from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.sample import sample_pdf

HANDBOOK = (
    ("Registration.", "Registration opens in spring."),
    ("Fees.", "The tuition payment deadline is Monday."),
    (
        "Academic calendar.",
        "The registration deadline is Friday.",
        "Students can submit their forms at the registrar's office.",
    ),
    ("Library hours.", "The library closes at sunset on Friday."),
    ("Lab rules.", "The robotics lab requires a blue access card."),
    ("Exam rules.", "Students must bring a green admission card to exams."),
)
CASES = (
    ("What is the registration deadline?", 3),
    ("When is the tuition payment deadline?", 2),
    ("When does the library close on Friday?", 4),
    ("Which access card is required for the robotics lab?", 5),
    ('"admission card"', 6),
    ('"registration" "spring"', 1),
    ('"green access card"', None),
    ("What is the parking permit deadline?", None),
    ("Where is the swimming pool?", None),
)


def main() -> None:
    with TemporaryDirectory() as folder:
        settings = Settings(
            _env_file=None,
            chroma_dir=Path(folder),
            embedding_model="offline",
            llm_provider="extractive",
            max_pages=len(HANDBOOK),
        )
        with TestClient(create_app(settings)) as client:
            upload = client.post(
                "/upload", files={"file": ("handbook.pdf", sample_pdf(HANDBOOK))}
            )
            upload.raise_for_status()
            matches = abstentions = 0
            for question, expected in CASES:
                response = client.post("/search", json={"question": question, "top_k": 1})
                hits = response.raise_for_status().json()
                actual = hits[0]["page"] if hits else None
                if expected is None:
                    abstentions += int(actual is None)
                else:
                    matches += int(actual == expected)
                status = "PASS" if actual == expected else "FAIL"
                print(f"{status}  {question}  expected={expected} actual={actual}")

    answerable = sum(page is not None for _, page in CASES)
    print(f"Correct first page: {matches}/{answerable}")
    print(f"Correctly returned no results: {abstentions}/{len(CASES) - answerable}")
    if matches + abstentions != len(CASES):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
