import os
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

# Use a writable OS temp location; do not put disposable test DB files in the source tree.
TEST_DB = Path(os.getenv("YTAI_TEST_DB", str(Path(tempfile.gettempdir()) / "youtube_ai_studio_test.db")))
TEST_DB.parent.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"

from app.main import app
from app.database.session import Base, engine

@pytest.fixture()
def client():
    engine.dispose()
    if TEST_DB.exists():
        TEST_DB.unlink()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if TEST_DB.exists():
        TEST_DB.unlink()
