"""Read new mail from Percy's Gmail account (IMAP) and turn it into Mail objects.

Percy remembers the number (UID) of the last mail it handled. Reading changes nothing in the
mailbox. Only delete_forwarded() does: it moves old forwarded mail to the bin.
"""
import hashlib
import imaplib
import io
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from email import message_from_bytes, policy
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser

from pypdf import PdfReader

from . import config

log = logging.getLogger(__name__)

MAX_PDF_PAGES = 5
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
FORWARD_PREFIX = re.compile(r"^\s*(fwd?|wg)\s*:\s*", re.I)
ORIGINAL_SENDER = re.compile(rf"^\W*(?:From|Von)\s*:.*?({ADDRESS.pattern})", re.I | re.M)


@dataclass
class Mail:
    message_id: str
    forwarded_by: list[str]  # possible addresses of the user who forwarded this mail
    sender: str
    to: list[str]
    cc: list[str]
    subject: str
    received_at: datetime
    body: str
    attachment_text: str    # text of PDF and calendar attachments


def _open_inbox(readonly: bool = True) -> imaplib.IMAP4_SSL:
    inbox = imaplib.IMAP4_SSL("imap.gmail.com", timeout=60)
    inbox.login(config.PERCY_EMAIL, config.PERCY_APP_PASSWORD)
    inbox.select("INBOX", readonly=readonly)
    return inbox


def newest_uid() -> int:
    """The UID of the newest mail, or 0 if the inbox is empty."""
    with _open_inbox() as inbox:
        return max(_search(inbox, "ALL"), default=0)


def read_new(last_uid: int):
    """Yield (uid, raw mail) for up to BATCH_SIZE mails that are newer than last_uid."""
    with _open_inbox() as inbox:
        uids = _search(inbox, f"UID {last_uid + 1}:*")
        # Gmail always returns at least the newest mail, even if it is not new.
        new_uids = sorted(uid for uid in uids if uid > last_uid)[:config.BATCH_SIZE]
        mails = [(uid, _download(inbox, uid)) for uid in new_uids]
    yield from mails


def delete_forwarded(last_uid: int, days: int) -> int:
    """Move forwarded mail that is older than this many days to the bin. Returns how many.

    Newer mail than last_uid is not touched, because Percy has not handled it yet. Other mail, for
    example from Google about this account, stays. Gmail empties the bin after 30 days.
    """
    before = config.now() - timedelta(days=days)
    with _open_inbox(readonly=False) as inbox:
        old_uids = _search(inbox, f"UID 1:{last_uid} BEFORE {before:%d-%b-%Y}")
        forwarded = [uid for uid in old_uids if _is_forwarded(inbox, uid)]
        for uid in forwarded:
            status, _ = inbox.uid("store", str(uid), "+X-GM-LABELS", r"(\Trash)")  # Gmail's own command
            if status != "OK":
                raise RuntimeError("Gmail refused to delete a mail")
    return len(forwarded)


def _is_forwarded(inbox, uid: int) -> bool:
    _, data = inbox.uid("fetch", str(uid), "(BODY.PEEK[HEADER])")
    if not data or not data[0]:
        return False
    headers = message_from_bytes(data[0][1], policy=policy.default)
    return bool(_forwarded_by(headers) or FORWARD_PREFIX.match(str(headers["Subject"] or "")))


def _search(inbox, criteria: str) -> list[int]:
    _, data = inbox.uid("search", None, criteria)
    return [int(uid) for uid in (data[0] or b"").split()]


def _download(inbox, uid: int) -> bytes:
    _, data = inbox.uid("fetch", str(uid), "(BODY.PEEK[])")
    return data[0][1] if data and data[0] else b""


# ---------------------------------------------------------------- understanding one mail

def parse(raw: bytes) -> Mail:
    message = message_from_bytes(raw, policy=policy.default)
    senders = _addresses(message, "From")
    mail = Mail(
        message_id=_message_id(raw),
        forwarded_by=_forwarded_by(message),
        sender=senders[0] if senders else "",
        to=_addresses(message, "To"),
        cc=_addresses(message, "Cc"),
        subject=" ".join(str(message["Subject"] or "(no subject)").split()),
        received_at=_received_at(message),
        body=_body_text(message),
        attachment_text=_attachment_text(message),
    )
    if not mail.forwarded_by and FORWARD_PREFIX.match(mail.subject):
        _read_manual_forward(mail)
    return mail


def _message_id(raw: bytes) -> str:
    # Read with the simple default policy, which does not shorten unusual ids.
    message_id = message_from_bytes(raw)["Message-ID"]
    return str(message_id).strip() if message_id else hashlib.sha256(raw).hexdigest()


def _forwarded_by(message) -> list[str]:
    """Automatic forwarding keeps the original sender and names the user in these headers.

    "To" is not used: a mail to several Percy users would be given to the wrong one.
    """
    addresses = []
    for header in ("X-Forwarded-For", "Delivered-To", "Resent-From"):
        for value in message.get_all(header, []):
            addresses += find_addresses(str(value))
    return [address for address in addresses if address != config.PERCY_EMAIL]


def _read_manual_forward(mail: Mail) -> None:
    """With the "Forward" button, the user is the sender and the original sender is in the text."""
    original = ORIGINAL_SENDER.search(mail.body)
    if original:
        mail.forwarded_by, mail.to, mail.cc = [mail.sender], [mail.sender], []
        mail.sender = original.group(1).lower()
        mail.subject = FORWARD_PREFIX.sub("", mail.subject)


def find_addresses(text: str) -> list[str]:
    """All email addresses in a text, in the order in which they appear."""
    return [address.lower() for address in ADDRESS.findall(text)]


def _addresses(message, header: str) -> list[str]:
    values = [str(value) for value in message.get_all(header, [])]
    return [address.lower() for _, address in getaddresses(values) if "@" in address]


def _received_at(message) -> datetime:
    try:
        return parsedate_to_datetime(str(message["Date"])).astimezone(config.TIMEZONE)
    except (TypeError, ValueError):
        return config.now()


def _body_text(message) -> str:
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    text = _part_text(part)
    return html_to_text(text) if part.get_content_type() == "text/html" else text.strip()


def _part_text(part) -> str:
    try:
        return part.get_content()
    except (LookupError, ValueError):  # unknown character set
        return part.get_payload(decode=True).decode("latin-1")


def _attachment_text(message) -> str:
    texts = []
    for part in message.walk():
        name = (part.get_filename() or "").lower()
        if part.get_content_type() == "application/pdf" or name.endswith(".pdf"):
            texts.append(pdf_to_text(part.get_payload(decode=True) or b""))
        elif part.get_content_type() == "text/calendar":
            texts.append(_part_text(part))
    return "\n".join(texts).strip()


def pdf_to_text(data: bytes) -> str:
    try:
        pages = PdfReader(io.BytesIO(data)).pages[:MAX_PDF_PAGES]
        return "\n".join(page.extract_text() for page in pages)
    except Exception as error:  # broken or password-protected PDF
        log.warning("Could not read a PDF attachment (%s)", type(error).__name__)
        return ""


class _TextCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.hidden = [], False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden = True
        elif tag in ("br", "p", "div", "tr", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    collector = _TextCollector()
    collector.feed(html)
    lines = (" ".join(line.split()) for line in "".join(collector.parts).splitlines())
    return "\n".join(line for line in lines if line)
