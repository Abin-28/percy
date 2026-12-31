"""Meeting polls: vote on a time, ask the user for approval, then book the meeting.

The status of a poll:
    open      -> people are voting
    approval  -> the user was asked and has not answered yet
    approved  -> the user said yes            -> done
    declined  -> the user said no             -> failed
    done      -> the meeting is booked
    failed    -> there is no meeting
"""
import json
import logging
import re
import secrets
import threading
from collections import Counter
from datetime import datetime, timedelta, timezone

from . import alerts, config, database, google_calendar, mailer, notify, users

log = logging.getLogger(__name__)
_one_at_a_time = threading.Lock()

POLL_TIME = timedelta(hours=48)        # a poll never takes longer than this
WAIT_FOR_CC = timedelta(hours=24)      # time for the Cc people after all others have voted
APPROVAL_TIME = timedelta(hours=24)    # no answer from the user in this time means yes


# ---------------------------------------------------------------- 1. start

def start(user, title: str, slots: list[tuple], required: list[str], optional: list[str]) -> None:
    """Send everybody a voting link."""
    poll_id = _save(user, title, slots)
    people = "\n".join(f"- {email}" for email in [user["email"], *required, *optional])
    for email in required + optional:
        token = _add_voter(poll_id, email, email in required)
        _try_to_mail(email, f"Choose a time: {title}",
                     f"On behalf of {user['email']}, Percy is arranging the meeting \"{title}\".\n\n"
                     "Please choose a suitable time within 24 hours:\n"
                     f"{config.PUBLIC_URL}/vote/{token}\n\n"
                     f"The following people are invited:\n{people}\n\n"
                     f"If someone is missing, please write to {user['email']} again, with a new subject "
                     "and with all participants in To or Cc.")
    notify.send(user, "Meeting poll started", f"Percy has asked the following people to choose a time for "
                                              f"\"{title}\":\n{', '.join(required + optional)}")
    log.info("Sent a meeting poll to %s people for user %s", len(required + optional), user["id"])


def start_without_vote(user, title: str, slot: tuple, people: list[str]) -> None:
    """Percy knows all calendars, so there is only one time and everybody has already "chosen" it."""
    poll_id = _save(user, title, [slot])
    for email in people:
        _add_voter(poll_id, email, required=True, choice=0)


def _save(user, title: str, slots: list[tuple]) -> int:
    slots_json = json.dumps([[start.isoformat(), end.isoformat()] for start, end in slots])
    return database.execute(
        "INSERT INTO polls (user_id, title, slots, closes_at) VALUES (?, ?, ?, ?)",
        user["id"], title, slots_json, (config.now() + POLL_TIME).isoformat())


def _add_voter(poll_id: int, email: str, required: bool, choice: int | None = None) -> str:
    token = secrets.token_urlsafe(24)  # a personal link, so nobody can vote for others
    database.execute("INSERT INTO voters (poll_id, email, token, required, choice) VALUES (?, ?, ?, ?, ?)",
                     poll_id, email, token, int(required), choice)
    return token


def slots_of(poll) -> list[tuple]:
    return [(datetime.fromisoformat(start), datetime.fromisoformat(end))
            for start, end in json.loads(poll["slots"])]


def slot_text(slot: tuple) -> str:
    return f"{slot[0]:%A, %d %B %Y, %H:%M} - {slot[1]:%H:%M}"


# ---------------------------------------------------------------- 2. next step

def continue_polls() -> None:
    """Take every unfinished poll one step further, if it is time for that.

    Called every minute, and at once after a vote or an answer. The lock makes sure that two calls
    at the same time do not book the same meeting twice.
    """
    with _one_at_a_time:
        for poll in database.fetch_all("SELECT * FROM polls WHERE status NOT IN ('done', 'failed')"):
            try:
                _continue(poll)
            except Exception:  # for example no internet: try again in the next round
                log.exception("Could not continue poll %s", poll["id"])


def _continue(poll) -> None:
    user = users.find(id=poll["user_id"])
    voters = database.fetch_all("SELECT * FROM voters WHERE poll_id = ? ORDER BY id", poll["id"])
    if poll["status"] == "open":
        is_quiet = alerts.is_quiet(user["quiet_start"], user["quiet_end"], config.now())
        if _voting_is_over(poll, voters) and not is_quiet:
            _ask_for_approval(user, poll, voters)
    elif poll["status"] == "declined":
        _cancel(user, poll, voters)
    elif poll["status"] == "approved" or config.now() >= datetime.fromisoformat(poll["approve_until"]):
        _book(user, poll, voters)


def _voting_is_over(poll, voters: list) -> bool:
    if all(voter["choice"] is not None for voter in voters):
        return True
    closes_at = datetime.fromisoformat(poll["closes_at"])
    if all(voter["choice"] is not None for voter in voters if voter["required"]):
        earlier = config.now() + WAIT_FOR_CC
        if earlier < closes_at:  # true only once: from then on, closes_at is the earlier time
            closes_at = earlier
            database.execute("UPDATE polls SET closes_at = ? WHERE id = ?", closes_at.isoformat(), poll["id"])
    return config.now() >= closes_at


def choose_slot(voters: list, free: list[int]) -> int | None:
    """The slot with the most votes. In a tie, the choice of the first voter, the sender, wins."""
    votes = Counter(voter["choice"] for voter in voters if voter["choice"] in free)
    if not votes:
        return None
    sender_choice = voters[0]["choice"]
    return min(votes, key=lambda choice: (-votes[choice], choice != sender_choice, choice))


