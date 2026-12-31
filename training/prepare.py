"""Step 1, on the laptop: turn the training and validation mails into questions and answers.

Run from the project folder:
    python -m training.prepare

The questions are exactly what Percy sends to the model, and the answers are the labels from our
dataset. The result is percy_training.zip, which is uploaded to Google Colab (step 2).
The test mails are never used here.
"""
import json
import zipfile
from datetime import datetime
from pathlib import Path

from percy import config, llm

FOLDER = Path(__file__).resolve().parent
ZIP_FILE = FOLDER / "percy_training.zip"

# How Ollama writes a chat for Qwen3 when "thinking" is switched off.
CHAT = ("<|im_start|>system\n{system}<|im_end|>\n"
        "<|im_start|>user\n{user} /no_think<|im_end|>\n"
        "<|im_start|>assistant\n<think>\n\n</think>\n\n")


def main() -> None:
    with zipfile.ZipFile(ZIP_FILE, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(FOLDER / "train.py", "train.py")
        for part in ("train", "validation"):
            text = (config.ROOT / "dataset" / f"{part}.jsonl").read_text(encoding="utf-8")
            mails = [json.loads(line) for line in text.splitlines()]
            examples = [example(mail, *rule_for(number, mail)) for number, mail in enumerate(mails)]
            archive.writestr(f"{part}.jsonl", "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in examples))
            print(f"{part}: {len(examples)} examples")
    print(f"Created {ZIP_FILE.name}")


def example(mail: dict, rule: str, label: str) -> dict:
    question = llm.mail_as_text(mail["from"], mail["subject"], mail["body"],
                                datetime.fromisoformat(mail["received_at"]), mail["attachment_text"])
    answer = {"label": label, "summary": mail["summary"], "deadline": mail["deadline"],
              "scheduling": mail["scheduling"]}
    return {"question": CHAT.format(system=llm.triage_prompt(rule), user=question),
            "answer": json.dumps(answer, ensure_ascii=False) + "<|im_end|>"}


def rule_for(number: int, mail: dict) -> tuple[str, str]:
    """Give some mails a rule of the professor, so that the model does not forget to follow rules.

    In every 20 mails, one has a rule that makes it urgent, and two have a rule that does not fit.
    """
    sender = mail["from"].split("<")[-1].strip(" >")
    if number % 20 == 0:
        return f"Everything from {sender} is urgent.", "urgent"
    if number % 20 in (7, 14):
        return "Everything from dean@thws.de is urgent.", mail["label"]
    return "", mail["label"]


if __name__ == "__main__":
    main()
