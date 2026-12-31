"""Tests of the complete flow. Run from the project folder: python -m pytest"""
import json
import sqlite3
from datetime import date, datetime, time, timedelta
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient

import run
from conftest import make_user
from evaluation import evaluate
from percy import alerts, approvals, attachments, config, database, dates, digest, google_calendar
from percy import llm, mailbox, mailer, notify, polls, telegram_bot, users, web, worker
from training import install, prepare


REAL_DELETE_FORWARDED = mailbox.delete_forwarded  # conftest.py replaces it with a fake


def raw_mail(user, sender="dean@thws.de", subject="Hello", body="Text", to=None, cc=None):
    """A mail as Gmail forwards it: the original mail plus the forwarding headers."""
    message = EmailMessage()
    message["Delivered-To"] = config.PERCY_EMAIL
    message["X-Forwarded-For"] = f"{user['email']} {config.PERCY_EMAIL}"
    message["Message-ID"] = f"<{subject}-{sender}>".replace(" ", "_")
    message["From"], message["To"], message["Subject"] = sender, to or user["email"], subject
    if cc:
        message["Cc"] = cc
    message["Date"] = "Wed, 30 Dec 2026 09:59:00 +0100"
    message.set_content(body)
    return message.as_bytes()


@pytest.fixture
def model(monkeypatch):
    """Decides what the language model answers."""
    class Model:
        label, scheduling, event, calls = "fyi", "none", None, 0

        def triage(self, *args, **kwargs):
            self.calls += 1
            if self.label == "unknown":
                return None
            return llm.Triage(label=self.label, summary="A summary.", deadline=None,
                              scheduling=self.scheduling)

    fake = Model()
    monkeypatch.setattr(llm, "triage", fake.triage)
    monkeypatch.setattr(llm, "find_event", lambda *args: fake.event)
    monkeypatch.setattr(llm, "summarise_fyi", lambda lines: f"Short text about {len(lines)} mails.")
    return fake


def saved_mails():
    return database.fetch_all("SELECT * FROM emails")


# ---------------------------------------------------------------- sorting and alerts

def test_urgent_mail_is_alerted_once(user, model, outside_world):
    model.label = "urgent"
    worker.handle_mail(raw_mail(user, subject="Exam moved"))
    alerts.send_alerts()
    assert len(outside_world.telegrams) == 1
    assert "Exam moved" in outside_world.telegrams[0]["text"]


def test_same_mail_is_handled_only_once(user, model):
    worker.handle_mail(raw_mail(user))
    worker.handle_mail(raw_mail(user))
    assert model.calls == 1


def test_mail_body_is_never_stored(user, model):
    worker.handle_mail(raw_mail(user, body="very secret text"))
    assert "very secret text" not in config.DATABASE.read_bytes().decode("latin-1")


def test_mail_of_strangers_and_of_percy_is_ignored(user, model):
    worker.handle_mail(raw_mail(user, sender="percy@gmail.com"))
    worker.handle_mail(raw_mail({"email": "stranger@gmail.com"}, to=user["email"]))
    assert not saved_mails()


def test_users_only_get_their_own_mail(user, model):
    other = make_user("other@gmail.com")
    worker.handle_mail(raw_mail(other, to="prof@gmail.com, other@gmail.com"))
    assert [mail["user_id"] for mail in saved_mails()] == [other["id"]]


def test_only_selected_senders(user, model):
    users.update(user["id"], mail_scope="selected", allowed_senders="dean@thws.de\n@uni.de")
    for sender in ("dean@thws.de", "anna@uni.de", "shop@other.com", "x@fakeuni.de"):
        worker.handle_mail(raw_mail(user, sender=sender))
    assert [mail["sender"] for mail in saved_mails()] == ["dean@thws.de", "anna@uni.de"]


def test_quiet_hours_hold_back_the_alert(user, model, outside_world):
    users.update(user["id"], quiet_start="22:00", quiet_end="07:00")
    outside_world.set_time("2026-12-30T23:00")
    model.label = "urgent"
    worker.handle_mail(raw_mail(user))
    assert not outside_world.telegrams
    outside_world.set_time("2026-12-31T07:00")
    alerts.send_alerts()
    assert len(outside_world.telegrams) == 1


def test_failed_alert_is_tried_again(user, model, outside_world, monkeypatch):
    model.label = "urgent"
    with monkeypatch.context() as broken:
        broken.setattr(notify, "telegram", lambda *a, **v: 1 / 0)
        worker.handle_mail(raw_mail(user))
    alerts.send_alerts()
    assert len(outside_world.telegrams) == 1