def _free_slots(user, slots: list[tuple]) -> list[int]:
    """The positions of the slots that are in the future and still free in the user's calendar."""
    busy = google_calendar.busy_times([user["email"]], slots[0][0], slots[-1][1])
    return [i for i, slot in enumerate(slots) if slot[0] > config.now() and is_free(slot, busy)]


def is_free(slot: tuple, busy: list[tuple]) -> bool:
    return all(slot[1] <= start or slot[0] >= end for start, end in busy)


# ---------------------------------------------------------------- 3. approval

def _ask_for_approval(user, poll, voters: list) -> None:
    slots = slots_of(poll)
    chosen = choose_slot(voters, _free_slots(user, slots))
    if chosen is None:
        _fail(user, poll)
        return

    token = secrets.token_urlsafe(24)
    until = min(config.now() + APPROVAL_TIME, slots[chosen][0] - timedelta(hours=1))
    text = (f"Percy has found a time for the meeting \"{poll['title']}\":\n{slot_text(slots[chosen])}\n"
            f"Participants: {', '.join(voter['email'] for voter in voters)}\n\n"
            f"Is this time convenient for you? If you do not answer by {until:%A, %H:%M}, Percy will "
            "book the meeting.")
    if notify.ask_for_approval(user, text, token):  # otherwise: try again in the next round
        database.execute(
            "UPDATE polls SET status = 'approval', chosen = ?, approval_token = ?, approve_until = ? "
            "WHERE id = ?", chosen, token, until.isoformat(), poll["id"])
        log.info("Asked user %s to approve a meeting", user["id"])


def _cancel(user, poll, voters: list) -> None:
    database.execute("UPDATE polls SET status = 'failed' WHERE id = ?", poll["id"])
    for voter in voters:
        _try_to_mail(voter["email"], f"Meeting not confirmed: {poll['title']}",
                     f"Unfortunately, the chosen time for the meeting \"{poll['title']}\" is not "
                     f"convenient for {user['email']}. No meeting has been booked.\n\n"
                     f"Please contact {user['email']} directly to arrange another time.")
    log.info("User %s declined a meeting", user["id"])


def _fail(user, poll) -> None:
    database.execute("UPDATE polls SET status = 'failed' WHERE id = ?", poll["id"])
    notify.send(user, "No meeting time found", f"Unfortunately, Percy could not find a suitable time for "
                                               f"\"{poll['title']}\". Please arrange this meeting yourself.")


# ---------------------------------------------------------------- 4. booking

def _book(user, poll, voters: list) -> None:
    """Add the meeting to every connected calendar and email an invitation to the others."""
    slots = slots_of(poll)
    if poll["chosen"] not in _free_slots(user, slots):  # something else was booked in the meantime
        _fail(user, poll)
        return
    title, slot = poll["title"], slots[poll["chosen"]]
    people = [voter["email"] for voter in voters]
    description = f"Arranged by Percy for {user['email']}.\nParticipants: {', '.join(people)}"
    google_calendar.add_event(user["email"], title, *slot, description)
    database.execute("UPDATE polls SET status = 'done' WHERE id = ?", poll["id"])

    for email in people:
        if not _add_to_calendar(email, title, slot, description):
            _try_to_mail(email, f"Meeting confirmed: {title}",
                         f"The meeting \"{title}\" with {user['email']} has been confirmed:\n"
                         f"{slot_text(slot)}\n\nPlease find the calendar invitation in this email.",
                         calendar_invite=invitation(title, *slot, email))
    notify.send(user, "Meeting booked", f"The following meeting has been added to your calendar:\n\n"
                                        f"{title}\n{slot_text(slot)}\nParticipants: {', '.join(people)}")
    log.info("Booked a meeting for user %s", user["id"])


def _add_to_calendar(email: str, title: str, slot: tuple, description: str) -> bool:
    """Only for people who use Percy and allowed it. Returns False for everybody else."""
    if not users.lets_percy_book(email):
        return False
    try:
        google_calendar.add_event(email, title, *slot, description)
        return True
    except Exception:
        log.exception("Could not write into a calendar, sending an invitation instead")
        return False


def _try_to_mail(email: str, subject: str, text: str, calendar_invite: str = "") -> None:
    """One wrong address must not stop the mails to the other people."""
    try:
        mailer.send(email, subject, text, calendar_invite)
    except Exception as error:
        log.error("Could not send a meeting mail (%s)", type(error).__name__)


def invitation(title: str, start: datetime, end: datetime, attendee: str) -> str:
    """A calendar invitation in the iCalendar format (.ics)."""
    def utc(moment: datetime) -> str:
        return moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    safe_title = re.sub(r"([\\;,])", r"\\\1", title)
    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Percy//Meeting Scheduler//EN",
        "METHOD:REQUEST", "BEGIN:VEVENT",
        f"UID:{secrets.token_hex(16)}@percy", f"DTSTAMP:{utc(config.now())}",
        f"DTSTART:{utc(start)}", f"DTEND:{utc(end)}", f"SUMMARY:{safe_title}",
        f"ORGANIZER;CN=Percy:mailto:{config.PERCY_EMAIL}",
        f"ATTENDEE;ROLE=REQ-PARTICIPANT;RSVP=TRUE:mailto:{attendee}",
        "STATUS:CONFIRMED", "END:VEVENT", "END:VCALENDAR", ""])
