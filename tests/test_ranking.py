import pytest

from app.ingest import join_page, split_page
from app.llm import extract
from app.ranking import rank
from app.schemas import Source


def passage(page: int, text: str) -> Source:
    return Source(document_id="b" * 64, name="Guide.pdf", page=page, text=text)


def test_coverage_beats_short_partial_result() -> None:
    weak = passage(1, "Registration.")
    strong = passage(2, "The registration deadline is Friday.")
    hits = rank(
        "registration deadline",
        [(weak, 0.8), (strong, 0.25)],
        offline=True,
        cutoff=0.3,
        limit=1,
    )
    assert hits == [strong]


def test_filter_before_limit_and_ignore_duplicates() -> None:
    weak = passage(1, "Invoice for another order.")
    strong = passage(2, "The invoice code is AX19.")
    repeat = passage(3, strong.text)
    hits = rank(
        "invoice code AX19",
        [(weak, 0.9), (strong, 0.6), (repeat, 0.65)],
        offline=True,
        cutoff=0.3,
        limit=3,
    )
    assert hits == [repeat]


def test_quoted_phrase_and_cutoff() -> None:
    text = passage(1, "The final invoice was sent. Find the invoice total here.")
    prompt = 'Find "INVOICE total"'
    assert extract(prompt, [text]).answer == "Find the invoice total here. [1]"
    assert rank(prompt, [(text, 0.1)], offline=False, cutoff=0.3, limit=1) == []
    assert rank('"final total"', [(text, 0.9)], offline=False, cutoff=0.3, limit=1) == []
    assert rank("the and", [(text, 1)], offline=True, cutoff=0.3, limit=1) == []


@pytest.mark.parametrize(
    "text",
    [
        "",
        "short",
        "x" * 12000,
        " ".join(f"term{i}" for i in range(2500)),
        "alpha beta gamma " * 1000,
        "a " * 1000,
    ],
)
def test_join_page_removes_only_index_overlap(text: str) -> None:
    parts = [chunk.text for chunk in split_page(text, 1)]
    assert join_page(parts) == text.strip()
