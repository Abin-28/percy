"""Listen to our Telegram bot: a user presses Start, or answers an approval with a button.

This runs in its own thread, so that a button reacts at once, even while the language model works.
"""
import logging
import secrets
import time

import requests

from . import approvals, config, database, notify, polls, users

log = logging.getLogger(__name__)

WAIT_SECONDS = 25   # Telegram keeps the connection open this long and answers as soon as there is news


def run_forever() -> None:
    if not config.TELEGRAM_BOT_TOKEN:
        return
    while True:
        try:
            read_updates()
        except requests.RequestException as error:
            log.warning("Telegram does not answer (%s), trying again", notify.short_error(error))
            time.sleep(5)
        except Exception:
            log.exception("Could not handle a Telegram message")


def read_updates() -> None:
    offset = int(database.get_state("telegram_offset") or 0)
    for update in notify.telegram("getUpdates", offset=offset, timeout=WAIT_SECONDS):
        database.set_state("telegram_offset", update["update_id"] + 1)
        if "callback_query" in update:
            _button_pressed(update["callback_query"])
        elif "message" in update:
            _message_received(update["message"])


def _message_received(message: dict) -> None:
    command, _, code = message.get("text", "").partition(" ")
    user = users.find(telegram_code=code) if command == "/start" and code else None
    if user:
        users.update(user["id"], telegram_chat_id=str(message["chat"]["id"]),
                     telegram_code=secrets.token_hex(16))  # the old link works only once
        notify.send(users.find(id=user["id"]), "Percy is connected",
                    "You will receive your urgent alerts and your digests in this chat.")


def _button_pressed(button: dict) -> None:
    answer, _, token = button.get("data", "").partition(":")
    is_first_answer = approvals.answer(token, is_approved=answer == "yes")
    if not is_first_answer:
        result = "This meeting was already answered or booked."
    elif answer == "yes":
        result = "You approved this meeting."
    else:
        result = "You declined this meeting."

    _try("answerCallbackQuery", callback_query_id=button["id"], text=result)  # stops the animation
    message = button.get("message")
    if message:
        place = {"chat_id": message["chat"]["id"], "message_id": message["message_id"]}
        if is_first_answer:
            _try("editMessageText", **place, text=f"{message.get('text', '')}\n\n{result}")
        else:
            _try("editMessageReplyMarkup", **place)  # only removes the old buttons
    polls.continue_polls()  # book or cancel now, not in the next round


def _try(method: str, **values) -> None:
    """These calls only change how the chat looks, so an error must not stop the booking."""
    try:
        notify.telegram(method, **values)
    except requests.RequestException as error:
        log.info("Telegram did not accept %s (%s)", method, notify.short_error(error))
