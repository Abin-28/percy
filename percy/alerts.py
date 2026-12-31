"""Send urgent mails to the user at once, except during quiet hours."""
from datetime import datetime

from . import config, database, notify


def send_alerts() -> None:
    """Send every urgent mail that was not sent yet.

    Alerts that arrive in quiet hours, or that fail, simply stay unsent and are tried
    again in the next round.
    """
    for user in database.fetch_all("SELECT * FROM users WHERE active = 1"):
        if is_quiet(user["quiet_start"], user["quiet_end"], config.now()):
            continue
        mails = database.fetch_all(
            "SELECT * FROM emails WHERE user_id = ? AND label = 'urgent' AND alerted = 0", user["id"])
        for mail in mails:
            text = ("You have received an email that requires your immediate attention.\n\n"
                    f"From: {mail['sender']}\nSubject: {mail['subject']}\n\n{mail['summary']}")
            if mail["deadline"]:
                text += f"\nDeadline: {mail['deadline']}"
            if notify.send(user, f"Urgent email: {mail['subject']}", text):
                database.execute("UPDATE emails SET alerted = 1 WHERE id = ?", mail["id"])


def is_quiet(start: str, end: str, now: datetime) -> bool:
    """Is it quiet time? Works for 12:00-14:00 and also over midnight, for 22:00-07:00."""
    if not start or not end:
        return False
    time = now.strftime("%H:%M")
    if start < end:
        return start <= time < end
    return time >= start or time < end
