from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_VERSION = "2.2.0"
# Populate os.environ from .env without overriding explicit shell/test env vars.
# Use utf-8-sig so Windows BOM-prefixed .env files do not corrupt the first key.
load_dotenv(PROJECT_ROOT / ".env", override=False, encoding="utf-8-sig")

class Settings(BaseSettings):
    app_name: str = "YouTube AI Studio"
    environment: str = "development"
    database_url: str = f"sqlite:///{(PROJECT_ROOT / 'database' / 'youtube_ai_studio.db').as_posix()}"
    log_level: str = "INFO"
    log_dir: str = str(PROJECT_ROOT / "logs")
    log_format: str = "text"  # text | json
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Hostnames this server answers to. Blocks DNS-rebinding attacks on the loopback API.
    allowed_hosts: str = "localhost,127.0.0.1,[::1]"
    storage_dir: str = str(PROJECT_ROOT / "storage")
    backup_dir: str = str(PROJECT_ROOT / "backups")
    config_dir: str = str(PROJECT_ROOT / "config")
    worker_enabled: bool = True
    rate_limit_per_minute: int = 600
    max_upload_mb: int = 2048
    tts_provider: str = "edge_tts"
    tts_voice: str = "en-US-AriaNeural"
    video_encoder: str = "auto"  # auto | libx264 | h264_nvenc
    ffmpeg_threads: int = 0  # 0 lets FFmpeg decide

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8-sig",
        extra="ignore",
    )

    @property
    def app_version(self) -> str:
        return APP_VERSION

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [item.strip().lower() for item in self.allowed_hosts.split(",") if item.strip()]

    @staticmethod
    def _path(raw: str) -> Path:
        """Resolve relative paths against the project, never the process working directory."""
        path = Path(raw).expanduser()
        return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()

    @property
    def storage_path(self) -> Path:
        return self._path(self.storage_dir)

    @property
    def backup_path(self) -> Path:
        return self._path(self.backup_dir)

    @property
    def config_path(self) -> Path:
        return self._path(self.config_dir)

    @property
    def log_path(self) -> Path:
        return self._path(self.log_dir)

@lru_cache
def get_settings() -> Settings:
    return Settings()

settings = get_settings()
