from hashlib import sha256
from threading import RLock

import chromadb
from chromadb.config import Settings as ChromaSettings
from fastapi import HTTPException

from app.config import Settings
from app.embeddings import OFFLINE, Encoder, terms
from app.ingest import extract_pdf
from app.schemas import Document, Question, Source


class Library:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.encoder = Encoder(settings.embedding_model)
        self.lock = RLock()
        self.client = chromadb.PersistentClient(
            path=str(settings.chroma_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        # Different encoders can share dimensions but still give incomparable vectors.
        model_id = sha256(settings.embedding_model.encode()).hexdigest()[:16]
        self.collection = self.client.get_or_create_collection(
            f"pdf_v1_{model_id}",
            metadata={"hnsw:space": "cosine"},
            embedding_function=None,
        )

    def close(self) -> None:
        self.client.close()

    def documents(self) -> list[Document]:
        with self.lock:
            rows = self.collection.get(where={"first": True}, include=["metadatas"])
        docs = [Document.model_validate(row) for row in rows["metadatas"] or []]
        return sorted(docs, key=lambda doc: doc.name.casefold())

    def add(self, data: bytes, name: str) -> tuple[Document, bool]:
        digest = sha256(data).hexdigest()
        with self.lock:
            existing = self.collection.get(ids=[digest], include=["metadatas"])
            if existing["metadatas"]:
                return Document.model_validate(existing["metadatas"][0]), False

            pages, chunks = extract_pdf(data, self.settings)
            doc = Document(id=digest, name=name, pages=pages, chunks=len(chunks))
            texts = [chunk.text for chunk in chunks]
            embeddings = self.encoder.encode(texts)
            self.collection.add(
                ids=[digest if i == 0 else f"{digest}-{i}" for i in range(len(chunks))],
                documents=texts,
                embeddings=embeddings,
                metadatas=[
                    {**doc.model_dump(), "first": i == 0, "page": chunk.page}
                    for i, chunk in enumerate(chunks)
                ],
            )
        return doc, True

    def remove(self, document_id: str) -> None:
        with self.lock:
            if not self.collection.get(ids=[document_id], include=[])["ids"]:
                raise HTTPException(404, "Document not found.")
            self.collection.delete(where={"id": document_id})

    def search(self, request: Question) -> list[Source]:
        with self.lock:
            docs = self.documents()
            selected = request.document_ids
            if selected and set(selected) - {doc.id for doc in docs}:
                raise HTTPException(404, "A selected document was not found.")
            count = sum(doc.chunks for doc in docs if not selected or doc.id in selected)
            if not count:
                raise HTTPException(409, "Upload a PDF before asking a question.")
            result = self.collection.query(
                query_embeddings=self.encoder.encode([request.question]),
                n_results=min(count, request.top_k),
                where={"id": {"$in": selected}} if selected else None,
                include=["metadatas", "documents", "distances"],
            )
        sources: list[Source] = []
        if not result["metadatas"] or not result["documents"] or not result["distances"]:
            return sources
        for meta, text, distance in zip(
            result["metadatas"][0],
            result["documents"][0],
            result["distances"][0],
            strict=True,
        ):
            if self.settings.embedding_model == OFFLINE:
                # Confirm actual overlap to discard hash collisions.
                if not terms(request.question) & terms(text):
                    continue
            elif 1 - distance < self.settings.min_similarity:
                continue
            sources.append(
                Source(
                    document_id=str(meta["id"]),
                    name=str(meta["name"]),
                    page=int(str(meta["page"])),
                    text=text,
                )
            )
        return sources
