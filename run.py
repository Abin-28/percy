"""Start Percy.

    python run.py                       start the website, the mail worker and the Telegram bot
    python run.py check                 test every connection in the .env file
    python run.py invite a@b.de c@d.de  email the homepage link to staff members
    python run.py whatsapp +4915112345  send a Twilio example text to test WhatsApp
"""
import logging
import sys
import threading

import uvicorn

from percy import config, database, google_calendar, llm, mailbox, mailer, notify, telegram_bot, worker


def start() -> None:
    database.create_tables()
    threading.Thread(target=worker.run_forever, daemon=True).start()
    threading.Thread(target=telegram_bot.run_forever, daemon=True).start()
    # No access log: it would write the secret links into the console.
    uvicorn.run("percy.web:app", host="127.0.0.1", port=8000, access_log=False)


def check() -> None:
    checks = [
        ("Read Percy's Gmail", mailbox.newest_uid, config.PERCY_APP_PASSWORD),
        ("Send with Percy's Gmail", mailer.check_login, config.PERCY_APP_PASSWORD),
        (f"Language model {config.OLLAMA_MODEL}", llm.check_model, True),
        ("Telegram bot", notify.check_telegram, config.TELEGRAM_BOT_TOKEN),
        ("WhatsApp (Twilio)", notify.check_twilio, config.TWILIO_ACCOUNT_SID),
        ("Google Calendar key", google_calendar.percy_calendar_address, google_calendar.is_configured()),
    ]
    for name, test, is_configured in checks:
        if not is_configured:
            print(f"[ -- ] {name}: not configured")
            continue
        try:
            test()
            print(f"[ OK ] {name}")
        except Exception as error:
            print(f"[FAIL] {name}: {error}")


def invite(emails: list[str]) -> None:
    for email in emails:
        mailer.send(email, "Invitation to use Percy, your email assistant",
                    "You are invited to use Percy, an email assistant. Percy reads the emails that you "
                    "forward, informs you at once when something is urgent, and sends you a short "
                    "digest of the rest.\n\n"
                    f"If you would like to use Percy, please start here:\n{config.PUBLIC_URL}")
        print(f"Invited {email}")


def whatsapp(number: str) -> None:
    if not config.TWILIO_ACCOUNT_SID or not config.TWILIO_EXAMPLE_TEMPLATE:
        print("Please fill in TWILIO_ACCOUNT_SID and TWILIO_EXAMPLE_TEMPLATE in the .env file.")
        return
    try:
        notify.send_whatsapp_example(number)
        print("Twilio accepted the example text. Look at your phone.")
    except Exception as error:
        print(f"[FAIL] {error}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    command, arguments = (sys.argv[1:2] or ["start"])[0], sys.argv[2:]
    if command == "start":
        start()
    elif command == "check":
        check()
    elif command == "invite" and arguments:
        invite(arguments)
    elif command == "whatsapp" and len(arguments) == 1:
        whatsapp(arguments[0])
    else:
        print(__doc__)
