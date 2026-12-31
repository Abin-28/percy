# Evaluation

How well does a model sort Percy's mail? Here are the commands, the results so far and what they mean.
The mails themselves are described in [`dataset/README.md`](../dataset/README.md).

## Commands

Run everything from the project folder. Stop Percy first, because both use the same graphics card.

| Command | What it does |
|---|---|
| `python -m evaluation.evaluate --limit 20` | A quick try with 20 mails and the model from `.env` |
| `python -m evaluation.evaluate --model qwen3:1.7b` | The full test of one model |
| `python -m evaluation.evaluate --model qwen3:4b` | The same for a bigger model |
| `python -m evaluation.evaluate --model percy-1.7b` | The same for our trained model |
| `python -m evaluation.compare` | One table with all saved results |

`Ctrl+C` stops a test early and still saves the mails done so far.

Every test saves two files in `results/`: a `.json` file with the scores and a `.csv` file with every single answer and
summary. `compare` also lists short trial runs, so delete their files if they are in the way.

## What is measured

The script gives the model the 249 mails in `dataset/test.jsonl`, in the same way as Percy does, including the
attached files. No model was trained with these mails.

- **Accuracy**: how many of all mails got the right label.
- **Urgent recall**: how many of the urgent mails were found. This is the most important number, because a missed
  urgent mail is the worst mistake.
- **Urgent precision**: how many of the alerts were really urgent.
- **Macro F1**: recall and precision together, averaged over the four labels.

## Results (31 December 2026)

All models ran in Ollama on a laptop with a GTX 1650 (4 GB). `percy-1.7b` is `qwen3:1.7b` after our training with LoRA.

| | `qwen3:1.7b` | `qwen3:4b` | `percy-1.7b` |
|---|---|---|---|
| Trained by us | no | no | **yes** |
| Accuracy | 0.71 | 0.76 | **0.84** |
| Macro F1 | 0.71 | 0.76 | **0.84** |
| Urgent precision | 0.70 | 0.77 | **0.87** |
| Urgent recall | 0.76 | 0.87 | **0.89** |
| Seconds per mail | 1.1 | 4.8 | **1.0** |

Accuracy for each kind of mail:

| | Mails | `qwen3:1.7b` | `qwen3:4b` | `percy-1.7b` |
|---|---|---|---|---|
| Real mails | 143 | 0.66 | 0.67 | **0.80** |
| Synthetic mails | 58 | 0.81 | **0.90** | 0.86 |
| Mails with files | 48 | 0.71 | 0.88 | **0.96** |

Urgent mails that were found:

| | Mails | `qwen3:1.7b` | `qwen3:4b` | `percy-1.7b` |
|---|---|---|---|---|
| Real mails | 21 | 11 | 14 | **15** |
| Synthetic mails | 29 | 27 | **29** | 28 |
| Mails with files | 12 | 9 | 11 | **12** |

Meetings and events (only 19 of the 249 mails have one):

| | `qwen3:1.7b` | `qwen3:4b` | `percy-1.7b` |
|---|---|---|---|
| Found correctly, of 19 | **15** | 10 | 12 |
| Wrongly seen in other mails, of 230 | 90 | 41 | **6** |

The trained model finds a few less than before, but it almost never invents a meeting any more.

### Is the difference real?

We compared the models mail by mail with an exact McNemar test. A p value below 0.05 means that luck is unlikely.

| Comparison | Only the first was right | Only the second was right | p |
|---|---|---|---|
| `percy-1.7b` and `qwen3:1.7b`, all mails | 43 | 9 | < 0.001 |
| `percy-1.7b` and `qwen3:4b`, all mails | 35 | 15 | 0.007 |
| `qwen3:4b` and `qwen3:1.7b`, all mails | 37 | 23 | 0.09 |
| `percy-1.7b` and `qwen3:1.7b`, urgent mails | 9 | 1 | 0.02 |
| `percy-1.7b` and `qwen3:4b`, urgent mails | 5 | 4 | 1.00 |

- The training clearly improved the small model. It is now better than the 4B model and almost 5 times faster.
- For urgent mails alone, the trained model and the 4B model are equally good.
- With 249 mails, the accuracy of `percy-1.7b` is between 0.79 and 0.88 (95% confidence interval).

### What still goes wrong

- 7 of 62 urgent mails are missed, and 6 of these are real mails. The model always calls them `action`.
- 3 scam mails still cause an alert: "Vertrauliche Bitte", "Please pay today" and "Invoice 88213 overdue".

## Please keep in mind

- **The results are preliminary.** An AI model wrote the labels, and no person has checked them yet.
- **The same AI model labelled the training and the test mails.** The trained model may partly have learned its habits.
  Checking the test labels by hand is therefore important for a fair comparison.
- Check the labels in `dataset/label_check.csv` without looking at the answers of the models. Then run
  `python dataset/split.py` and repeat all tests.
- 25% of the test mails are urgent. In a normal inbox, there are far fewer, so more of the alerts will be wrong there.
- Only 21 of the urgent test mails are real mails. Small differences there mean little.
- The quality of the summaries has not been measured yet.

## Done so far

1. Built a new dataset with 1,120 mails and split it into training, validation and test.
2. Tested `qwen3:1.7b` and `qwen3:4b` without training.
3. Trained `qwen3:1.7b` with LoRA on Google Colab (756 mails, see "Training with LoRA" in the main README).
4. Tested the trained model `percy-1.7b`.

Still open:

- [ ] Two people check the labels of the test mails.
- [ ] Repeat the tests with the checked labels.
- [ ] Test `qwen3.5:9b` on the university server, without training.
- [ ] Rate some summaries by hand.
