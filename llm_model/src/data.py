"""Load labelled mails for evaluation.

Every file uses the dataset format: {"emails": [{"id", "from", "subject", "body",
"labels": {"urgency", "alert_expected", ...}}, ...]} (see ../dataset/README.md).

If a labels.csv sits next to the file (dataset/prepare_enron.py makes one), its "urgency" column
is used. That is how hand-labelled real mails get their labels.
"""
import csv
import json
from pathlib import Path

from .config import LABELS

# The dataset says "action_needed"; the model answers "action". Same thing.
LABEL_ALIASES = {"action_needed": "action"}


def normalise_label(label) -> str:
    label = str(label or "").strip().lower()
    return LABEL_ALIASES.get(label, label)


def load_emails(path) -> list[dict]:
    """Return the labelled mails of one file. Mails without a valid label are left out."""
    path = Path(path)
    raw = json.loads(path.read_text(encoding="utf-8"))
    sheet = _read_label_sheet(path.with_name("labels.csv"))

    emails = []
    for mail in raw["emails"]:
        labels = mail.get("labels") or {}
        label = normalise_label(sheet.get(mail["id"], labels.get("urgency")))
        if label not in LABELS:
            continue
        alert = labels.get("alert_expected")
        if mail["id"] in sheet or alert is None:
            alert = label == "urgent"
        emails.append({
            "id": mail["id"],
            "sender": mail.get("from", ""),
            "subject": mail.get("subject", ""),
            "body": mail.get("body", ""),
            "label": label,
            "alert_expected": bool(alert),
            "origin": mail.get("origin", path.parent.name),  # real / synthetic
        })
    return emails


def count_unlabelled(path) -> int:
    path = Path(path)
    total = len(json.loads(path.read_text(encoding="utf-8"))["emails"])
    return total - len(load_emails(path))


def _read_label_sheet(path: Path) -> dict:
    """{mail id: urgency} for every row of labels.csv that has an urgency filled in."""
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8-sig") as f:
        return {row["id"]: row["urgency"] for row in csv.DictReader(f)
                if (row.get("urgency") or "").strip()}
