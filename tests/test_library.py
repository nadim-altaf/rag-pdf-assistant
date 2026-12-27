from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.config import Settings
from app.ingest import CHUNK_SIZE, OVERLAP, split_page
from app.main import create_app
from app.sample import sample_pdf


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        chroma_dir=tmp_path / "store",
        embedding_model="offline",
        llm_provider="extractive",
        max_upload_mb=1,
        max_pages=3,
    )


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as browser:
        yield browser


def test_library_lifecycle(settings: Settings) -> None:
    app = create_app(settings)
    with TestClient(app) as client:
        sample = client.get("/sample.pdf").content
        result = client.post("/upload", files={"file": ("../notes.pdf", sample)})
        assert result.status_code == 201, result.text
        doc = result.json()
        assert doc["name"] == "notes.pdf"
        assert doc["pages"] == doc["chunks"] == 2
        repeat = client.post("/upload", files={"file": ("copy.pdf", sample)})
        assert repeat.status_code == 200 and repeat.json() == doc
    with TestClient(app) as client:
        assert client.get("/documents").json() == [doc]
        query = {"question": "What do page citations let readers check?"}
        reply = client.post("/ask", json=query).json()
        assert reply["mode"] == "extractive"
        assert "claim" in reply["answer"] and "[1]" in reply["answer"]
        assert reply["sources"][0]["page"] == 2
        assert reply["sources"][0]["document_id"] == doc["id"]
        url = "/documents/" + doc["id"] + "/pages/"
        page = client.get(url + "2")
        assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
        assert reply["sources"][0]["text"] in page.json()["text"]
        assert "Retrieval finds" not in page.json()["text"]
        assert client.get(url + "0").status_code == 404
        assert client.get(url + "3").status_code == 404
        assert client.get("/documents/invalid/pages/1").status_code == 422
        assert (
            client.post("/search", json={"question": '"original document"'}).json()[0]["page"]
            == 2
        )
        assert client.post("/search", json={"question": '"document original"'}).json() == []
        for phrase in ('"ORIGINAL DOCUMENT"', '"original" "page citations"'):
            results = client.post("/search", json={"question": phrase}).json()
            assert [item["page"] for item in results] == [2]
        common = client.post("/search", json={"question": '"the original"'}).json()
        assert {hit["page"] for hit in common} == {1, 2}
        for phrase in ('"original.*document"', '"vectors" "page citations"'):
            assert client.post("/search", json={"question": phrase}).json() == []
        other = client.post("/upload", files={"file": ("other.pdf", sample + b"\n")}).json()
        query.update(document_ids=[other["id"]], top_k=1)
        hits = client.post("/search", json=query).json()
        assert len(hits) == 1 and hits[0]["name"] == "other.pdf"
        assert client.post("/ask", json={"question": "zebra?"}).json()["sources"] == []
        assert client.delete("/documents/" + other["id"]).status_code == 204
        assert client.post("/ask", json=query).status_code == 404
        assert client.delete("/documents/" + doc["id"]).status_code == 204
        assert client.delete("/documents/" + doc["id"]).status_code == 404
        assert client.get("/documents").json() == []
        assert app.state.library.collection.count() == 0
        assert client.get(url + "1").status_code == 404


def test_validation(client: TestClient) -> None:
    assert client.post("/ask", json={"question": "hello"}).status_code == 409
    for body in (
        {"question": " "},
        {"question": "a", "top_k": 0},
        {"question": "a", "document_ids": []},
        {"question": "a", "extra": "no"},
    ):
        assert client.post("/ask", json=body).status_code == 422
    for name, content, status in [
        ("notes.txt", sample_pdf(), 415),
        ("fake.pdf", b"fake", 415),
        ("bad.pdf", b"%PDF-broken", 422),
        ("huge.pdf", b"x" * (1024 * 1024 + 1), 413),
    ]:
        assert client.post("/upload", files={"file": (name, content)}).status_code == status


@pytest.mark.parametrize(
    ("pages", "encrypted", "message"),
    [(4, False, "at most"), (1, False, "OCR"), (1, True, "Unlock")],
)
def test_unsupported(client: TestClient, pages: int, encrypted: bool, message: str) -> None:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=500, height=500)
    if encrypted:
        writer.encrypt("test")
    data = BytesIO()
    writer.write(data)
    result = client.post("/upload", files={"file": ("blank.pdf", data.getvalue())})
    assert result.status_code in (413, 422)
    assert message in result.json()["detail"]
    assert client.get("/documents").json() == []


def test_chunks() -> None:
    text = "x" * (CHUNK_SIZE * 2) + "end"
    chunks = split_page(text, 4)
    assert all(chunk.page == 4 and len(chunk.text) <= CHUNK_SIZE for chunk in chunks)
    assert chunks[0].text + "".join(c.text[OVERLAP:] for c in chunks[1:]) == text


def test_ui_and_public_config(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200 and 'id="question"' in page.text
    for asset in ("app.js", "reader.js", "style.css", "book.svg"):
        assert client.get("/static/" + asset).status_code == 200
    assert client.get("/config").json() == {
        "provider": "extractive",
        "embedding": "keyword",
        "max_upload_mb": 1,
        "max_pages": 3,
    }
    assert "/ask" in client.get("/openapi.json").json()["paths"]


def test_saved_model_and_cutoff(settings: Settings, tmp_path: Path) -> None:
    from sentence_transformers import SentenceTransformer
    from sentence_transformers.sentence_transformer.modules import BoW

    path = tmp_path / "encoder"
    SentenceTransformer(modules=[BoW(["vectors", "original", "other"])]).save(str(path))
    settings.embedding_model = str(path)
    settings.min_similarity = 0.6
    with TestClient(create_app(settings)) as client:
        result = client.post("/upload", files={"file": ("sample.pdf", sample_pdf())})
        assert result.status_code == 201, result.text
        hits = client.post("/search", json={"question": "vectors"}).json()
        assert [hit["page"] for hit in hits] == [1]
        reply = client.post("/ask", json={"question": "other"}).json()
        assert reply["mode"] == "no_match"
    settings.embedding_model = "offline"
    with TestClient(create_app(settings)) as client:
        assert client.get("/documents").json() == []


def test_reader_handles_long_and_empty_pages(client: TestClient) -> None:
    text = " ".join(f"entry-{i}" for i in range(1250))
    pdf = sample_pdf((("First.",), ("Long page.", text), ("",)))
    result = client.post("/upload", files={"file": ("guide.pdf", pdf)}).raise_for_status()
    doc = result.json()
    assert doc["chunks"] > 12
    url = f"/documents/{doc['id']}/pages/"
    assert client.get(url + "2").json()["text"] == "Long page. " + text
    assert client.get(url + "3").json()["text"] == ""
    query = {"question": '"entry-1100"', "top_k": 1}
    source = client.post("/search", json=query).raise_for_status().json()[0]
    assert source["page"] == 2 and source["text"] in text
