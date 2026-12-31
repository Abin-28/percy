"""Measure how well Percy finds urgent mail: precision, recall and F1.

Run from the project folder:
    python -m evaluation.evaluate                     all 200 mails, model from .env
    python -m evaluation.evaluate --limit 20          a random sample of 20 mails
    python -m evaluation.evaluate --model qwen3:4b    another model
    python -m evaluation.evaluate --no-attachments    without PDF text, to compare

Press Ctrl+C to stop early; the mails done so far are still reported and saved.
Results go to evaluation/results/: a .json file with the scores, and a .csv file with every
summary, in which two people can rate the summary quality (see summary_quality.py).
"""
import argparse
import csv
import json
import random
import time
from datetime import datetime
from pathlib import Path

from percy import config, llm, mailbox

from .metrics import accuracy, binary_scores, macro_f1, precision_recall

DATA = config.ROOT / "dataset" / "mixed" / "emails.json"
RESULTS = Path(__file__).resolve().parent / "results"
CSV_COLUMNS = ["id", "origin", "subject", "expected", "got", "seconds", "summary",
               "correct_1_to_5", "complete_1_to_5"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Percy's mail sorting.")
    parser.add_argument("--model", default=config.OLLAMA_MODEL)
    parser.add_argument("--limit", type=int, default=0, help="size of a random sample (0 = all)")
    parser.add_argument("--no-attachments", action="store_true", help="ignore PDF attachments")
    args = parser.parse_args()

    mails = json.loads(DATA.read_text(encoding="utf-8"))["emails"]
    if 0 < args.limit < len(mails):
        mails = random.Random(0).sample(mails, args.limit)  # always the same sample

    rows = classify(mails, args.model, use_attachments=not args.no_attachments)
    if rows:
        scores = calculate_scores(rows)
        print_scores(scores)
        name = args.model.replace(":", "_").replace("/", "_")
        save(rows, scores, name + ("_no_attachments" if args.no_attachments else ""))


def classify(mails: list[dict], model: str, use_attachments: bool) -> list[dict]:
    rows = []
    try:
        for number, mail in enumerate(mails, start=1):
            start = time.time()
            result = llm.triage(
                mail["from"], mail["subject"], mail["body"],
                datetime.fromisoformat(mail["received_at"]),
                attachment_text=read_attachments(mail) if use_attachments else "", model=model)
            rows.append({
                "id": mail["id"], "origin": mail["origin"], "subject": mail["subject"],
                "expected": mail["labels"]["urgency"],
                "got": result.label if result else "unknown",
                "seconds": round(time.time() - start, 1),
                "summary": result.summary if result else "",
            })
            print(f"{number}/{len(mails)} {mail['id']}: expected {rows[-1]['expected']}, "
                  f"got {rows[-1]['got']} ({rows[-1]['seconds']} s)")
    except (KeyboardInterrupt, llm.LLMUnavailable) as error:
        print(f"\nStopped after {len(rows)} mails. {error}")
    return rows


def read_attachments(mail: dict) -> str:
    """Text of the PDF files. Real Enron mails only have attachment names, no files."""
    files = [DATA.parent / a["path"] for a in mail["attachments"] if "path" in a]
    return "\n".join(mailbox.pdf_to_text(file.read_bytes())
                     for file in files if file.suffix == ".pdf" and file.exists())


def calculate_scores(rows: list[dict]) -> dict:
    expected, got = [r["expected"] for r in rows], [r["got"] for r in rows]
    labels = precision_recall(expected, got, llm.LABELS)
    return {
        "mails": len(rows),
        "accuracy": accuracy(expected, got),
        "macro_f1": macro_f1(labels),
        "seconds_per_mail": sum(r["seconds"] for r in rows) / len(rows),
        "labels": labels,
        "urgent_by_origin": {origin: _urgent_scores([r for r in rows if r["origin"] == origin])
                             for origin in ("real", "synthetic")},
    }


def _urgent_scores(rows: list[dict]) -> dict:
    return binary_scores([r["expected"] == "urgent" for r in rows], [r["got"] == "urgent" for r in rows])


def print_scores(scores: dict) -> None:
    lines = {**scores["labels"], **{f"urgent, {origin} mails only": s
                                    for origin, s in scores["urgent_by_origin"].items()}}
    print(f"\n{'':<30}{'precision':>10}{'recall':>8}{'f1':>6}{'mails':>7}")
    for name, s in lines.items():
        print(f"{name:<30}{s['precision']:>10.2f}{s['recall']:>8.2f}{s['f1']:>6.2f}{s['support']:>7}")
    print(f"\nAccuracy {scores['accuracy']:.2f}, macro-F1 {scores['macro_f1']:.2f}, "
          f"{scores['seconds_per_mail']:.1f} s per mail")


def save(rows: list[dict], scores: dict, name: str) -> None:
    file = RESULTS / f"{name}_{datetime.now():%Y-%m-%d_%H%M}"  # never overwrites your ratings
    file.with_name(file.name + ".json").write_text(json.dumps(scores, indent=2), encoding="utf-8")
    with file.with_name(file.name + ".csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, CSV_COLUMNS, restval="")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved in {RESULTS}")


if __name__ == "__main__":
    main()
