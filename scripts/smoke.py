from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def main() -> None:
    with TemporaryDirectory() as folder:
        settings = Settings(
            chroma_dir=Path(folder), embedding_model="offline", llm_provider="extractive"
        )
        with TestClient(create_app(settings)) as client:
            pdf = client.get("/sample.pdf").raise_for_status().content
            upload = client.post("/upload", files={"file": ("Study notes.pdf", pdf)})
            document = upload.raise_for_status().json()
            print("Indexed", document["name"], "with", document["pages"], "pages")
            for question, expected in [
                ("What are embeddings?", 1),
                ("Why use page citations?", 2),
            ]:
                print(question)
                response = client.post("/ask", json={"question": question})
                reply = response.raise_for_status().json()
                print(reply["answer"])
                assert reply["sources"][0]["page"] == expected
                print("Verified page", expected)
            client.delete("/documents/" + document["id"]).raise_for_status()
            assert client.get("/documents").json() == []


if __name__ == "__main__":
    main()
