"""Helpers for locating, validating and describing the FAISS RAG index."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from core.config import BASE_DIR, settings

METADATA_SCHEMA_VERSION = 1


class RAGIndexUnavailableError(RuntimeError):
    """Raised when the RAG vector index is missing, stale, or invalid."""


def get_index_dir(index_dir: str | os.PathLike | None = None) -> Path:
    if index_dir is not None:
        return Path(index_dir)
    if settings.RAG_INDEX_DIR:
        return Path(settings.RAG_INDEX_DIR)
    return Path(BASE_DIR) / "data" / "faiss_amr_index"


def get_raw_docs_dir() -> Path:
    return Path(BASE_DIR) / "data" / "raw_docs"


def get_metadata_path(index_dir: str | os.PathLike | None = None) -> Path:
    return get_index_dir(index_dir) / "index_metadata.json"


def write_index_metadata(index_dir: str | os.PathLike, metadata: dict[str, Any]) -> Path:
    target = get_index_dir(index_dir) / "index_metadata.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".json.tmp")
    temp.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, target)
    return target


def validate_index(index_dir: str | os.PathLike | None = None) -> dict[str, Any]:
    """Validate persisted FAISS index files + metadata and return metadata."""
    directory = get_index_dir(index_dir)
    if not directory.is_dir():
        raise RAGIndexUnavailableError(
            f"RAG index directory not found at '{directory}'. "
            "Run `python scripts/build_index.py` with source documents."
        )

    faiss_file = directory / "index.faiss"
    pickle_file = directory / "index.pkl"
    for path in (faiss_file, pickle_file):
        if not path.is_file() or path.stat().st_size == 0:
            raise RAGIndexUnavailableError(
                f"RAG index file '{path}' is missing or empty. "
                "Run `python scripts/build_index.py` with source documents."
            )

    metadata_path = directory / "index_metadata.json"
    if not metadata_path.is_file():
        raise RAGIndexUnavailableError(
            f"RAG index metadata not found at '{metadata_path}'. "
            "The index is stale/unversioned; rebuild it with `python scripts/build_index.py`."
        )

    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RAGIndexUnavailableError(
            f"RAG index metadata could not be parsed: {exc}"
        ) from exc

    if metadata.get("schema_version") != METADATA_SCHEMA_VERSION:
        raise RAGIndexUnavailableError(
            "RAG index metadata schema version is unsupported; rebuild the index."
        )
    if not metadata.get("embedding_model"):
        raise RAGIndexUnavailableError("RAG metadata is missing embedding_model.")
    chunk_count = metadata.get("chunk_count")
    if not isinstance(chunk_count, int) or chunk_count <= 0:
        raise RAGIndexUnavailableError(
            "RAG index contains no indexed chunks; refusing to use an empty index."
        )
    if not metadata.get("sources"):
        raise RAGIndexUnavailableError(
            "RAG index metadata has no source provenance records."
        )
    return metadata


def index_status(index_dir: str | os.PathLike | None = None) -> dict[str, Any]:
    """Lightweight status for readiness checks (does not load embeddings)."""
    try:
        metadata = validate_index(index_dir)
        return {
            "available": True,
            "error": None,
            "document_count": metadata.get("document_count"),
            "chunk_count": metadata.get("chunk_count"),
            "embedding_model": metadata.get("embedding_model"),
            "built_at": metadata.get("built_at"),
        }
    except RAGIndexUnavailableError as exc:
        return {
            "available": False,
            "error": str(exc),
            "document_count": None,
            "chunk_count": None,
            "embedding_model": None,
            "built_at": None,
        }
