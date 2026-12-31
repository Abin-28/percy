# Percy: mail sorting with a local LLM

Part of Project Percy (MAI Project Module, WS 26/27). This module sorts each mail into
**urgent / action / fyi / noise**, summarises it, writes the digest from those summaries, and
measures how well it sorts.
The model (Qwen3 via Ollama) runs on the same machine, so mail text never leaves it.

Team: Abin, Harshavardini, Anshu. Supervisor: Prof. Dr. Ivan P. Yamshchikov.

## Layout

```
llm_model/
├── api.py             JSON API for the rest of Percy (POST /classify, POST /digest)
├── evaluate.py        measure precision / recall / F1 on a labelled set
├── requirements.txt
├── results/           evaluate.py writes one JSON file per run here
└── src/
    ├── config.py      model name, labels, default paths
    ├── llm.py         prompts and calls to Ollama: classify_email(), summarize_emails()
    ├── data.py        loads labelled mails (+ hand labels from labels.csv)
    └── metrics.py     precision / recall / F1, macro-F1, alert scores
```

The rest of Percy talks to this module only through the JSON API in `api.py` (see below).

## Setup

1. Install Ollama from https://ollama.com/download and check with `ollama --version`.
2. Download the model once: `ollama pull qwen3:1.7b` (larger GPUs: `qwen3:4b`, `qwen3:8b`).
3. Python 3.10+: `pip install -r requirements.txt` (ollama, fastapi, uvicorn)

Useful Ollama commands: `ollama list` (installed models), `ollama ps` (loaded model, GPU or
CPU), `ollama stop <model>` (unload), `ollama rm <model>` (delete).

## JSON API (for the rest of Percy)

Start the service (Ollama must be running):
```
uvicorn api:app --host 127.0.0.1 --port 8000
```
Interactive docs with examples: http://127.0.0.1:8000/docs

**POST /classify**: sort AND summarise one or many mails in one call (max 100). One model
call per mail gives the label, the reason, a 1-2 sentence summary and any deadline.
```json
{
  "user_rules": "Anything from the dean or about exams is urgent.",
  "emails": [
    {"id": "m-1", "sender": "pruefungsamt@thws.de", "subject": "Exam room changed",
     "body": "The exam at 13:00 moved to room B2. Students are waiting."}
  ]
}
```
Response:
```json
{
  "model": "qwen3:1.7b",
  "results": [
    {"id": "m-1", "label": "urgent", "reason": "Exam room changed and students are waiting.",
     "summary": "The 13:00 exam moved to room B2; students are waiting and need confirmation.",
     "deadline": "13:00", "alert": true}
  ]
}
```
- `id` is yours; it comes back unchanged so you can match results to mails.
- `user_rules` is **not** part of a mail: it is the user's urgency setting from the settings
  page. Leave it empty for the default rules.
- `label`: `urgent` / `action` / `fyi` / `noise`, or `unknown` if the model's answer was
  unreadable (send no alert; include it in the digest).
- `alert: true` means: push the WhatsApp/Telegram alert now.

**POST /digest**: write the digest for one user from the `/classify` results collected since
the last digest (send sender and subject along with each result).
```json
{"emails": [{"sender": "dean@thws.de", "subject": "Budget draft", "label": "action",
             "summary": "The dean asks for comments on the budget draft.", "deadline": "Friday"}]}
```
Response: `{"model": "qwen3:1.7b", "digest": "Needs your attention: ...", "counts": {"action": 1}}`.
Urgent mails come first; mails of one thread are merged; noise mails are left out.

So the flow is: each new mail → `/classify` (alert at once if `alert` is true) → store the
result → at the user's digest time → `/digest` with the stored results → send the text.

**GET /health**: `{"status": "ok", "model": "qwen3:1.7b"}` when the model is reachable.

Errors: `422` = the request JSON is wrong (the response says which field); `503` = Ollama is
not running or the model is not installed. Keep the service on `127.0.0.1` (or behind the
university network): it has no login.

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

- One prompt per mail returns label, reason, summary and deadline (no second call needed).
- The user's own urgency rules (`user_rules`, a user setting required by the brief) are added
  to the prompt only when the user has set some; otherwise the defaults apply.
- The digest is written from the per-mail summaries, not from the full mails, so it stays fast.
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
- Summary quality is not scored automatically yet: `evaluate.py` saves every summary in the
  results file so the team can rate them (e.g. 1-5 for correctness and completeness).
