"""SQLite state: settings, sessions (one per day), spaced-repeat schedule."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  day TEXT NOT NULL UNIQUE,            -- local date YYYY-MM-DD
  question_id TEXT NOT NULL,
  kind TEXT NOT NULL,                  -- 'sd' or 'dsa'
  topic TEXT NOT NULL,
  is_review INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'open', -- open | graded
  answers INTEGER NOT NULL DEFAULT 0,  -- user answers received
  followups_asked INTEGER NOT NULL DEFAULT 0,
  score REAL,
  feedback TEXT,
  nag_sent INTEGER NOT NULL DEFAULT 0,
  messages TEXT NOT NULL DEFAULT '[]'  -- JSON [{role, content}]
);
CREATE TABLE IF NOT EXISTS review (
  question_id TEXT PRIMARY KEY,
  stage INTEGER NOT NULL,              -- -1 = failed, next good score starts at 0
  next_due TEXT NOT NULL,
  last_score REAL NOT NULL,
  topic TEXT NOT NULL
);
"""

INTERVALS = [7, 21, 45, 90, 180]
WEAK_THRESHOLD = 3.5
WEAK_INTERVAL = 2
MIN_REVIEW_GAP_DAYS = 3


class DB:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    # settings
    def get(self, key: str, default: str | None = None) -> str | None:
        r = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return r["value"] if r else default

    def set(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    # sessions
    def session_for(self, day: date) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM sessions WHERE day=?", (day.isoformat(),)).fetchone()

    def last_session(self) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM sessions ORDER BY day DESC LIMIT 1").fetchone()

    def create_session(self, day: date, q: dict, is_review: bool) -> sqlite3.Row:
        self.conn.execute(
            "INSERT INTO sessions(day,question_id,kind,topic,is_review) VALUES(?,?,?,?,?)",
            (day.isoformat(), q["id"], q["kind"], q["topic"], int(is_review)),
        )
        self.conn.commit()
        return self.session_for(day)

    def messages(self, sid: int) -> list[dict]:
        r = self.conn.execute("SELECT messages FROM sessions WHERE id=?", (sid,)).fetchone()
        return json.loads(r["messages"])

    def add_message(self, sid: int, role: str, content: str) -> None:
        msgs = self.messages(sid) + [{"role": role, "content": content}]
        self.conn.execute("UPDATE sessions SET messages=? WHERE id=?", (json.dumps(msgs), sid))
        self.conn.commit()

    def bump(self, sid: int, column: str) -> None:
        assert column in ("answers", "followups_asked", "nag_sent")
        self.conn.execute(f"UPDATE sessions SET {column}={column}+1 WHERE id=?", (sid,))
        self.conn.commit()

    def finish_session(self, sid: int, score: float, feedback: str) -> None:
        self.conn.execute(
            "UPDATE sessions SET status='graded', score=?, feedback=? WHERE id=?", (score, feedback, sid)
        )
        self.conn.commit()

    def asked_ids(self) -> dict[str, str]:
        """question_id -> last day asked."""
        rows = self.conn.execute("SELECT question_id, MAX(day) d FROM sessions GROUP BY question_id").fetchall()
        return {r["question_id"]: r["d"] for r in rows}

    def last_review_day(self) -> date | None:
        r = self.conn.execute("SELECT MAX(day) d FROM sessions WHERE is_review=1").fetchone()
        return date.fromisoformat(r["d"]) if r and r["d"] else None

    # spaced repeat
    def due_reviews(self, today: date) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM review WHERE next_due<=? ORDER BY last_score ASC, next_due ASC",
            (today.isoformat(),),
        ).fetchall()

    def record_score(self, q: dict, score: float, today: date) -> date:
        prev = self.conn.execute("SELECT stage FROM review WHERE question_id=?", (q["id"],)).fetchone()
        if score < WEAK_THRESHOLD:
            stage, gap = -1, WEAK_INTERVAL
        else:
            stage = 0 if prev is None or prev["stage"] < 0 else min(prev["stage"] + 1, len(INTERVALS) - 1)
            gap = INTERVALS[stage]
        due = today + timedelta(days=gap)
        self.conn.execute(
            "INSERT INTO review(question_id,stage,next_due,last_score,topic) VALUES(?,?,?,?,?) "
            "ON CONFLICT(question_id) DO UPDATE SET stage=excluded.stage,next_due=excluded.next_due,"
            "last_score=excluded.last_score",
            (q["id"], stage, due.isoformat(), score, q["topic"]),
        )
        self.conn.commit()
        return due

    # stats
    def streak(self, today: date) -> int:
        days = {
            date.fromisoformat(r["day"])
            for r in self.conn.execute("SELECT day FROM sessions WHERE answers>0").fetchall()
        }
        d = today if today in days else today - timedelta(days=1)
        n = 0
        while d in days:
            n += 1
            d -= timedelta(days=1)
        return n

    def longest_streak(self) -> int:
        days = sorted(
            date.fromisoformat(r["day"])
            for r in self.conn.execute("SELECT day FROM sessions WHERE answers>0").fetchall()
        )
        best = cur = 0
        prev = None
        for d in days:
            cur = cur + 1 if prev and (d - prev).days == 1 else 1
            best = max(best, cur)
            prev = d
        return best

    def topic_averages(self, limit: int = 5) -> list[tuple[str, float, int]]:
        rows = self.conn.execute(
            "SELECT topic, AVG(score) a, COUNT(*) n FROM sessions WHERE score IS NOT NULL "
            "GROUP BY topic ORDER BY a ASC LIMIT ?",
            (limit,),
        ).fetchall()
        return [(r["topic"], r["a"], r["n"]) for r in rows]

    def totals(self) -> tuple[int, float | None]:
        r = self.conn.execute("SELECT COUNT(*) n, AVG(score) a FROM sessions WHERE score IS NOT NULL").fetchone()
        return r["n"], r["a"]
