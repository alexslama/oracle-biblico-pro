"""Validated local corpus ingestion with stable passage locators."""

from pathlib import Path

from scripts.rag_store import load_jsonl_documents


def load_corpus(path: str | Path, source_name: str | None = None) -> list[dict]:
    path = Path(path)
    if path.suffix.lower() == ".jsonl":
        records = load_jsonl_documents(path)
    elif path.suffix.lower() in {".txt", ".md"}:
        records = [
            {
                "text": path.read_text(encoding="utf-8"),
                "metadata": {"source_file": source_name or path.name},
            }
        ]
    else:
        raise ValueError("Use a UTF-8 .txt, .md or .jsonl corpus")
    chunks = []
    for record in records:
        text = record["text"].strip()
        # Bounded input to local embedding models; retain exact original offsets.
        start = 0
        while start < len(text):
            end = min(start + 1200, len(text))
            if end < len(text):
                boundary = text.rfind(" ", start + 600, end)
                if boundary > start:
                    end = boundary
            metadata = dict(record["metadata"])
            metadata.update(char_start=start, char_end=end)
            if source_name:
                metadata["source_file"] = source_name
            chunks.append({"text": text[start:end], "metadata": metadata})
            if end == len(text):
                break
            start = max(start + 1, end - 120)
    if not chunks:
        raise ValueError("Corpus contains no indexable text")
    return chunks
