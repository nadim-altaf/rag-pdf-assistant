import re
from dataclasses import dataclass

from app.embeddings import terms
from app.ranking import query_terms, quoted_phrases
from app.schemas import Answer, Source

BOUNDARY = re.compile(r"(?<!\b[A-Za-z]\.)(?<!\bDr\.)(?<!\bMr\.)(?<=[.!?])\s+")
CONTINUATION = re.compile(
    r"^(?:it|they|this|these|however|unless|except|for example|for instance)\b", re.I
)


@dataclass(frozen=True)
class Excerpt:
    text: str
    index: int
    matches: int
    complete: bool


def candidates(
    source: Source, index: int, keywords: set[str], phrases: list[str]
) -> list[Excerpt]:
    lines: list[str] = []
    for sentence in BOUNDARY.split(source.text.strip()):
        if lines and (CONTINUATION.match(sentence) or re.fullmatch(r"\d+\.", lines[-1])):
            lines[-1] += " " + sentence
        else:
            lines.append(sentence)
    options = []
    for pos, line in enumerate(lines):
        if not all(phrase in line.casefold() for phrase in phrases):
            continue
        overlap = len(terms(line) & keywords)
        if not overlap and not phrases:
            continue
        if line.endswith("?") and pos + 1 < len(lines) and not lines[pos + 1].endswith("?"):
            line += " " + lines[pos + 1]
        complete = (
            line.endswith((".", "!"))
            and len(line.split()) >= 3
            and bool(terms(line) - keywords)
        )
        options.append(Excerpt(line, index, overlap, complete))
    if not options and phrases:
        # Quoted phrases can span multiple sentences in one matching passage.
        options.append(Excerpt(source.text, index, len(terms(source.text) & keywords), False))
    return options


def extract(question: str, sources: list[Source], *, search: bool = False) -> Answer:
    if not sources:
        return Answer(
            mode="search", sources=[], answer="No matching passages. Try fewer keywords."
        )
    keywords = query_terms(question)
    phrases = quoted_phrases(question)
    options = [
        item
        for index, source in enumerate(sources)
        for item in candidates(source, index, keywords, phrases)
    ]
    options.sort(key=lambda item: (item.matches + item.complete, item.complete), reverse=True)
    if not options:
        # A semantic match can use entirely different words.
        options = [Excerpt(sources[0].text, 0, 0, False)]

    points: list[str] = []
    seen: list[str] = []
    cited = list(sources) if search else []
    for item in options:
        text = item.text.casefold()
        if points and (not item.complete or item.matches * 2 < options[0].matches):
            continue
        if any(text in previous or previous in text for previous in seen):
            continue
        seen.append(text)
        source = sources[item.index]
        if source not in cited:
            cited.append(source)
        points.append(f"{item.text} [{cited.index(source) + 1}]")
        if len(points) == 3:
            break
    summary = points[0]
    if len(points) > 1:
        summary += "\n\n" + "\n".join(f"- {point}" for point in points[1:])
    return Answer(mode="search" if search else "extractive", answer=summary, sources=cited)
