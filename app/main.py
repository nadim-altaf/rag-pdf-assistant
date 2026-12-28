from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import Settings
from app.history import Chat, History, Name, Receipt, Turn, TurnRequest, Workspace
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
        app.state.history = History(settings.chroma_dir / f"{library.collection.name}.sqlite3")
        try:
            yield
        finally:
            library.close()

    app = FastAPI(title="RAG PDF Assistant", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )

    @app.middleware("http")
    async def local_only(request: Request, call_next: RequestResponseEndpoint) -> Response:
        origin = request.headers.get("origin")
        if (
            request.method not in ("GET", "HEAD")
            and origin
            and origin != str(request.base_url).rstrip("/")
        ):
            return JSONResponse(
                {"detail": "Use the local app to make changes."}, status_code=403
            )
        if (
            request.url.path == "/upload"
            and request.headers.get("content-length", "").isdigit()
        ):
            if (
                int(request.headers["content-length"])
                > (settings.max_upload_mb + 1) * 1024 * 1024
            ):
                return JSONResponse({"detail": "File exceeds upload limit."}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        if not request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def history() -> History:
        return app.state.history

    def library(space: str) -> Library:
        history().check(space)
        return app.state.library.scoped(space)

    @app.get("/workspaces")
    def spaces() -> list[Workspace]:
        return history().spaces()

    @app.post("/workspaces", status_code=201)
    def create_workspace(body: Name) -> Workspace:
        return history().create(body.name)

    @app.get("/chats")
    def chats(workspace: str = "default") -> list[Chat]:
        history().check(workspace)
        return history().chats(workspace)

    @app.get("/chats/{key}")
    def read_chat(key: str, workspace: str = "default") -> list[Turn]:
        return history().read(workspace, key)

    @app.put("/chats/{key}")
    def update_chat(key: str, body: Name, pinned: bool, workspace: str = "default") -> Chat:
        return history().change(workspace, key, body.name, pinned)

    @app.delete("/chats/{key}", status_code=204)
    def delete_chat(key: str, workspace: str = "default") -> None:
        history().delete(workspace, key)

    @app.post("/turns")
    def submit(body: TurnRequest, workspace: str = "default") -> Receipt:
        store = library(workspace)
        with store.lock:
            if body.chat_id is not None:
                history().validate_revision(workspace, body.chat_id, body.revision)
            ids = body.document_ids or [doc.id for doc in store.documents()]
            sources = store.search(body)
        if body.action == "search":
            result = Answer(
                mode="search",
                sources=sources,
                answer="" if sources else "No matching passages. Try fewer keywords.",
            )
        else:
            result = answer(body.question, sources, settings)
        turn = Turn(question=body.question, document_ids=ids, result=result)
        with store.lock:
            if set(ids) - {doc.id for doc in store.documents()}:
                raise HTTPException(409, "The source selection changed. Reload the page.")
            chat = history().save(workspace, body, turn) if body.save else None
        return Receipt(chat=chat, turn=turn)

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
    def documents(workspace: str = "default") -> list[Document]:
        return library(workspace).documents()

    @app.post("/upload", status_code=201, responses={200: {"model": Document}})
    def upload(file: UploadFile, response: Response, workspace: str = "default") -> Document:
        name = clean_name(file.filename)
        limit = settings.max_upload_mb * 1024 * 1024
        data = file.file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"Upload a PDF under {settings.max_upload_mb} MB.")
        doc, created = library(workspace).add(data, name)
        if not created:
            response.status_code = 200
        return doc

    @app.get("/documents/{document_id}/pages/{number}")
    def read_page(
        document_id: DocumentId, number: int, response: Response, workspace: str = "default"
    ) -> Source:
        response.headers["Cache-Control"] = "no-store"
        return library(workspace).page(document_id, number)

    @app.delete("/documents/{document_id}", status_code=204)
    def delete(document_id: DocumentId, workspace: str = "default") -> None:
        store = library(workspace)
        with store.lock:
            store.remove(document_id)
            history().forget(workspace, document_id)

    @app.post("/search")
    def search(request: Question, workspace: str = "default") -> list[Source]:
        return library(workspace).search(request)

    @app.post("/ask")
    def ask(request: Question, workspace: str = "default") -> Answer:
        return answer(request.question, search(request, workspace), settings)

    return app


app = create_app(Settings())
