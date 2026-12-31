"""All settings of the application. Values come from the .env file."""
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

DATABASE = ROOT / "percy.db"

# Percy's Gmail account
PERCY_EMAIL = os.getenv("PERCY_EMAIL", "percy@gmail.com").strip().lower()
PERCY_APP_PASSWORD = os.getenv("PERCY_APP_PASSWORD", "")

# Website
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://127.0.0.1:8000").rstrip("/")

# Local language model
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:1.7b")

# Telegram and WhatsApp
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_BOT_NAME = os.getenv("TELEGRAM_BOT_NAME", "").lstrip("@")
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_WHATSAPP_FROM = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
TWILIO_EXAMPLE_TEMPLATE = os.getenv("TWILIO_EXAMPLE_TEMPLATE", "").strip()
TWILIO_JOIN_CODE = os.getenv("TWILIO_JOIN_CODE", "").strip()

# Google Calendar
GOOGLE_KEY_FILE = ROOT / os.getenv("GOOGLE_KEY_FILE", "google_key.json")

# Behaviour
TIMEZONE = ZoneInfo(os.getenv("TIMEZONE", "Europe/Berlin"))
CHECK_EVERY_SECONDS = int(os.getenv("CHECK_EVERY_SECONDS", "60"))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "100"))
KEEP_DAYS = int(os.getenv("KEEP_DAYS", "7"))
DELETE_MAIL_DAYS = int(os.getenv("DELETE_MAIL_DAYS", "3"))   # 0 = never delete mail


def now() -> datetime:
    """The current time in Percy's time zone."""
    return datetime.now(TIMEZONE)
