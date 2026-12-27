import re
from dataclasses import dataclass
from io import BytesIO
from itertools import pairwise
from pathlib import PureWindowsPath

from fastapi import HTTPException
from pypdf import PdfReader

from app.config import Settings

CHUNK_SIZE = 750
OVERLAP = 100
MAX_CHUNKS = 1500


@dataclass(frozen=True)
class Chunk:
    page: int
    text: str


def clean_name(filename: str | None) -> str:
    name = PureWindowsPath(filename or "").name
    name = re.sub(r"[\x00-\x1f\u202a-\u202e]", "", name).strip()
    if not name.lower().endswith(".pdf"):
        raise HTTPException(415, "Choose a PDF file.")
    return name[:176] + ".pdf" if len(name) > 180 else name


def split_page(text: str, page: int) -> list[Chunk]:
    text = " ".join(text.replace("\x00", " ").split())
    chunks: list[Chunk] = []
    start = 0
    while start < len(text):
        end = start + CHUNK_SIZE
        if end < len(text):
            boundary = text.rfind(" ", start + CHUNK_SIZE // 2, end)
            if boundary > start:
                end = boundary
        chunks.append(Chunk(page, text[start:end].strip()))
        if end >= len(text) or len(chunks) > MAX_CHUNKS:
            break
        start = end - OVERLAP
    return chunks


def join_page(parts: list[str]) -> str:
    if not parts:
        return ""
    fragments = [parts[0]]
    for previous, part in pairwise(parts):
        # split_page can trim a single leading space from the overlap.
        overlap = OVERLAP if previous.endswith(part[:OVERLAP]) else OVERLAP - 1
        fragments.append(part[overlap:])
    return "".join(fragments)


def extract_pdf(data: bytes, settings: Settings) -> tuple[int, list[Chunk]]:
    if not data.startswith(b"%PDF-"):
        raise HTTPException(415, "The file is not a PDF.")
    chunks: list[Chunk] = []
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise HTTPException(422, "Unlock the PDF before uploading.")
        count = len(reader.pages)
        if count > settings.max_pages:
            raise HTTPException(413, f"Upload at most {settings.max_pages} pages.")
        for number, page in enumerate(reader.pages, start=1):
            chunks.extend(split_page(page.extract_text(), number))
            if len(chunks) > MAX_CHUNKS:
                raise HTTPException(413, "Too much text. Split this PDF into smaller files.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "Could not read this PDF. Try exporting it again.") from exc
    if not chunks:
        raise HTTPException(422, "No readable text found. Run OCR on scanned pages first.")
    return count, chunks
