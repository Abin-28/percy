"""Calendar entries and meeting requests.

1. A mail gives a fixed date  -> add it to the user's calendar.
2. A mail asks for a meeting  -> find free times and start a poll (see polls.py).
"""
import logging
import re
from datetime import datetime, timedelta

from . import config, database, google_calendar, llm, polls, users

log = logging.getLogger(__name__)

MEETING_LENGTH = timedelta(minutes=30)
FIRST_HOUR, LAST_HOUR = 9, 17     # meetings are offered in this time, Monday to Friday
SEARCH_DAYS = 14
MAX_SLOTS = 6                     # three days with a morning and an afternoon time
MAX_PARTICIPANTS = 8              # more people than this is probably a mailing list

MEETING_LINK = re.compile(
    r"https://\S*(?:teams\.microsoft\.com|teams\.live\.com|zoom\.us|meet\.google\.com|webex\.com)/[^\s<>\"]+")
REPLY_PREFIX = re.compile(r"^\s*((re|aw|fw|fwd|wg)\s*:\s*)+", re.I)


def handle(user, mail, label: str, scheduling: str) -> None:
    """Called for every sorted mail. `scheduling` is "event", "request" or "none"."""
    if not user["use_calendar"]:
        return
    if scheduling == "event":
        _add_announced_event(user, mail)
    elif scheduling == "request" and user["auto_meetings"] and label != "urgent":
        # A poll takes two days. That is no answer to "Please call me immediately".
        _arrange_meeting(user, mail)


def _title(mail) -> str:
    return REPLY_PREFIX.sub("", mail.subject)


# ---------------------------------------------------------------- 1. fixed dates

def _add_announced_event(user, mail) -> None:
    event = llm.find_event(mail.subject, mail.body, mail.received_at, mail.attachment_text)
    if event is None or event.date < config.now().date():
        log.info("Added nothing to the calendar: the date is not clear or is in the past")
        return
    description = f"Added by Percy from an email by {mail.sender}."
    link = MEETING_LINK.search(mail.body)
    if link:
        description += f"\nMeeting link: {link.group(0)}"

    if event.start_time is None:
        google_calendar.add_all_day_event(user["email"], _title(mail), event.date, description)
        log.info("Added an all-day event to the calendar of user %s", user["id"])
        return
    start = datetime.combine(event.date, event.start_time, config.TIMEZONE)
    minutes = event.duration_minutes if 0 < (event.duration_minutes or 0) <= 720 else 60
    google_calendar.add_event(user["email"], _title(mail), start,
                              start + timedelta(minutes=minutes), description)
    log.info("Added a meeting to the calendar of user %s", user["id"])


# ---------------------------------------------------------------- 2. finding a time

def _arrange_meeting(user, mail) -> None:
    required, optional = _participants(user, mail)
    if not required:
        log.info("No meeting arranged: a mailing list, an automatic mail or too many people")
        return
    if _is_handled(user, mail):
        log.info("No new poll: this meeting is already being arranged, or the mail is only a reply")
        return

    # Only offer times after the vote and the approval, so the result is never in the past.
    people = required + optional
    colleagues = [email for email in people if users.lets_percy_book(email)]
    if len(colleagues) == len(people):
        slots = _free_slots([user["email"], *people], config.now() + polls.APPROVAL_TIME)
        if slots:
            polls.start_without_vote(user, _title(mail), slots[0], people)
    else:
        slots = _free_slots([user["email"], *colleagues],
                            config.now() + polls.POLL_TIME + polls.APPROVAL_TIME)
        if slots:
            polls.start(user, _title(mail), slots, required, optional)


def _is_handled(user, mail) -> bool:
    """Is there already a poll for this meeting?

    While a poll is running, every mail with the same subject belongs to it. Afterwards only
    replies ("Re: ...") do, and a new mail starts a new poll.
    """
    known = database.fetch_all(
        "SELECT status FROM polls WHERE user_id = ? AND title = ?", user["id"], _title(mail))
    is_reply = REPLY_PREFIX.match(mail.subject) is not None
    return any(is_reply or poll["status"] not in ("done", "failed") for poll in known)


def _participants(user, mail) -> tuple[list[str], list[str]]:
    """Who must vote (sender and To) and who may vote (Cc)."""
    if user["email"] not in mail.to + mail.cc:
        return [], []  # the mail went to a mailing list, not to the user
    not_invited = {user["email"], config.PERCY_EMAIL}
    required = [e for e in dict.fromkeys([mail.sender, *mail.to]) if e not in not_invited]
    optional = [e for e in dict.fromkeys(mail.cc) if e not in not_invited and e not in required]
    is_robot = "noreply" in mail.sender.replace("-", "").replace("_", "")
    if is_robot or len(required + optional) > MAX_PARTICIPANTS:
        return [], []
    return required, optional


def _free_slots(emails: list[str], after: datetime) -> list[tuple]:
    busy = google_calendar.busy_times(emails, after, after + timedelta(days=SEARCH_DAYS))
    return find_free_slots(busy, after)


def find_free_slots(busy: list[tuple], after: datetime) -> list[tuple]:
    """Up to MAX_SLOTS free times, at most one in the morning and one in the afternoon."""
    slots = []
    for days in range(1, SEARCH_DAYS):
        day = after + timedelta(days=days)
        if day.weekday() >= 5:  # Saturday, Sunday
            continue
        for hours in (range(FIRST_HOUR, 12), range(13, LAST_HOUR)):
            for hour in hours:
                start = day.replace(hour=hour, minute=0, second=0, microsecond=0)
                slot = (start, start + MEETING_LENGTH)
                if polls.is_free(slot, busy):
                    slots.append(slot)
                    break
            if len(slots) == MAX_SLOTS:
                return slots
    return slots
