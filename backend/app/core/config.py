"""Runtime configuration for local AI services."""

from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]

try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_GENERATE_MODEL = os.getenv("OLLAMA_GENERATE_MODEL", "qwen2.5:7b")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "bge-m3")

SQLITE_PATH = Path(os.getenv("LOCAL_FILE_AI_SQLITE", PROJECT_ROOT / "local_file_ai.sqlite3"))
CHROMA_PATH = Path(os.getenv("LOCAL_FILE_AI_CHROMA", PROJECT_ROOT / "chroma_db"))
CHROMA_COLLECTION = os.getenv("LOCAL_FILE_AI_COLLECTION", "file_documents")

MAX_ANALYSIS_CHARS = int(os.getenv("LOCAL_FILE_AI_MAX_ANALYSIS_CHARS", "2000"))
