# Percy dataset

1,120 emails with labels, 280 for each label. Used to train a small model with LoRA and to test all models.

| File | Mails | Used for |
|---|---|---|
| `train.jsonl` | 756 | Training |
| `validation.jsonl` | 115 | Checking during training |
| `test.jsonl` | 249 | **Only for the final scores.** Never train with it |
| `mails.jsonl` | 1,120 | All mails before the split |
| `label_check.csv` | 1,120 | The team checks the labels here |
| `attachments/` | 118 files | The attached files |
| `split.py` | | Makes the three parts from `mails.jsonl` |

## Where the mails come from

| Origin | Mails | What it is |
|---|---|---|
| `real` | 710 | Mails from 11 mailboxes of the public [Enron archive](https://www.cs.cmu.edu/~enron/) |
| `synthetic` | 410 | Written by an AI model: university life, urgent cases, phishing, advertising. 120 of them have an attachment |

166 mails are German. All of them are synthetic, because the Enron mails are English.

The Enron mails were not picked at random. We searched for words such as "today", "ASAP" or "unsubscribe",
because urgent mails are rare. So the share of urgent mails here (25%) is much higher than in a normal inbox.
Quoted older mails, pornographic spam, mails about private illnesses and mails with passwords were left out.

## Attachments

In most of the 120 mails with a file, the important information is **only in the file**. The mail itself just
says "please see attached".

| Type | Files |
|---|---|
| PDF, 7 of them scanned | 41 |
| Pictures (photos of signs and notes, screenshots) | 24 |
| Word | 18 |
| Excel | 14 |
| CSV | 9 |
| PowerPoint | 8 |
| Calendar | 3 |
| Text | 1 |

Two scam mails name a program file and a zip file. These files do not exist here, for safety. The Enron archive has no
attached files, so all files are synthetic. Photos and scans were made by a program and are cleaner than real
phone photos. `attachment_text` holds the text that Percy could read, with the mistakes of the text recognition.

## Labels

- **urgent**: needs attention within a few hours (deadline today, something is broken now, a meeting that starts soon).
- **action**: the reader must do or answer something, but not within hours.
- **fyi**: information only.
- **noise**: advertising, newsletters, automatic mails, and scams, even if they claim to be urgent.

Every mail also has a `summary`, a `deadline` (words copied from the mail, or null) and `scheduling`
(`event`, `request` or `none`), the same answers that Percy asks the model for.

## Check the labels

**An AI model wrote all labels and summaries.** A person must check at least the 249 test mails before the scores
go into the paper.

1. Open `label_check.csv` in Excel. The test mails come first.
2. Is the label wrong? Write the right one into `correct_label`. Leave it empty if the label is fine.
3. Save it as CSV and run `python dataset/split.py`. It takes over the corrections. No mail changes its part.

For the paper, two people should check the test mails without seeing each other's answers.

## The split

Every part has the same mix of labels, and of real, synthetic and attachment mails. The test has a bigger share of the
mails with attachments (40%), because there are only 120. Mails with the same sender, nearly the same text or a similar
story always stay in one part, so the test contains nothing the model has almost seen before.
