"""Average the summary ratings of one or more people.

1. Copy the .csv file from evaluation/results/ once per person.
2. Each person fills in both columns (1 = bad, 5 = very good) without seeing the others:
       correct_1_to_5    is everything in the summary true?
       complete_1_to_5   does it contain the main point and what must be done?
   About 30 to 50 mails are enough. Rows without a rating are skipped.
3. Run: python -m evaluation.summary_quality anna.csv ben.csv
"""
import csv
import sys
from statistics import mean

COLUMNS = ["correct_1_to_5", "complete_1_to_5"]


def read_ratings(path: str) -> dict:
    """{mail id: [correct, complete]} for all rated mails of one person."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        text = f.read()
    separator = ";" if text.split("\n")[0].count(";") > text.split("\n")[0].count(",") else ","
    rows = csv.DictReader(text.splitlines(), delimiter=separator)  # German Excel saves with ;
    return {r["id"]: [int(r[c]) for c in COLUMNS] for r in rows if all(r.get(c) for c in COLUMNS)}


def main(paths: list[str]) -> None:
    people = [read_ratings(path) for path in paths]
    for path, ratings in zip(paths, people):
        if ratings:
            correct, complete = (mean(r[i] for r in ratings.values()) for i in (0, 1))
            print(f"{path}: {len(ratings)} mails, correct {correct:.2f}, complete {complete:.2f}")
    if len(people) == 2:
        both = people[0].keys() & people[1].keys()
        pairs = [(people[0][i][c], people[1][i][c]) for i in both for c in (0, 1)]
        if pairs:
            close = mean(abs(a - b) <= 1 for a, b in pairs)
            print(f"Agreement (at most 1 point apart): {close:.0%} of {len(pairs)} ratings")


if __name__ == "__main__":
    main(sys.argv[1:]) if len(sys.argv) > 1 else print(__doc__)
