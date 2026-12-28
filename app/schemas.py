from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

DocumentId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class Document(BaseModel):
    id: DocumentId
    name: str
    pages: int
    chunks: int


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=1000)
    document_ids: list[DocumentId] | None = Field(default=None, min_length=1, max_length=100)
    top_k: int = Field(default=5, ge=1, le=10)


class Source(BaseModel):
    document_id: DocumentId
    name: str
    page: int
    text: str


class Answer(BaseModel):
    answer: str
    sources: list[Source]
    mode: Literal["extractive", "ollama", "openai", "no_match", "search"]
