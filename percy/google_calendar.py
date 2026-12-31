"""Read free times from Google Calendar and add events.

Percy uses one Google "service account". A user connects by sharing their calendar with
that account's email address, so Percy never sees the user's Google password.
"""
import hashlib
import json
from datetime import date, datetime, timedelta
from urllib.parse import quote

from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account

from . import config

API = "https://www.googleapis.com/calendar/v3"
SCOPES = ["https://www.googleapis.com/auth/calendar"]
# The first one is enough for Percy: it shows private events only as "busy".
ROLES_THAT_CAN_WRITE = ("writerWithoutPrivateAccess", "writer", "owner")


def is_configured() -> bool:
    return config.GOOGLE_KEY_FILE.is_file()


def percy_calendar_address() -> str:
    """The address with which users share their calendar."""
    if not is_configured():
        return ""
    return json.loads(config.GOOGLE_KEY_FILE.read_text(encoding="utf-8"))["client_email"]


def _session() -> AuthorizedSession:
    credentials = service_account.Credentials.from_service_account_file(
        str(config.GOOGLE_KEY_FILE), scopes=SCOPES)
    return AuthorizedSession(credentials)


def is_shared(email: str) -> bool:
    """Has this user given Percy permission to change their calendar?"""
    response = _session().get(f"{API}/calendars/{quote(email)}/events",
                              params={"maxResults": 1}, timeout=20)
    return response.ok and response.json().get("accessRole") in ROLES_THAT_CAN_WRITE


def busy_times(emails: list[str], start: datetime, end: datetime) -> list[tuple]:
    """All (start, end) times at which at least one of these people is busy."""
    response = _session().post(f"{API}/freeBusy", timeout=20, json={
        "timeMin": start.isoformat(), "timeMax": end.isoformat(),
        "items": [{"id": email} for email in emails]})
    response.raise_for_status()
    busy = []
    for email, calendar in response.json()["calendars"].items():
        if calendar.get("errors"):
            raise RuntimeError("A calendar is not shared with Percy any more")
        busy += [(datetime.fromisoformat(b["start"].replace("Z", "+00:00")),
                  datetime.fromisoformat(b["end"].replace("Z", "+00:00")))
                 for b in calendar["busy"]]
    return busy


def add_event(email: str, title: str, start: datetime, end: datetime, description: str) -> None:
    _add(email, title, description, {"dateTime": start.isoformat()}, {"dateTime": end.isoformat()})


def add_all_day_event(email: str, title: str, day: date, description: str) -> None:
    next_day = day + timedelta(days=1)
    _add(email, title, description, {"date": day.isoformat()}, {"date": next_day.isoformat()})


def _add(email: str, title: str, description: str, start: dict, end: dict) -> None:
    # The same event always gets the same id, so a reminder mail does not add it twice.
    event_id = hashlib.sha256(f"{email}|{title}|{start}".encode()).hexdigest()
    response = _session().post(f"{API}/calendars/{quote(email)}/events", timeout=20, json={
        "id": event_id, "summary": title, "description": description, "start": start, "end": end})
    if response.status_code != 409:  # 409 = the event already exists
        response.raise_for_status()
