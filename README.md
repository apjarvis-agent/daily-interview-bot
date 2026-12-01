# daily-interview-bot

A Telegram bot that asks you **one staff-level interview question a day** (alternating system design and DSA concepts), plays interviewer with 2-3 follow-ups, then gives a rubric score and a model-answer outline. Streaks, an evening nag, and spaced repetition for weak topics.

- **Verbal, not coding.** Answer by voice note or text. The interviewer pushes on scale, failure modes and trade-offs.
- **No open ports.** Long polling: the bot only makes outbound calls to Telegram and your LLM endpoint.
- **Provider-agnostic LLM.** Any OpenAI-compatible `/chat/completions` endpoint. Defaults to Google's Gemini API (free tier).
- **Local voice transcription** with faster-whisper (small, int8, CPU). Voice notes never leave your machine.
- **SQLite state**, one file.

## How a day works

1. At the push time (default 08:00 America/Los_Angeles) the bot sends today's question. If the machine was off, it catches up on the next start.
2. You answer. The interviewer asks up to 3 follow-ups (`FOLLOWUPS`), one per answer.
3. After the last answer (or `/done` any time) you get: score out of 5, rubric breakdown, strengths, gaps, model answer outline, and when the question returns.
4. If you haven't answered by 21:00, one nag.

Spaced repetition: a score under 3.5 returns in 2 days. Otherwise the question returns after 7, 21, 45, 90, then 180 days. At most one review is served per 3 days, so new questions keep flowing.

## Commands

| Command | What it does |
|---|---|
| `/question` | Today's question (resent if already asked) |
| `/done` | Grade now |
| `/stats` | Streak, average, weakest topics |
| `/time HH:MM` | Daily push time |
| `/nag HH:MM` or `/nag off` | Evening reminder time |
| `/skip` | Skip today (before answering) |

## Setup

### 1. Create the Telegram bot
Open Telegram, message **@BotFather**, send `/newbot`, pick a name and username. Copy the token it gives you.

### 2. Get an LLM key
Google AI Studio: https://aistudio.google.com/apikey creates a free API key (no card). To use another provider see "Other LLM endpoints" below.

### 3. Install
Needs Python 3.10+ (Ubuntu: `sudo apt install -y python3-venv ffmpeg git`).

```bash
git clone https://github.com/apjarvis-agent/daily-interview-bot.git
cd daily-interview-bot
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
```

### 4. Configure
Edit `.env`: set `TELEGRAM_BOT_TOKEN` and `LLM_API_KEY`. Leave `ALLOWED_USER_ID` empty for now.

### 5. First run (finds your Telegram id)
```bash
.venv/bin/python -m interviewbot
```
Message your bot `/start`. It replies with your numeric Telegram user id. Stop the bot (Ctrl+C), put the id in `.env` as `ALLOWED_USER_ID`, and run it again. Now `/start` works, then `/question`. The first voice note downloads the Whisper model (about 460 MB) once.

The bot ignores everyone except `ALLOWED_USER_ID`.

### 6. Run as a service
Edit `User=` and the paths in `deploy/daily-interview-bot.service` if yours differ, then:
```bash
sudo cp deploy/daily-interview-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now daily-interview-bot
systemctl status daily-interview-bot
journalctl -u daily-interview-bot -f
```
Verify: restart it (`sudo systemctl restart daily-interview-bot`), send `/stats` and get a reply.

## Other LLM endpoints
Set these in `.env`; nothing else changes.

| Provider | LLM_BASE_URL | LLM_MODEL example |
|---|---|---|
| Gemini (default) | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-2.5-flash` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| OpenRouter | `https://openrouter.ai/api/v1` | `google/gemini-2.5-flash` |
| Ollama (local) | `http://localhost:11434/v1` | `llama3.1` |

If a model name returns 404, list what your key can use, e.g. for Gemini:
`curl -s "https://generativelanguage.googleapis.com/v1beta/openai/models" -H "Authorization: Bearer $LLM_API_KEY"`

## Questions
`interviewbot/questions.json` has 30 seed questions (15 system design, 15 DSA concepts). Each has private `notes` (key points) that go only into the interviewer's system prompt and are never shown to you. Add your own by appending objects with `id`, `kind` (`sd` or `dsa`), `topic`, `text`, `notes`. Topics are inspired by common staff-level interview material, such as the problem breakdowns on Hello Interview and popular system design channels; the wording and notes here are original. Extend the bank from those sources as you study.

## Tests
```bash
python3 -m unittest discover -s tests
```
Covers the database, picker, spaced repetition, scheduler and catch-up, streaks, interview flow with a fake LLM, prompt construction and the HTTP client against a local mock server. Not covered: live Telegram, live LLM, real Whisper.

## Backup
```bash
sqlite3 data/bot.db ".backup 'bot-backup.db'"
```
