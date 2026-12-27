# Folio · RAG PDF Assistant

Ask questions across a collection of text-based PDFs. Expand a citation to read the matching passage, filename and page number. Run entirely on your machine or connect a chat model for generated answers.

## Try it locally

Use Python 3.11 or newer. From the repository root in PowerShell, run

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python run.py --offline
```

On macOS or Linux, use `.venv/bin/python` for the virtual environment interpreter. Open the address printed by the server. Choose **Try a sample PDF**, then **Why use page citations?** Expand the result to check the original text. You can also drop your own PDFs onto the page, select sources in the sidebar and remove documents from the index.

The offline flag selects keyword search and direct quotes, with no model download or API key after installation. For semantic search, run `python run.py` in the activated environment. The first upload downloads the configured embedding model unless it is already cached. The model runs locally.

## Configure answers

Copy `.env.example` to `.env` if you need to change the defaults. Restart the app after editing. Shell variables take precedence.

| Setting | Purpose |
| --- | --- |
| `EMBEDDING_MODEL` | Sentence Transformers model name, local model path, or `offline` for keyword search |
| `CHROMA_DIR` | Private directory for persisted vectors, extracted text and metadata |
| `LLM_PROVIDER` | `extractive` returns matching sentences. `ollama` and `openai` generate cited answers. |
| `LLM_MODEL` | Model identifier required for generation |
| `LLM_BASE_URL` | Ollama server root or the OpenAI-compatible API root, including its version prefix when applicable |
| `LLM_API_KEY` | Optional bearer token for the configured provider |
| `MIN_SIMILARITY` | Cosine similarity cutoff for semantic matches |
| `MAX_UPLOAD_MB`, `MAX_PAGES` | Limits for each uploaded PDF |

For local generation, start Ollama, run `ollama list`, then set `LLM_PROVIDER=ollama` and `LLM_MODEL` to an installed model name. Leave the base URL blank for the local default. To use keyword retrieval with Ollama, set `EMBEDDING_MODEL=offline` and launch without the offline flag.

For an OpenAI-compatible service, set `LLM_PROVIDER=openai`, provide its API root, model name and any required key. The app appends `/chat/completions`. **Generated answers send your question and retrieved passages to the configured server.** Use a provider you trust with that content.

## How retrieval works

- FastAPI receives a PDF. The app checks the filename, size, file signature and page count. Duplicate file contents reuse their existing index entry.
- pypdf extracts text by page. Overlapping passages retain the physical PDF page number, which can differ from printed numbering. Scans need OCR before upload. Blank pages are skipped.
- Sentence Transformers encodes passages locally. Offline mode uses a hashed bag of words and checks for real word overlap. It works best with terms that appear in the PDF.
- Chroma stores vectors with their source text. Each embedding model gets its own collection. Switching models requires re-uploading documents or switching back to the previous model.
- Search filters by the selected files before ranking. The assistant returns passages, asks the configured model for a cited answer, or reports no match. Missing or out-of-range model citations trigger a fallback to excerpts. Valid citation numbers alone cannot guarantee factual accuracy.

The app is for trusted, single-user use on localhost. It has no account isolation. Run a single server process per store. Original PDFs are not kept by the app. Treat the index as private, even after deleting a document. Chat history lives in the current browser tab. Each question is evaluated independently.

## API

Open `/docs` on the running server to try the endpoints.

| Method | Path | Input or result |
| --- | --- | --- |
| POST | `/upload` | Multipart `file`. Returns document ID, name, pages and chunk count. |
| GET | `/documents` | List indexed documents |
| DELETE | `/documents/{document_id}` | Remove a document and its passages from the active collection |
| POST | `/search` | Retrieve passages without calling the chat model |
| POST | `/ask` | Return `answer`, `sources` and the actual response `mode` |
| GET | `/config` | Active modes and upload limits |
| GET | `/health` | Server liveness |

Send JSON to either question endpoint. Add `document_ids` to restrict the search to specific IDs returned by upload, or `top_k` to change the retrieval limit.

```json
{"question": "Why use page citations?"}
```

## Verify

From an activated environment, run

```sh
python -m scripts.smoke
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

The smoke test generates a PDF in memory, verifies source pages and removes the document from a temporary index. The test suite exercises actual local vector storage and uses simulated chat responses. Neither needs provider credentials.

[MIT license](LICENSE)
