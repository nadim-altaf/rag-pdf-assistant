# Project Rules

## Stack & Architecture
- Python 3.11+, FastAPI, strict type hints, small focused modules, no unused code.
- Local embeddings via `sentence-transformers` (no paid key).
- Vector store: ChromaDB persisted locally.
- LLM provider is configured via environment variables so providers can be switched without code changes.

## Honesty & Metrics
- Never invent facts, metrics, or results. Any number in `README.md` must come from a runnable script.

## Comment Style
- Comment sparingly: short, casual, one-line, explaining only the "why".
- No decorative banners, dividers, emojis, step comments, or docstring walls on simple functions.

## Security & Git
- Never commit `.env` files, API keys, uploaded PDFs, or the vector store folder.
- Commit after each task with a short lowercase Conventional Commit.
- Push to `origin main` after checks pass. Before every push, verify no `.env` or key is tracked.
- Never force push. If a push is rejected, run `git pull --rebase origin main`, show the result, and wait.
