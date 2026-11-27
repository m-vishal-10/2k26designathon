"""Test configuration: isolated data dir + DB, shared pretrained models and demo assets."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
ROOT = BACKEND.parent
_TMP = Path(tempfile.mkdtemp(prefix="sentinel-test-"))

os.environ["SENTINEL_DATA_DIR"] = str(_TMP)
os.environ["SENTINEL_MODEL_DIR"] = str(BACKEND / "data" / "models")
os.environ["SENTINEL_HASH_SALT"] = "test-salt"
os.environ["SENTINEL_REVIEWERS"] = ("analyst1:analyst:tok-analyst:Asha,reviewer1:reviewer:tok-reviewer:Ravi,"
                                    "senior1:senior_reviewer:tok-senior:Sara")
os.environ["SENTINEL_LOG_LEVEL"] = "WARNING"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(ROOT / "scripts"))

DEMO = BACKEND / "data" / "demo"


@pytest.fixture(scope="session")
def demo_dir() -> Path:
    if not (DEMO / "scenarios.json").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_demo_cases.py")], check=True)
    return DEMO


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db():
    from app.database import SessionLocal, init_db
    init_db()
    s = SessionLocal()
    yield s
    s.close()


def auth(role: str = "reviewer") -> dict:
    return {"Authorization": f"Bearer tok-{role}"}
