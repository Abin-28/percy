"""The website: homepage, personal settings page and voting page."""
import logging
import re
from datetime import datetime

from fastapi import BackgroundTasks, FastAPI, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import approvals, config, database, google_calendar, notify, polls, users

log = logging.getLogger(__name__)

PACKAGE = config.ROOT / "percy"
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
PHONE = re.compile(r"\+\d{8,15}")

app = FastAPI(title="Percy", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=PACKAGE / "static"), name="static")
templates = Jinja2Templates(directory=PACKAGE / "templates")


@app.middleware("http")
async def protect_secret_links(request: Request, call_next):
    """Settings and voting links are secret: do not store them or pass them to other sites."""
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    return response


def message_page(request: Request, title: str, text: str, status: int = 200):
    return templates.TemplateResponse(request, "message.html", {"title": title, "text": text},
                                      status_code=status)


def unknown_link(request: Request):
    return message_page(request, "This link is not valid", "Please check the link in your email.", 404)


# ---------------------------------------------------------------- homepage

@app.get("/")
def home(request: Request):
    return _home_page(request)


@app.post("/")
def request_link(request: Request, background: BackgroundTasks, email: str = Form("")):
    email = email.strip().lower()
    if not users.is_email(email):
        return _home_page(request, "Please enter a valid email address.", 400)
    background.add_task(_send_link, email)
    # The same answer for new and existing users, so nobody can find out who uses Percy.
    return message_page(request, "Check your inbox", f"We sent your personal Percy link to {email}. "
                        "Keep it private, because it opens your settings without a password.")


def _home_page(request: Request, error: str = "", status: int = 200):
    return templates.TemplateResponse(request, "home.html", {
        "error": error, "has_whatsapp": bool(config.TWILIO_ACCOUNT_SID)}, status_code=status)


def _send_link(email: str) -> None:
    try:
        users.send_settings_link(email)
    except Exception:
        log.exception("Could not send a settings link")


# ---------------------------------------------------------------- settings

@app.get("/settings/{token}")
def show_settings(request: Request, token: str, step: int = 0, saved: bool = False):
    """The overview. In the first setup, or to change something, one of the five steps."""
    user = users.find(token=token)
    if user is None:
        return unknown_link(request)
    if user["active"] and not 1 <= step <= 5:
        return templates.TemplateResponse(request, "overview.html", {**_about(user), "saved": saved})
    return _steps_page(request, user, dict(user), step=step if 1 <= step <= 5 else 1)


@app.post("/settings/{token}")
def save_settings(
        request: Request, token: str,
        digest_time: list[str] = Form([]), mail_scope: str = Form("all"),
        allowed_senders: str = Form(""), urgency_rules: str = Form(""),
        channel: str = Form("telegram"), whatsapp_number: str = Form(""),
        quiet_start: str = Form(""), quiet_end: str = Form(""),
        use_calendar: bool = Form(False), auto_meetings: bool = Form(False)):
    user = users.find(token=token)
    if user is None:
        return unknown_link(request)

    values = {
        "digest_times": ",".join(sorted({time for time in digest_time if time})),
        "mail_scope": mail_scope,
        "allowed_senders": "\n".join(re.split(r"[\s,;]+", allowed_senders.strip().lower())),
        "urgency_rules": urgency_rules.strip()[:1000],
        "channel": channel,
        "whatsapp_number": re.sub(r"[\s()/-]", "", whatsapp_number),
        "quiet_start": quiet_start,
        "quiet_end": quiet_end,
        "use_calendar": int(use_calendar),
        "auto_meetings": int(use_calendar and auto_meetings),
    }
    errors = _find_errors(user, values)
    if errors:
        first_wrong_step = errors[0][0]
        return _steps_page(request, user, {**dict(user), **values}, first_wrong_step, errors, 400)

    if not user["active"]:  # first setup: the first digest covers the mail from now on
        values.update(active=1, last_digest_at=config.now().isoformat())
    users.update(user["id"], **values)
    return RedirectResponse(f"/settings/{token}?saved=true", status_code=303)


@app.get("/settings/{token}/forwarding")
def show_forwarding_guide(request: Request, token: str):
    user = users.find(token=token)
    if user is None:
        return unknown_link(request)
    return templates.TemplateResponse(request, "forwarding.html", {
        "user": user, "percy_address": config.PERCY_EMAIL, "works": _forwarding_works(user)})


@app.get("/settings/{token}/calendar")
def show_calendar_guide(request: Request, token: str):
    user = users.find(token=token)
    if user is None or not google_calendar.is_configured():
        return unknown_link(request)
    return templates.TemplateResponse(request, "calendar.html", {
        "user": user, "calendar_address": google_calendar.percy_calendar_address(),
        "works": _calendar_works(user["email"])})


def _forwarding_works(user) -> bool:
    """Did Percy receive any mail from this user in the last days?"""
    return database.fetch_one("SELECT id FROM emails WHERE user_id = ?", user["id"]) is not None


@app.post("/settings/{token}/delete")
def delete_account(request: Request, token: str):
    user = users.find(token=token)
    if user is None:
        return unknown_link(request)
    users.delete(user["id"])
    return message_page(request, "Your data was deleted",
                        "Please also remove the forwarding rule in your mailbox.")


