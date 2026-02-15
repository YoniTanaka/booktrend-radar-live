from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import BookTrend


SCHEMA = """
CREATE TABLE IF NOT EXISTS trend_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT NOT NULL,
    book_key TEXT NOT NULL,
    title TEXT NOT NULL,
    author TEXT,
    genre TEXT,
    score REAL NOT NULL,
    mention_count INTEGER NOT NULL,
    engagement_total REAL NOT NULL,
    platform_count INTEGER NOT NULL,
    velocity REAL NOT NULL,
    sources_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_trend_snapshots_run_at ON trend_snapshots(run_at);
CREATE INDEX IF NOT EXISTS idx_trend_snapshots_book_key ON trend_snapshots(book_key);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

CREATE TABLE IF NOT EXISTS watchlists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    segment TEXT NOT NULL DEFAULT 'all',
    keyword TEXT NOT NULL DEFAULT '',
    min_score REAL NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_watchlists_user_id ON watchlists(user_id);

CREATE TABLE IF NOT EXISTS alert_channels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    channel_type TEXT NOT NULL,
    target TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_alert_channels_user_id ON alert_channels(user_id);

CREATE TABLE IF NOT EXISTS alert_sends (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    watchlist_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    run_at TEXT NOT NULL,
    status TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY(watchlist_id) REFERENCES watchlists(id) ON DELETE CASCADE,
    FOREIGN KEY(channel_id) REFERENCES alert_channels(id) ON DELETE CASCADE,
    UNIQUE(user_id, watchlist_id, channel_id, run_at)
);

CREATE INDEX IF NOT EXISTS idx_alert_sends_user_id ON alert_sends(user_id);
CREATE INDEX IF NOT EXISTS idx_alert_sends_run_at ON alert_sends(run_at);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path) -> None:
    with _connect(db_path) as conn:
        conn.executescript(SCHEMA)


# Trend snapshots

def latest_run_at(db_path: Path) -> str | None:
    with _connect(db_path) as conn:
        row = conn.execute("SELECT MAX(run_at) AS run_at FROM trend_snapshots").fetchone()
    if not row:
        return None
    return row["run_at"]


def fetch_previous_counts(db_path: Path, run_at: str | None = None) -> dict[str, int]:
    with _connect(db_path) as conn:
        target_run = run_at
        if not target_run:
            row = conn.execute("SELECT MAX(run_at) AS run_at FROM trend_snapshots").fetchone()
            target_run = row["run_at"] if row else None

        if not target_run:
            return {}

        rows = conn.execute(
            "SELECT book_key, mention_count FROM trend_snapshots WHERE run_at = ?",
            (target_run,),
        ).fetchall()

    return {row["book_key"]: int(row["mention_count"]) for row in rows}


def save_snapshot(db_path: Path, trends: list[BookTrend], run_at: datetime | None = None) -> str:
    run_dt = run_at or datetime.now(timezone.utc)
    run_stamp = run_dt.replace(microsecond=0).isoformat()

    rows = [
        (
            run_stamp,
            trend.book.key,
            trend.book.title,
            trend.book.author,
            trend.book.genre,
            trend.score,
            trend.mention_count,
            trend.engagement_total,
            len(trend.platforms),
            trend.velocity,
            json.dumps(trend.sources),
        )
        for trend in trends
    ]

    if not rows:
        return run_stamp

    with _connect(db_path) as conn:
        conn.executemany(
            """
            INSERT INTO trend_snapshots (
                run_at, book_key, title, author, genre, score,
                mention_count, engagement_total, platform_count, velocity, sources_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )

    return run_stamp


def load_run(db_path: Path, run_at: str | None = None) -> list[sqlite3.Row]:
    with _connect(db_path) as conn:
        target_run = run_at
        if not target_run:
            row = conn.execute("SELECT MAX(run_at) AS run_at FROM trend_snapshots").fetchone()
            target_run = row["run_at"] if row else None

        if not target_run:
            return []

        rows = conn.execute(
            """
            SELECT *
            FROM trend_snapshots
            WHERE run_at = ?
            ORDER BY score DESC, mention_count DESC
            """,
            (target_run,),
        ).fetchall()

    return rows


# Auth users and sessions

def get_user_by_email(db_path: Path, email: str) -> sqlite3.Row | None:
    with _connect(db_path) as conn:
        return conn.execute("SELECT * FROM users WHERE lower(email) = lower(?)", (email,)).fetchone()


def get_user_by_id(db_path: Path, user_id: int) -> sqlite3.Row | None:
    with _connect(db_path) as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def create_user(db_path: Path, email: str, password_hash: str, display_name: str) -> sqlite3.Row | None:
    now = _utc_now_iso()
    with _connect(db_path) as conn:
        try:
            cursor = conn.execute(
                """
                INSERT INTO users (email, password_hash, display_name, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (email.strip().lower(), password_hash, display_name.strip(), now),
            )
        except sqlite3.IntegrityError:
            return None

        user_id = int(cursor.lastrowid)
        return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def ensure_system_user(
    db_path: Path,
    email: str = "workspace@local",
    display_name: str = "Workspace",
) -> sqlite3.Row:
    existing = get_user_by_email(db_path, email)
    if existing:
        return existing

    created = create_user(
        db_path=db_path,
        email=email,
        password_hash="disabled",
        display_name=display_name,
    )
    if created:
        return created

    # Handle race: another process may have created it between read and insert.
    fallback = get_user_by_email(db_path, email)
    if fallback:
        return fallback
    raise RuntimeError("Failed to initialize system user")


def cleanup_expired_sessions(db_path: Path) -> None:
    now = _utc_now_iso()
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))


def create_session(db_path: Path, user_id: int, token_hash: str, expires_at: str) -> None:
    now = _utc_now_iso()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO sessions (user_id, token_hash, created_at, last_seen_at, expires_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, token_hash, now, now, expires_at),
        )


def get_session_user(db_path: Path, token_hash: str) -> sqlite3.Row | None:
    cleanup_expired_sessions(db_path)
    now = _utc_now_iso()
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT users.id, users.email, users.display_name, users.created_at
            FROM sessions
            JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
            """,
            (token_hash, now),
        ).fetchone()

        if row:
            conn.execute("UPDATE sessions SET last_seen_at = ? WHERE token_hash = ?", (now, token_hash))

    return row


