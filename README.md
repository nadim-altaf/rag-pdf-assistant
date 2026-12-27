# Folio · RAG PDF Assistant

Search your PDFs, ask questions, and jump from an answer to the passage that supports it. Folio runs locally with FastAPI, Sentence Transformers and ChromaDB. The offline workflow needs no account or API key.

| Task | In Folio |
| --- | --- |
| Look up an exact phrase | Select **Search** and enter `"page citations"`. Results stay local even when a chat provider is enabled. |
| Ask across files | Check the relevant PDFs in **Sources**, select **Ask**, and enter a question. |
| Verify a claim | Click a numbered citation to highlight the passage in the extracted page text. Browse nearby pages and use **Back to citation** to return. |
| Save a reference | Use **Copy with sources** to copy the answer with filenames and page numbers. |

The reader shows normalized text. Figures, tables and page layout may differ from the original PDF.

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
- Search filters by selected files and quoted phrases before vector retrieval. All quoted phrases must occur within the same indexed passage. Phrase matching ignores case.
- The reranker combines vector similarity with query term coverage, giving more weight to terms that occur in fewer candidate passages. It removes repeated passages within each file. In offline mode, unquoted searches need at least half of the meaningful query terms to match.
- The assistant returns passages, asks the configured model for a cited answer, or reports no match. Missing or out-of-range model citations trigger a fallback to excerpts. Valid citation numbers alone cannot guarantee factual accuracy.

The app is for trusted, single-user use on localhost. It has no account isolation. Run a single server process per store. Original PDFs are not kept by the app. Treat the index as private, even after deleting a document. Chat history lives in the current browser tab. Each question is evaluated independently.

## API

Open `/docs` on the running server to try the endpoints.

| Method | Path | Input or result |
| --- | --- | --- |
| POST | `/upload` | Multipart `file`. Returns document ID, name, pages and chunk count. |
| GET | `/documents` | List indexed documents |
| GET | `/documents/{document_id}/pages/{number}` | Read a page of extracted text with chunk overlaps removed |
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
python -m scripts.evaluate
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

The smoke test generates a PDF in memory, verifies source pages and removes the document from a temporary index. The test suite exercises actual local vector storage and uses simulated chat responses. Neither needs provider credentials.

### Retrieval evaluation

`python -m scripts.evaluate` creates a synthetic student handbook with similar deadlines, different access requirements and several missing topics. It runs offline, prints the expected and actual page for every query, and exits with an error on a mismatch.

| Check | Local result |
| --- | --- |
| Correct page ranked first | 6 of 6 |
| Unsupported query returned no passages | 3 of 3 |

These counts describe the bundled examples only. They measure retrieval, and do not establish answer accuracy on other PDFs. To try a harder collection, edit `HANDBOOK` and `CASES` in [the evaluation script](scripts/evaluate.py).

[MIT license](LICENSE)
