"""The background loop: read new mail, send alerts and digests, finish meeting polls."""
import logging
import re
import time

from . import alerts, config, database, digest, llm, mailbox, mailer, meetings, polls, users

log = logging.getLogger(__name__)

GOOGLE_FORWARDING_SENDER = "forwarding-noreply@google.com"
GOOGLE_CONFIRM_LINK = re.compile(r"https://mail(?:-settings)?\.google\.com/\S+")


def run_forever() -> None:
    log.info("Percy checks for new mail every %s seconds", config.CHECK_EVERY_SECONDS)
    while True:
        run_once()
        time.sleep(config.CHECK_EVERY_SECONDS)


def run_once() -> None:
    """One round. A step that fails is logged and does not stop the others."""
    for step in (read_new_mail, alerts.send_alerts, digest.send_due_digests, polls.continue_polls,
                 database.delete_old_data, delete_old_mail):
        try:
            step()
        except llm.LLMUnavailable as error:
            log.error("%s. The mail is kept and tried again.", error)
        except Exception:
            log.exception("Step %s failed", step.__name__)


def read_new_mail() -> None:
    last_uid = database.get_state("last_uid")
    if last_uid is None:  # very first start: ignore the mail that is already there
        database.set_state("last_uid", mailbox.newest_uid())
        return

    for uid, raw in mailbox.read_new(int(last_uid)):
        try:
            handle_mail(raw)
        except llm.LLMUnavailable:
            raise  # stop here: last_uid is unchanged, so this mail is tried again
        except Exception:
            log.exception("Skipped mail %s", uid)
        database.set_state("last_uid", uid)
        digest.send_due_digests()  # must not wait until a long batch is done


def delete_old_mail() -> None:
    """Once a day: clean up Percy's mailbox."""
    last_uid = database.get_state("last_uid")
    today = f"{config.now():%Y-%m-%d}"
    if not config.DELETE_MAIL_DAYS or last_uid is None or database.get_state("last_cleanup") == today:
        return
    count = mailbox.delete_forwarded(int(last_uid), config.DELETE_MAIL_DAYS)
    database.set_state("last_cleanup", today)
    log.info("Moved %s old forwarded mails to the bin", count)


def handle_mail(raw: bytes) -> None:
    mail = mailbox.parse(raw)
    if mail.sender == GOOGLE_FORWARDING_SENDER:
        _pass_on_confirmation(mail)
        return
    if mail.sender == config.PERCY_EMAIL:
        return
    user = users.find_first(mail.forwarded_by)
    if user is None:
        log.info("Ignored one mail: it was not forwarded by a Percy user")
        return
    if not user["active"] or not _is_wanted(user, mail.sender) or _is_known(user, mail):
        return

    result = llm.triage(mail.sender, mail.subject, mail.body, mail.received_at,
                        mail.attachment_text, user["urgency_rules"])
    label = result.label if result else "unknown"
    database.execute(
        "INSERT INTO emails (user_id, message_id, sender, subject, label, summary, deadline) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        user["id"], mail.message_id, mail.sender, mail.subject, label,
        result.summary if result else "", result.deadline if result else None)
    log.info("Sorted one mail for user %s: %s", user["id"], label)
    alerts.send_alerts()  # at once, before the slower calendar work

    if result and label != "noise":
        try:
            meetings.handle(user, mail, label, result.scheduling)
        except Exception:  # the mail itself is saved, only the calendar part failed
            log.exception("Could not handle the date or meeting in a mail")


def _is_wanted(user, sender: str) -> bool:
    """Users can choose single addresses (dean@thws.de) or whole domains (@thws.de)."""
    if user["mail_scope"] == "all":
        return True
    return any(sender.endswith(entry) if entry.startswith("@") else sender == entry
               for entry in user["allowed_senders"].split())


def _is_known(user, mail) -> bool:
    return database.fetch_one("SELECT id FROM emails WHERE user_id = ? AND message_id = ?",
                              user["id"], mail.message_id) is not None


def _pass_on_confirmation(mail) -> None:
    """Gmail asks Percy to confirm the forwarding. Only the user should decide that."""
    user = users.find_first(mailbox.find_addresses(f"{mail.subject} {mail.body}"))
    link = GOOGLE_CONFIRM_LINK.search(mail.body)
    if user and link:
        log.info("Passed on a Gmail forwarding confirmation to user %s", user["id"])
        mailer.send(user["email"], "Confirm the forwarding to Percy",
                    "Gmail asks for your permission to forward your emails to Percy.\n\n"
                    f"If you requested this, please open this link to confirm it:\n{link.group(0)}\n\n"
                    "If you did not request this, please ignore this email.")
