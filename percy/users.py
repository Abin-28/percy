"""Create, find and change users, and send them their settings link."""
import re
import secrets
from datetime import datetime, timedelta

from . import config, database, mailer

EMAIL_PATTERN = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")


def is_email(text: str) -> bool:
    return bool(EMAIL_PATTERN.fullmatch(text))


def find(**condition):
    """Find one user by one column, for example find(email="a@b.de")."""
    (column, value), = condition.items()
    return database.fetch_one(f"SELECT * FROM users WHERE {column} = ?", value)


def find_first(emails: list[str]):
    """The first of these addresses that belongs to a user, or None."""
    return next((user for email in emails if (user := find(email=email))), None)


def create(email: str):
    database.execute(
        "INSERT INTO users (email, token, telegram_code) VALUES (?, ?, ?) "
        "ON CONFLICT (email) DO NOTHING",
        email, secrets.token_urlsafe(32), secrets.token_hex(16))
    return find(email=email)


def update(user_id: int, **values) -> None:
    columns = ", ".join(f"{column} = ?" for column in values)
    database.execute(f"UPDATE users SET {columns} WHERE id = ?", *values.values(), user_id)


def delete(user_id: int) -> None:
    """Delete the user and, through the database rules, all of their data."""
    database.execute("DELETE FROM users WHERE id = ?", user_id)


def lets_percy_book(email: str) -> bool:
    """Does this person use Percy and allow it to arrange meetings?"""
    user = find(email=email)
    return bool(user and user["active"] and user["use_calendar"] and user["auto_meetings"])


def settings_link(user) -> str:
    return f"{config.PUBLIC_URL}/settings/{user['token']}"


def send_settings_link(email: str) -> None:
    """Email the settings link. New users are created first."""
    user = find(email=email)
    is_new = user is None
    if is_new:
        user = create(email)
    elif _link_sent_just_now(user):
        return  # stops people from flooding someone's inbox

    if is_new:
        subject, intro = "Set up Percy", "Welcome to Percy! Open your personal link to set it up:"
    else:
        subject, intro = "Your Percy settings", "Open your personal link to change your settings:"
    mailer.send(email, subject,
                f"Hello,\n\n{intro}\n{settings_link(user)}\n\n"
                "IMPORTANT: KEEP THIS EMAIL\n"
                "- This link is only for you. Do not share or forward it: anyone who has it can "
                "open and change your settings without a password.\n"
                "- You need it whenever you want to change your settings, so save it safely.\n"
                f"- If you lose it, enter your email address at {config.PUBLIC_URL} and we will "
                "send it to you again.\n\n"
                "If you did not ask for this link, you can ignore this email.\n\n"
                "Best regards,\nPercy")
    update(user["id"], last_link_at=config.now().isoformat())


def _link_sent_just_now(user) -> bool:
    if not user["last_link_at"]:
        return False
    return config.now() - datetime.fromisoformat(user["last_link_at"]) < timedelta(minutes=1)
