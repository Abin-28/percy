"""The SQLite database: its tables and three small helpers to use it.

Mail bodies are never stored. Only the sender, subject, label and summary are kept,
and they are deleted after KEEP_DAYS days.
"""
import sqlite3
from contextlib import contextmanager

from . import config

TABLES = """
CREATE TABLE IF NOT EXISTS users (
    id               INTEGER PRIMARY KEY,
    email            TEXT NOT NULL UNIQUE,
    token            TEXT NOT NULL UNIQUE,         -- secret part of the settings link
    telegram_code    TEXT NOT NULL UNIQUE,         -- used once to connect Telegram
    active           INTEGER NOT NULL DEFAULT 0,   -- 1 after the first setup was saved
    digest_times     TEXT NOT NULL DEFAULT '08:00,18:00',
    urgency_rules    TEXT NOT NULL DEFAULT '',
    mail_scope       TEXT NOT NULL DEFAULT 'all',  -- all / selected
    allowed_senders  TEXT NOT NULL DEFAULT '',
    channel          TEXT NOT NULL DEFAULT 'telegram',  -- telegram / whatsapp / email
    telegram_chat_id TEXT,
    whatsapp_number  TEXT NOT NULL DEFAULT '',
    quiet_start      TEXT NOT NULL DEFAULT '',
    quiet_end        TEXT NOT NULL DEFAULT '',
    use_calendar     INTEGER NOT NULL DEFAULT 0,
    auto_meetings    INTEGER NOT NULL DEFAULT 0,
    last_link_at     TEXT,
    last_digest_at   TEXT
);

CREATE TABLE IF NOT EXISTS emails (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message_id  TEXT NOT NULL,
    sender      TEXT NOT NULL,
    subject     TEXT NOT NULL,
    label       TEXT NOT NULL,                -- urgent / action / fyi / noise / unknown
    summary     TEXT NOT NULL,
    deadline    TEXT,
    alerted     INTEGER NOT NULL DEFAULT 0,
    digested    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, message_id)
);

CREATE TABLE IF NOT EXISTS polls (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    slots       TEXT NOT NULL,                -- JSON list of [start, end]
    status      TEXT NOT NULL DEFAULT 'open', -- see polls.py
    closes_at   TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    chosen          INTEGER,                  -- position of the winning slot
    approval_token  TEXT,                     -- secret part of the user's approval link
    approve_until   TEXT                      -- after this time, no answer means yes
);

CREATE TABLE IF NOT EXISTS voters (
    id          INTEGER PRIMARY KEY,
    poll_id     INTEGER NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
    email       TEXT NOT NULL,
    token       TEXT NOT NULL UNIQUE,         -- secret part of this person's voting link
    required    INTEGER NOT NULL,             -- 1 = sender or To, 0 = Cc
    choice      INTEGER                       -- position of the chosen slot
);

CREATE TABLE IF NOT EXISTS state (            -- what Percy must remember between restarts
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


@contextmanager
def _connect():
    connection = sqlite3.connect(config.DATABASE, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        with connection:  # commits, or rolls back after an error
            yield connection
    finally:
        connection.close()


# Columns that were added later. A database from an older version gets them here.
NEW_COLUMNS = {
    "polls": {"chosen": "INTEGER", "approval_token": "TEXT", "approve_until": "TEXT"},
    "users": {"whatsapp_number": "TEXT NOT NULL DEFAULT ''"},
}


def create_tables() -> None:
    with _connect() as connection:
        connection.executescript(TABLES)
        for table, columns in NEW_COLUMNS.items():
            existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
            for name, kind in columns.items():
                if name not in existing:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


def fetch_all(sql: str, *values) -> list[sqlite3.Row]:
    with _connect() as connection:
        return connection.execute(sql, values).fetchall()


def fetch_one(sql: str, *values) -> sqlite3.Row | None:
    with _connect() as connection:
        return connection.execute(sql, values).fetchone()


def execute(sql: str, *values) -> int:
    """Run INSERT, UPDATE or DELETE. Returns the id of the new row."""
    with _connect() as connection:
        return connection.execute(sql, values).lastrowid


def get_state(key: str) -> str | None:
    row = fetch_one("SELECT value FROM state WHERE key = ?", key)
    return row["value"] if row else None


def set_state(key: str, value) -> None:
    execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", key, str(value))


def delete_old_data() -> None:
    age = f"-{config.KEEP_DAYS} days"
    execute("DELETE FROM emails WHERE created_at < datetime('now', ?)", age)
    execute("DELETE FROM polls WHERE status IN ('done', 'failed') AND created_at < datetime('now', ?)", age)
