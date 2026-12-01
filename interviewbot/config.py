"""Environment-based configuration. Reads .env if present (no extra dependency)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(path: str | Path = ".env") -> None:
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class Config:
    telegram_token: str
    allowed_user_id: int | None
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    whisper_model: str
    whisper_compute_type: str
    whisper_device: str
    timezone: str
    default_push_time: str
    default_nag_time: str
    followups: int
    db_path: str

    @classmethod
    def from_env(cls) -> "Config":
        uid = os.environ.get("ALLOWED_USER_ID", "").strip()
        g = os.environ.get
        return cls(
            telegram_token=g("TELEGRAM_BOT_TOKEN", ""),
            allowed_user_id=int(uid) if uid else None,
            llm_api_key=g("LLM_API_KEY", ""),
            llm_base_url=g("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai"),
            llm_model=g("LLM_MODEL", "gemini-2.5-flash"),
            whisper_model=g("WHISPER_MODEL", "small"),
            whisper_compute_type=g("WHISPER_COMPUTE_TYPE", "int8"),
            whisper_device=g("WHISPER_DEVICE", "cpu"),
            timezone=g("TIMEZONE", "America/Los_Angeles"),
            default_push_time=g("DEFAULT_PUSH_TIME", "08:00"),
            default_nag_time=g("DEFAULT_NAG_TIME", "21:00"),
            followups=int(g("FOLLOWUPS", "3")),
            db_path=g("DB_PATH", "data/bot.db"),
        )
