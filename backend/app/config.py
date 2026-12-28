from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Populate os.environ from .env without overriding explicit shell/test env vars.
# Use utf-8-sig so Windows BOM-prefixed .env files do not corrupt the first key.
load_dotenv(PROJECT_ROOT / ".env", override=False, encoding="utf-8-sig")

class Settings(BaseSettings):
    app_name: str = "YouTube AI Studio"
    app_version: str = "1.0.0"
    environment: str = "development"
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'database' / 'youtube_ai_studio.db').as_posix()}"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    storage_dir: str = str(PROJECT_ROOT / "storage")
    tts_provider: str = "edge_tts"
    tts_voice: str = "en-US-AriaNeural"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
