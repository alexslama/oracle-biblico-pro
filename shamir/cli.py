"""Command-line interface for SHAMIR."""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
from pathlib import Path
from typing import Any

from scripts.analysis_pipeline import BiblicalAnalysisPipeline
from scripts.rag_store import ChromaRAGStore
from shamir.corpus import load_corpus
from shamir.evaluation import evaluate_result


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def command_doctor(args: argparse.Namespace) -> int:
    checks: dict[str, Any] = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "rag_requested": os.getenv("SHAMIR_ENABLE_RAG", "0"),
        "llm_requested": os.getenv("SHAMIR_ENABLE_LLM", "0"),
        "ollama_python": False,
        "chromadb_python": False,
        "ollama_service": False,
    }
    try:
        import ollama

        checks["ollama_python"] = True
        try:
            response = ollama.Client(timeout=3).list()
            checks["ollama_service"] = True
            available = {item.model for item in response.models}
            checks["available_models"] = sorted(available)
            for key, model in [
                (
                    "embedding_model",
                    os.getenv("SHAMIR_EMBEDDING_MODEL", "nomic-embed-text"),
                ),
                ("generation_model", os.getenv("SHAMIR_LLM_MODEL", "llama3.1")),
            ]:
                checks[key] = model
                checks[key + "_installed"] = (
                    model in available or model + ":latest" in available
                )
        except Exception as exc:
            checks["ollama_service_error"] = str(exc)
    except Exception as exc:
        checks["ollama_error"] = str(exc)

    try:
        import chromadb  # noqa: F401

        checks["chromadb_python"] = True
    except Exception as exc:
        checks["chromadb_error"] = str(exc)

    checks["ready_for_base_mode"] = True
    checks["ready_for_rag_dependencies"] = bool(
        checks["ollama_python"] and checks["chromadb_python"]
    )
    checks["ready_for_local_rag"] = bool(
        checks["ready_for_rag_dependencies"]
        and checks["ollama_service"]
        and checks.get("embedding_model_installed", False)
    )
    checks["ready_for_generation"] = bool(
        checks["ollama_service"] and checks.get("generation_model_installed", False)
    )
    _print_json(checks)
    return (
        0
        if not getattr(args, "strict", False)
        or (checks["ready_for_local_rag"] and checks["ready_for_generation"])
        else 2
    )


def command_analyze(args: argparse.Namespace) -> int:
    pipeline = BiblicalAnalysisPipeline(results_dir=args.results_dir)
    result = pipeline.analyze(args.query)
    _print_json(result)
    return 0 if result["analysis_status"] in {"complete", "retrieval_only"} else 2


def command_build_rag(args: argparse.Namespace) -> int:
    documents = load_corpus(args.input)
    store = ChromaRAGStore(
        persist_dir=args.persist_dir,
        collection_name=args.collection,
        embedding_model=args.embedding_model,
    )
    indexed = store.index_documents(documents)
    _print_json(
        {
            "indexed": indexed,
            "collection": args.collection,
            "persist_dir": str(Path(args.persist_dir)),
            "embedding_model": args.embedding_model,
            "total_documents": store.count(),
        }
    )
    return 0


def command_evaluate(args: argparse.Namespace) -> int:
    result_path = Path(args.input)
    if not result_path.exists():
        _print_json({"error": f"Result file not found: {result_path}"})
        return 2

    try:
        result = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _print_json({"error": f"Could not read result JSON: {exc}"})
        return 2

    report = evaluate_result(result)
    _print_json(report)
    return 0 if report["passed"] else 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shamir",
        description="Local-first source-aware research toolkit.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    doctor = subparsers.add_parser("doctor", help="Inspect local SHAMIR prerequisites.")
    doctor.add_argument(
        "--strict",
        action="store_true",
        help="Fail unless embedding and generation models are installed.",
    )
    doctor.set_defaults(func=command_doctor)

    serve = subparsers.add_parser("serve", help="Start the local research interface.")
    serve.set_defaults(func=command_serve)

    analyze = subparsers.add_parser("analyze", help="Run one research analysis.")
    analyze.add_argument("query", help="Research question.")
    analyze.add_argument(
        "--results-dir", default=os.getenv("SHAMIR_RESULTS_DIR", "outputs")
    )
    analyze.set_defaults(func=command_analyze)

    build_rag = subparsers.add_parser(
        "build-rag", help="Index a JSONL corpus into ChromaDB."
    )
    build_rag.add_argument("--input", default="data/demo_corpus.jsonl")
    build_rag.add_argument(
        "--persist-dir", default=os.getenv("SHAMIR_VECTOR_DB", "data/vector_db")
    )
    build_rag.add_argument(
        "--collection", default=os.getenv("SHAMIR_COLLECTION", "shamir_sources")
    )
    build_rag.add_argument(
        "--embedding-model",
        default=os.getenv("SHAMIR_EMBEDDING_MODEL", "nomic-embed-text"),
    )
    build_rag.set_defaults(func=command_build_rag)

    evaluate = subparsers.add_parser(
        "evaluate",
        help="Audit citation-label integrity in a saved SHAMIR result.",
    )
    evaluate.add_argument("--input", default="outputs/analysis_results.json")
    evaluate.set_defaults(func=command_evaluate)
    return parser


def command_serve(_args: argparse.Namespace) -> int:
    from shamir.web import run

    run()
    return 0


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv()
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except Exception as exc:
        _print_json({"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
