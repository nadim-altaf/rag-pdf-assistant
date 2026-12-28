import re
from collections import Counter
from math import log

from app.embeddings import terms
from app.schemas import Source


def quoted_phrases(question: str) -> list[str]:
    return [p.strip().casefold() for p in re.findall(r'"([^"]+)"', question) if p.strip()]


def query_terms(question: str) -> set[str]:
    topic = re.sub(
        r"^(?:(?:can|could|would) you )?(?:please )?(?:explain|define|describe|summarize)\s+",
        "",
        question.strip(),
        flags=re.I,
    )
    topic = re.sub(
        r"\s+in (?:simple (?:terms|words|language)|detail|brief)[?.!]*$", "", topic, flags=re.I
    )
    return terms(topic) or terms(question)


def rank(
    question: str,
    candidates: list[tuple[Source, float]],
    *,
    offline: bool,
    cutoff: float,
    limit: int,
) -> list[Source]:
    keywords = query_terms(question)
    phrases = quoted_phrases(question)
    if not candidates or (offline and not keywords and not phrases):
        return []
    matches = [terms(source.text) & keywords for source, _ in candidates]
    frequency = Counter(word for match in matches for word in match)
    weights = {
        word: 1 + log((len(candidates) + 1) / (frequency[word] + 1))
        for word in sorted(keywords)
    }
    total = sum(weights.values()) or 1
    scored: list[tuple[float, Source]] = []
    for (source, similarity), match in zip(candidates, matches, strict=True):
        if offline:
            if not phrases and (not match or len(match) * 2 < len(keywords)):
                continue
        elif similarity < cutoff:
            continue
        if not all(phrase in source.text.casefold() for phrase in phrases):
            continue
        coverage = sum(weights[word] for word in sorted(match)) / total
        # Keyword vectors favor short snippets, even when they miss important terms.
        weight = 0.75 if offline else 0.3
        scored.append((weight * coverage + (1 - weight) * similarity, source))

    ranked: list[Source] = []
    seen: set[tuple[str, str]] = set()
    for _, source in sorted(scored, key=lambda item: -item[0]):
        key = (source.document_id, source.text.casefold())
        if key in seen:
            continue
        seen.add(key)
        ranked.append(source)
        if len(ranked) == limit:
            break
    return ranked
