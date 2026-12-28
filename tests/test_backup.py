from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.sample import sample_pdf
from scripts.backup import transfer


def test_restore_reopens_real_index_and_history(tmp_path: Path) -> None:
    original, backup, restored = (
        tmp_path / name for name in ("original", "backup", "restored")
    )
    settings = Settings(
        _env_file=None,
        chroma_dir=original,
        embedding_model="offline",
        llm_provider="extractive",
    )
    with TestClient(create_app(settings)) as client:
        client.post("/upload", files={"file": ("notes.pdf", sample_pdf())}).raise_for_status()
        question = {"question": "What is grounding?"}
        result = client.post("/turns", json=question).raise_for_status().json()

    transfer(original, backup, restore=False)
    transfer(backup, restored, restore=True)
    with TestClient(create_app(settings.model_copy(update={"chroma_dir": restored}))) as client:
        saved = client.get("/chats/" + result["chat"]["id"]).raise_for_status().json()
        assert saved == [result["turn"]]
        assert client.post("/ask", json=question).json() == result["turn"]["result"]

    with pytest.raises(ValueError, match="new directory"):
        transfer(backup, original, restore=True)
    (backup / "data" / "chroma.sqlite3").write_bytes(b"broken copy")
    with pytest.raises(ValueError, match="checksums"):
        transfer(backup, tmp_path / "invalid", restore=True)
    assert not (tmp_path / "invalid").exists()


def test_backup_rejects_unrelated_files(tmp_path: Path) -> None:
    source = tmp_path / "data"
    source.mkdir()
    (source / "chroma.sqlite3").touch()
    (source / ".env").touch()
    with pytest.raises(ValueError, match="unrelated"):
        transfer(source, tmp_path / "backup", restore=False)
    assert not (tmp_path / "backup").exists()
