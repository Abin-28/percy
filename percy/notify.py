"""Send messages to a user's phone (Telegram or WhatsApp) or by email."""
import logging
import time
from urllib.parse import quote

import requests

from . import config, mailer

log = logging.getLogger(__name__)

TELEGRAM_LIMIT = 4000   # characters per message
WHATSAPP_LIMIT = 1500


def send(user, title: str, text: str) -> bool:
    """Send a message on the user's chosen channel. Returns False if it did not work."""
    message = f"{title}\n\n{text}"
    try:
        if user["channel"] == "telegram" and user["telegram_chat_id"]:
            for part in _split(message, TELEGRAM_LIMIT):
                telegram("sendMessage", chat_id=user["telegram_chat_id"], text=part)
        elif user["channel"] == "whatsapp" and user["whatsapp_number"]:
            _whatsapp_or_email(user, title, text)
        else:  # email, or the chosen app is not connected yet
            mailer.send(user["email"], title, text)
        return True
    except Exception as error:
        log.error("Could not notify user %s (%s)", user["id"], short_error(error))
        return False


def ask_for_approval(user, text: str, token: str) -> bool:
    """Ask the user to approve a meeting: with buttons in Telegram, otherwise with a link."""
    title = "Meeting approval required"
    if user["channel"] != "telegram" or not user["telegram_chat_id"]:
        return send(user, title, f"{text}\n\nPlease approve or decline here:\n"
                                 f"{config.PUBLIC_URL}/approve/{token}")
    buttons = [{"text": "Approve", "callback_data": f"yes:{token}"},
               {"text": "Decline", "callback_data": f"no:{token}"}]
    try:
        telegram("sendMessage", chat_id=user["telegram_chat_id"], text=f"{title}\n\n{text}",
                  reply_markup={"inline_keyboard": [buttons]})
        return True
    except Exception as error:
        log.error("Could not ask user %s for approval (%s)", user["id"], short_error(error))
        return False


def short_error(error: Exception) -> str:
    """The full error text can contain the secret bot token, so only show the type and the number."""
    response = getattr(error, "response", None)
    return f"{type(error).__name__} {response.status_code if response is not None else ''}".strip()


def _split(text: str, limit: int) -> list[str]:
    return [text[i:i + limit] for i in range(0, len(text), limit)]


# ---------------------------------------------------------------- Telegram

def telegram(method: str, **values):
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{method}"
    response = requests.post(url, json=values, timeout=20 + values.get("timeout", 0))
    response.raise_for_status()
    return response.json()["result"]


def telegram_link(user) -> str:
    """The link that opens our bot. Pressing Start there connects the user."""
    if not config.TELEGRAM_BOT_NAME:
        return ""
    return f"https://t.me/{config.TELEGRAM_BOT_NAME}?start={user['telegram_code']}"


def check_telegram() -> None:
    try:
        telegram("getMe")
    except requests.RequestException as error:
        raise RuntimeError(f"Telegram refused the bot token ({type(error).__name__})") from None


# ---------------------------------------------------------------- WhatsApp

def _whatsapp_or_email(user, title: str, text: str) -> None:
    """WhatsApp refuses messages when the user has not written for a while. Then send an email."""
    try:
        for part in _split(f"{title}\n\n{text}", WHATSAPP_LIMIT):
            _whatsapp(user["whatsapp_number"], Body=part)
    except Exception as error:
        log.warning("WhatsApp did not work for user %s (%s), sending an email", user["id"], error)
        mailer.send(user["email"], title, f"{text}\n\nNote: Percy could not reach you on WhatsApp. "
                                          "Please connect your phone again on your settings page.")


def send_whatsapp_example(number: str) -> None:
    """Send one of Twilio's ready-made texts. A trial account cannot send anything else."""
    _whatsapp(number, ContentSid=config.TWILIO_EXAMPLE_TEMPLATE)


def _whatsapp(number: str, **content) -> None:
    message = _twilio("POST", "/Messages.json", data={
        "From": config.TWILIO_WHATSAPP_FROM, "To": f"whatsapp:{number}", **content})
    # Twilio accepts every message first and only notices a moment later that it cannot deliver it.
    for _ in range(4):
        time.sleep(3)
        message = _twilio("GET", f"/Messages/{message['sid']}.json")
        if message["status"] in ("failed", "undelivered"):
            raise RuntimeError(f"Twilio error {message['error_code']}")
        if message["status"] in ("delivered", "read"):
            return


def _twilio(method: str, path: str, data: dict | None = None) -> dict:
    account = config.TWILIO_ACCOUNT_SID
    response = requests.request(
        method, f"https://api.twilio.com/2010-04-01/Accounts/{account}{path}",
        auth=(account, config.TWILIO_AUTH_TOKEN), data=data, timeout=20)
    if not response.ok:
        try:
            reason = response.json()["message"]
        except (ValueError, KeyError):
            reason = "no reason given"
        raise RuntimeError(f"Twilio error {response.status_code}: {reason}")
    return response.json()


def check_twilio() -> None:
    _twilio("GET", ".json")


def whatsapp_link() -> str:
    """Opens WhatsApp with the join message for Twilio's test number (the "sandbox")."""
    if not config.TWILIO_JOIN_CODE:
        return ""
    number = config.TWILIO_WHATSAPP_FROM.removeprefix("whatsapp:+")
    return f"https://wa.me/{number}?text={quote(config.TWILIO_JOIN_CODE)}"
