"""Measure how well the model sorts mail: precision, recall and F1 per label,
macro-F1, and precision/recall of the urgent alert.

Run from this folder:
    python evaluate.py                                           (mixed set: 150 real + 50 synthetic)
    python evaluate.py --data ../dataset/real/emails.json          (real mails only)
    python evaluate.py --model qwen3:4b --limit 20
    python evaluate.py --digest                                  (also print a digest)

Results are saved as a JSON file in results/.
"""
import argparse
import json
import time
from pathlib import Path

from src.config import DEFAULT_DATA, LABELS, MODEL, RESULTS_DIR
from src.data import count_unlabelled, load_emails
from src.llm import classify_email, summarize_emails, warm_up
from src.metrics import accuracy, binary_scores, macro_f1, precision_recall


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate Percy's mail sorting.")
    parser.add_argument("--model", default=MODEL, help="model name as in `ollama list`")
    parser.add_argument("--data", nargs="+", type=Path, default=DEFAULT_DATA,
                        help="one or more labelled mail files (JSON)")
    parser.add_argument("--limit", type=int, default=0, help="only the first N mails (0 = all)")
    parser.add_argument("--digest", action="store_true", help="also write a digest at the end")
    return parser.parse_args()


def load_all(paths: list[Path]) -> list[dict]:
    emails = []
    for path in paths:
        if not path.exists():
            raise SystemExit(f"{path} not found. Build it with the scripts in dataset/ "
                             "(see dataset/README.md), or pass another file with --data.")
        mails = load_emails(path)
        skipped = count_unlabelled(path)
        note = f" ({skipped} without a label, skipped)" if skipped else ""
        print(f"{path}: {len(mails)} labelled mails{note}")
        emails.extend(mails)
    return emails


def classify_all(emails: list[dict], model: str) -> list[dict]:
    warm_up(model)  # load the model first, so its loading time is not counted
    rows = []
    for mail in emails:
        start = time.time()
        answer = classify_email(mail["subject"], mail["body"], mail["sender"], model=model)
        seconds = time.time() - start
        flag = "OK  " if answer["label"] == mail["label"] else "DIFF"
        print(f"[{flag}] {mail['id']:>8} {seconds:5.1f}s  expected={mail['label']:<7} "
              f"got={answer['label']:<7} | {mail['subject'][:60]}")
        rows.append({**mail, "got": answer["label"], "reason": answer["reason"],
                     "summary": answer["summary"], "deadline": answer["deadline"],
                     "seconds": round(seconds, 2)})
    return rows


def report(rows: list[dict]) -> dict:
    truth = [r["label"] for r in rows]
    predicted = [r["got"] for r in rows]
    scores = precision_recall(truth, predicted, LABELS)
    result = {
        "accuracy": accuracy(truth, predicted),
        "macro_f1": macro_f1(scores),
        # What the brief asks for: was an alert pushed exactly when it should have been?
        "alert": binary_scores([r["alert_expected"] for r in rows],
                               [p == "urgent" for p in predicted]),
        "avg_seconds": sum(r["seconds"] for r in rows) / len(rows),
        "unreadable": predicted.count("unknown"),
        "scores": scores,
    }

    print(f"\n{'label':<8}{'precision':>10}{'recall':>9}{'f1':>7}{'mails':>7}")
    for label in LABELS:
        s = scores[label]
        print(f"{label:<8}{s['precision']:>10.2f}{s['recall']:>9.2f}{s['f1']:>7.2f}{s['support']:>7}")
    a = result["alert"]
    print(f"\nAccuracy {result['accuracy']:.2f} | macro-F1 {result['macro_f1']:.2f} | "
          f"{result['avg_seconds']:.1f}s per mail")
    print(f"Urgent alerts: precision {a['precision']:.2f}, recall {a['recall']:.2f}, "
          f"f1 {a['f1']:.2f} ({a['support']} mails should alert)")
    if result["unreadable"]:
        print(f"{result['unreadable']} answer(s) could not be read and count as wrong.")

    # The same scores split by where the mails come from (real Enron vs. synthetic).
    origins = sorted({r["origin"] for r in rows})
    if len(origins) > 1:
        result["by_origin"] = {}
        for origin in origins:
            part = [r for r in rows if r["origin"] == origin]
            alert = binary_scores([r["alert_expected"] for r in part],
                                  [r["got"] == "urgent" for r in part])
            acc = accuracy([r["label"] for r in part], [r["got"] for r in part])
            result["by_origin"][origin] = {"mails": len(part), "accuracy": acc, "alert": alert}
            print(f"  {origin:<10} {len(part):>4} mails | accuracy {acc:.2f} | urgent alerts: "
                  f"precision {alert['precision']:.2f}, recall {alert['recall']:.2f} "
                  f"({alert['support']} should alert)")
    return result


def main() -> None:
    args = parse_args()
    emails = load_all(args.data)
    if args.limit:
        emails = emails[:args.limit]
    if not emails:
        print("No labelled mails. Fill in the 'urgency' column of labels.csv first.")
        return
    print(f"\nModel: {args.model} | {len(emails)} mails\n")

    try:
        rows = classify_all(emails, args.model)
        result = report(rows)
        if args.digest:
            print("\n--- Digest ---")
            print(summarize_emails([{**r, "label": r["got"]} for r in rows]))
    except RuntimeError as err:
        print(f"ERROR: {err}")
        return

    RESULTS_DIR.mkdir(exist_ok=True)
    data_tag = "+".join(p.parent.name if p.stem == "emails" else p.stem for p in args.data)
    out_file = RESULTS_DIR / f"eval_{args.model.replace(':', '_').replace('/', '_')}_{data_tag}.json"
    out_file.write_text(json.dumps({
        "model": args.model, "data": [str(p) for p in args.data], **result,
        "rows": [{k: r[k] for k in ("id", "origin", "label", "got", "reason", "summary",
                                    "seconds")}
                 for r in rows],
    }, indent=2), encoding="utf-8")
    print(f"\nSaved: {out_file}")


if __name__ == "__main__":
    main()