def delete_session(db_path: Path, token_hash: str) -> None:
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


# Watchlists

def list_watchlists(db_path: Path, user_id: int, active_only: bool = False) -> list[sqlite3.Row]:
    query = "SELECT * FROM watchlists WHERE user_id = ?"
    args: list[object] = [user_id]
    if active_only:
        query += " AND is_active = 1"
    query += " ORDER BY id DESC"

    with _connect(db_path) as conn:
        return conn.execute(query, tuple(args)).fetchall()


def create_watchlist(
    db_path: Path,
    user_id: int,
    name: str,
    segment: str,
    keyword: str,
    min_score: float,
) -> sqlite3.Row:
    now = _utc_now_iso()
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO watchlists (user_id, name, segment, keyword, min_score, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            """,
            (user_id, name.strip(), segment.strip().lower(), keyword.strip(), float(min_score), now),
        )
        watchlist_id = int(cursor.lastrowid)
        return conn.execute("SELECT * FROM watchlists WHERE id = ?", (watchlist_id,)).fetchone()


def delete_watchlist(db_path: Path, user_id: int, watchlist_id: int) -> bool:
    with _connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM watchlists WHERE id = ? AND user_id = ?", (watchlist_id, user_id))
        return cursor.rowcount > 0


# Alert channels and events

def list_alert_channels(db_path: Path, user_id: int, active_only: bool = False) -> list[sqlite3.Row]:
    query = "SELECT * FROM alert_channels WHERE user_id = ?"
    args: list[object] = [user_id]
    if active_only:
        query += " AND is_active = 1"
    query += " ORDER BY id DESC"

    with _connect(db_path) as conn:
        return conn.execute(query, tuple(args)).fetchall()


def create_alert_channel(db_path: Path, user_id: int, channel_type: str, target: str) -> sqlite3.Row:
    now = _utc_now_iso()
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO alert_channels (user_id, channel_type, target, is_active, created_at)
            VALUES (?, ?, ?, 1, ?)
            """,
            (user_id, channel_type.strip().lower(), target.strip(), now),
        )
        channel_id = int(cursor.lastrowid)
        return conn.execute("SELECT * FROM alert_channels WHERE id = ?", (channel_id,)).fetchone()


def delete_alert_channel(db_path: Path, user_id: int, channel_id: int) -> bool:
    with _connect(db_path) as conn:
        cursor = conn.execute("DELETE FROM alert_channels WHERE id = ? AND user_id = ?", (channel_id, user_id))
        return cursor.rowcount > 0


def list_alert_events(db_path: Path, user_id: int, limit: int = 50) -> list[sqlite3.Row]:
    with _connect(db_path) as conn:
        return conn.execute(
            """
            SELECT
                alert_sends.id,
                alert_sends.run_at,
                alert_sends.status,
                alert_sends.message,
                alert_sends.created_at,
                watchlists.name AS watchlist_name,
                alert_channels.channel_type,
                alert_channels.target
            FROM alert_sends
            LEFT JOIN watchlists ON watchlists.id = alert_sends.watchlist_id
            LEFT JOIN alert_channels ON alert_channels.id = alert_sends.channel_id
            WHERE alert_sends.user_id = ?
            ORDER BY alert_sends.id DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()


def alert_send_exists(db_path: Path, user_id: int, watchlist_id: int, channel_id: int, run_at: str) -> bool:
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT 1
            FROM alert_sends
            WHERE user_id = ? AND watchlist_id = ? AND channel_id = ? AND run_at = ?
            LIMIT 1
            """,
            (user_id, watchlist_id, channel_id, run_at),
        ).fetchone()
    return row is not None


def record_alert_send(
    db_path: Path,
    user_id: int,
    watchlist_id: int,
    channel_id: int,
    run_at: str,
    status: str,
    message: str,
) -> None:
    now = _utc_now_iso()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO alert_sends (
                user_id, watchlist_id, channel_id, run_at, status, message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, watchlist_id, channel_id, run_at, status, message[:1000], now),
        )


def list_users_with_alerting(db_path: Path) -> list[sqlite3.Row]:
    with _connect(db_path) as conn:
        return conn.execute(
            """
            SELECT DISTINCT users.id, users.email, users.display_name
            FROM users
            JOIN watchlists ON watchlists.user_id = users.id AND watchlists.is_active = 1
            JOIN alert_channels ON alert_channels.user_id = users.id AND alert_channels.is_active = 1
            ORDER BY users.id ASC
            """
        ).fetchall()
