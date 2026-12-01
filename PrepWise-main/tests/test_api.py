import os
import tempfile

from fastapi.testclient import TestClient

import src.db
from src.api.main import app


def test_health():
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}


def test_register_and_create_interview(monkeypatch):
    tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
    tmp.close()
    monkeypatch.setattr(src.db, "DB_PATH", __import__("pathlib").Path(tmp.name))

    client = TestClient(app)
    src.db.init_db()

    registered = client.post(
        "/auth/register",
        json={"email": "candidate@example.com", "password": "strong-password"},
    )
    assert registered.status_code == 200
    token = registered.json()["access_token"]

    created = client.post(
        "/interviews",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "resume_text": "Python, SQL and Docker engineer",
            "jd_text": "Looking for Python and AWS experience",
        },
    )
    assert created.status_code == 200
    assert created.json()["session_id"] > 0
