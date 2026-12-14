"""Build the evaluation set: all real (Enron) mails plus a selection of synthetic mails.

Run from this (dataset) folder, after real/labels.csv is filled in:
    python build_mixed.py

Writes mixed/emails.json (same format as the other sets, one owner: Vince Kaminski).

The synthetic mails are picked to cover what the real mails cannot test, in this order:
phishing, urgency that is only in a PDF, German mail, other urgent mail, other mail with a PDF.
"""
import argparse
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REAL = HERE / "real" / "emails.json"
REAL_LABELS = HERE / "real" / "labels.csv"
SYNTHETIC = HERE / "synthetic" / "emails.json"
OUT = HERE / "mixed" / "emails.json"

OWNER = {"name": "Vince Kaminski",
         "emails": ["vince.kaminski@enron.com", "vince.kaminski@thws.example"]}

# Picked in this order until the synthetic quota is full.
SYNTHETIC_PRIORITY = [
    ("phishing", lambda m: m["labels"]["is_threat_or_phishing"]),
    ("pdf_changes_urgency", lambda m: m["labels"]["pdf_changes_urgency"]),
    ("german", lambda m: m["language"] == "de"),
    ("urgent", lambda m: m["labels"]["urgency"] == "urgent"),
    ("has_pdf", lambda m: m["labels"]["has_pdf"]),
]


def load_real() -> list[dict]:
    mails = json.loads(REAL.read_text(encoding="utf-8"))["emails"]
    with REAL_LABELS.open(newline="", encoding="utf-8-sig") as f:
        labels = {row["id"]: row for row in csv.DictReader(f)}

    missing = [m["id"] for m in mails if not labels.get(m["id"], {}).get("urgency", "").strip()]
    if missing:
        raise SystemExit(f"{len(missing)} real mails have no label in {REAL_LABELS.name} "
                         f"(first: {missing[0]}). Label them first.")

    for m in mails:
        urgency = labels[m["id"]]["urgency"].strip()
        m["labels"]["urgency"] = urgency
        m["labels"]["alert_expected"] = urgency == "urgent"
        m["labels"]["label_note"] = labels[m["id"]].get("notes", "")
        m["origin"] = "real"
    return mails


def pick_synthetic(count: int) -> list[dict]:
    mails = json.loads(SYNTHETIC.read_text(encoding="utf-8"))["emails"]
    chosen: dict[str, dict] = {}
    for reason, wanted in SYNTHETIC_PRIORITY:
        for m in mails:
            if len(chosen) == count:
                break
            if m["id"] not in chosen and wanted(m):
                # One label set for the whole file: the synthetic set says "action_needed".
                if m["labels"]["urgency"] == "action_needed":
                    m["labels"]["urgency"] = "action"
                m["origin"] = "synthetic"
                m["picked_as"] = reason
                for a in m.get("attachments", []):  # so the PDFs can be found from mixed/
                    a["path"] = f"../synthetic/attachments/{a['filename']}"
                chosen[m["id"]] = m
    return list(chosen.values())


def main() -> None:
    parser = argparse.ArgumentParser(description="Build mixed/emails.json")
    parser.add_argument("--synthetic", type=int, default=50, help="number of synthetic mails")
    args = parser.parse_args()

    real = load_real()
    synthetic = pick_synthetic(args.synthetic)
    emails = real + synthetic

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"owner": OWNER, "emails": emails}, indent=1, ensure_ascii=False),
                   encoding="utf-8")

    counts: dict[str, int] = {}
    for m in emails:
        counts[m["labels"]["urgency"]] = counts.get(m["labels"]["urgency"], 0) + 1
    print(f"{len(real)} real + {len(synthetic)} synthetic = {len(emails)} mails -> {OUT}")
    print("Labels: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))


if __name__ == "__main__":
    main()
