"""Turn date and time words from a mail into a real date and time.

The language model is bad at calculating dates. It only copies the words, for example
"next Friday" and "2 pm", and this file does the rest.
"""
import re
from datetime import date, datetime, time

import dateparser

# Words that dateparser does not understand and does not need.
FILLER_WORDS = re.compile(r"\b(next|this|coming|on|at|the|am|den|dem|n[äa]chste[nrsm]?|diese[nrsm]?|"
                          r"kommende[nrsm]?)\b", re.I)
ONLY_A_TIME = re.compile(r"[\d:.\s]*(am|pm|uhr|h)?", re.I)
TIME = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|uhr|h)?\b", re.I)


def read_date(words: str, received_at: datetime) -> date | None:
    """ "11 January", "11.01.2027", "tomorrow" or "nächsten Freitag" as a date."""
    if ONLY_A_TIME.fullmatch(words.strip()) and not re.search(r"\d+\.\d+\.", words):
        return None
    result = dateparser.parse(FILLER_WORDS.sub(" ", words).strip(" ,"), languages=["en", "de"], settings={
        "RELATIVE_BASE": received_at.replace(tzinfo=None),
        "PREFER_DATES_FROM": "future",
        "DATE_ORDER": "DMY",
    })
    return result.date() if result else None


def read_time(words: str) -> time | None:
    """ "14:00", "2 pm", "14 Uhr" or "14.30 Uhr" as a time. A number alone is not enough."""
    for hour, minute, unit in TIME.findall(words):
        hour, minute, unit = int(hour), int(minute or -1), unit.lower()
        if minute < 0 and not unit:
            continue
        if unit in ("am", "pm"):
            hour = hour % 12 + (12 if unit == "pm" else 0)
        if hour < 24 and minute < 60:
            return time(hour, max(minute, 0))
    return None


def is_quoted_from(words: str, text: str) -> bool:
    """Are these words really in the text, or did the model make them up?"""
    def simple(value: str) -> str:
        return " ".join(value.lower().split()).strip(" .,;")
    return bool(simple(words)) and simple(words) in simple(text)
