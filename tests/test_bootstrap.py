import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from interviewbot.bot import App


class FakeMessage:
    def __init__(self):
        self.replies = []

    async def reply_text(self, text):
        self.replies.append(text)


class Bootstrap(unittest.TestCase):
    def config(self, path, allowed_user_id=None):
        return SimpleNamespace(
            allowed_user_id=allowed_user_id,
            db_path=str(Path(path) / "bot.db"),
            timezone="UTC",
            llm_base_url="unused",
            llm_api_key="unused",
            llm_model="unused",
            followups=3,
            default_push_time="08:00",
            default_nag_time="21:00",
            whisper_model="small",
            whisper_compute_type="int8",
            whisper_device="cpu",
        )

    def test_unconfigured_app_does_not_initialize_database_or_model(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch("interviewbot.bot.DB") as db, \
             patch("interviewbot.bot.Engine") as engine, \
             patch("interviewbot.bot.LLMClient") as llm:
            app = App(self.config(tmp))
            db.assert_not_called()
            engine.assert_not_called()
            llm.assert_not_called()
            self.assertFalse((Path(tmp) / "bot.db").exists())
            self.assertIsNone(app.db)
            self.assertIsNone(app.engine)

    def test_only_start_reveals_id_when_owner_is_unset(self):
        msg = FakeMessage()
        update = SimpleNamespace(
            effective_user=SimpleNamespace(id=123456),
            effective_chat=SimpleNamespace(id=987654),
            message=msg,
        )
        with tempfile.TemporaryDirectory() as tmp:
            app = App(self.config(tmp))
            asyncio.run(app.start(update, None))
            self.assertEqual(len(msg.replies), 1)
            self.assertIn("123456", msg.replies[0])
            self.assertIn("ALLOWED_USER_ID", msg.replies[0])
            msg.replies.clear()
            asyncio.run(app.question(update, None))
            asyncio.run(app.text(update, None))
            asyncio.run(app.voice(update, None))
            asyncio.run(app.done(update, None))
            asyncio.run(app.stats(update, None))
            asyncio.run(app.set_time(update, None))
            asyncio.run(app.set_nag(update, None))
            asyncio.run(app.skip(update, None))
            asyncio.run(app.tick(None))
            self.assertEqual(msg.replies, [])
            self.assertIsNone(app.db)
            self.assertFalse((Path(tmp) / "bot.db").exists())


if __name__ == "__main__":
    unittest.main()
