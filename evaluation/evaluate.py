"""Test a model with the mails in dataset/test.jsonl, exactly the way Percy uses it.

Run from the project folder:
    python -m evaluation.evaluate                      the model from the .env file
    python -m evaluation.evaluate --model qwen3:4b     another model
    python -m evaluation.evaluate --limit 20           a quick try with 20 mails

Stop early with Ctrl+C: the mails done so far are still reported and saved.
Every run saves a .json file (scores) and a .csv file (every answer) in evaluation/results/.
"""
import argparse
import csv
import json
import random
import time
from datetime import datetime
from pathlib import Path

from sklearn.metrics import classification_report

from percy import attachments, config, llm

DATASET = config.ROOT / "dataset"
RESULTS = Path(__file__).resolve().parent / "results"


def main() -> None:
    parser = argparse.ArgumentParser(description="Test how well a model sorts mail.")
    parser.add_argument("--model", default=config.OLLAMA_MODEL)
    parser.add_argument("--limit", type=int, default=0, help="only this many mails, for a quick try")
    args = parser.parse_args()

    lines = (DATASET / "test.jsonl").read_text(encoding="utf-8").splitlines()
    mails = [json.loads(line) for line in lines]
    random.Random(0).shuffle(mails)  # always the same order, so that every --limit is a fair mix
    answers = ask_model(mails[:args.limit or None], args.model)
    if answers:
        scores = calculate_scores(answers)
        print_scores(args.model, scores)
        save(args.model, answers, scores)


def ask_model(mails: list[dict], model: str) -> list[dict]:
    answers = []
    try:
        for number, mail in enumerate(mails, start=1):
            files = read_files(mail)
            start = time.time()
            result = llm.triage(mail["from"], mail["subject"], mail["body"],
                                datetime.fromisoformat(mail["received_at"]), files, model=model)
            answers.append({
                "id": mail["id"], "kind": kind_of(mail), "subject": mail["subject"],
                "expected": mail["label"], "got": result.label if result else "no answer",
                "seconds": round(time.time() - start, 1),
                "expected_scheduling": mail["scheduling"],
                "got_scheduling": result.scheduling if result else "no answer",
                "expected_summary": mail["summary"], "got_summary": result.summary if result else "",
            })
            last = answers[-1]
            mark = "ok   " if last["expected"] == last["got"] else "WRONG"
            print(f"{number}/{len(mails)} {mark} {last['id']}: expected {last['expected']}, "
                  f"got {last['got']} ({last['seconds']} s)")
    except (KeyboardInterrupt, llm.LLMUnavailable) as error:
        print(f"\nStopped after {len(answers)} mails. {error}")
    return answers


def read_files(mail: dict) -> str:
    """Read the attached files with Percy's own code, so that this is tested too."""
    texts = []
    for name in mail["attachments"]:
        file = DATASET / "attachments" / name
        texts.append(attachments.read(name, file.read_bytes() if file.exists() else b""))
    return "\n\n".join(texts)


def kind_of(mail: dict) -> str:
    return "with files" if mail["attachments"] else mail["origin"]


def calculate_scores(answers: list[dict]) -> dict:
    kinds = {"all": answers}
    for kind in ("real", "synthetic", "with files"):
        kinds[kind] = [answer for answer in answers if answer["kind"] == kind]
    right_scheduling = [a["expected_scheduling"] == a["got_scheduling"] for a in answers]
    return {
        "mails": len(answers),
        "seconds_per_mail": sum(a["seconds"] for a in answers) / len(answers),
        "scheduling_accuracy": sum(right_scheduling) / len(answers),
        "kinds": {kind: _report(some) for kind, some in kinds.items() if some},
    }


def _report(answers: list[dict]) -> dict:
    """Precision, recall and F1 of every label. An unusable answer counts as wrong."""
    expected, got = [a["expected"] for a in answers], [a["got"] for a in answers]
    report = classification_report(expected, got, labels=llm.LABELS, output_dict=True, zero_division=0)
    return {
        "mails": len(answers),
        "accuracy": sum(e == g for e, g in zip(expected, got)) / len(answers),
        "macro_f1": report["macro avg"]["f1-score"],
        "labels": {label: report[label] for label in llm.LABELS},
    }


def print_scores(model: str, scores: dict) -> None:
    print(f"\n{model}: {scores['mails']} mails, {scores['seconds_per_mail']:.1f} s per mail\n")
    print(f"{'label':<12}{'precision':>10}{'recall':>8}{'f1':>6}{'mails':>7}")
    for label, s in scores["kinds"]["all"]["labels"].items():
        print(f"{label:<12}{s['precision']:>10.2f}{s['recall']:>8.2f}{s['f1-score']:>6.2f}{s['support']:>7.0f}")
    print(f"\n{'mails':<12}{'accuracy':>10}{'macro f1':>10}{'urgent recall':>15}{'mails':>7}")
    for kind, s in scores["kinds"].items():
        print(f"{kind:<12}{s['accuracy']:>10.2f}{s['macro_f1']:>10.2f}"
              f"{s['labels']['urgent']['recall']:>15.2f}{s['mails']:>7}")
    print(f"\nMeeting or event recognised correctly: {scores['scheduling_accuracy']:.0%}")


def save(model: str, answers: list[dict], scores: dict) -> None:
    name = f"{model.replace(':', '_').replace('/', '_')}_{datetime.now():%Y-%m-%d_%H%M}"
    (RESULTS / f"{name}.json").write_text(json.dumps({"model": model, **scores}, indent=2), encoding="utf-8")
    with (RESULTS / f"{name}.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, answers[0].keys())
        writer.writeheader()
        writer.writerows(answers)
    print(f"Saved as evaluation/results/{name}")


if __name__ == "__main__":
    main()
