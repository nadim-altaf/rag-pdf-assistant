from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings
from app.ingest import clean_name
from app.llm import answer
from app.retrieval import Library
from app.sample import sample_pdf
from app.schemas import Answer, Document, DocumentId, Question, Source

STATIC = Path(__file__).parent / "static"


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        library = Library(settings)
        app.state.library = library
        try:
            yield
        finally:
            library.close()

    app = FastAPI(title="RAG PDF Assistant", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/config")
    def config() -> dict[str, str | int]:
        return {
            "provider": settings.llm_provider,
            "embedding": "keyword" if settings.embedding_model == "offline" else "semantic",
            "max_upload_mb": settings.max_upload_mb,
            "max_pages": settings.max_pages,
        }

    @app.get("/sample.pdf", include_in_schema=False)
    def sample() -> Response:
        return Response(sample_pdf(), media_type="application/pdf")

    @app.get("/documents")
    def documents() -> list[Document]:
        return app.state.library.documents()

    @app.post("/upload", status_code=201, responses={200: {"model": Document}})
    def upload(file: UploadFile, response: Response) -> Document:
        name = clean_name(file.filename)
        limit = settings.max_upload_mb * 1024 * 1024
        data = file.file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"Upload a PDF under {settings.max_upload_mb} MB.")
        doc, created = app.state.library.add(data, name)
        if not created:
            response.status_code = 200
        return doc

    @app.get("/documents/{document_id}/pages/{number}")
    def read_page(document_id: DocumentId, number: int, response: Response) -> Source:
        response.headers["Cache-Control"] = "no-store"
        return app.state.library.page(document_id, number)

    @app.delete("/documents/{document_id}", status_code=204)
    def delete(document_id: DocumentId) -> None:
        app.state.library.remove(document_id)

    @app.post("/search")
    def search(request: Question) -> list[Source]:
        return app.state.library.search(request)

    @app.post("/ask")
    def ask(request: Question) -> Answer:
        return answer(request.question, search(request), settings)

    return app


app = create_app(Settings())
