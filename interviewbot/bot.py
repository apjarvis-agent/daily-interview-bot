"""Telegram bot (python-telegram-bot, long polling: no inbound ports)."""
from __future__ import annotations

import logging
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from . import transcribe as tr
from .config import Config, load_dotenv
from .db import DB
from .engine import Engine
from .llm import LLMClient, LLMError
from .picker import due_actions, load_questions, parse_hhmm

log = logging.getLogger("interviewbot")
HELP = (
    "Commands:\n/question  today's question (resends if already asked)\n/done  grade now\n"
    "/stats  streak and weak topics\n/time HH:MM  daily push time\n/nag HH:MM|off  evening reminder\n/skip  skip today"
)


class App:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.tz = ZoneInfo(cfg.timezone)
        # Bootstrap must not create a database (or initialize a model client) before
        # the owner ID is configured. Restart after setting ALLOWED_USER_ID.
        self.db = DB(cfg.db_path) if cfg.allowed_user_id is not None else None
        self.engine = (
            Engine(
                self.db, load_questions(), LLMClient(cfg.llm_base_url, cfg.llm_api_key, cfg.llm_model), cfg.followups
            )
            if self.db is not None
            else None
        )

    def now(self) -> datetime:
        return datetime.now(self.tz).replace(tzinfo=None)

    def authorised(self, update: Update) -> bool:
        u = update.effective_user
        return bool(u and self.cfg.allowed_user_id and u.id == self.cfg.allowed_user_id)

    async def guard(self, update: Update, *, bootstrap: bool = False) -> bool:
        if self.cfg.allowed_user_id is None:
            # Only /start may reveal the requesting user's ID during setup.
            if bootstrap and update.message:
                uid = update.effective_user.id if update.effective_user else "unknown"
                await update.message.reply_text(
                    f"Your Telegram user id is {uid}. Put it in .env as ALLOWED_USER_ID and restart the bot."
                )
            return False
        if not self.authorised(update):
            return False  # silently ignore strangers
        self.db.set("chat_id", str(update.effective_chat.id))
        return True

    # ---- handlers
    async def start(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if await self.guard(update, bootstrap=True):
            await update.message.reply_text("Ready. One staff-level question a day.\n\n" + HELP)

    async def question(self, update: Update, ctx):
        if not await self.guard(update):
            return
        await self.reply(update, lambda: [self.engine.start_today(self.now().date())[0]])

    async def done(self, update: Update, ctx):
        if await self.guard(update):
            await self.reply(update, lambda: self.engine.grade(self.now().date()))

    async def stats(self, update: Update, ctx):
        if await self.guard(update):
            await update.message.reply_text(self.engine.stats(self.now().date()))

    async def set_time(self, update: Update, ctx):
        if await self.guard(update):
            await self._set_time(update, ctx, "push_time", "Daily question")

    async def set_nag(self, update: Update, ctx):
        if not await self.guard(update):
            return
        if ctx.args and ctx.args[0].lower() == "off":
            self.db.set("nag_enabled", "0")
            await update.message.reply_text("Evening nag off.")
            return
        self.db.set("nag_enabled", "1")
        await self._set_time(update, ctx, "nag_time", "Evening nag")

    async def _set_time(self, update, ctx, key, label):
        if not ctx.args:
            cur = self.db.get(key, self.cfg.default_push_time if key == "push_time" else self.cfg.default_nag_time)
            await update.message.reply_text(f"{label} is at {cur} {self.cfg.timezone}. Change with /{'time' if key == 'push_time' else 'nag'} HH:MM")
            return
        try:
            t = parse_hhmm(ctx.args[0])
        except (ValueError, IndexError):
            await update.message.reply_text("Use 24h format, e.g. 08:00")
            return
        self.db.set(key, t.strftime("%H:%M"))
        await update.message.reply_text(f"{label} set to {t.strftime('%H:%M')} {self.cfg.timezone}.")

    async def skip(self, update: Update, ctx):
        if not await self.guard(update):
            return
        s = self.db.session_for(self.now().date())
        if s and s["status"] == "open" and s["answers"] == 0:
            self.db.conn.execute("UPDATE sessions SET status='graded', nag_sent=1 WHERE id=?", (s["id"],))
            self.db.conn.commit()
            await update.message.reply_text("Skipped. Streak will break if you don't answer today, so... up to you.")
        else:
            await update.message.reply_text("Nothing to skip.")

    async def text(self, update: Update, ctx):
        if await self.guard(update):
            await self.reply(update, lambda: self.engine.answer(self.now().date(), update.message.text))

    async def voice(self, update: Update, ctx):
        if not await self.guard(update):
            return
        msg = update.message
        media = msg.voice or msg.audio
        await msg.chat.send_action("typing")
        f = await media.get_file()
        with tempfile.NamedTemporaryFile(suffix=".ogg") as tmp:
            await f.download_to_drive(tmp.name)
            try:
                text = tr.transcribe(tmp.name, self.cfg.whisper_model, self.cfg.whisper_compute_type, self.cfg.whisper_device)
            except Exception as e:  # noqa: BLE001
                log.exception("transcription failed")
                await msg.reply_text(f"Could not transcribe that ({e}). Try again or type it.")
                return
        if not text:
            await msg.reply_text("I heard nothing in that voice note. Try again.")
            return
        await msg.reply_text(f"Heard: {text}")
        await self.reply(update, lambda: self.engine.answer(self.now().date(), text))

    async def reply(self, update: Update, fn):
        await update.message.chat.send_action("typing")
        try:
            msgs = fn()
        except LLMError as e:
            log.error("LLM error: %s", e)
            await update.message.reply_text(f"LLM error: {e}\nYour answer is saved. Send /done or another message to retry.")
            return
        for m in msgs:
            await update.message.reply_text(m)

    # ---- scheduler tick
    async def tick(self, ctx: ContextTypes.DEFAULT_TYPE):
        if self.cfg.allowed_user_id is None or self.db is None or self.engine is None:
            return
        chat_id = self.db.get("chat_id")
        if not chat_id:
            return  # user has not said /start yet
        now = self.now()
        for a in due_actions(self.db, now, self.cfg.default_push_time, self.cfg.default_nag_time):
            if a.kind == "push":
                text, _ = self.engine.start_today(now.date())
                await ctx.bot.send_message(chat_id, text)
            elif a.kind == "nag":
                s = self.db.session_for(now.date())
                await ctx.bot.send_message(chat_id, "You haven't answered today's question yet. One answer keeps the streak alive. Even 2 minutes counts.")
                self.db.bump(s["id"], "nag_sent")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    load_dotenv()
    cfg = Config.from_env()
    if not cfg.telegram_token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is empty. Fill in .env (see .env.example).")
    app = App(cfg)
    ptb = Application.builder().token(cfg.telegram_token).build()
    for name, fn in [("start", app.start), ("question", app.question), ("done", app.done), ("stats", app.stats),
                     ("time", app.set_time), ("nag", app.set_nag), ("skip", app.skip)]:
        ptb.add_handler(CommandHandler(name, fn))
    ptb.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, app.voice))
    ptb.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, app.text))
    # first tick 5s after start catches up a push missed while the bot was down
    ptb.job_queue.run_repeating(app.tick, interval=60, first=5)
    ptb.run_polling()


if __name__ == "__main__":
    main()
