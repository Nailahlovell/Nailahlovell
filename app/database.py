"""
SQLite database layer using the built-in sqlite3 module.
Tables:
  news_events  — daily FF calendar rows
  news_levels  — 30-min OHLC candle highs/lows per event × instrument
  signals      — fired trade signals and their outcomes
"""

import sqlite3
import json
from datetime import datetime
from contextlib import contextmanager
from app.config import settings


# ---------------------------------------------------------------------------
# Connection helper
# ---------------------------------------------------------------------------

@contextmanager
def get_conn():
    conn = sqlite3.connect(settings.DATABASE_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Schema creation
# ---------------------------------------------------------------------------

def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS news_events (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            event_date  TEXT NOT NULL,          -- YYYY-MM-DD
            event_time  TEXT NOT NULL,          -- HH:MM (ET)
            currency    TEXT NOT NULL,
            event_name  TEXT NOT NULL,
            impact      TEXT NOT NULL,          -- High | Medium
            created_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS news_levels (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id    INTEGER NOT NULL REFERENCES news_events(id),
            instrument  TEXT NOT NULL,
            ticker      TEXT NOT NULL,
            news_high   REAL,
            news_low    REAL,
            candle_open REAL,
            candle_close REAL,
            candle_time TEXT,                   -- ISO timestamp of candle open
            created_at  TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS monitor_sessions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id        INTEGER NOT NULL REFERENCES news_events(id),
            instrument      TEXT NOT NULL,
            ticker          TEXT NOT NULL,
            news_high       REAL,
            news_low        REAL,
            monitor_start   TEXT NOT NULL,          -- ISO timestamp (30min candle close)
            monitor_end     TEXT,                   -- ISO timestamp (window expiry)
            status          TEXT NOT NULL DEFAULT 'active',  -- active | signal_fired | expired
            expiry_note     TEXT,                   -- e.g. "NO SETUP — window expired"
            created_at      TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS signals (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id        INTEGER REFERENCES news_events(id),
            level_id        INTEGER REFERENCES news_levels(id),
            instrument      TEXT NOT NULL,
            event_name      TEXT NOT NULL,
            impact          TEXT NOT NULL,
            direction       TEXT NOT NULL,      -- long | short
            entry           REAL NOT NULL,
            stop            REAL NOT NULL,
            target          REAL NOT NULL,
            rr              REAL NOT NULL,
            candle_type     INTEGER NOT NULL,   -- 1 or 3
            candle_close_dir TEXT NOT NULL,     -- bullish | bearish
            sweep_extreme   REAL NOT NULL,
            fired_at        TEXT NOT NULL,      -- ISO timestamp
            outcome         TEXT,               -- win | loss | open
            outcome_pnl_r   REAL,              -- pnl in R multiples
            outcome_checked_at TEXT
        );
        """)


# ---------------------------------------------------------------------------
# news_events CRUD
# ---------------------------------------------------------------------------

def upsert_news_events(events: list[dict]) -> None:
    """Insert today's news events, skip duplicates."""
    with get_conn() as conn:
        for ev in events:
            existing = conn.execute(
                "SELECT id FROM news_events WHERE event_date=? AND event_time=? AND currency=? AND event_name=?",
                (ev["date"], ev["time"], ev["currency"], ev["title"]),
            ).fetchone()
            if not existing:
                conn.execute(
                    "INSERT INTO news_events (event_date, event_time, currency, event_name, impact) VALUES (?,?,?,?,?)",
                    (ev["date"], ev["time"], ev["currency"], ev["title"], ev["impact"]),
                )


def get_todays_events() -> list[dict]:
    today = datetime.utcnow().strftime("%Y-%m-%d")
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM news_events WHERE event_date=? ORDER BY event_time",
            (today,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_events(limit: int = 200) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM news_events ORDER BY event_date DESC, event_time DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# news_levels CRUD
# ---------------------------------------------------------------------------

def save_news_level(
    event_id: int,
    instrument: str,
    ticker: str,
    news_high: float,
    news_low: float,
    candle_open: float,
    candle_close: float,
    candle_time: str,
) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO news_levels
               (event_id, instrument, ticker, news_high, news_low, candle_open, candle_close, candle_time)
               VALUES (?,?,?,?,?,?,?,?)""",
            (event_id, instrument, ticker, news_high, news_low, candle_open, candle_close, candle_time),
        )
        return cur.lastrowid


def get_levels_for_event(event_id: int) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM news_levels WHERE event_id=?", (event_id,)
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# signals CRUD
# ---------------------------------------------------------------------------

def save_signal(signal: dict) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO signals
               (event_id, level_id, instrument, event_name, impact, direction,
                entry, stop, target, rr, candle_type, candle_close_dir,
                sweep_extreme, fired_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                signal["event_id"],
                signal["level_id"],
                signal["instrument"],
                signal["event_name"],
                signal["impact"],
                signal["direction"],
                signal["entry"],
                signal["stop"],
                signal["target"],
                signal["rr"],
                signal["candle_type"],
                signal["candle_close_dir"],
                signal["sweep_extreme"],
                signal["fired_at"],
            ),
        )
        return cur.lastrowid


def get_all_signals(limit: int = 500) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT s.*, e.event_date, e.event_time, e.currency
               FROM signals s
               LEFT JOIN news_events e ON s.event_id = e.id
               ORDER BY s.fired_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def update_signal_outcome(signal_id: int, outcome: str, pnl_r: float | None) -> None:
    with get_conn() as conn:
        conn.execute(
            """UPDATE signals
               SET outcome=?, outcome_pnl_r=?, outcome_checked_at=datetime('now')
               WHERE id=?""",
            (outcome, pnl_r, signal_id),
        )


def get_open_signals() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM signals WHERE outcome IS NULL OR outcome='open'"
        ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Dashboard summary stats
# ---------------------------------------------------------------------------

def get_stats() -> dict:
    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
        wins  = conn.execute("SELECT COUNT(*) FROM signals WHERE outcome='win'").fetchone()[0]
        losses = conn.execute("SELECT COUNT(*) FROM signals WHERE outcome='loss'").fetchone()[0]
        open_  = conn.execute("SELECT COUNT(*) FROM signals WHERE outcome IS NULL OR outcome='open'").fetchone()[0]
        avg_rr = conn.execute("SELECT AVG(rr) FROM signals").fetchone()[0] or 0
        today_count = conn.execute(
            """SELECT COUNT(*) FROM signals s
               JOIN news_events e ON s.event_id=e.id
               WHERE e.event_date=?""",
            (datetime.utcnow().strftime("%Y-%m-%d"),),
        ).fetchone()[0]
    win_rate = round(wins / total * 100, 1) if total else 0
    return {
        "total": total,
        "wins": wins,
        "losses": losses,
        "open": open_,
        "win_rate": win_rate,
        "avg_rr": round(avg_rr, 2),
        "today_count": today_count,
    }


# ---------------------------------------------------------------------------
# monitor_sessions CRUD
# ---------------------------------------------------------------------------

def create_monitor_session(
    event_id: int,
    instrument: str,
    ticker: str,
    news_high: float,
    news_low: float,
    monitor_start: str,
) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO monitor_sessions
               (event_id, instrument, ticker, news_high, news_low, monitor_start, status)
               VALUES (?,?,?,?,?,?, 'active')""",
            (event_id, instrument, ticker, news_high, news_low, monitor_start),
        )
        return cur.lastrowid


def expire_monitor_session(session_id: int, note: str) -> None:
    with get_conn() as conn:
        conn.execute(
            """UPDATE monitor_sessions
               SET status='expired', monitor_end=datetime('now'), expiry_note=?
               WHERE id=?""",
            (note, session_id),
        )


def mark_session_signal_fired(session_id: int) -> None:
    with get_conn() as conn:
        conn.execute(
            """UPDATE monitor_sessions
               SET status='signal_fired', monitor_end=datetime('now')
               WHERE id=?""",
            (session_id,),
        )


def get_todays_sessions() -> list[dict]:
    today = datetime.utcnow().strftime("%Y-%m-%d")
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT ms.*, e.event_name, e.event_time, e.currency, e.impact
               FROM monitor_sessions ms
               JOIN news_events e ON ms.event_id = e.id
               WHERE e.event_date = ?
               ORDER BY ms.monitor_start DESC""",
            (today,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_sessions(limit: int = 200) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT ms.*, e.event_name, e.event_time, e.currency, e.impact, e.event_date
               FROM monitor_sessions ms
               JOIN news_events e ON ms.event_id = e.id
               ORDER BY ms.created_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
