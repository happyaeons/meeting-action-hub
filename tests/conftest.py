import pytest
from fastapi.testclient import TestClient

from backend import audio
from backend.storage import Database


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HUB_DB", str(tmp_path / "default.db"))
    monkeypatch.setenv("HUB_SEED", "0")
    from backend import main

    monkeypatch.setattr(main, "db", Database(tmp_path / "test.db"))
    monkeypatch.setattr(audio, "AUDIO", tmp_path / "audio")
    with TestClient(main.app) as c:
        yield c
