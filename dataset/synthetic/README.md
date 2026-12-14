# Percy synthetic inbox (119 emails)

Owner persona: Prof. Dr. Vince Kaminski <vince.kaminski@thws.example>. "Today" in the dataset is Tue 3 Nov 2026. All people, organisations, numbers and links are fictional.

## Files
- `emails.json` - full emails + ground-truth labels + scheduling metadata + RAG QA pairs
- `emails.csv` - flat label table for quick analysis
- `attachments/` - real PDFs (and .ics invites) referenced by the emails
- `stats.json` - label counts

## Labels
- `urgency`: urgent | action_needed | fyi | noise
- `alert_expected`: should Percy push a real-time alert (default = urgent)
- `has_attachment`, `has_pdf`, `has_scheduling`
- `requires_pdf_rag`: the answer is ONLY in the PDF; `rag_eval` has question + gold answer
- `pdf_changes_urgency`: body looks harmless, PDF makes it urgent (tests that PDF text feeds the triage step)
- `is_threat_or_phishing`: looks urgent but should be flagged, not alerted
- `scheduling`: type (meeting_request, reschedule, cancellation, deadline, recurring, conflict, ...), start/end, proposed_slots, `source: pdf` when the date is only in the PDF

## Counts
```
{
  "total": 119,
  "urgent": 27,
  "action_needed": 44,
  "fyi": 32,
  "noise": 16,
  "with_attachment": 48,
  "with_pdf": 33,
  "pdf_rag_required": 32,
  "pdf_changes_urgency": 9,
  "with_scheduling": 55,
  "urgent_and_pdf": 9,
  "urgent_and_scheduling": 17,
  "pdf_and_scheduling": 20,
  "urgent_pdf_scheduling": 8,
  "phishing_or_threat": 3,
  "german": 8
}
```

## Suggested evaluation
- Urgency: precision/recall on `alert_expected` and macro-F1 over 4 classes
- RAG: answer match on `rag_eval` (exact/LLM-judge)
- Scheduling: extraction F1 for start time/location/type
- Hard negatives: phishing, keyword-heavy marketing, de-escalating follow-up (PRC with reply_to)
