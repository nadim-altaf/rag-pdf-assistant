from __future__ import annotations

import re
from hashlib import blake2b
from typing import TYPE_CHECKING

from fastapi import HTTPException

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer

OFFLINE = "offline"
BUCKETS = 4096
STOP_WORDS = set(
    "a an and are as at be by can did do does for from had has have how i in is it its "
    "me of on or that the this to was were what when where which who why will with would "
    "you your about please tell give pdf document according".split()
)


def terms(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold())) - STOP_WORDS


def bucket_words(text: str) -> str:
    # Stable buckets keep the offline vocabulary identical across restarts.
    return " ".join(
        str(int.from_bytes(blake2b(word.encode(), digest_size=4).digest(), "big") % BUCKETS)
        for word in terms(text)
    )


class Encoder:
    def __init__(self, name: str) -> None:
        self.name = name
        self.model: SentenceTransformer | None = None

    def _load(self) -> SentenceTransformer:
        from sentence_transformers import SentenceTransformer

        if self.name == OFFLINE:
            from sentence_transformers.sentence_transformer.modules import BoW

            module = BoW([str(i) for i in range(BUCKETS)], cumulative_term_frequency=False)
            return SentenceTransformer(modules=[module], device="cpu")
        return SentenceTransformer(self.name, trust_remote_code=False)

    def encode(self, texts: list[str]) -> list[list[float]]:
        try:
            if self.model is None:
                self.model = self._load()
            if self.name == OFFLINE:
                texts = [bucket_words(text) for text in texts]
            vectors = self.model.encode(
                texts,
                normalize_embeddings=True,
                show_progress_bar=False,
                convert_to_numpy=True,
            )
            return vectors.tolist()
        except Exception as exc:
            raise HTTPException(
                503,
                "Embedding model unavailable. Check its download or start in offline mode.",
            ) from exc
