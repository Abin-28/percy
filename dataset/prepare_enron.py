"""Build a small, real evaluation set (about 150 mails) from the Enron email corpus.

Download the corpus once (public, released during the FERC investigation):
    https://www.cs.cmu.edu/~enron/enron_mail_20150507.tar.gz

Then run, from this (dataset) folder:
    python prepare_enron.py --source path/to/enron_mail_20150507.tar.gz

The script reads the archive directly (no need to unpack it; an unpacked folder works too),
picks a balanced mix from one mailbox's incoming mail, and writes:
    real/emails.json   the mails, in the same format as synthetic/emails.json
    real/labels.csv    one row per mail: fill in the "urgency" column by hand

The mix (default 150 mails):
    threads       several replies on the same subject
    scheduling    meetings, calls, interviews, reschedules
    attachments   mails that carry or mention an attached file
    urgent hints  "ASAP", "today", "deadline" ... (only a hint, YOU decide the label)
    noise hints   newsletters, offers
    general       everything else

The CMU copy has no attachment files, only their names; see README.md.
Needs Python 3.10+ and nothing outside the standard library.
"""
import argparse
import csv
import json
import random
import re
import tarfile
from collections import Counter, defaultdict
from html.parser import HTMLParser
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path

DEFAULT_MAILBOX = "kaminski-v"   # Vince Kaminski, head of research: universities, students, talks
DEFAULT_OUT = Path(__file__).resolve().parent / "real"
SEED = 42

# How many mails of each kind to aim for, as a share of --max.
QUOTAS = {"thread": 0.30, "scheduling": 0.22, "attachment": 0.16,
          "urgent_hint": 0.14, "noise_hint": 0.08, "general": 0.10}

SCHEDULING = re.compile(r"\b(meeting|meet with|conference call|reschedul\w*|calendar|"
                        r"appointment|interview|availability|available on|lunch on)\b", re.I)
URGENT_HINT = re.compile(r"\b(urgent|asap|immediately|as soon as possible|today|"
                         r"by tomorrow|deadline|right away)\b", re.I)
NOISE_HINT = re.compile(r"\b(unsubscribe|newsletter|special offer|click here|promotion)\b", re.I)
ATTACHMENT_NAME = re.compile(r"<<\s*(?:File:\s*)?([^<>]+?\.(?:pdf|docx?|xlsx?|pptx?))\s*>>"
                             r"|^\s*-\s+(\S+\.(?:pdf|docx?|xlsx?|pptx?))\s*$", re.I | re.M)
ATTACHMENT_WORD = re.compile(r"\b(attached|attachment|enclosed)\b", re.I)
REPLY_PREFIX = re.compile(r"^\s*((re|fw|fwd)\s*:\s*)+", re.I)


# ---------------------------------------------------------------- reading the corpus

def iter_raw_messages(source: Path, mailbox: str):
    """Yield (folder, raw bytes) for every mail of one mailbox (all folders).

    Works with the .tar.gz file or an unpacked folder.
    """
    prefix = f"maildir/{mailbox}/"

    def wanted(rel_path: str) -> str | None:
        if not rel_path.startswith(prefix):
            return None
        return rel_path[len(prefix):].rsplit("/", 1)[0]

    if source.is_dir():
        root = source if (source / "maildir").exists() else source.parent
        for path in sorted((root / "maildir" / mailbox).rglob("*")):
            if path.is_file():
                folder = wanted(path.relative_to(root).as_posix())
                if folder is not None:
                    yield folder, path.read_bytes()
        return

    with tarfile.open(source, mode="r|gz") as archive:  # stream: reads the file once
        for member in archive:
            if member.isfile():
                folder = wanted(member.name.lstrip("./"))
                if folder is not None:
                    yield folder, archive.extractfile(member).read()


