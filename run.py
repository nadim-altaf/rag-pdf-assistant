import argparse
import os

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Start the local PDF assistant with Python 3.11 or newer."
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use keyword vectors and excerpts without downloading a model.",
    )
    args = parser.parse_args()
    if args.offline:
        os.environ.update(EMBEDDING_MODEL="offline", LLM_PROVIDER="extractive")
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
