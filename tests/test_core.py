import json
import random
import unittest
from datetime import date, datetime, timedelta

from interviewbot import grading, prompts
from interviewbot.db import DB
from interviewbot.engine import Engine
from interviewbot.llm import LLMError, extract_content, parse_json_object
from interviewbot.picker import due_actions, load_questions, next_kind, pick_question

D0 = date(2026, 12, 1)


class FakeLLM:
    def __init__(self, overall=4.0):
        self.overall, self.calls = overall, []

    def chat(self, messages, temperature=0.6, json_mode=False):
        self.calls.append((messages, json_mode))
        if json_mode:
            return "```json\n" + json.dumps({"scores": {"a": self.overall}, "overall": self.overall, "strengths": ["x"], "gaps": ["y"], "model_answer_outline": ["1", "2"], "next_time": "z"}) + "\n```"
        return "Follow-up?"


class QuestionBank(unittest.TestCase):
    def test_bank(self):
        qs = load_questions()
        self.assertEqual(sum(q["kind"] == "sd" for q in qs.values()), 15)
        self.assertEqual(sum(q["kind"] == "dsa" for q in qs.values()), 15)
        for q in qs.values():
            self.assertTrue(q["text"] and q["notes"] and q["topic"])


class Picker(unittest.TestCase):
    def setUp(self):
        self.db, self.qs = DB(":memory:"), load_questions()

    def test_alternates_and_no_repeats(self):
        kinds, seen = [], set()
        for i in range(30):
            d = D0 + timedelta(days=i)
            q, rev = pick_question(self.db, self.qs, d, random.Random(i))
            self.assertFalse(rev)
            self.assertNotIn(q["id"], seen)
            seen.add(q["id"])
            kinds.append(q["kind"])
            self.db.create_session(d, q, False)
        self.assertEqual(kinds[:4], ["sd", "dsa", "sd", "dsa"])
        self.assertEqual(len(seen), 30)

    def test_exhausted_bank_reuses_oldest(self):
        for i in range(30):
            q, _ = pick_question(self.db, self.qs, D0 + timedelta(days=i), random.Random(i))
            self.db.create_session(D0 + timedelta(days=i), q, False)
        q, rev = pick_question(self.db, self.qs, D0 + timedelta(days=30), random.Random(0))
        self.assertEqual(q["kind"], "sd")

    def test_weak_review_in_two_days_and_gap_rule(self):
        q = self.qs["sd-rate-limiter"]
        self.db.create_session(D0, q, False)
        due = self.db.record_score(q, 3.0, D0)
        self.assertEqual(due, D0 + timedelta(days=2))
        # day+1: not due yet
        _, rev = pick_question(self.db, self.qs, D0 + timedelta(days=1), random.Random(1))
        self.assertFalse(rev)
        # day+2: due -> review served
        picked, rev = pick_question(self.db, self.qs, D0 + timedelta(days=2), random.Random(1))
        self.assertTrue(rev)
        self.assertEqual(picked["id"], "sd-rate-limiter")
        self.db.create_session(D0 + timedelta(days=2), picked, True)
        # another weak one due day+3 must wait: max one review per 3 days
        q2 = self.qs["dsa-bloom-prob"]
        self.db.create_session(D0 + timedelta(days=1), q2, False) if False else None
        self.db.record_score(q2, 2.0, D0 + timedelta(days=1))  # due day+3
        _, rev = pick_question(self.db, self.qs, D0 + timedelta(days=3), random.Random(1))
        self.assertFalse(rev)
        _, rev = pick_question(self.db, self.qs, D0 + timedelta(days=5), random.Random(1))
        self.assertTrue(rev)

    def test_good_score_interval_ladder(self):
        q = self.qs["sd-chat"]
        gaps = []
        d = D0
        for _ in range(7):
            due = self.db.record_score(q, 4.5, d)
            gaps.append((due - d).days)
            d = due
        self.assertEqual(gaps, [7, 21, 45, 90, 180, 180, 180])
        # fail resets, next pass starts the ladder again
        self.assertEqual((self.db.record_score(q, 2.0, d) - d).days, 2)
        self.assertEqual((self.db.record_score(q, 4.0, d) - d).days, 7)

    def test_threshold_boundary(self):
        q = self.qs["sd-chat"]
        self.assertEqual((self.db.record_score(q, 3.4, D0) - D0).days, 2)
        self.assertEqual((self.db.record_score(q, 3.5, D0) - D0).days, 7)


