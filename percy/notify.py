"""Send messages to a user's phone (Telegram) or by email."""
import logging

import requests

from . import config, mailer

log = logging.getLogger(__name__)

TELEGRAM_LIMIT = 4000   # characters per message


def send(user, title: str, text: str) -> bool:
    """Send a message on the user's chosen channel. Returns False if it did not work."""
    message = f"{title}\n\n{text}"
    try:
        if user["channel"] == "telegram" and user["telegram_chat_id"]:
            for part in _split(message, TELEGRAM_LIMIT):
                telegram("sendMessage", chat_id=user["telegram_chat_id"], text=part)
        else:  # email, or the chosen app is not connected yet
            mailer.send(user["email"], title, text)
        return True
    except Exception as error:
        log.error("Could not notify user %s (%s)", user["id"], short_error(error))
        return False


def ask_for_approval(user, text: str, token: str) -> bool:
    """Ask the user to approve a meeting: with buttons in Telegram, otherwise with a link."""
    title = "APPROVAL NEEDED"
    if user["channel"] != "telegram" or not user["telegram_chat_id"]:
        return send(user, title, f"{text}\n\n{config.PUBLIC_URL}/approve/{token}")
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
