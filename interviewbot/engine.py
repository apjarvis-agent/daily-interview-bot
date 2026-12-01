"""Interview flow, independent of Telegram so it can be tested with a fake LLM."""
from __future__ import annotations

import random
from datetime import date, datetime

from . import grading, prompts
from .db import DB
from .llm import parse_json_object
from .picker import pick_question


class Engine:
    def __init__(self, db: DB, questions: dict[str, dict], llm, followups: int = 3, rng: random.Random | None = None):
        self.db, self.questions, self.llm, self.followups, self.rng = db, questions, llm, followups, rng

    def start_today(self, today: date) -> tuple[str, bool]:
        """Create today's session if none exists. Returns (message, created)."""
        existing = self.db.session_for(today)
        if existing:
            return self.question_message(existing), False
        q, is_review = pick_question(self.db, self.questions, today, self.rng)
        s = self.db.create_session(today, q, is_review)
        self.db.add_message(s["id"], "bot", q["text"])
        return self.question_message(s), True

    def question_message(self, s) -> str:
        q = self.questions[s["question_id"]]
        tag = "Review" if s["is_review"] else ("System design" if q["kind"] == "sd" else "DSA concepts")
        return (
            f"Today's question ({tag}, {q['topic']}):\n\n{q['text']}\n\n"
            "Answer by voice note or text. Think out loud: assumptions, numbers, trade-offs. No code needed. "
            "Send /done any time to get graded."
        )

    def open_session(self, today: date):
        s = self.db.session_for(today)
        return s if s and s["status"] == "open" else None

    def answer(self, today: date, text: str) -> list[str]:
        """Handle a candidate answer. Returns messages to send."""
        s = self.open_session(today)
        if s is None:
            if self.db.session_for(today):
                return ["Today's question is already graded. Come back tomorrow, or see /stats."]
            return ["No question yet today. Send /question to get one."]
        sid = s["id"]
        self.db.add_message(sid, "user", text)
        self.db.bump(sid, "answers")
        s = self.db.session_for(today)
        if s["followups_asked"] >= self.followups:
            return self.grade(today)
        q = self.questions[s["question_id"]]
        n = s["followups_asked"] + 1
        msgs = prompts.build_messages(q, self.db.messages(sid)[1:], prompts.followup_instruction(n, self.followups))
        fu = self.llm.chat(msgs, temperature=0.7)
        self.db.add_message(sid, "bot", fu)
        self.db.bump(sid, "followups_asked")
        return [fu]

    def grade(self, today: date) -> list[str]:
        s = self.open_session(today)
        if s is None:
            return ["Nothing to grade right now."]
        if s["answers"] == 0:
            return ["You haven't answered yet. Answer first, then /done."]
        q = self.questions[s["question_id"]]
        msgs = prompts.build_messages(q, self.db.messages(s["id"])[1:], prompts.grade_instruction(q["kind"]))
        raw = self.llm.chat(msgs, temperature=0.2, json_mode=True)
        g = grading.normalise(parse_json_object(raw))
        due = self.db.record_score(q, g["overall"], today)
        self.db.finish_session(s["id"], g["overall"], grading.render(g))
        streak = self.db.streak(today)
        return [grading.render(g, due.strftime("%a %b %d")), f"Streak: {streak} day{'s' if streak != 1 else ''}."]

    def stats(self, today: date) -> str:
        n, avg = self.db.totals()
        weak = self.db.topic_averages(3)
        lines = [
            f"Streak: {self.db.streak(today)} (best {self.db.longest_streak()})",
            f"Graded sessions: {n}" + (f", average {avg:.1f}/5" if avg else ""),
        ]
        if weak:
            lines.append("Weakest topics: " + "; ".join(f"{t} {a:.1f} ({c})" for t, a, c in weak))
        return "\n".join(lines)
