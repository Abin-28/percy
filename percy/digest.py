"""Write and send the regular digest at the times each user has chosen."""
from datetime import datetime, timedelta

from . import config, database, llm, notify, users


def send_due_digests() -> None:
    for user in database.fetch_all("SELECT * FROM users WHERE active = 1"):
        now = config.now()
        if is_due(user["digest_times"], datetime.fromisoformat(user["last_digest_at"]), now):
            _send_digest(user, now)


def is_due(digest_times: str, last_digest: datetime, now: datetime) -> bool:
    """Has a digest time passed since the last digest?"""
    for digest_time in digest_times.split(","):
        hour, minute = map(int, digest_time.split(":"))
        latest = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if latest > now:
            latest -= timedelta(days=1)
        if last_digest < latest:
            return True
    return False


def _send_digest(user, now: datetime) -> None:
    mails = database.fetch_all(
        "SELECT * FROM emails WHERE user_id = ? AND digested = 0 ORDER BY id", user["id"])
    if notify.send(user, f"Percy digest, {now:%d.%m.%Y %H:%M}", write_digest(mails)):
        for mail in mails:
            database.execute("UPDATE emails SET digested = 1 WHERE id = ?", mail["id"])
        users.update(user["id"], last_digest_at=now.isoformat())


def write_digest(mails: list) -> str:
    """Our code lists every important mail, so none can be forgotten.

    The language model only shortens the mails that are for information.
    """
    if not mails:
        return "You have received no new emails since the last digest."

    groups = {label: [mail for mail in mails if mail["label"] == label]
              for label in ("urgent", "action", "unknown", "fyi", "noise")}
    sections = [f"Please find below the summary of your new emails. Total: {len(mails)}"]
    for label, heading in (("urgent", "URGENT"), ("action", "ACTION NEEDED"),
                           ("unknown", "PLEASE REVIEW (Percy could not assess these emails)")):
        if groups[label]:
            sections.append(heading + "\n" + "\n".join(_line(mail) for mail in groups[label]))
    if groups["fyi"]:
        sections.append("FOR YOUR INFORMATION\n" + _shorten(groups["fyi"]))
    if groups["noise"]:
        sections.append(f"Unimportant emails not listed: {len(groups['noise'])}")
    return "\n\n".join(sections)


def _line(mail) -> str:
    line = f"- {mail['sender']}: {mail['subject']}"
    if mail["summary"]:
        line += f"\n  {mail['summary']}"
    if mail["deadline"]:
        line += f"\n  Deadline: {mail['deadline']}"
    return line


def _shorten(mails: list) -> str:
    # At most 30 mails, so that the text fits into the model's memory.
    lines = [f"- {mail['sender']}: {mail['subject']} | {mail['summary']}" for mail in mails[:30]]
    try:
        text = llm.summarise_fyi(lines)
    except llm.LLMUnavailable:
        text = "\n".join(f"- {mail['sender']}: {mail['subject']}" for mail in mails[:30])
    if len(mails) > 30:
        text += f"\n... and {len(mails) - 30} more."
    return text