@pytest.mark.parametrize("status, sent_by_email", [("delivered", False), ("failed", True)])
def test_whatsapp_falls_back_to_email(user, model, outside_world, monkeypatch, status, sent_by_email):
    users.update(user["id"], channel="whatsapp", whatsapp_number="+4915112345678")
    monkeypatch.setattr(notify.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(notify, "_twilio", lambda method, path, data=None: {
        "sid": "SM1", "status": "queued" if method == "POST" else status, "error_code": 63016})
    model.label = "urgent"
    worker.handle_mail(raw_mail(user))
    alerts.send_alerts()
    assert len(outside_world.mails) == sent_by_email
    assert saved_mails()[0]["alerted"] == 1


def test_mail_waits_while_the_model_is_down(user, model, monkeypatch):
    database.set_state("last_uid", 5)
    monkeypatch.setattr(mailbox, "read_new", lambda last: [(6, raw_mail(user))] if last < 6 else [])

    def down(*args):
        raise llm.LLMUnavailable("off")
    with monkeypatch.context() as broken:
        broken.setattr(llm, "triage", down)
        worker.run_once()
    assert database.get_state("last_uid") == "5"
    worker.run_once()
    assert database.get_state("last_uid") == "6" and len(saved_mails()) == 1


def test_broken_mail_does_not_block_the_next_one(user, model, monkeypatch):
    database.set_state("last_uid", 5)
    monkeypatch.setattr(mailbox, "read_new", lambda last: [(6, None), (7, raw_mail(user))])
    worker.read_new_mail()
    assert len(saved_mails()) == 1 and database.get_state("last_uid") == "7"


def test_mailbox_is_cleaned_once_a_day(outside_world, monkeypatch):
    worker.delete_old_mail()
    assert not outside_world.cleanups, "Percy has not handled any mail yet"
    database.set_state("last_uid", 9)
    worker.delete_old_mail()
    worker.delete_old_mail()
    assert outside_world.cleanups == [(9, 3)]
    outside_world.set_time("2026-12-31T10:00")
    monkeypatch.setattr(config, "DELETE_MAIL_DAYS", 0)
    worker.delete_old_mail()
    assert len(outside_world.cleanups) == 1, "0 means never"


def test_only_old_forwarded_mail_goes_to_the_bin(user, monkeypatch):
    own = b"Delivered-To: percy@gmail.com\r\nSubject: Security alert\r\n\r\n"
    by_hand = b"Delivered-To: percy@gmail.com\r\nSubject: Fwd: Budget\r\n\r\n"
    mails, calls = {1: raw_mail(user), 2: own, 3: by_hand}, []

    class Inbox:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def uid(self, command, *args):
            calls.append((command, *args))
            if command == "search":
                return "OK", [b"1 2 3"]
            return "OK", [(b"", mails[int(args[0])])]

    monkeypatch.setattr(mailbox, "_open_inbox", lambda readonly: Inbox())
    assert REAL_DELETE_FORWARDED(last_uid=9, days=3) == 2
    assert calls[0][2] == "UID 1:9 BEFORE 27-Dec-2026"
    assert [call[1] for call in calls if call[0] == "store"] == ["1", "3"]


def test_google_confirmation_is_passed_on(user, model, outside_world):
    link = "https://mail-settings.google.com/mail/vf-abc"
    body = f"{user['email']} has requested to automatically forward mail to percy@gmail.com.\n{link}\n"
    stranger = {"email": "nobody@gmail.com"}  # Google writes to Percy directly, no user forwards it
    worker.handle_mail(raw_mail(stranger, sender="forwarding-noreply@google.com", body=body))
    to, _, text, _ = outside_world.mails[0]
    assert to == user["email"] and link in text and not saved_mails()


# ---------------------------------------------------------------- the language model's answers

def test_unreadable_answer_is_tried_twice(monkeypatch):
    answers = ["no json", '{"label": "urgent", "summary": "x", "deadline": null, "scheduling": "none"}']
    monkeypatch.setattr(llm, "_chat", lambda *args: answers.pop(0))
    assert llm.triage("a@b.de", "s", "b", config.now()).label == "urgent"
    monkeypatch.setattr(llm, "_chat", lambda *args: "no json")
    assert llm.triage("a@b.de", "s", "b", config.now()) is None


def test_prompt_contains_rules_date_and_attachments(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "_chat", lambda *args: seen.extend(args[:2]) or "")
    llm.triage("a@b.de", "s", "b", config.now(), "PDF text", "The {dean} is urgent")
    assert "The {dean} is urgent" in seen[0]
    assert "Wednesday, 2026-12-30" in seen[1] and "PDF text" in seen[1]


BOARD_MAIL = "The faculty board meets on Monday, 11 January 2027 at 14:00 in room H.1.5."


@pytest.mark.parametrize("answer, expected", [
    ('"Monday, 11 January 2027", "time_words": "14:00"', llm.Event(date(2027, 1, 11), time(14), None)),
    ('"Monday, 11 January 2027 at 14:00", "time_words": null', llm.Event(date(2027, 1, 11), None, None)),
    ('"Wednesday, 2026-12-30", "time_words": "23:29"', None),    # not in the mail: the arrival time
    ('"14:00", "time_words": "14:00"', None),                   # not a date
])
def test_event_date_must_come_from_the_mail(monkeypatch, answer, expected):
    monkeypatch.setattr(llm, "_chat", lambda *a: f'{{"date_words": {answer}, "duration_minutes": null}}')
    assert llm.find_event("Faculty board meeting", BOARD_MAIL, config.now()) == expected


@pytest.mark.parametrize("words, expected", [
    ("11 January", "2027-01-11"), ("11.01.2027", "2027-01-11"), ("Montag, den 11. Januar 2027", "2027-01-11"),
    ("11.1.", "2027-01-11"), ("tomorrow", "2026-12-31"), ("heute", "2026-12-30"), ("nächsten Freitag", "2027-01-01"),
    ("Friday", "2027-01-01"), ("soon", "None"), ("2 pm", "None"), ("", "None"),
])
def test_read_date(words, expected):
    assert str(dates.read_date(words, config.now())) == expected


@pytest.mark.parametrize("words, expected", [
    ("14:00", time(14)), ("14.30 Uhr", time(14, 30)), ("17 Uhr", time(17)), ("2 pm", time(14)), ("12 am", time(0)),
    ("9:15-10:45", time(9, 15)), ("room 5", None), ("99:99", None),
])
def test_read_time(words, expected):
    assert dates.read_time(words) == expected


# ---------------------------------------------------------------- digest

@pytest.mark.parametrize("last, now, expected", [
    ("2026-12-30T07:00", "2026-12-30T07:59", False),
    ("2026-12-30T07:00", "2026-12-30T08:00", True),
    ("2026-12-30T08:00", "2026-12-30T17:00", False),
    ("2026-12-30T08:01", "2026-12-30T18:05", True),
    ("2026-12-29T18:00", "2026-12-30T00:30", False),
    ("2026-12-29T12:00", "2026-12-30T00:30", True),   # Percy was off at 18:00
])
def test_digest_is_due(last, now, expected):
    last, now = (datetime.fromisoformat(t).replace(tzinfo=config.TIMEZONE) for t in (last, now))
    assert digest.is_due("08:00,18:00", last, now) is expected


def test_digest_lists_important_mail_and_is_sent_once(user, model, outside_world):
    for label in ("action", "unknown", "fyi", "noise"):
        model.label = label
        worker.handle_mail(raw_mail(user, subject=f"Mail {label}"))
    outside_world.set_time("2026-12-30T18:00")
    digest.send_due_digests()
    digest.send_due_digests()
    text, = (telegram["text"] for telegram in outside_world.telegrams)
    assert "Mail action" in text and "Mail unknown" in text and "Short text about 1 mails" in text
    assert "Mail noise" not in text


# ---------------------------------------------------------------- calendar and meetings

def test_fixed_date_goes_into_the_calendar(user, model, outside_world):
    model.scheduling = "event"
    model.event = llm.Event(date(2027, 1, 11), time(10), None)
    worker.handle_mail(raw_mail(user, subject="Re: Board", body="https://meet.google.com/abc-defg-hij"))
    email, title, start, end, text = outside_world.events[0]
    assert (email, title) == (user["email"], "Board")
    assert start.isoformat() == "2027-01-11T10:00:00+01:00" and end - start == timedelta(hours=1)
    assert "meet.google.com/abc-defg-hij" in text


def test_past_dates_are_not_added(user, model, outside_world):
    model.scheduling = "event"
    model.event = llm.Event(date(2026, 1, 11), None, None)
    worker.handle_mail(raw_mail(user))
    assert not outside_world.events


def test_meeting_between_percy_users_needs_only_the_approval(user, model, outside_world):
    make_user("colleague@gmail.com")
    outside_world.busy.append((datetime(2027, 1, 1, 9, tzinfo=config.TIMEZONE),
                               datetime(2027, 1, 1, 10, 30, tzinfo=config.TIMEZONE)))
    model.scheduling = "request"
    worker.handle_mail(raw_mail(user, sender="colleague@gmail.com", subject="Meet?"))
    worker.handle_mail(raw_mail(user, sender="colleague@gmail.com", subject="Re: Meet?"))
    polls.continue_polls()
    assert not outside_world.events and not outside_world.mails
    assert approvals.answer(open_approval(), True)
    polls.continue_polls()
    assert {event[0] for event in outside_world.events} == {"prof@gmail.com", "colleague@gmail.com"}
    assert outside_world.events[0][2].isoformat() == "2027-01-01T11:00:00+01:00"


def test_urgent_mail_never_starts_a_poll(user, model, outside_world):
    model.label, model.scheduling = "urgent", "request"
    worker.handle_mail(raw_mail(user, body="The server is down. Please call me immediately."))
    assert len(outside_world.telegrams) == 1
    assert not outside_world.mails and not database.fetch_all("SELECT * FROM polls")


def test_twilio_error_shows_the_reason(monkeypatch):
    class Reply:
        ok, status_code = False, 400

        def json(self):
            return {"message": "Not available on a trial account"}

    monkeypatch.setattr(notify.requests, "request", lambda *args, **kwargs: Reply())
    with pytest.raises(RuntimeError, match="400: Not available on a trial account"):
        notify.check_twilio()


def start_poll(user, model):
    model.scheduling = "request"
    worker.handle_mail(raw_mail(user, sender="anna@uni.de", subject="Meet?",
                                to=f"{user['email']}, ben@uni.de", cc="cc@uni.de"))
    return {v["email"]: v["token"] for v in database.fetch_all("SELECT * FROM voters")}


def vote(tokens, **choices):
    """vote(tokens, anna=1, ben=0)"""
    client = TestClient(web.app)
    for name, choice in choices.items():
        assert client.post(f"/vote/{tokens[name + '@uni.de']}", data={"choice": choice}).status_code == 200


def open_approval():
    """The secret approval token of the poll that waits for the professor, or None."""
    poll = database.fetch_one("SELECT approval_token FROM polls WHERE status = 'approval'")
    return poll["approval_token"] if poll else None


def poll_status():
    return database.fetch_one("SELECT status FROM polls")["status"]


def test_poll_from_request_to_invitation(user, model, outside_world):
    tokens = start_poll(user, model)
    assert set(tokens) == {"anna@uni.de", "ben@uni.de", "cc@uni.de"}
    page = TestClient(web.app).get(f"/vote/{tokens['anna@uni.de']}").text
    assert "January 2027" in page and page.count('type="radio"') == 6
    vote(tokens, anna=1, cc=1)
    polls.continue_polls()
    assert open_approval() is None, "Ben has not voted yet"
    vote(tokens, ben=1)
    polls.continue_polls()
    polls.continue_polls()
    assert not outside_world.events, "the professor has not answered yet"
    question = outside_world.telegrams[-1]
    assert "approval required" in question["text"] and "Meet?" in question["text"]
    assert [b["text"] for b in question["reply_markup"]["inline_keyboard"][0]] == ["Approve", "Decline"]

    outside_world.mails.clear()
    assert approvals.answer(open_approval(), True)
    polls.continue_polls()
    polls.continue_polls()
    assert len(outside_world.events) == 1 and len(outside_world.mails) == 3
    assert "BEGIN:VCALENDAR" in outside_world.mails[0][3]
    assert "closed" in TestClient(web.app).post(f"/vote/{tokens['cc@uni.de']}", data={"choice": 0}).text


def test_cc_people_get_24_hours(user, model, outside_world):
    vote(start_poll(user, model), anna=1, ben=1)
    polls.continue_polls()
    outside_world.set_time("2026-12-31T09:59")
    polls.continue_polls()
    assert poll_status() == "open"
    outside_world.set_time("2026-12-31T10:00")
    polls.continue_polls()
    assert poll_status() == "approval"


@pytest.mark.parametrize("sender, others, winner", [
    (2, [0], 2),        # a tie: the sender decides
    (2, [0, 0], 0),     # the majority decides
    (None, [3, 1], 1),  # a tie, and the sender did not vote: the earlier time
    (5, [1], 1),        # the sender's time is not free any more
    (5, [], None),
])
def test_choose_slot(sender, others, winner):
    voters = [{"choice": choice} for choice in [sender, *others]]
    assert polls.choose_slot(voters, free=[0, 1, 2, 3, 4]) == winner


def test_no_answer_means_yes_after_24_hours(user, model, outside_world):
    vote(start_poll(user, model), anna=1, ben=1, cc=1)
    polls.continue_polls()
    outside_world.set_time("2026-12-31T09:59")
    polls.continue_polls()
    assert not outside_world.events
    outside_world.set_time("2026-12-31T10:00")
    polls.continue_polls()
    assert len(outside_world.events) == 1 and poll_status() == "done"


def test_declined_meeting_is_not_booked(user, model, outside_world):
    vote(start_poll(user, model), anna=1, ben=1, cc=1)
    polls.continue_polls()
    outside_world.mails.clear()
    client, page = TestClient(web.app), f"/approve/{open_approval()}"
    assert "Is this time OK?" in client.get(page).text
    assert "Declined" in client.post(page, data={"answer": "no"}).text
    assert "already answered" in client.post(page, data={"answer": "yes"}).text
    polls.continue_polls()
    assert not outside_world.events and poll_status() == "failed"
    assert [mail[1] for mail in outside_world.mails] == ["Meeting not confirmed: Meet?"] * 3


def test_approval_waits_for_the_end_of_quiet_hours(user, model, outside_world):
    tokens = start_poll(user, model)
    users.update(user["id"], quiet_start="09:00", quiet_end="12:00")
    vote(tokens, anna=1, ben=1, cc=1)
    assert poll_status() == "open"
    outside_world.set_time("2026-12-30T12:00")
    polls.continue_polls()
    assert poll_status() == "approval"


def test_time_that_is_taken_in_the_meantime_is_not_booked(user, model, outside_world):
    vote(start_poll(user, model), anna=0, ben=0, cc=0)
    polls.continue_polls()
    slot = polls.slots_of(database.fetch_one("SELECT * FROM polls"))[0]
    outside_world.busy.append(slot)
    approvals.answer(open_approval(), True)
    polls.continue_polls()
    assert not outside_world.events and "No meeting time found" in outside_world.telegrams[-1]["text"]


def test_telegram_button_books_at_once_and_only_once(user, model, outside_world, monkeypatch):
    vote(start_poll(user, model), anna=1, ben=1, cc=1)
    press = {"id": "q", "data": f"yes:{open_approval()}",
             "message": {"chat": {"id": 42}, "message_id": 5, "text": "Is this time OK?"}}
    calls = []

    def telegram(method, **values):
        calls.append((method, values))
        return [{"update_id": n, "callback_query": press} for n in (8, 9)]  # pressed twice

    monkeypatch.setattr(notify, "telegram", telegram)
    telegram_bot.read_updates()
    assert len(outside_world.events) == 1 and poll_status() == "done"
    methods = [method for method, _ in calls if method != "sendMessage"]
    assert methods == ["getUpdates", "answerCallbackQuery", "editMessageText",
                       "answerCallbackQuery", "editMessageReplyMarkup"]
    assert "You approved" in calls[2][1]["text"]


def test_check_command_runs(monkeypatch, capsys):
    monkeypatch.setattr(run.config, "PERCY_APP_PASSWORD", "")
    monkeypatch.setattr(run.config, "TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(run.config, "TWILIO_ACCOUNT_SID", "")
    monkeypatch.setattr(run.llm, "check_model", lambda: None)
    run.check()
    output = capsys.readouterr().out
    assert "[ OK ] Telegram bot" in output and "[ -- ] Google Calendar key" in output


def test_bot_token_never_appears_in_the_log(user, monkeypatch, caplog):
    def refuse(url, **values):
        reply = notify.requests.Response()
        reply.status_code, reply.url = 502, url
        return reply

    monkeypatch.undo()
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:SECRET")
    monkeypatch.setattr(notify.requests, "post", refuse)
    assert notify.send(user, "Title", "Text") is False
    assert "502" in caplog.text and "SECRET" not in caplog.text


def test_old_database_is_upgraded():
    with sqlite3.connect(config.DATABASE) as old:
        old.executescript("DROP TABLE voters; DROP TABLE polls; CREATE TABLE polls (id INTEGER PRIMARY KEY, "
                          "user_id INTEGER, title TEXT, slots TEXT, status TEXT, closes_at TEXT, created_at TEXT);"
                          "INSERT INTO polls (title) VALUES ('kept');")
    database.create_tables()
    database.create_tables()
    poll = database.fetch_one("SELECT * FROM polls")
    assert poll["title"] == "kept" and poll["approve_until"] is None


def test_same_subject_starts_a_new_poll_only_after_the_old_one(user, model):
    def ask(subject, number):
        mail = raw_mail(user, sender="anna@uni.de", subject=subject)
        worker.handle_mail(mail.replace(b"Message-ID: <", b"Message-ID: <%d" % number))
        return len(database.fetch_all("SELECT id FROM polls"))

    model.scheduling = "request"
    assert ask("Thesis meeting", 1) == 1
    assert ask("Thesis meeting", 2) == 1, "the first poll is still open"
    database.execute("UPDATE polls SET status = 'done'")
    assert ask("Re: Thesis meeting", 3) == 1, "only a reply"
    assert ask("Thesis meeting", 4) == 2


def test_poll_mail_lists_everybody(user, model, outside_world):
    start_poll(user, model)
    text = outside_world.mails[0][2]
    assert all(email in text for email in ("prof@gmail.com", "anna@uni.de", "ben@uni.de", "cc@uni.de"))
    assert "If someone is missing" in text


def test_whatsapp_example_uses_the_template(monkeypatch):
    sent = []
    monkeypatch.setattr(notify.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(config, "TWILIO_EXAMPLE_TEMPLATE", "HX1")
    monkeypatch.setattr(notify, "_twilio", lambda method, path, data=None: sent.append(data) or {
        "sid": "SM1", "status": "delivered"})
    notify.send_whatsapp_example("+4915112345678")
    assert sent[0]["ContentSid"] == "HX1" and "Body" not in sent[0]


def test_wrong_votes_are_refused(user, model):
    token = start_poll(user, model)["anna@uni.de"]
    client = TestClient(web.app)
    assert client.post(f"/vote/{token}", data={"choice": 99}).status_code == 400
    assert client.post("/vote/wrong", data={"choice": 0}).status_code == 404
    assert all(v["choice"] is None for v in database.fetch_all("SELECT choice FROM voters"))


def test_poll_without_votes_fails_after_48_hours(user, model, outside_world):
    start_poll(user, model)
    outside_world.set_time("2027-01-01T10:00")
    polls.continue_polls()
    assert not outside_world.events
    assert "No meeting time found" in outside_world.telegrams[-1]["text"]


@pytest.mark.parametrize("changes", [
    {"to": "all-staff@thws.de"},                                              # mailing list
    {"sender": "no-reply@shop.de"},
    {"to": "prof@gmail.com, " + ", ".join(f"p{i}@uni.de" for i in range(9))},  # too many people
])
def test_no_poll_for_lists_and_robots(user, model, outside_world, changes):
    model.scheduling = "request"
    worker.handle_mail(raw_mail(user, **changes))
    assert not outside_world.mails


# ---------------------------------------------------------------- reading mail

def test_parse_html_and_german_mail(user):
    message = EmailMessage()
    message["From"] = "Prüfungsamt <Amt@THWS.de>"
    message["Subject"] = "Prüfung verschoben"
    message.set_content("<style>x{}</style><p>Raum</p><p>B2 &amp; B3</p>", subtype="html")
    mail = mailbox.parse(message.as_bytes())
    assert (mail.sender, mail.subject, mail.body) == ("amt@thws.de", "Prüfung verschoben", "Raum\nB2 & B3")
    assert mail.message_id


@pytest.mark.parametrize("prefix, line", [
    ("Fwd: ", "---------- Forwarded message ---------\nFrom: Dean <dean@thws.de>\nDate: Wed"),
    ("WG: ", "Von: Dekan <Dean@thws.de>\nGesendet: Mittwoch"),
])
def test_mail_forwarded_by_hand(user, model, prefix, line):
    message = EmailMessage()
    message["Delivered-To"] = message["To"] = config.PERCY_EMAIL
    message["From"], message["Subject"] = user["email"], prefix + "Budget"
    message.set_content(f"{line}\nSubject: Budget\n\nPlease check it.")
    worker.handle_mail(message.as_bytes())
    mail, = saved_mails()
    assert (mail["user_id"], mail["sender"], mail["subject"]) == (user["id"], "dean@thws.de", "Budget")


def test_evaluation_counts_right_and_wrong_answers():
    def answer(kind, expected, got):
        return {"kind": kind, "expected": expected, "got": got, "seconds": 2,
                "expected_scheduling": "none", "got_scheduling": "none"}
    scores = evaluate.calculate_scores([
        answer("real", "urgent", "urgent"), answer("real", "urgent", "fyi"),
        answer("with files", "noise", "urgent"), answer("synthetic", "fyi", "no answer")])
    urgent = scores["kinds"]["all"]["labels"]["urgent"]
    assert (urgent["precision"], urgent["recall"]) == (0.5, 0.5)
    assert scores["kinds"]["all"]["accuracy"] == 0.25 and scores["kinds"]["real"]["accuracy"] == 0.5


def test_dataset_parts_do_not_share_mails():
    parts = [(config.ROOT / "dataset" / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
             for name in ("train", "validation", "test")]
    groups = [{json.loads(line)["group"] for line in part} for part in parts]
    assert not (groups[0] & groups[1] or groups[0] & groups[2] or groups[1] & groups[2])


def test_training_example_is_what_percy_asks_and_expects():
    mail = json.loads((config.ROOT / "dataset" / "train.jsonl").read_text(encoding="utf-8").splitlines()[0])
    pair = prepare.example(mail, "Everything from a@b.de is urgent.", "urgent")
    assert mail["subject"] in pair["question"] and "a@b.de" in pair["question"]
    answer = llm.Triage.model_validate_json(pair["answer"].removesuffix("<|im_end|>"))
    assert answer.label == "urgent" and answer.summary == mail["summary"]


def test_trained_model_keeps_the_settings_of_the_normal_model():
    settings = "# FROM qwen3:1.7b\n\nFROM C:\\models\\sha256-1\nTEMPLATE \"x\"\nPARAMETER top_k 20"
    result = install.use_our_model(settings)
    assert "\nFROM ./percy-1.7b.gguf\nTEMPLATE" in result and "PARAMETER top_k 20" in result


def test_broken_and_unknown_files_only_give_their_name():
    assert attachments.read("a.pdf", b"not a pdf") == "File: a.pdf (cannot be read)"
    assert attachments.read("virus.exe", b"MZ") == "File: virus.exe (cannot be read)"


@pytest.mark.parametrize("name, words", [
    ("exam_note.pdf", "tell us by 11:30"), ("scan_court.pdf", "14:00"),
    ("agreement_draft.docx", "Who owns the results?"), ("open_items.xlsx", "today 16:00"),
    ("speaker_info.pptx", "biography"), ("card_statement.csv", "Sao Paulo"),
    ("lab_display.jpg", "GAS LEAK"), ("colloquium.ics", "20260514T100000")])
def test_every_file_type_can_be_read(name, words):
    file = config.ROOT / "dataset" / "attachments" / name
    text = attachments.read(name, file.read_bytes())
    assert words.replace(" ", "") in text.replace(" ", "")  # text recognition loses some spaces


def test_attachments_of_a_mail_are_read_but_not_small_logos():
    message = EmailMessage()
    message["From"], message["Subject"] = "a@b.de", "Files"
    message.set_content("See attached")
    message.add_attachment(b"Meeting at 9", maintype="text", subtype="plain", filename="note.txt")
    message.add_attachment(b"tiny", maintype="image", subtype="png", filename="logo.png")
    text = mailbox.parse(message.as_bytes()).attachment_text
    assert "Meeting at 9" in text and "logo" not in text


def test_every_mail_has_a_formal_greeting_and_signature():
    text = mailer.LETTER.format(text="The meeting {A} is confirmed.")
    assert text.startswith("Dear Sir or Madam,\n\nThe meeting {A}") and "Kind regards,\nPercy" in text


# ---------------------------------------------------------------- website

SETTINGS = {"digest_time": ["09:00", "", ""], "mail_scope": "all", "channel": "email"}


def test_setup_from_homepage_to_saved_settings(outside_world):
    client = TestClient(web.app)
    client.post("/", data={"email": "New@Gmail.com"})
    to, subject, text, _ = outside_world.mails[0]
    assert (to, subject) == ("new@gmail.com", "Set up Percy")
    user = users.find(email="new@gmail.com")
    assert f"/settings/{user['token']}" in text and not user["active"]
    assert "do not share" in text and "If you lose it" in text

    page = client.post(f"/settings/{user['token']}", data=SETTINGS)
    assert "Your settings are saved" in page.text
    user = users.find(email="new@gmail.com")
    assert user["active"] and user["digest_times"] == "09:00"


def test_errors_open_the_first_wrong_step(user):
    wrong = {**SETTINGS, "channel": "whatsapp", "whatsapp_number": "123", "digest_time": [""]}
    page = TestClient(web.app).post(f"/settings/{user['token']}", data=wrong).text
    assert 'data-start="2"' in page and page.count('role="alert"') == 2


def test_setup_first_and_overview_afterwards(user):
    client = TestClient(web.app)
    new = users.create("new@gmail.com")
    assert 'data-start="1"' in client.get(f"/settings/{new['token']}").text
    page = f"/settings/{user['token']}"
    assert "Percy is ready" in client.get(page).text
    assert 'data-start="4"' in client.get(page + "?step=4").text


def test_forwarding_guide_shows_whether_it_works(user, model):
    client, page = TestClient(web.app), f"/settings/{user['token']}/forwarding"
    assert "has not received an email from you yet" in client.get(page).text
    worker.handle_mail(raw_mail(user))
    assert "Forwarding works" in client.get(page).text
    assert client.get("/settings/wrong/forwarding").status_code == 404


def test_calendar_guide_checks_the_sharing(user, monkeypatch):
    client, page = TestClient(web.app), f"/settings/{user['token']}/calendar"
    monkeypatch.setattr(google_calendar, "is_configured", lambda: True)
    monkeypatch.setattr(google_calendar, "percy_calendar_address", lambda: "percy@robot.com")
    monkeypatch.setattr(google_calendar, "is_shared", lambda email: False)
    assert "cannot open your calendar yet" in client.get(page).text
    monkeypatch.setattr(google_calendar, "is_shared", lambda email: email == user["email"])
    text = client.get(page).text
    assert "Percy can open your calendar" in text and "percy@robot.com" in text


@pytest.mark.parametrize("role, enough", [
    ("reader", False), ("writerWithoutPrivateAccess", True), ("writer", True)])
def test_calendar_permission(monkeypatch, role, enough):
    class Reply:
        ok = True

        def json(self):
            return {"accessRole": role}

    class Session:
        def get(self, *args, **kwargs):
            return Reply()

    monkeypatch.setattr(google_calendar, "_session", Session)
    assert google_calendar.is_shared("prof@gmail.com") is enough


def test_link_is_not_sent_twice_in_a_minute(outside_world):
    users.send_settings_link("a@b.de")
    users.send_settings_link("a@b.de")
    outside_world.set_time("2026-12-30T10:02")
    users.send_settings_link("a@b.de")
    assert [mail[1] for mail in outside_world.mails] == ["Set up Percy", "Your Percy settings"]


@pytest.mark.parametrize("wrong", [
    {"digest_time": [""]}, {"digest_time": ["25:00"]}, {"channel": "fax"},
    {"channel": "whatsapp", "whatsapp_number": "123"}, {"mail_scope": "selected"},
    {"quiet_start": "22:00"}, {"quiet_start": "22:00", "quiet_end": "22:00"},
    {"use_calendar": "true"},   # the calendar is not shared
])
def test_wrong_settings_are_refused(user, wrong):
    reply = TestClient(web.app).post(f"/settings/{user['token']}", data={**SETTINGS, **wrong})
    assert reply.status_code == 400 and 'role="alert"' in reply.text
    assert users.find(id=user["id"])["channel"] == "telegram"


def test_delete_removes_everything(user, model):
    start_poll(user, model)
    TestClient(web.app).post(f"/settings/{user['token']}/delete")
    for table in ("users", "emails", "polls", "voters"):
        assert not database.fetch_all(f"SELECT * FROM {table}")


def test_telegram_is_connected_with_the_start_link(monkeypatch):
    person = users.create("new@gmail.com")
    update = {"update_id": 7, "message": {"chat": {"id": 99}, "text": f"/start {person['telegram_code']}"}}
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(notify, "telegram", lambda method, **v: [update] if method == "getUpdates" else {})
    telegram_bot.read_updates()
    assert users.find(email="new@gmail.com")["telegram_chat_id"] == "99"
    assert database.get_state("telegram_offset") == "8"
    assert users.find(telegram_code=person["telegram_code"]) is None, "the link works only once"
