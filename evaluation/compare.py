"""One table with the scores of all saved runs, for example for the paper.

Run from the project folder:
    python -m evaluation.compare
"""
import json

from .evaluate import RESULTS


def main() -> None:
    print(f"{'model':<20}{'mails':>6}{'accuracy':>10}{'macro f1':>10}{'urgent precision':>18}"
          f"{'urgent recall':>15}{'s/mail':>8}")
    for file in sorted(RESULTS.glob("*.json")):
        run = json.loads(file.read_text(encoding="utf-8"))
        scores, urgent = run["kinds"]["all"], run["kinds"]["all"]["labels"]["urgent"]
        print(f"{run['model']:<20}{run['mails']:>6}{scores['accuracy']:>10.2f}{scores['macro_f1']:>10.2f}"
              f"{urgent['precision']:>18.2f}{urgent['recall']:>15.2f}{run['seconds_per_mail']:>8.1f}")


if __name__ == "__main__":
    main()
