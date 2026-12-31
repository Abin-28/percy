"""Shared test setup: a temporary database, and fakes instead of Gmail, Telegram and Google."""
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from percy import config, database, google_calendar, mailbox, mailer, notify, users  # noqa: E402


@pytest.fixture(autouse=True)
def outside_world(tmp_path, monkeypatch):
    """No test may touch the real database or send anything. Everything sent is collected."""
    class World:
        mails, telegrams, events, busy, cleanups = [], [], [], [], []

        def set_time(self, text):
            moment = datetime.fromisoformat(text).replace(tzinfo=config.TIMEZONE)
            monkeypatch.setattr(config, "now", lambda: moment)

    world = World()
    world.mails, world.telegrams, world.events, world.busy, world.cleanups = [], [], [], [], []
    monkeypatch.setattr(config, "DATABASE", tmp_path / "test.db")
    monkeypatch.setattr(config, "GOOGLE_KEY_FILE", tmp_path / "no_key.json")
    monkeypatch.setattr(config, "PERCY_EMAIL", "percy@gmail.com")
    monkeypatch.setattr(mailer, "send", lambda to, subject, text, calendar_invite="":
                        world.mails.append((to, subject, text, calendar_invite)))
    monkeypatch.setattr(notify, "telegram", lambda method, **values: world.telegrams.append(values))
    monkeypatch.setattr(mailbox, "delete_forwarded", lambda last_uid, days:
                        world.cleanups.append((last_uid, days)))
    monkeypatch.setattr(google_calendar, "busy_times", lambda emails, start, end: world.busy)
    monkeypatch.setattr(google_calendar, "add_event", lambda *values: world.events.append(values))
    monkeypatch.setattr(google_calendar, "add_all_day_event", lambda *values: world.events.append(values))
    database.create_tables()
    world.set_time("2026-12-30T10:00")
    return world


@pytest.fixture
def user():
    """A professor who finished the setup and uses Telegram and the calendar."""
    return make_user("prof@gmail.com")


def make_user(email, **values):
    person = users.create(email)
    settings = {"active": 1, "telegram_chat_id": "42", "last_digest_at": config.now().isoformat(),
                "use_calendar": 1, "auto_meetings": 1, **values}
    users.update(person["id"], **settings)
    return users.find(email=email)
