"""ChromaDB indexing and semantic search backed by Ollama embeddings."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import chromadb
import requests
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from ..core.config import CHROMA_COLLECTION, CHROMA_PATH, OLLAMA_BASE_URL, OLLAMA_EMBED_MODEL


class OllamaEmbeddingFunction(EmbeddingFunction):
    def __init__(self, model: str = OLLAMA_EMBED_MODEL, timeout: int = 600) -> None:
        self.model = model
        self.timeout = timeout

    def name(self) -> str:
        return f"ollama-{self.model}"

    def __call__(self, input: Documents) -> Embeddings:
        response = requests.post(
            f"{OLLAMA_BASE_URL}/api/embed",
            json={"model": self.model, "input": list(input)},
            timeout=self.timeout,
        )
        response.raise_for_status()
        return response.json()["embeddings"]


def document_id(path: str) -> str:
    return hashlib.sha256(str(Path(path).expanduser()).encode("utf-8")).hexdigest()


def get_collection():
    client = chromadb.PersistentClient(path=str(CHROMA_PATH))
    return client.get_or_create_collection(
        name=CHROMA_COLLECTION,
        embedding_function=OllamaEmbeddingFunction(),
        metadata={"hnsw:space": "cosine"},
    )


def index_documents(items: list[dict[str, Any]]) -> int:
    documents = [item.get("content") or item.get("normalized_text") or "" for item in items]
    usable = [(item, text) for item, text in zip(items, documents) if text.strip()]
    if not usable:
        return 0

    collection = get_collection()
    collection.upsert(
        ids=[document_id(item["path"]) for item, _ in usable],
        documents=[text for _, text in usable],
        metadatas=[
            {
                "path": item["path"],
                "name": item.get("name", Path(item["path"]).name),
                "ext": (item.get("extension") or Path(item["path"]).suffix).lstrip(".").upper(),
                "parent": str(Path(item["path"]).parent),
                "snippet": item.get("snippet") or item.get("preview_text") or text[:300],
                "recommended_name": item.get("recommended_name", ""),
                "recommended_folder": item.get("recommended_folder", ""),
            }
            for item, text in usable
        ],
    )
    return len(usable)


def update_document_path_metadata(old_path: str, new_path: str) -> bool:
    """Update ChromaDB metadata after a filesystem rename without re-embedding text."""
    collection = get_collection()
    old_id = document_id(old_path)
    new_id = document_id(new_path)
    existing = collection.get(ids=[old_id], include=["documents", "metadatas", "embeddings"])

    ids = existing.get("ids", [])
    if not ids:
        return False

    document = existing.get("documents", [""])[0]
    metadata = dict(existing.get("metadatas", [{}])[0] or {})
    embeddings = existing.get("embeddings")
    embedding = embeddings[0] if embeddings is not None and len(embeddings) > 0 else None

    path = Path(new_path).expanduser()
    metadata.update({
        "path": str(path),
        "name": path.name,
        "file_name": path.name,
        "parent": str(path.parent),
    })

    upsert_kwargs = {
        "ids": [new_id],
        "documents": [document],
        "metadatas": [metadata],
    }
    if embedding is not None:
        upsert_kwargs["embeddings"] = [embedding]
    collection.upsert(**upsert_kwargs)
    if old_id != new_id:
        collection.delete(ids=[old_id])
    return True


def delete_document(path: str) -> None:
    collection = get_collection()
    collection.delete(ids=[document_id(path)])


def search(query: str, top_k: int = 5) -> list[dict[str, Any]]:
    collection = get_collection()
    if collection.count() == 0:
        return []
    result = collection.query(query_texts=[query], n_results=top_k)
    hits = []
    ids = result.get("ids", [[]])[0]
    metadatas = result.get("metadatas", [[]])[0]
    documents = result.get("documents", [[]])[0]
    distances = result.get("distances", [[]])[0]
    for item_id, metadata, document, distance in zip(ids, metadatas, documents, distances):
        score = max(0, min(100, int((1 - float(distance)) * 100)))
        hits.append({
            "id": item_id,
            "metadata": metadata,
            "document": document,
            "score": score,
        })
    return hits
