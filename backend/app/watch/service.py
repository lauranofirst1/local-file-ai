"""Watch the active folder while the desktop app is running."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Any

from ..ai.chroma import delete_document as delete_vector_document
from ..ai.chroma import index_documents
from ..db.sqlite import delete_document, record_event, upsert_document
from ..extraction.service import SUPPORTED_TEXT_EXTENSIONS, extract_from_path

logger = logging.getLogger(__name__)

_observer: Any | None = None
_watched_root: Path | None = None
_lock = threading.Lock()


def start_folder_watch(path: str) -> bool:
    """Start watching one folder non-recursively, replacing any previous watcher."""
    global _observer, _watched_root
    root = Path(path).expanduser()
    if root.is_file():
        root = root.parent
    if not root.is_dir():
        return False

    try:
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers.polling import PollingObserver
    except ImportError:
        logger.warning("watchdog is not installed; folder watching is disabled.")
        return False

    class Handler(FileSystemEventHandler):
        def on_created(self, event):  # noqa: N802
            _handle_changed_event(event)

        def on_modified(self, event):  # noqa: N802
            _handle_changed_event(event)

        def on_deleted(self, event):  # noqa: N802
            _handle_deleted_event(event)

        def on_moved(self, event):  # noqa: N802
            _handle_deleted_path(event.src_path)
            _handle_path_for_index(event.dest_path)

    with _lock:
        stop_folder_watch()
        # PollingObserver is more stable inside packaged/Electron and sandboxed macOS contexts.
        observer = PollingObserver(timeout=1)
        observer.schedule(Handler(), str(root), recursive=False)
        observer.daemon = True
        observer.start()
        _observer = observer
        _watched_root = root
    logger.info("Watching folder: %s", root)
    return True


def stop_folder_watch() -> None:
    global _observer, _watched_root
    if _observer is None:
        return
    _observer.stop()
    _observer.join(timeout=3)
    _observer = None
    _watched_root = None


def current_watched_root() -> str:
    return str(_watched_root) if _watched_root else ""


def _handle_changed_event(event) -> None:
    if event.is_directory:
        return
    _handle_path_for_index(event.src_path)


def _handle_path_for_index(path_value: str) -> None:
    path = Path(path_value).expanduser()
    if path.suffix.lower() not in SUPPORTED_TEXT_EXTENSIONS:
        return
    time.sleep(0.3)
    if not path.exists():
        return
    try:
        indexed = _index_one(path)
        record_event(str(path), f"watch_indexed:{indexed}")
    except Exception as exc:
        logger.exception("Watch index failed: %s", path)
        record_event(str(path), f"watch_error:{type(exc).__name__}")


def _handle_deleted_event(event) -> None:
    if event.is_directory:
        return
    _handle_deleted_path(event.src_path)


def _handle_deleted_path(path_value: str) -> None:
    path = Path(path_value).expanduser()
    if path.suffix.lower() not in SUPPORTED_TEXT_EXTENSIONS:
        return
    try:
        delete_document(str(path))
        try:
            delete_vector_document(str(path))
        except Exception:
            logger.exception("Watch vector delete failed: %s", path)
        record_event(str(path), "watch_deleted")
    except Exception:
        logger.exception("Watch delete failed: %s", path)


def _index_one(path: Path) -> int:
    documents = []
    for item in extract_from_path(str(path), max_chars=2000):
        if item["error"]:
            raise RuntimeError(item["error"])
        document = {
            **item,
            "content": item["normalized_text"],
            "snippet": item["preview_text"],
        }
        upsert_document(document)
        documents.append(document)
    try:
        return index_documents(documents)
    except Exception:
        logger.exception("Watch vector indexing skipped: %s", path)
        return 0
