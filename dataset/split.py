"""Split mails.jsonl into train.jsonl, validation.jsonl and test.jsonl.

Run from the project folder:
    python dataset/split.py

Every part has the same mix of labels, and of real, synthetic and attachment mails. Mails with the
same "group" (same sender, nearly the same text, or a similar story) always stay together. Otherwise
the test would contain mails that the model has almost seen in training.

Corrections from label_check.csv are used too. A corrected mail stays in its part, so the three
parts never mix.
"""
import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
LABELS = ("urgent", "action", "fyi", "noise")
SHARES = {"test": 0.2, "validation": 0.1, "train": 0.7}
# There are fewer mails with attachments, so a bigger share is tested. Otherwise the score means little.
SHARES_WITH_FILES = {"test": 0.4, "validation": 0.1, "train": 0.5}
SEED = 42


def main() -> None:
    lines = (FOLDER / "mails.jsonl").read_text(encoding="utf-8").splitlines()
    mails = [json.loads(line) for line in lines]
    parts = split(mails)
    apply_corrections(mails)
    for name, part in parts.items():
        text = "".join(json.dumps(mail, ensure_ascii=False) + "\n" for mail in part)
        (FOLDER / f"{name}.jsonl").write_text(text, encoding="utf-8")
        print(f"{name:<11}{len(part):>4} mails  {dict(Counter(mail['label'] for mail in part))}")


def split(mails: list[dict]) -> dict[str, list[dict]]:
    """Put every group into the part that still needs its kinds of mail the most."""
    missing = {part: Counter() for part in SHARES}
    for kind, count in Counter(_kind(mail) for mail in mails).items():
        for part in SHARES:
            missing[part][kind] = count * _share(kind, part)

    groups = defaultdict(list)
    for mail in mails:
        groups[mail["group"]].append(mail)
    ordered = list(groups.values())
    random.Random(SEED).shuffle(ordered)
    ordered.sort(key=len, reverse=True)  # big groups first, the small ones fill the gaps

    parts = {part: [] for part in SHARES}
    for group in ordered:
        def need(part: str) -> float:
            return sum(missing[part][_kind(mail)] / _share(_kind(mail), part) for mail in group)
        best = max(SHARES, key=need)
        parts[best] += group
        missing[best].subtract(_kind(mail) for mail in group)
    return parts


def _kind(mail: dict) -> tuple:
    return mail["label"], "with files" if mail["attachments"] else mail["origin"]


def _share(kind: tuple, part: str) -> float:
    return (SHARES_WITH_FILES if kind[1] == "with files" else SHARES)[part]


def apply_corrections(mails: list[dict]) -> None:
    """Take over the labels that the team wrote into the column "correct_label"."""
    file = FOLDER / "label_check.csv"
    if not file.exists():
        return
    text = file.read_text(encoding="utf-8-sig")
    separator = ";" if text.split("\n")[0].count(";") > text.split("\n")[0].count(",") else ","
    by_id = {mail["id"]: mail for mail in mails}
    changed = 0
    for row in csv.DictReader(text.splitlines(), delimiter=separator):  # German Excel saves with ;
        label = (row["correct_label"] or "").strip().lower()
        if label and label not in LABELS:
            raise SystemExit(f"{row['id']}: '{label}' is not a label. Please use one of {LABELS}.")
        if label and label != by_id[row["id"]]["label"]:
            by_id[row["id"]]["label"] = label
            changed += 1
    print(f"Corrected labels: {changed}")


if __name__ == "__main__":
    main()
