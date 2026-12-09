"""Application settings. Values come from environment variables or backend/.env."""
from __future__ import annotations

from pathlib import Path

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
    V2 = True
except ImportError:
    from pydantic import BaseSettings
    V2 = False

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    if V2:
        model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")
    else:
        class Config:
            env_file = BASE_DIR / ".env"
            env_file_encoding = "utf-8"
            extra = "ignore"

    # "yahoo" (free, no token, 60 days of 5-min history) or "groww" (needs token)
    data_provider: str = "yahoo"

    # Groww credentials. Either a ready access token, or api_key + secret, or totp_token + totp_secret.
    groww_access_token: str = ""
    groww_api_key: str = ""
    groww_api_secret: str = ""
    groww_totp_token: str = ""
    groww_totp_secret: str = ""

    db_path: Path = BASE_DIR / "dashboard.db"
    instruments_cache: Path = BASE_DIR / "instruments.csv"

    # Scanner
    scan_interval_seconds: int = 60
    scan_outside_market_hours: bool = False

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]


settings = Settings()
