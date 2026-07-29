"""Watch a folder and index newly created supported documents."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.ai.chroma import index_documents
from app.db.sqlite import record_event, upsert_document
from app.extraction.service import SUPPORTED_TEXT_EXTENSIONS, extract_from_path


def index_path(path: str) -> int:
    items = []
    for item in extract_from_path(path, max_chars=2000):
        if item["error"]:
            print(f"[skip] {item['path']}: {item['error']}")
            continue
        document = {
            **item,
            "content": item["normalized_text"],
            "snippet": item["preview_text"],
        }
        upsert_document(document)
        record_event(item["path"], "indexed")
        items.append(document)
        print(f"[indexed] {item['path']}")
    try:
        return index_documents(items)
    except Exception as exc:
        print(f"[warn] vector indexing skipped: {exc}")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Watch a folder and index new supported documents.")
    parser.add_argument("path", type=Path)
    parser.add_argument("--recursive", action="store_true")
    args = parser.parse_args()

    target = args.path.expanduser()
    if not target.exists() or not target.is_dir():
        print(f"[error] Not a directory: {target}", file=sys.stderr)
        return 1

    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
    except ImportError:
        print("[error] watchdog is required: python -m pip install watchdog", file=sys.stderr)
        return 1

    class Handler(FileSystemEventHandler):
        def on_created(self, event):  # noqa: N802 - watchdog uses this method name.
            if event.is_directory:
                return
            path = Path(event.src_path)
            if path.suffix.lower() not in SUPPORTED_TEXT_EXTENSIONS:
                return
            time.sleep(0.5)
            try:
                index_path(str(path))
            except Exception as exc:
                record_event(str(path), f"error:{type(exc).__name__}")
                print(f"[error] {path}: {exc}")

    observer = Observer()
    observer.schedule(Handler(), str(target), recursive=args.recursive)
    observer.start()
    print(f"Watching {target.resolve()} ({'recursive' if args.recursive else 'non-recursive'})")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
