#!/usr/bin/env python3
"""Local-first retrieval primitives for SHAMIR.

This module keeps optional third-party imports lazy so the Flask application can
start even when the RAG stack is not installed or configured.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any


class OllamaEmbedder:
    """Create embeddings using a locally running Ollama server."""

    def __init__(self, model: str = "nomic-embed-text") -> None:
        self.model = model

    @staticmethod
    def _value(response: Any, key: str) -> Any:
        if isinstance(response, dict):
            return response.get(key)
        return getattr(response, key, None)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []

        import ollama  # Lazy import: optional unless RAG is enabled.

        client = ollama.Client(timeout=float(os.getenv("SHAMIR_MODEL_TIMEOUT", "180")))
        response = client.embed(model=self.model, input=list(texts))
        vectors = self._value(response, "embeddings")
        if not vectors or len(vectors) != len(texts) or any(not v for v in vectors):
            raise RuntimeError("Ollama returned incomplete embedding vectors")
        return [list(vector) for vector in vectors]


def _normalize_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Convert metadata to scalar values accepted by ChromaDB."""
    normalized: dict[str, Any] = {}
    for key, value in metadata.items():
        if value is None:
            continue
        if isinstance(value, (str, int, float, bool)):
            normalized[str(key)] = value
        else:
            normalized[str(key)] = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return normalized


def load_jsonl_documents(path: str | Path) -> list[dict[str, Any]]:
    """Load records with `text` plus optional `metadata` from a JSONL file."""
    source_path = Path(path)
    if not source_path.exists():
        raise FileNotFoundError(f"Input dataset not found: {source_path}")

    documents: list[dict[str, Any]] = []
    with source_path.open("r", encoding="utf-8") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                record = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {line_number}: {exc}") from exc

            if not isinstance(record, dict) or not isinstance(
                record.get("text", ""), str
            ):
                raise ValueError(f"Expected a text record on line {line_number}")
            if not isinstance(record.get("metadata", {}), dict):
                raise ValueError(f"Expected metadata object on line {line_number}")
            text = record.get("text", "").strip()
            if not text:
                continue

            metadata = dict(record.get("metadata") or {})
            if record.get("languages"):
                metadata.setdefault("languages", record["languages"])
            metadata.setdefault("source_file", source_path.name)
            metadata.setdefault("line_number", line_number)

            documents.append({"text": text, "metadata": metadata})

    return documents


class ChromaRAGStore:
    """Persistent ChromaDB store backed by local Ollama embeddings."""

    def __init__(
        self,
        persist_dir: str | Path = "data/vector_db",
        collection_name: str = "shamir_sources",
        embedding_model: str = "nomic-embed-text",
        embedder: Any | None = None,
    ) -> None:
        import chromadb  # Lazy import: optional unless RAG is enabled.

        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self.embedder = embedder or OllamaEmbedder(embedding_model)
        self.client = chromadb.PersistentClient(path=str(self.persist_dir))
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            metadata={"hnsw:space": "cosine", "embedding_model": embedding_model},
        )

        stored_model = (self.collection.metadata or {}).get("embedding_model")
        if stored_model is None and self.count():
            raise ValueError(
                "Existing collection has no embedding model provenance; use a new collection."
            )
        if stored_model and stored_model != embedding_model:
            raise ValueError(
                "Embedding model differs from the existing collection; use a new collection."
            )

    @staticmethod
    def _document_id(text: str, metadata: dict[str, Any]) -> str:
        material = text + json.dumps(metadata, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]

    def count(self) -> int:
        return int(self.collection.count())

    def index_documents(self, documents: Iterable[dict[str, Any]]) -> int:
        records = [doc for doc in documents if str(doc.get("text", "")).strip()]
        if not records:
            return 0

        # Deduplicate before upsert and bound embedding requests for large corpora.
        unique = {}
        for doc in records:
            text = doc["text"].strip()
            metadata = _normalize_metadata(dict(doc.get("metadata") or {}))
            metadata.setdefault("source", "user-corpus")
            unique[self._document_id(text, metadata)] = (text, metadata)
        items = list(unique.items())
        for start in range(0, len(items), 32):
            batch = items[start : start + 32]
            texts = [item[1][0] for item in batch]
            embeddings = self.embedder.embed(texts)
            if len(embeddings) != len(batch) or any(not v for v in embeddings):
                raise ValueError("Embedding provider returned an incomplete batch")
            self.collection.upsert(
                ids=[item[0] for item in batch],
                documents=texts,
                metadatas=[item[1][1] for item in batch],
                embeddings=embeddings,
            )
        return len(items)

    def retrieve(self, query: str, n_results: int = 5) -> list[dict[str, Any]]:
        query = query.strip()
        if not query or self.count() == 0:
            return []

        query_embedding = self.embedder.embed([query])[0]
        limit = max(1, min(int(n_results), self.count()))
        result = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=limit,
            include=["documents", "metadatas", "distances"],
        )

        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        sources: list[dict[str, Any]] = []
        for index, source_id in enumerate(ids):
            sources.append(
                {
                    "id": source_id,
                    "text": documents[index] if index < len(documents) else "",
                    "metadata": metadatas[index] if index < len(metadatas) else {},
                    "distance": distances[index] if index < len(distances) else None,
                }
            )
        return sources
