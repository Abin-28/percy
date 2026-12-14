# Percy evaluation data

```
dataset/
├── prepare_enron.py   builds real/ from the Enron corpus
├── real/              REAL mails (main evaluation set), created by prepare_enron.py
│   ├── emails.json      the mails
│   └── labels.csv       your hand labels (fill in the "urgency" column)
└── synthetic/         119 SYNTHETIC mails for hard cases only (see synthetic/README.md)
```

| Set | Use it for | Why |
|---|---|---|
| `real/` | **the main result** in the paper | real threads, meeting requests, attachments, everyday requests |
| `synthetic/` | a separate "hard cases" test | things no public real dataset has: urgency hidden in a PDF, German mail, phishing, academic context |

Report the two sets separately; never mix them into one number.

Both use the same JSON format: `{"emails": [{"id", "from", "to", "subject", "received_at",
"body", "in_reply_to", "attachments", "labels": {"urgency", "alert_expected", ...}}]}`.
Labels: `urgent`, `action_needed` (or `action`), `fyi`, `noise`.

## Build the real set (once)

Needs Python 3.10+; no extra packages.

1. Download the Enron corpus (public; released during the FERC investigation):
   https://www.cs.cmu.edu/~enron/enron_mail_20150507.tar.gz
   Leave it packed; the script reads the `.tar.gz` directly. An unpacked folder also works.

2. In a terminal, go to this folder and run the script with the path of the download:
   ```
   cd C:\Users\91852\Downloads\Percy\dataset
   python prepare_enron.py --source C:\Users\91852\Downloads\enron_mail_20150507.tar.gz
   ```
   Reading the archive takes a few minutes. It ends with a line like
   `Read 9000 incoming mails, kept 150: attachment 24, general 15, ...`.

   Options: `--mailbox <name>` (another Enron mailbox, default `kaminski-v`),
   `--max <n>` (number of mails, default 150), `--out <folder>`.

3. Open `real/labels.csv` in Excel and fill in the `urgency` column (guide below). Save it as
   CSV. Once labels are filled in, the script refuses to rebuild (it would renumber the mails).

The default mailbox is Vince Kaminski's (head of Enron's research group: universities,
students, talks, interviews), the closest match to a professor's inbox. Sent mail is skipped,
because Percy only sees incoming mail. The CMU copy keeps attachment **names** but not the files.

## Labelling guide

Judge each mail as its recipient, on the day it was sent:

- **urgent**: needs attention within a few hours (today's deadline, something broken now, an
  escalation from leadership, a meeting starting soon that changed).
- **action**: the recipient must do or answer something, but not within hours.
- **fyi**: information only; nothing to do.
- **noise**: newsletters, advertising, automatic or mass mailings.

The `picked_as` column only says why the script chose a mail; it is **not** the label.
When unsure, write why in `notes`. Ideally two team members label independently and resolve
disagreements; the agreement rate is worth reporting in the paper.

## Licence and privacy

The Enron mails are public, but they are real people's mail: use them only for this evaluation
and do not republish them. The synthetic set is fictional.
