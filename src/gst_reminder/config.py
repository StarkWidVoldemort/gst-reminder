"""Settings from .env and environment variables."""

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving


def now_ist() -> datetime:
    return datetime.now(IST)


def load_env(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


@dataclass(frozen=True)
class Settings:
    db_path: Path
    dry_run: bool
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    backup_base_url: str
    backup_api_key: str
    backup_model: str
    wa_token: str
    wa_phone_id: str
    wa_version: str
    template_gentle: str
    template_urgent: str
    template_language: str
    firm_name: str


def get_settings() -> Settings:
    load_env()
    env = os.environ.get
    return Settings(
        db_path=Path(env("DB_PATH", "data/gst.db")),
        # Anything other than an explicit "false" stays in dry run.
        dry_run=env("DRY_RUN", "true").strip().lower() != "false",
        llm_base_url=env("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/"),
        llm_api_key=env("LLM_API_KEY", ""),
        llm_model=env("LLM_MODEL", "openai/gpt-oss-20b"),
        backup_base_url=env("LLM_BACKUP_BASE_URL", "").rstrip("/"),
        backup_api_key=env("LLM_BACKUP_API_KEY", ""),
        backup_model=env("LLM_BACKUP_MODEL", "openrouter/free"),
        wa_token=env("WHATSAPP_TOKEN", ""),
        wa_phone_id=env("WHATSAPP_PHONE_NUMBER_ID", ""),
        wa_version=env("WHATSAPP_API_VERSION", "v25.0"),
        template_gentle=env("TEMPLATE_GENTLE", "gst_bills_reminder"),
        template_urgent=env("TEMPLATE_URGENT", "gst_bills_urgent"),
        template_language=env("TEMPLATE_LANGUAGE", "en"),
        firm_name=env("FIRM_NAME", "Your Firm Name"),
    )