class _TextExtractor(HTMLParser):
    """Collect the visible text of an HTML mail (scripts and styles left out)."""

    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], False

    def handle_starttag(self, tag, attrs):
        self._skip = tag in ("script", "style")
        if tag in ("br", "p", "div", "tr", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        self._skip = False

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(body: str) -> str:
    parser = _TextExtractor()
    parser.feed(body)
    text = "".join(parser.parts)
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


def is_sent_folder(folder: str) -> bool:
    return "sent" in folder.lower()


def parse_message(folder: str, raw: bytes) -> dict | None:
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    try:
        body = msg.get_content()
    except (LookupError, KeyError, ValueError):  # odd charsets in old mail
        body = (msg.get_payload(decode=True) or b"").decode("latin-1", errors="replace")
    if re.match(r"\s*<(!doctype|html|head|body)", body, re.I):
        body = html_to_text(body)
    try:
        received = parsedate_to_datetime(msg["Date"]).isoformat()
    except (TypeError, ValueError):
        return None

    subject = str(msg["Subject"] or "").strip()
    body = body.strip()
    if not body:
        return None
    names = [a or b for a, b in ATTACHMENT_NAME.findall(body)]
    return {
        "from": str(msg["From"] or "").strip().lower(),
        "to": str(msg["To"] or ""),
        "cc": str(msg["Cc"] or ""),
        "subject": subject,
        "received_at": received,
        "body": body[:20000],
        "folder": folder,
        "thread_key": REPLY_PREFIX.sub("", subject).strip().lower(),
        "is_reply": bool(REPLY_PREFIX.match(subject)),
        "attachments": [{"filename": n.strip()} for n in dict.fromkeys(names)],
        "mentions_attachment": bool(names or ATTACHMENT_WORD.search(body)),
    }


# ---------------------------------------------------------------- choosing the mix

def tag(mail: dict) -> str:
    """The one kind a single (non-thread) mail is counted under."""
    text = f"{mail['subject']}\n{mail['body']}"
    if SCHEDULING.search(text):
        return "scheduling"
    if mail["mentions_attachment"]:
        return "attachment"
    if URGENT_HINT.search(text):
        return "urgent_hint"
    if NOISE_HINT.search(text):
        return "noise_hint"
    return "general"


def pick(mails: list, total: int) -> list:
    rng = random.Random(SEED)
    # Prefer mails of readable length; skip near-empty and huge ones.
    mails = [m for m in mails if 80 <= len(m["body"]) <= 6000]

    # Remove exact duplicates (the same mail filed in two folders).
    unique = {}
    for m in mails:
        unique.setdefault((m["subject"], m["received_at"], m["from"]), m)
    mails = list(unique.values())

    chosen: list = []

    # 1) Whole threads of 3-5 incoming mails.
    threads = defaultdict(list)
    for m in mails:
        if m["thread_key"]:
            threads[m["thread_key"]].append(m)
    good = [t for t in threads.values() if 3 <= len(t) <= 5 and any(x["is_reply"] for x in t)]
    rng.shuffle(good)
    budget = round(total * QUOTAS["thread"])
    for thread in good:
        if len(chosen) + len(thread) > budget:
            continue
        for m in thread:
            m["kind"] = "thread"
        chosen.extend(sorted(thread, key=lambda x: x["received_at"]))

    # 2) Single mails per kind, from what is left.
    taken = {id(m) for m in chosen}
    by_kind = defaultdict(list)
    for m in mails:
        if id(m) not in taken:
            by_kind[tag(m)].append(m)
    for kind in ("scheduling", "attachment", "urgent_hint", "noise_hint", "general"):
        pool = by_kind[kind]
        rng.shuffle(pool)
        for m in pool[:round(total * QUOTAS[kind])]:
            m["kind"] = kind
            chosen.append(m)

    # 3) Top up with any kind if a pool was short (a mailbox may have few newsletters).
    leftovers = [m for pool in by_kind.values() for m in pool if "kind" not in m]
    rng.shuffle(leftovers)
    for m in leftovers[:max(0, total - len(chosen))]:
        m["kind"] = tag(m)
        chosen.append(m)
    return chosen[:total]


# ---------------------------------------------------------------- writing the output

def to_dataset_format(chosen: list) -> list:
    """Same fields as synthetic/emails.json, so the same loader reads both."""
    records, last_in_thread = [], {}
    for i, m in enumerate(chosen, start=1):
        mail_id = f"ENR-{i:03d}"
        in_reply_to = last_in_thread.get(m["thread_key"]) if m["kind"] == "thread" else None
        if m["kind"] == "thread":
            last_in_thread[m["thread_key"]] = mail_id
        records.append({
            "id": mail_id,
            "from": m["from"],
            "to": m["to"],
            "cc": m["cc"],
            "subject": m["subject"],
            "received_at": m["received_at"],
            "language": "en",
            "body": m["body"],
            "in_reply_to": in_reply_to,
            "attachments": m["attachments"],
            "labels": {
                "urgency": None,          # filled in from labels.csv
                "alert_expected": None,   # defaults to urgency == "urgent"
                "has_attachment": m["mentions_attachment"],
                "has_scheduling": bool(SCHEDULING.search(m["subject"] + "\n" + m["body"])),
                "thread": m["kind"] == "thread",
            },
            "source": {"corpus": "enron-cmu-2015", "folder": m["folder"], "picked_as": m["kind"]},
        })
    return records


def has_labels(labels_file: Path) -> bool:
    if not labels_file.exists():
        return False
    with labels_file.open(newline="", encoding="utf-8-sig") as f:
        return any((row.get("urgency") or "").strip() for row in csv.DictReader(f))


def write_outputs(records: list, mailbox: str, owner: str, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "emails.json").write_text(json.dumps(
        {"owner": {"mailbox": mailbox, "email": owner}, "emails": records},
        indent=1, ensure_ascii=False), encoding="utf-8")
    # utf-8-sig so Excel opens it with the right characters.
    with (out_dir / "labels.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "picked_as", "from", "subject", "urgency", "notes"])
        for r in records:
            writer.writerow([r["id"], r["source"]["picked_as"], r["from"], r["subject"], "", ""])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", required=True, type=Path,
                        help="enron_mail_20150507.tar.gz, or the unpacked folder")
    parser.add_argument("--mailbox", default=DEFAULT_MAILBOX, help="mailbox folder name")
    parser.add_argument("--max", type=int, default=150, help="number of mails to keep")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder")
    args = parser.parse_args()

    # Rebuilding renumbers the mails, so existing labels would end up on the wrong mails.
    if has_labels(args.out / "labels.csv"):
        raise SystemExit(f"{args.out / 'labels.csv'} already has labels. Rebuilding would mix them "
                         "up. Move or delete the real/ folder first if you really want a new set.")

    print(f"Reading {args.mailbox} from {args.source} (a few minutes for the .tar.gz) ...")
    all_mails = [m for folder, raw in iter_raw_messages(args.source, args.mailbox)
                 if (m := parse_message(folder, raw))]
    if not all_mails:
        raise SystemExit(f"No mails found for mailbox '{args.mailbox}'. Check --source and --mailbox.")

    # Percy only sees mail that ARRIVES. Folders such as all_documents also hold copies of the
    # owner's own mail, so drop sent folders and every mail sent by the owner. The owner also
    # writes from other addresses (j.kaminski@..., a private account), so any sender address
    # containing the mailbox surname ("kaminski" for kaminski-v) counts as the owner too.
    sent_from = Counter(m["from"] for m in all_mails if is_sent_folder(m["folder"]))
    owner = sent_from.most_common(1)[0][0] if sent_from else ""
    surname = args.mailbox.split("-")[0].lower()

    def by_owner(sender: str) -> bool:
        return sender == owner or surname in sender.split("@")[0]

    mails = [m for m in all_mails if not is_sent_folder(m["folder"]) and not by_owner(m["from"])]
    print(f"Mailbox owner: {owner or 'unknown'} (their own mails are left out)")

    chosen = pick(mails, args.max)
    records = to_dataset_format(chosen)
    write_outputs(records, args.mailbox, owner, args.out)

    counts = defaultdict(int)
    for r in records:
        counts[r["source"]["picked_as"]] += 1
    print(f"Read {len(mails)} incoming mails, kept {len(records)}: "
          + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"Written to {args.out}. Next: fill in the 'urgency' column of labels.csv.")


if __name__ == "__main__":
    main()
