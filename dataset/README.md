# Percy dataset

1,000 emails with labels, 250 for each label. Used to train a small model with LoRA and to test all models.

| File | Mails | Used for |
|---|---|---|
| `train.jsonl` | 697 | Training |
| `validation.jsonl` | 103 | Checking during training |
| `test.jsonl` | 200 | **Only for the final scores.** Never train with it |
| `mails.jsonl` | 1,000 | All mails before the split |
| `label_check.csv` | 1,000 | The team checks the labels here |
| `split.py` | | Makes the three parts from `mails.jsonl` |

## Where the mails come from

| Origin | Mails | What it is |
|---|---|---|
| `real` | 710 | Mails from 11 mailboxes of the public [Enron archive](https://www.cs.cmu.edu/~enron/) |
| `synthetic` | 290 | Written by an AI model: university life, urgent cases, phishing, advertising |

122 mails are German. All of them are synthetic, because the Enron mails are English.

The Enron mails were not picked at random. We searched for words such as "today", "ASAP" or "unsubscribe",
because urgent mails are rare. So the share of urgent mails here (25%) is much higher than in a normal inbox.
Quoted older mails, pornographic spam, mails about private illnesses and mails with passwords were left out.

## Labels

- **urgent**: needs attention within a few hours (deadline today, something is broken now, a meeting that starts soon).
- **action**: the reader must do or answer something, but not within hours.
- **fyi**: information only.
- **noise**: advertising, newsletters, automatic mails, and scams, even if they claim to be urgent.

Every mail also has a `summary`, a `deadline` (words copied from the mail, or null) and `scheduling`
(`event`, `request` or `none`), the same answers that Percy asks the model for.

## Check the labels

**An AI model wrote all labels and summaries.** A person must check at least the 200 test mails before the scores
go into the paper.

1. Open `label_check.csv` in Excel. The test mails come first.
2. Is the label wrong? Write the right one into `correct_label`. Leave it empty if the label is fine.
3. Save it as CSV and run `python dataset/split.py`. It takes over the corrections. No mail changes its part.

For the paper, two people should check the test mails without seeing each other's answers.

## The split

Every part has the same share of each label, and of real and synthetic mails. Mails with the same sender, the same
subject or nearly the same text always stay in one part, so the test contains nothing the model has almost seen before.
