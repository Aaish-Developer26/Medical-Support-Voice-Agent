"""Application configuration loaded from environment variables."""

import os
from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
if ENV_PATH.exists():
    load_dotenv(dotenv_path=ENV_PATH)


class Settings:
    """Central settings for the CareCloud Voice AI Patient Registration API."""

    def __init__(self) -> None:
        self.app_name: str = "CareCloud Voice AI Patient Registration API"
        self.database_url: str = os.getenv("DATABASE_URL", "sqlite:///./patients.db")
        # Normalize postgres:// URLs (some PaaS providers emit postgres:// instead of postgresql://)
        if self.database_url.startswith("postgres://"):
            self.database_url = self.database_url.replace("postgres://", "postgresql://", 1)

        self.host: str = os.getenv("HOST", "0.0.0.0")
        self.port: int = int(os.getenv("PORT", "8000"))
        self.log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()
        self.vapi_webhook_secret: str = os.getenv("VAPI_WEBHOOK_SECRET", "").strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
