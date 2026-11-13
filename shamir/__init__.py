"""Public Python API for SHAMIR, with lazy provider imports."""

__version__ = "0.2.0"
__all__ = [
    "BiblicalAnalysisPipeline",
    "ChromaRAGStore",
    "OllamaEmbedder",
    "evaluate_result",
    "load_jsonl_documents",
]


def __getattr__(name):
    if name == "BiblicalAnalysisPipeline":
        from scripts.analysis_pipeline import BiblicalAnalysisPipeline

        return BiblicalAnalysisPipeline
    if name in {"ChromaRAGStore", "OllamaEmbedder", "load_jsonl_documents"}:
        from scripts import rag_store

        return getattr(rag_store, name)
    if name == "evaluate_result":
        from .evaluation import evaluate_result

        return evaluate_result
    raise AttributeError(name)
