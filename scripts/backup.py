import argparse
import hashlib
import json
from pathlib import Path
from shutil import copyfile

from app.config import Settings


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def snapshot(folder: Path) -> dict[str, str]:
    if not (folder / "chroma.sqlite3").is_file():
        raise ValueError("Choose the Chroma data directory.")
    contents: dict[str, str] = {}
    for path in folder.rglob("*"):
        if path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
            raise ValueError("Linked files are not supported.")
        if not path.is_file():
            continue
        if path.name.lower().startswith(".env") or path.suffix.lower() in {
            ".key",
            ".pem",
            ".pdf",
        }:
            raise ValueError("Move unrelated files out of the data directory before backup.")
        contents[path.relative_to(folder).as_posix()] = digest(path)
    return contents


def transfer(source: Path, target: Path, *, restore: bool) -> None:
    source, target = source.resolve(), target.resolve()
    if target.exists() or target.is_relative_to(source):
        raise ValueError("Choose a new directory outside the source folder.")
    if restore:
        manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
        source = source / "data"
        if source.is_symlink() or not source.resolve().is_relative_to(source.parent):
            raise ValueError("Linked backup directories are not supported.")
    before = snapshot(source)
    if restore and before != manifest:
        raise ValueError("Backup contents differ from the recorded checksums.")
    target.mkdir(parents=True, exist_ok=False)
    if not restore:
        (target / ".gitignore").write_text("*\n", encoding="utf-8")
    output = target if restore else target / "data"
    for name in before:
        file = output / name
        file.parent.mkdir(parents=True, exist_ok=True)
        copyfile(source / name, file)
    if snapshot(output) != before or snapshot(source) != before:
        raise RuntimeError("Data changed during copying. Discard the incomplete copy.")
    if not restore:
        (target / "manifest.json").write_text(json.dumps(before, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Stop Folio before copying its private data.")
    parser.add_argument("action", choices=["backup", "restore"])
    parser.add_argument("backup", type=Path)
    parser.add_argument("--data", type=Path, default=Settings().chroma_dir)
    args = parser.parse_args()
    restoring = args.action == "restore"
    source, target = (args.backup, args.data) if restoring else (args.data, args.backup)
    transfer(source, target, restore=restoring)
    print("Verified copy at", target.resolve())


if __name__ == "__main__":
    main()