def _about(user) -> dict:
    """What both the overview and the steps show."""
    return {
        "user": user,
        "works": _forwarding_works(user),
        "percy_address": config.PERCY_EMAIL,
        "telegram_link": notify.telegram_link(user),
        "whatsapp_link": notify.whatsapp_link(),
        "keep_days": config.KEEP_DAYS,
        "delete_mail_days": config.DELETE_MAIL_DAYS,
    }


def _steps_page(request, user, values: dict, step: int, errors=(), status=200):
    return templates.TemplateResponse(request, "settings.html", {
        **_about(user), "values": values, "step": step, "errors": errors,
        "times": (values["digest_times"].split(",") + ["", "", ""])[:3],
        "has_whatsapp": bool(config.TWILIO_ACCOUNT_SID),
        "calendar_address": google_calendar.percy_calendar_address(),
    }, status_code=status)


def _find_errors(user, values: dict) -> list[tuple[int, str]]:
    """Every error with the number of its step."""
    errors = []
    times = values["digest_times"].split(",")
    if not all(TIME.fullmatch(time) for time in times):
        errors.append((2, "Please choose at least one digest time."))
    if values["mail_scope"] not in ("all", "selected"):
        errors.append((1, "Please choose which emails Percy should read."))
    if values["mail_scope"] == "selected" and not values["allowed_senders"]:
        errors.append((1, "Please enter at least one sender, or choose all emails."))
    if values["channel"] not in ("telegram", "whatsapp", "email"):
        errors.append((4, "Please choose where you want to be notified."))
    if values["channel"] == "whatsapp" and not PHONE.fullmatch(values["whatsapp_number"]):
        errors.append((4, "Please enter your WhatsApp number with country code, like +4915112345678."))
    quiet = [values["quiet_start"], values["quiet_end"]]
    if any(quiet) and not all(TIME.fullmatch(time) for time in quiet):
        errors.append((4, "Please enter both the start and the end of your quiet hours."))
    if quiet[0] and quiet[0] == quiet[1]:
        errors.append((4, "The start and the end of your quiet hours must be different."))
    if values["use_calendar"] and not _calendar_works(user["email"]):
        errors.append((5, "Percy cannot open your calendar yet. Click \"Show me how\" first."))
    return sorted(errors)


def _calendar_works(email: str) -> bool:
    try:
        return google_calendar.is_configured() and google_calendar.is_shared(email)
    except Exception as error:
        log.error("Could not check a calendar (%s)", type(error).__name__)
        return False


# ---------------------------------------------------------------- voting

@app.get("/vote/{token}")
def show_poll(request: Request, token: str):
    voter, poll = _find_poll(token)
    if poll is None:
        return unknown_link(request)
    if poll["status"] != "open":
        return message_page(request, "This poll is closed", "You will get an email when the time is fixed.")
    return templates.TemplateResponse(request, "vote.html", {
        "title": poll["title"], "choice": voter["choice"], "slots": polls.slots_of(poll),
        "organiser": users.find(id=poll["user_id"])["email"], "people": _emails_of_voters(poll)})


@app.post("/vote/{token}")
def save_vote(request: Request, token: str, background: BackgroundTasks, choice: int = Form(-1)):
    _, poll = _find_poll(token)
    if poll is None:
        return unknown_link(request)
    if poll["status"] != "open":
        return message_page(request, "This poll is closed", "Your vote came too late.")
    if not 0 <= choice < len(polls.slots_of(poll)):
        return message_page(request, "Please choose one of the times", "Go back and try again.", 400)
    database.execute("UPDATE voters SET choice = ? WHERE token = ?", choice, token)
    background.add_task(polls.continue_polls)
    return message_page(request, "Thank you for your vote",
                        "You will get an invitation by email when the time is fixed.")


def _find_poll(token: str):
    voter = database.fetch_one("SELECT * FROM voters WHERE token = ?", token)
    if voter is None:
        return None, None
    return voter, database.fetch_one("SELECT * FROM polls WHERE id = ?", voter["poll_id"])


def _emails_of_voters(poll) -> list[str]:
    voters = database.fetch_all("SELECT email FROM voters WHERE poll_id = ? ORDER BY id", poll["id"])
    return [voter["email"] for voter in voters]


# ---------------------------------------------------------------- approval

@app.get("/approve/{token}")
def show_approval(request: Request, token: str):
    poll = approvals.find(token)
    if poll is None:
        return message_page(request, "Nothing to approve", "This meeting was already answered or booked.")
    start, end = polls.slots_of(poll)[poll["chosen"]]
    return templates.TemplateResponse(request, "approve.html", {
        "title": poll["title"], "start": start, "end": end, "people": ", ".join(_emails_of_voters(poll)),
        "until": datetime.fromisoformat(poll["approve_until"])})


@app.post("/approve/{token}")
def save_approval(request: Request, token: str, background: BackgroundTasks, answer: str = Form("")):
    if answer not in ("yes", "no") or not approvals.answer(token, answer == "yes"):
        return message_page(request, "Nothing to approve", "This meeting was already answered or booked.")
    background.add_task(polls.continue_polls)
    if answer == "yes":
        return message_page(request, "Approved", "Percy books the meeting now.")
    return message_page(request, "Declined", "Percy tells the other people that this time does not suit you.")
