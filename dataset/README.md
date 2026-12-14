# Percy evaluation data

```
dataset/
├── prepare_enron.py   step 1: builds real/ from the Enron corpus
├── build_mixed.py     step 2: builds mixed/ from real/ + synthetic/
├── mixed/             THE EVALUATION SET: 150 real + 50 synthetic = 200 mails
├── real/              150 real Enron mails
│   ├── emails.json      the mails
│   └── labels.csv       the labels (urgency + a one-line reason per mail)
└── synthetic/         119 synthetic mails with PDF attachments (see synthetic/README.md)
```

| Part | Mails | What it adds |
|---|---|---|
| real | 150 | real threads, meeting requests, attachment names, everyday requests, spam |
| synthetic | 50 | what real mail lacks: phishing, urgency hidden in a PDF, German mail, more urgent cases, real PDFs |

The mailbox owner is the same in both: **Vince Kaminski** (the real Enron mailbox owner; the
synthetic persona was renamed to him). Every mail has an `origin` field (`real` or
`synthetic`), and `evaluate.py` reports scores for each part as well as overall.

Both use the same JSON format: `{"emails": [{"id", "from", "to", "subject", "received_at",
"body", "in_reply_to", "attachments", "labels": {"urgency", "alert_expected", ...}}]}`.
Labels: `urgent`, `action`, `fyi`, `noise` (the synthetic set writes `action_needed`; the
loader and `build_mixed.py` treat it as `action`).

## Build the mixed set

```
python build_mixed.py
```
It takes all labelled real mails and adds 50 synthetic ones, picked in this order: phishing,
urgency only in a PDF, German, other urgent, other mail with a PDF (`--synthetic <n>` changes
the number). Run it again whenever `real/labels.csv` changes.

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

3. Fill in the `urgency` column of `real/labels.csv` (guide below), then run `build_mixed.py`.
   Once labels are filled in, `prepare_enron.py` refuses to rebuild (it would renumber the mails).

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

The real labels were drafted by an LLM (Claude) following the guide above, with a reason per
mail in `labels.csv`, and should be reviewed by the team. State this in the paper.
