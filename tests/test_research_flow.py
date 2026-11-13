"""Real persistence, HTTP ingestion and failure semantics regressions."""

import io
import json

import pytest

from scripts.analysis_pipeline import BiblicalAnalysisPipeline
from scripts.rag_store import ChromaRAGStore
from shamir.corpus import load_corpus
from shamir.evaluation import evaluate_result


class LocalVectors:
    # Deterministic provider for testing the actual persistent Chroma integration.
    def embed(self, texts):
        return [[1.0, float("covenant" in text.lower()), 0.1] for text in texts]


def test_real_store_persists_deduplicates_and_retrieves(tmp_path):
    store = ChromaRAGStore(tmp_path / "db", embedder=LocalVectors())
    docs = [{"text": "A source about covenant.", "metadata": {"title": "Note"}}]
    assert store.index_documents(docs + docs) == 1
    assert store.index_documents(docs) == 1
    restored = ChromaRAGStore(tmp_path / "db", embedder=LocalVectors())
    assert restored.count() == 1
    assert restored.retrieve("covenant")[0]["text"] == docs[0]["text"]
    with pytest.raises(ValueError, match="model differs"):
        ChromaRAGStore(
            tmp_path / "db", embedding_model="different", embedder=LocalVectors()
        )


def test_chunk_offsets_and_empty_corpus(tmp_path):
    path = tmp_path / "note.txt"
    text = "A documented source passage. " * 180
    path.write_text(text)
    docs = load_corpus(path)
    assert len(docs) > 1
    for doc in docs:
        m = doc["metadata"]
        assert doc["text"] == text.strip()[m["char_start"] : m["char_end"]]
        assert len(doc["text"]) <= 1200
    path.write_text("  ")
    with pytest.raises(ValueError, match="no indexable"):
        load_corpus(path)


@pytest.mark.parametrize("line", ["[]", '{"text":123}', '{"text":"ok","metadata":[]}'])
def test_corpus_rejects_malformed_records(tmp_path, line):
    path = tmp_path / "note.jsonl"
    path.write_text(line)
    with pytest.raises(ValueError, match="line 1"):
        load_corpus(path)


def test_no_evidence_never_calls_generator(tmp_path):
    class Empty:
        def retrieve(self, *_args, **_kwargs):
            return []

    class Generator:
        def generate(self, *_args):
            pytest.fail("Must not interpret without retrieved evidence")

    result = BiblicalAnalysisPipeline(Empty(), Generator(), tmp_path).analyze(
        "Question"
    )
    assert result["analysis_status"] == "no_sources"
    assert not result["evaluation"]["passed"]


def test_model_failure_does_not_count_as_success(tmp_path):
    class Retriever:
        def retrieve(self, *_args, **_kwargs):
            return [{"id": "a", "text": "Evidence", "metadata": {}}]

    class Generator:
        def generate(self, *_args):
            raise RuntimeError("Model offline")

    result = BiblicalAnalysisPipeline(Retriever(), Generator(), tmp_path).analyze(
        "Question"
    )
    assert result["analysis_status"] == "failed"
    assert result["synthesis"]["status"] == "generation_failed"
    assert not evaluate_result(result)["passed"]
    assert json.loads((tmp_path / "analysis_results.json").read_text()) == result
    assert (tmp_path / (result["run"]["id"] + ".json")).exists()


def test_web_ingestion_and_query_with_real_chroma(monkeypatch, tmp_path):
    from shamir import web

    store = ChromaRAGStore(tmp_path / "db", embedder=LocalVectors())
    pipeline = BiblicalAnalysisPipeline(
        retriever=store, results_dir=tmp_path / "results"
    )
    pipeline.generator = None
    monkeypatch.setattr(web, "pipeline", pipeline)
    client = web.app.test_client()
    assert client.post("/api/corpus").status_code == 400
    response = client.post(
        "/api/corpus",
        data={"file": (io.BytesIO(b"Local covenant evidence."), "note.txt")},
        headers={"X-Shamir-Request": "corpus-import"},
    )
    assert response.status_code == 200
    assert response.json["indexed"] == 1
    result = client.post("/api/analyze", json={"query": "covenant"})
    assert result.status_code == 200
    assert result.json["analysis_status"] == "retrieval_only"
    assert result.json["sources"][0]["metadata"]["source_file"] == "note.txt"
    assert client.get("/api/results").json["results"]["run"] == result.json["run"]
    assert client.get("/").status_code == 200
    assert client.get("/static/oracle.js").status_code == 200
    for data in [[], ["bad"], {"query": []}, {"query": 1}]:
        assert client.post("/api/analyze", json=data).status_code == 400


def test_irrelevant_retrieval_is_withheld(tmp_path):
    class Retriever:
        def retrieve(self, *_args, **_kwargs):
            return [{"id": "x", "text": "Unrelated", "distance": 0.9}]

    pipeline = BiblicalAnalysisPipeline(retriever=Retriever(), results_dir=tmp_path)
    assert pipeline.analyze("Question")["analysis_status"] == "no_sources"


def test_uncited_layers_cannot_feed_synthesis(tmp_path):
    class Retriever:
        def retrieve(self, *_args, **_kwargs):
            return [{"id": "a", "text": "Evidence", "metadata": {}}]

    class Generator:
        def __init__(self):
            self.calls = 0

        def generate(self, *_args):
            self.calls += 1
            return "Uncited claim"

    generator = Generator()
    result = BiblicalAnalysisPipeline(Retriever(), generator, tmp_path).analyze(
        "Question"
    )
    assert result["analysis_status"] == "needs_review"
    assert result["synthesis"]["status"] == "needs_review"
    assert generator.calls == 4


def test_truncated_generation_is_not_reported_as_complete(monkeypatch):
    import ollama

    from scripts.analysis_pipeline import OllamaGenerator

    class Client:
        def __init__(self, **kwargs):
            pass

        def chat(self, **kwargs):
            return {"message": {"content": "Incomplete [S1]"}, "done_reason": "length"}

    monkeypatch.setattr(ollama, "Client", Client)
    with pytest.raises(RuntimeError, match="token limit"):
        OllamaGenerator().generate("instructions", "question")
