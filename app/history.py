import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.schemas import Answer, DocumentId, Question


class Name(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)


class Workspace(Name):
    id: str


class Chat(Workspace):
    updated: str
    count: int
    pinned: bool


class TurnRequest(Question):
    chat_id: str | None = None
    revision: int = Field(default=0, ge=0)
    action: Literal["ask", "search"] = "ask"
    save: bool = True


class Turn(BaseModel):
    question: str
    document_ids: list[DocumentId]
    result: Answer


class Receipt(BaseModel):
    chat: Chat | None
    turn: Turn


class History:
    def __init__(self, path: Path) -> None:
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS spaces (
                    id TEXT PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE NOT NULL
                );
                INSERT OR IGNORE INTO spaces VALUES ('default','My library');
                CREATE TABLE IF NOT EXISTS chats (
                    id TEXT PRIMARY KEY, space TEXT REFERENCES spaces ON DELETE CASCADE,
                    name TEXT NOT NULL, updated TEXT NOT NULL, count INTEGER DEFAULT 0,
                    pinned INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS turns (
                    chat TEXT REFERENCES chats ON DELETE CASCADE,
                    ordinal INTEGER, payload TEXT NOT NULL, PRIMARY KEY(chat, ordinal)
                );
                CREATE TABLE IF NOT EXISTS dependencies (
                    chat TEXT REFERENCES chats ON DELETE CASCADE,
                    doc TEXT, PRIMARY KEY(chat, doc)
                );
            """)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def spaces(self) -> list[Workspace]:
        with self.connect() as db:
            return [
                Workspace(**row) for row in db.execute("SELECT * FROM spaces ORDER BY rowid")
            ]

    def create(self, name: str) -> Workspace:
        space = Workspace(id=uuid4().hex, name=name)
        try:
            with self.connect() as db:
                db.execute("INSERT INTO spaces VALUES (?,?)", (space.id, name))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "That workspace name is already taken.") from exc
        return space

    def check(self, space: str) -> None:
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM spaces WHERE id=?", (space,)).fetchone():
                raise HTTPException(404, "Workspace not found.")

    def chats(self, space: str) -> list[Chat]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT * FROM chats WHERE space=? ORDER BY pinned DESC, updated DESC, rowid DESC",
                (space,),
            )
            return [Chat(**row) for row in rows]

    def _chat(self, db: sqlite3.Connection, space: str, key: str) -> Chat:
        row = db.execute("SELECT * FROM chats WHERE space=? AND id=?", (space, key)).fetchone()
        if not row:
            raise HTTPException(404, "Chat not found. Start a new chat.")
        return Chat(**row)

    def validate_revision(self, space: str, key: str, revision: int) -> None:
        with self.connect() as db:
            if self._chat(db, space, key).count != revision:
                raise HTTPException(
                    409, "Chat changed in another tab. Reopen it before sending."
                )

    def read(self, space: str, key: str) -> list[Turn]:
        with self.connect() as db:
            self._chat(db, space, key)
            return [
                Turn.model_validate_json(row[0])
                for row in db.execute(
                    "SELECT payload FROM turns WHERE chat=? ORDER BY ordinal", (key,)
                )
            ]

    def change(self, space: str, key: str, name: str, pinned: bool) -> Chat:
        with self.connect() as db:
            db.execute(
                "UPDATE chats SET name=?, pinned=? WHERE space=? AND id=?",
                (name, pinned, space, key),
            )
            return self._chat(db, space, key)

    def delete(self, space: str, key: str) -> None:
        with self.connect() as db:
            if not db.execute(
                "DELETE FROM chats WHERE space=? AND id=?", (space, key)
            ).rowcount:
                raise HTTPException(404, "Chat not found.")

    def forget(self, space: str, doc: str) -> None:
        with self.connect() as db:
            db.execute(
                "DELETE FROM chats WHERE space=? AND id IN (SELECT chat FROM dependencies WHERE doc=?)",
                (space, doc),
            )

    def save(self, space: str, request: TurnRequest, turn: Turn) -> Chat:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            key = request.chat_id
            if key is None:
                key = uuid4().hex
                db.execute(
                    "INSERT INTO chats(id,space,name,updated) VALUES (?,?,?,'')",
                    (key, space, turn.question[:80]),
                )
            chat = self._chat(db, space, key)
            if chat.count != request.revision:
                raise HTTPException(
                    409, "Chat changed in another tab. Reopen it before sending."
                )
            db.execute(
                "INSERT INTO turns VALUES (?,?,?)", (key, chat.count, turn.model_dump_json())
            )
            db.executemany(
                "INSERT OR IGNORE INTO dependencies VALUES (?,?)",
                ((key, doc) for doc in turn.document_ids),
            )
            db.execute(
                "UPDATE chats SET count=count+1, updated=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                (key,),
            )
            return self._chat(db, space, key)