class Scheduler(unittest.TestCase):
    def setUp(self):
        self.db, self.qs = DB(":memory:"), load_questions()

    def acts(self, h, m=0, day=D0):
        return [a.kind for a in due_actions(self.db, datetime(day.year, day.month, day.day, h, m), "08:00", "21:00")]

    def test_push_nag_flow(self):
        self.assertEqual(self.acts(7, 59), [])
        self.assertEqual(self.acts(8, 0), ["push"])
        q = self.qs["sd-chat"]
        s = self.db.create_session(D0, q, False)
        self.assertEqual(self.acts(12), [])
        self.assertEqual(self.acts(21, 0), ["nag"])
        self.db.bump(s["id"], "nag_sent")
        self.assertEqual(self.acts(21, 30), [])

    def test_no_nag_when_answered(self):
        s = self.db.create_session(D0, self.qs["sd-chat"], False)
        self.db.bump(s["id"], "answers")
        self.assertEqual(self.acts(22), [])

    def test_catch_up_after_downtime(self):
        self.assertEqual(self.acts(14, 30), ["push"])  # bot was off at 8am

    def test_custom_times_and_nag_off(self):
        self.db.set("push_time", "06:30")
        self.assertEqual(self.acts(6, 29), [])
        self.assertEqual(self.acts(6, 30), ["push"])
        s = self.db.create_session(D0, self.qs["sd-chat"], False)
        self.db.set("nag_enabled", "0")
        self.assertEqual(self.acts(21, 5), [])


class Streak(unittest.TestCase):
    def test_streak(self):
        db, qs = DB(":memory:"), load_questions()
        for i in (0, 1, 2, 4):
            s = db.create_session(D0 + timedelta(days=i), qs["sd-chat"], False)
            db.bump(s["id"], "answers")
        self.assertEqual(db.streak(D0 + timedelta(days=4)), 1)
        self.assertEqual(db.longest_streak(), 3)
        self.assertEqual(db.streak(D0 + timedelta(days=5)), 1)  # today not done yet keeps yesterday's run
        self.assertEqual(db.streak(D0 + timedelta(days=6)), 0)


class EngineFlow(unittest.TestCase):
    def test_full_interview(self):
        db, llm = DB(":memory:"), FakeLLM(4.0)
        e = Engine(db, load_questions(), llm, followups=3, rng=random.Random(0))
        msg, created = e.start_today(D0)
        self.assertTrue(created)
        self.assertIn("Today's question", msg)
        self.assertEqual(e.start_today(D0)[1], False)
        for i in range(3):
            self.assertEqual(e.answer(D0, f"answer {i}"), ["Follow-up?"])
        out = e.answer(D0, "final")
        self.assertIn("Score: 4.0/5", out[0])
        self.assertIn("Streak: 1 day", out[1])
        self.assertIn("already graded", e.answer(D0, "more")[0])
        self.assertEqual(db.session_for(D0)["status"], "graded")
        self.assertEqual(db.due_reviews(D0 + timedelta(days=7))[0]["stage"], 0)

    def test_done_early_and_empty(self):
        db = DB(":memory:")
        e = Engine(db, load_questions(), FakeLLM(2.0), rng=random.Random(0))
        e.start_today(D0)
        self.assertIn("haven't answered", e.grade(D0)[0])
        e.answer(D0, "short answer")
        out = e.grade(D0)
        self.assertIn("Score: 2.0/5", out[0])
        self.assertEqual(len(db.due_reviews(D0 + timedelta(days=2))), 1)

    def test_secret_notes_only_in_system_prompt(self):
        qs = load_questions()
        q = qs["sd-url-shortener"]
        msgs = prompts.build_messages(q, [{"role": "user", "content": "hi"}], prompts.followup_instruction(1, 3))
        self.assertEqual(msgs[0]["role"], "system")
        self.assertIn(q["notes"], msgs[0]["content"])
        self.assertNotIn(q["notes"], "".join(m["content"] for m in msgs[1:]))
        self.assertIn("NOT write code", msgs[0]["content"])


class LLMParsing(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_json_object('```json\n{"a":1}\n```'), {"a": 1})
        self.assertEqual(parse_json_object('Sure! {"a": 2} done'), {"a": 2})
        with self.assertRaises(LLMError):
            parse_json_object("nope")

    def test_extract(self):
        self.assertEqual(extract_content({"choices": [{"message": {"content": " hi "}}]}), "hi")
        with self.assertRaises(LLMError):
            extract_content({"error": "x"})

    def test_grading_normalise(self):
        g = grading.normalise({"scores": {"a": 4, "b": 3}, "overall": 9})
        self.assertEqual(g["overall"], 5.0)
        g = grading.normalise({"scores": {"a": 4, "b": 3}})
        self.assertEqual(g["overall"], 3.5)
        self.assertEqual(grading.normalise({})["overall"], 1.0)


if __name__ == "__main__":
    unittest.main()
