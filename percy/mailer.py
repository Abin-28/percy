"""Send mail from Percy's Gmail account (SMTP)."""
import smtplib
from email.message import EmailMessage

from . import config

LETTER = """Dear Sir or Madam,

{text}

Kind regards,
Percy
Email assistant (student project, MAI, THWS)
"""


def send(to: str, subject: str, text: str, calendar_invite: str = "") -> None:
    """Every email gets the same greeting and signature, so the callers only write the text."""
    message = EmailMessage()
    message["From"] = f"Percy <{config.PERCY_EMAIL}>"
    message["To"] = to
    message["Subject"] = " ".join(subject.split())
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(LETTER.format(text=text))
    if calendar_invite:
        message.add_alternative(calendar_invite, subtype="calendar", params={"method": "REQUEST"})

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
        server.login(config.PERCY_EMAIL, config.PERCY_APP_PASSWORD)
        server.send_message(message)


def check_login() -> None:
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
        server.login(config.PERCY_EMAIL, config.PERCY_APP_PASSWORD)
