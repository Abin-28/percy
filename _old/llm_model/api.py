"""Percy LLM service: a small JSON API around src/llm.py.

Other parts of Percy (mail intake, WhatsApp/Telegram alerts, digest sender) call this
service over HTTP and exchange JSON only.

Start it (from this folder):
    uvicorn api:app --host 127.0.0.1 --port 8000

Then open http://127.0.0.1:8000/docs for interactive documentation and examples.

Endpoints:
    GET  /health     is the service up, and can it reach Ollama?
    POST /classify   sort and summarise one or many mails
    POST /digest     write the digest from the per-mail summaries
"""
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.config import MODEL
from src.llm import classify_email, summarize_emails, warm_up

Label = Literal["urgent", "action", "fyi", "noise", "unknown"]

app = FastAPI(title="Percy LLM service", version="1.0",
              description="Sorts mails into urgent / action / fyi / noise and writes digests. "
                          "Runs on a local model; no mail text leaves the machine.")


# ------------------------------------------------------------------ request / response shapes

class Email(BaseModel):
    id: str = Field(..., description="Your id for the mail; returned unchanged in the result.")
    sender: str = Field("", description="From address, e.g. dean@thws.de")
    subject: str = ""
    body: str = Field(..., description="Plain-text body. Cut to 3000 characters internally.")


class ClassifyRequest(BaseModel):
    emails: list[Email] = Field(..., min_length=1, max_length=100)
    user_rules: str = Field("", description="The user's own urgency rules from the settings "
                                            "page (not part of any mail). Empty = defaults.")

    model_config = {"json_schema_extra": {"examples": [{
        "user_rules": "Anything from the dean or about exams is urgent.",
        "emails": [{"id": "m-1", "sender": "pruefungsamt@thws.de",
                    "subject": "Exam room changed",
                    "body": "The exam at 13:00 moved to room B2. Students are waiting."}],
    }]}}


class Classification(BaseModel):
    id: str
    label: Label = Field(..., description='"unknown" if the model answer could not be read.')
    reason: str = Field(..., description="Why this label, one sentence.")
    summary: str = Field(..., description="What the mail says and what is needed, 1-2 sentences.")
    deadline: str | None = Field(None, description="Date or time mentioned in the mail, if any.")
    alert: bool = Field(..., description="True when the label is urgent: send the alert now.")


class ClassifyResponse(BaseModel):
    model: str
    results: list[Classification]


class SortedEmail(BaseModel):
    """One result of /classify plus the mail's sender and subject."""
    sender: str = ""
    subject: str = ""
    label: Label
    summary: str = ""
    deadline: str | None = None


class DigestRequest(BaseModel):
    emails: list[SortedEmail] = Field(..., max_length=500)


class DigestResponse(BaseModel):
    model: str
    digest: str
    counts: dict[str, int]


# ------------------------------------------------------------------ endpoints

def _ollama_error(err: RuntimeError) -> HTTPException:
    # 503 = the service is fine but its model backend is not available right now.
    return HTTPException(status_code=503, detail=str(err))


@app.get("/health")
def health() -> dict:
    try:
        warm_up(MODEL)
    except RuntimeError as err:
        raise _ollama_error(err)
    return {"status": "ok", "model": MODEL}


@app.post("/classify", response_model=ClassifyResponse)
def classify(request: ClassifyRequest) -> ClassifyResponse:
    results = []
    for mail in request.emails:
        try:
            answer = classify_email(mail.subject, mail.body, mail.sender,
                                    user_rules=request.user_rules)
        except RuntimeError as err:
            raise _ollama_error(err)
        results.append(Classification(
            id=mail.id,
            label=answer["label"],
            reason=answer["reason"],
            summary=answer["summary"],
            deadline=answer["deadline"],
            alert=answer["label"] == "urgent",
        ))
    return ClassifyResponse(model=MODEL, results=results)


@app.post("/digest", response_model=DigestResponse)
def digest(request: DigestRequest) -> DigestResponse:
    items = [m.model_dump() for m in request.emails]
    counts: dict[str, int] = {}
    for m in items:
        counts[m["label"]] = counts.get(m["label"], 0) + 1
    try:
        text = summarize_emails(items)
    except RuntimeError as err:
        raise _ollama_error(err)
    return DigestResponse(model=MODEL, digest=text, counts=counts)
