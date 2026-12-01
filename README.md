# daily-interview-bot

A Telegram bot that asks you **one staff-level interview question a day** (alternating system design and DSA concepts), plays interviewer with 2-3 follow-ups, then gives a rubric score and a model-answer outline. Streaks, an evening nag, and spaced repetition for weak topics.

- **Verbal, not coding.** Answer by voice note or text. The interviewer pushes on scale, failure modes and trade-offs.
- **No open ports.** Long polling: the bot only makes outbound calls to Telegram and your LLM endpoint.
- **Provider-agnostic LLM.** Any OpenAI-compatible `/chat/completions` endpoint. Defaults to Google's Gemini API (free tier).
- **Local voice transcription** with faster-whisper (small, int8, CPU). Voice notes never leave your machine.
- **SQLite state**, one file.

## Privacy and Gemini's free tier

If you use Gemini's unpaid API quota, do not submit personal, confidential, or sensitive information. Google says inputs and outputs may be read or processed by human reviewers. Practice with fictional or anonymized architectures, not real employer systems. Gemini API rate limits vary by model, usage tier, project, and account status, and are not guaranteed; check your active limits in [Google AI Studio](https://ai.google.dev/gemini-api/docs/rate-limits) rather than relying on a fixed free-tier allowance. See [Gemini API Additional Terms](https://ai.google.dev/gemini-api/terms).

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

### 3. Install (systemd fallback path; k3s users skip to step 6)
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

### 6. Run on k3s (recommended)
Runs as a single-replica Deployment in its own namespace `interview-bot`, with a local-path PVC (2Gi) for the SQLite DB and the Whisper model cache. Manifests are in `deploy/k3s/`. Steps 1 and 2 above (bot token, LLM key) still apply; steps 3 to 5 are replaced by this.

```bash
git clone https://github.com/apjarvis-agent/daily-interview-bot.git
cd daily-interview-bot

# 1. Build the image on the node and import it into k3s (needs docker or podman)
deploy/k3s/build-and-import.sh

# 2. Namespace, storage, settings
kubectl apply -f deploy/k3s/namespace.yaml -f deploy/k3s/pvc.yaml -f deploy/k3s/configmap.yaml

# 3. Secret: put TELEGRAM_BOT_TOKEN, LLM_API_KEY (and ALLOWED_USER_ID once known) in a .env file, then
kubectl -n interview-bot create secret generic interview-bot-secrets --from-env-file=.env
#    (see deploy/k3s/secret.example.yaml for the shape)

# 4. Start
kubectl apply -f deploy/k3s/deployment.yaml
kubectl -n interview-bot logs deploy/interview-bot -f
```

First run: leave `ALLOWED_USER_ID` empty, message the bot `/start`, and it replies with your Telegram id. Then update the Secret and restart:
```bash
kubectl -n interview-bot create secret generic interview-bot-secrets --from-env-file=.env --dry-run=client -o yaml | kubectl apply -f -
kubectl -n interview-bot rollout restart deploy/interview-bot
```
Verify: send `/stats` and get a reply. The first voice note downloads the Whisper model (about 460 MB) into the PVC once.

Other settings (LLM endpoint and model, push and nag times, timezone) are in `deploy/k3s/configmap.yaml`; edit, `kubectl apply`, then `rollout restart`.

Update after code changes: `git pull && deploy/k3s/build-and-import.sh && kubectl -n interview-bot rollout restart deploy/interview-bot`.

Backup the DB: `kubectl -n interview-bot exec deploy/interview-bot -- python -c "import sqlite3;s=sqlite3.connect('/data/bot.db');d=sqlite3.connect('/data/backup.db');s.backup(d)"`, then `kubectl -n interview-bot cp <pod>:/data/backup.db ./bot-backup.db`.

The bot makes only outbound calls (Telegram, LLM endpoint, Hugging Face for the one-time model download). No Service or Ingress is needed. If you use a default-deny NetworkPolicy, allow egress for it.

### 6b. Fallback: run with systemd (no k3s)
Do steps 3 to 5 above (venv, `.env`, first run), then edit `User=` and the paths in `deploy/daily-interview-bot.service` if yours differ:
```bash
sudo cp deploy/daily-interview-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now daily-interview-bot
systemctl status daily-interview-bot
journalctl -u daily-interview-bot -f
```
Verify: restart it (`sudo systemctl restart daily-interview-bot`), send `/stats` and get a reply. Do not run this and the k3s deployment at the same time: two pollers on one bot token fight each other.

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
