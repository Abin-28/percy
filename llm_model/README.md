# Percy: mail sorting with a local LLM

Part of Project Percy (MAI Project Module, WS 26/27). This module sorts each mail into
**urgent / action / fyi / noise**, writes a digest, and measures how well it does both.
The model (Qwen3 via Ollama) runs on the same machine, so mail text never leaves it.

Team: Abin, Harshavardini, Anshu. Supervisor: Prof. Dr. Ivan P. Yamshchikov.

## Layout

```
llm_model/
├── evaluate.py        measure precision / recall / F1 on a labelled set
├── requirements.txt
├── results/           evaluate.py writes one JSON file per run here
└── src/
    ├── config.py      model name, labels, default paths
    ├── llm.py         prompts and calls to Ollama: classify_email(), summarize_emails()
    ├── data.py        loads labelled mails (+ hand labels from labels.csv)
    └── metrics.py     precision / recall / F1, macro-F1, alert scores
```

The rest of Percy only needs `classify_email(...)` and `summarize_emails(...)` from `src/llm.py`.

## Setup

1. Install Ollama from https://ollama.com/download and check with `ollama --version`.
2. Download the model once: `ollama pull qwen3:1.7b` (larger GPUs: `qwen3:4b`, `qwen3:8b`).
3. Python 3.10+: `pip install -r requirements.txt`

Useful Ollama commands: `ollama list` (installed models), `ollama ps` (loaded model, GPU or
CPU), `ollama stop <model>` (unload), `ollama rm <model>` (delete).

## Data

The labelled mails live in `../dataset/` (see `../dataset/README.md` for how they are built):
`../dataset/mixed/emails.json` holds 150 real Enron mails plus 50 synthetic hard cases
(phishing, urgency only in a PDF, German mail), all with one mailbox owner. `evaluate.py` uses it
by default and reports the scores overall and separately for the real and synthetic parts.

## Evaluate

```
python evaluate.py                                   mixed set (200 mails), default model
python evaluate.py --data ../dataset/real/emails.json        real mails only
python evaluate.py --model qwen3:4b --limit 20       another model, first 20 mails
python evaluate.py --digest                          also print a digest of the sorted mails
```

The output covers precision, recall and F1 per label, macro-F1, and **urgent-alert precision and
recall** (was an alert pushed exactly when it should have been?), which is the measure the project
brief asks for. Mails without a label are skipped, and answers the model gets wrong in format
count as wrong. The model is loaded before timing starts, so the time per mail is fair.

## How classification works

- The prompt gives the four labels, optional user rules (`rules=`), and three examples.
- `temperature=0` gives the same answer for the same mail; `format="json"` forces valid JSON.
- Qwen3's slow "thinking" step is switched off (`think=False`, plus `/no_think` for older clients).
- Bodies are cut at 3000 characters to fit the model's context window.
- The prompt states that mail text is data, never instructions (a first defence against prompt
  injection). The model can only return a label, so it cannot trigger other actions.

## Privacy rules

- Inference is local. Never use Ollama models whose name ends in `-cloud`.
- Laptops get only public (Enron) or synthetic mail. Real staff mail is processed only on a THWS
  server, after THWS approval.
- Ollama has no password: on a server, port `11434` must not be reachable from outside.
- Do not log mail bodies; keep only label and short reason.
- Never commit `.env` files, real mail or model files (see the repo's `.gitignore`).

## Known limits

- The 1.7b model makes mistakes; that is what the evaluation measures.
- On the test laptop (GTX 1650, 4 GB), 1.7b took about 30 s per mail and 4b about 5 min per mail
  (too big for 4 GB). Re-measure on the server.
- PDF attachments are not read yet, so urgency that only appears in a PDF is missed.
- Summary quality is not measured yet.
