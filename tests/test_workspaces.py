from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.sample import sample_pdf


def test_workspace_and_history(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        chroma_dir=tmp_path,
        embedding_model="offline",
        llm_provider="extractive",
    )
    with TestClient(create_app(settings)) as c:
        space = c.post("/workspaces", json={"name": "Research"}).raise_for_status().json()
        params = {"workspace": space["id"]}
        assert c.post("/workspaces", json={"name": "research"}).status_code == 409
        assert c.get("/documents?workspace=invalid").status_code == 404
        pdf = sample_pdf()
        doc = c.post("/upload", files={"file": ("guide.pdf", pdf)}).raise_for_status().json()
        assert c.get("/documents", params=params).json() == []
        assert c.get(f"/documents/{doc['id']}/pages/1", params=params).status_code == 404
        assert (
            c.post("/search", params=params, json={"question": "grounding"}).status_code == 409
        )
        c.post("/upload", params=params, files={"file": ("local.pdf", pdf)}).raise_for_status()
        query = {"question": "What is grounding?"}
        result = c.post("/turns", params=params, json=query).raise_for_status().json()
        assert result["turn"]["result"]["sources"][0]["name"] == "local.pdf"
        key = result["chat"]["id"]
        path = "/chats/" + key
        assert c.get(path).status_code == 404
        assert c.delete(path).status_code == 404
        assert (
            c.post("/turns", json={**query, "chat_id": key, "revision": 1}).status_code == 404
        )
        new = {**query, "chat_id": key, "revision": 1, "action": "search"}
        assert (
            c.post("/turns", params=params, json=new).raise_for_status().json()["chat"]["count"]
            == 2
        )
        assert c.post("/turns", params=params, json=new).status_code == 409
        c.put(
            path, params={**params, "pinned": True}, json={"name": "Notes"}
        ).raise_for_status()
        c.post("/turns", json=query).raise_for_status()
        c.delete("/documents/" + doc["id"]).raise_for_status()
        assert c.get("/chats").json() == []
    with TestClient(create_app(settings)) as c:
        chat = c.get("/chats", params=params).json()[0]
        assert chat["pinned"] and chat["name"] == "Notes"
        turns = c.get(path, params=params).json()
        assert len(turns) == 2 and turns[-1]["result"]["mode"] == "search"
        assert turns[-1]["result"]["answer"].startswith("Grounding means")
        assert turns[0]["document_ids"] == [doc["id"]]
        assert (
            c.post("/turns", params=params, json={**query, "save": False}).json()["chat"]
            is None
        )
        assert len(c.get("/chats", params=params).json()) == 1
        other = c.post(
            "/upload", params=params, files={"file": ("other.pdf", pdf + b" ")}
        ).json()
        unrelated = c.post(
            "/turns", params=params, json={**query, "document_ids": [other["id"]]}
        ).json()["chat"]
        c.delete("/documents/" + doc["id"], params=params).raise_for_status()
        assert c.get(path, params=params).status_code == 404
        assert c.get("/chats", params=params).json() == [unrelated]
        c.delete("/chats/" + unrelated["id"], params=params).raise_for_status()
        assert len(c.get("/documents", params=params).json()) == 1


def test_search_summary_stays_local(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        chroma_dir=tmp_path,
        embedding_model="offline",
        llm_provider="ollama",
        llm_model="test",
    )
    with TestClient(create_app(settings)) as c, patch("app.llm.generate") as generate:
        c.post("/upload", files={"file": ("notes.pdf", sample_pdf())}).raise_for_status()
        question = "Explain vectors in simple words"
        response = c.post("/turns", json={"action": "search", "question": question})
        result = response.raise_for_status().json()["turn"]["result"]
        assert result["answer"].startswith("Embeddings represent text")
        assert "\n- A vector database" in result["answer"]
        assert result["sources"] == c.post("/search", json={"question": question}).json()
        generate.assert_not_called()


def test_local_boundaries(tmp_path: Path) -> None:
    with TestClient(create_app(Settings(_env_file=None, chroma_dir=tmp_path))) as c:
        assert (
            c.post(
                "/workspaces", headers={"Origin": "https://other.invalid"}, json={"name": "X"}
            ).status_code
            == 403
        )
        assert c.get("/documents", headers={"Host": "other.invalid"}).status_code == 400
        assert c.get("/chats").headers["Cache-Control"] == "no-store"
        assert (
            c.post(
                "/workspaces", headers={"Origin": "http://testserver"}, json={"name": "X"}
            ).status_code
            == 201
        )
