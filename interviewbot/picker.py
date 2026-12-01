"""Question selection and the daily-action scheduler. Pure logic, no network."""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from .db import DB, MIN_REVIEW_GAP_DAYS

QUESTIONS_PATH = Path(__file__).with_name("questions.json")


def load_questions(path: Path = QUESTIONS_PATH) -> dict[str, dict]:
    qs = json.loads(Path(path).read_text())
    ids = [q["id"] for q in qs]
    assert len(ids) == len(set(ids)), "duplicate question ids"
    return {q["id"]: q for q in qs}


def next_kind(db: DB) -> str:
    last = db.last_session()
    if last is None:
        return "sd"
    return "dsa" if last["kind"] == "sd" else "sd"


def pick_question(db: DB, questions: dict[str, dict], today: date, rng: random.Random | None = None):
    """Return (question, is_review). Alternates SD/DSA; serves a due review at most once per 3 days."""
    rng = rng or random.Random()
    kind = next_kind(db)
    asked = db.asked_ids()

    last_rev = db.last_review_day()
    review_ok = last_rev is None or (today - last_rev).days >= MIN_REVIEW_GAP_DAYS
    if review_ok:
        due = [r for r in db.due_reviews(today) if r["question_id"] in questions]
        same = [r for r in due if questions[r["question_id"]]["kind"] == kind]
        pool = same or due
        if pool:
            return questions[pool[0]["question_id"]], True

    fresh = [q for q in questions.values() if q["kind"] == kind and q["id"] not in asked]
    if fresh:
        return rng.choice(fresh), False
    # bank exhausted for this kind: least recently asked
    of_kind = sorted((q for q in questions.values() if q["kind"] == kind), key=lambda q: asked.get(q["id"], ""))
    return of_kind[0], False


@dataclass
class Action:
    kind: str  # 'push' | 'nag'


def parse_hhmm(s: str) -> time:
    h, m = s.split(":")
    t = time(int(h), int(m))
    return t


def due_actions(db: DB, now: datetime, default_push: str, default_nag: str) -> list[Action]:
    """What should happen right now? Also covers catch-up after downtime (now >= scheduled time)."""
    today = now.date()
    push_t = parse_hhmm(db.get("push_time", default_push))
    nag_t = parse_hhmm(db.get("nag_time", default_nag))
    out: list[Action] = []
    sess = db.session_for(today)
    if sess is None and now.time() >= push_t:
        out.append(Action("push"))
        return out
    if (
        sess is not None
        and sess["answers"] == 0
        and sess["nag_sent"] == 0
        and now.time() >= nag_t
        and db.get("nag_enabled", "1") == "1"
    ):
        out.append(Action("nag"))
    return out
