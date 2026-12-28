from unittest.mock import patch

import httpx
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.config import Settings
from app.excerpts import extract
from app.llm import answer
from app.schemas import Source

SOURCES = [
    Source(document_id="a" * 64, name="a.pdf", page=1, text="The sky is blue."),
    Source(document_id="b" * 64, name="b.pdf", page=2, text="The grass is green."),
]


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="ollama",
        llm_model="local-test",
        llm_base_url="http://localhost:11434",
    )


def test_openai(settings: Settings) -> None:
    settings.llm_provider = "openai"
    data = {"choices": [{"message": {"content": "Green [2]. Blue [1]. Green [2]."}}]}
    with patch("app.llm.httpx.post") as post:
        post.return_value.json.return_value = data
        response = answer("Which colors?", SOURCES, settings)
    assert response.answer == "Green [1]. Blue [2]. Green [1]."
    assert response.sources == SOURCES[::-1]
    assert post.call_args.args[0].endswith("/chat/completions")
    assert post.call_args.kwargs["json"]["model"] == settings.llm_model


@pytest.mark.parametrize(
    "invalid",
    ["Uncited", "Incorrect [3]", "Invalid [0]", "Green [2].\n- An unsupported extra claim."],
)
def test_invalid_references(settings: Settings, invalid: str) -> None:
    with patch("app.llm.httpx.post") as post:
        post.return_value.json.return_value = {"message": {"content": invalid}}
        response = answer("What color is grass?", SOURCES, settings)
    assert response.mode == "extractive"
    assert response.answer == "The grass is green. [1]"
    assert response.sources == [SOURCES[1]]


def test_ollama_and_abstention(settings: Settings) -> None:
    with patch("app.llm.httpx.post") as post:
        assert answer("Unknown", [], settings).mode == "no_match"
        post.assert_not_called()
        post.return_value.json.return_value = {"message": {"content": "NO_ANSWER"}}
        assert answer("Unknown", SOURCES, settings).sources == []
        assert post.call_args.args[0].endswith("/api/chat")
        post.return_value.json.return_value = {"message": {"content": "Blue [1]"}}
        assert answer("Sky?", SOURCES, settings).mode == "ollama"


def test_provider_failure(settings: Settings) -> None:
    with patch("app.llm.httpx.post", side_effect=httpx.ConnectError("private details")):
        with pytest.raises(HTTPException) as error:
            answer("Sky?", SOURCES, settings)
        assert error.value.status_code == 502
        assert "private details" not in error.value.detail


def test_provider_requires_model() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, llm_provider="ollama", llm_model="")


def test_structured_model_answer_keeps_each_reference(settings: Settings) -> None:
    content = "Grass is green. [2]\n\n- The sky is blue. [1]\n- The colors differ. [1][2]"
    with patch("app.llm.generate", return_value=content):
        result = answer("Compare the colors", SOURCES, settings)
    assert result.sources == SOURCES[::-1]
    assert result.answer == (
        "Grass is green. [1]\n\n- The sky is blue. [2]\n- The colors differ. [2][1]"
    )


def test_distinct_details_from_one_passage_keep_the_same_citation() -> None:
    text = "Vectors. Vectors represent text. Vectors support similarity search."
    first = SOURCES[0].model_copy(update={"text": text})
    repeat = SOURCES[1].model_copy(update={"text": "Vectors represent text."})
    result = extract("Explain vectors in simple words", [first, repeat])
    assert (
        result.answer
        == "Vectors represent text. [1]\n\n- Vectors support similarity search. [1]"
    )
    assert result.sources == [first]


def test_excerpts_keep_exceptions_and_avoid_unrelated_text() -> None:
    text = (
        "Registration ends on May 7. However, transfers have until May 10. "
        "The office is closed on weekends."
    )
    source = SOURCES[0].model_copy(update={"text": text})
    result = extract("When does registration end?", [source])
    assert (
        result.answer == "Registration ends on May 7. However, transfers have until May 10. [1]"
    )


def test_search_keeps_all_matches_and_original_numbers() -> None:
    heading = SOURCES[0].model_copy(update={"text": "Grass."})
    result = extract("grass", [heading, SOURCES[1]], search=True)
    assert result.mode == "search"
    assert result.answer == "The grass is green. [2]"
    assert result.sources == [heading, SOURCES[1]]
    assert extract("grass", [], search=True).mode == "search"
