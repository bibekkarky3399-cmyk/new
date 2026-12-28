import os
import shutil
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

# Every test artifact goes to a disposable folder; the owner's database, storage and keys are never touched.
ROOT = Path(__file__).resolve().parents[2]
SANDBOX = Path(tempfile.mkdtemp(prefix="ytai-tests-"))
TEST_DB = SANDBOX / "test.db"
shutil.copytree(ROOT / "storage", SANDBOX / "storage")
os.environ.update({
    "DATABASE_URL": f"sqlite:///{TEST_DB.as_posix()}",
    "STORAGE_DIR": str(SANDBOX / "storage"),
    "BACKUP_DIR": str(SANDBOX / "backups"),
    "CONFIG_DIR": str(SANDBOX / "config"),
    "LOG_DIR": str(SANDBOX / "logs"),
    "WORKER_ENABLED": "false",
    "ALLOWED_HOSTS": "localhost,127.0.0.1",
    "RATE_LIMIT_PER_MINUTE": "100000",
})
for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "AGENT_PROVIDER", "AGENT_MODEL", "BRAVE_SEARCH_API_KEY", "YOUTUBE_API_KEY",
             "PEXELS_API_KEY", "YTAI_OWNER_API_KEY", "GOOGLE_CLIENT_SECRETS_FILE", "GOOGLE_TOKEN_ENCRYPTION_KEY"):
    os.environ[name] = ""

from app.main import app
from app.database.session import Base, engine


def _wipe():
    engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        Path(f"{TEST_DB}{suffix}").unlink(missing_ok=True)


@pytest.fixture()
def client():
    _wipe()
    Base.metadata.create_all(bind=engine)
    with TestClient(app, base_url="http://127.0.0.1") as test_client:
        yield test_client
    _wipe()


def pytest_sessionfinish(session, exitstatus):
    engine.dispose()
    shutil.rmtree(SANDBOX, ignore_errors=True)
