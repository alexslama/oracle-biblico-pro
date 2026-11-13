#!/usr/bin/env python3
"""SHAMIR Flask web application."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from werkzeug.utils import secure_filename

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    # `.env` loading is convenient locally but not required for the core app.
    pass

from scripts.analysis_pipeline import BiblicalAnalysisPipeline
from shamir import __version__
from shamir.corpus import load_corpus

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
pipeline = BiblicalAnalysisPipeline(
    results_dir=os.getenv("SHAMIR_RESULTS_DIR", "outputs")
)


MAX_QUERY_LENGTH = int(os.getenv("SHAMIR_MAX_QUERY_LENGTH", "4000"))


@app.route("/")
def index():
    """Serve the main web interface."""
    return render_template("index.html", max_query_length=MAX_QUERY_LENGTH)


@app.route("/api/analyze", methods=["POST"])
def analyze():
    """Analyze a research question with the configured SHAMIR pipeline."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("query"), str):
        return jsonify(
            {"status": "error", "message": "Provide a JSON object with a text query"}
        ), 400
    query = data["query"].strip()

    if not query:
        return jsonify({"status": "error", "message": "Query is required"}), 400
    if len(query) > MAX_QUERY_LENGTH:
        return (
            jsonify(
                {
                    "status": "error",
                    "message": f"Query exceeds the {MAX_QUERY_LENGTH}-character limit",
                }
            ),
            400,
        )

    try:
        result = pipeline.analyze(query)
    except ValueError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except Exception:
        app.logger.exception("SHAMIR analysis failed")
        return (
            jsonify(
                {
                    "status": "error",
                    "message": "Analysis failed. Check server logs and local model configuration.",
                }
            ),
            500,
        )

    return jsonify({"status": "success", **result}), 200


@app.route("/api/results")
def get_results():
    """Retrieve the most recently persisted analysis result."""
    results_file = pipeline.results_dir / "analysis_results.json"
    if not results_file.exists():
        return jsonify({"status": "error", "message": "No results found"}), 404

    try:
        with results_file.open("r", encoding="utf-8") as handle:
            results = json.load(handle)
        return jsonify({"status": "success", "results": results}), 200
    except (OSError, json.JSONDecodeError):
        app.logger.exception("Failed to read persisted SHAMIR results")
        return jsonify(
            {"status": "error", "message": "Stored results could not be read"}
        ), 500


@app.route("/api/health")
def health():
    """Report service and optional local-AI component status."""
    return (
        jsonify(
            {
                "status": "healthy",
                "service": "SHAMIR",
                "version": __version__,
                "pipeline": pipeline.health(),
            }
        ),
        200,
    )


@app.errorhandler(413)
def too_large(_error):
    return jsonify(
        {"status": "error", "message": "Corpus exceeds the 5 MiB limit"}
    ), 413


@app.post("/api/corpus")
def import_corpus():
    # Browser mutations are same-origin; never enable global CORS on this local service.
    if request.headers.get("X-Shamir-Request") != "corpus-import":
        return jsonify(
            {"status": "error", "message": "Missing corpus import header"}
        ), 400
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"status": "error", "message": "Choose a corpus file"}), 400
    if pipeline.retriever is None:
        return jsonify(
            {
                "status": "error",
                "message": "Enable SHAMIR_ENABLE_RAG=1 and restart before importing",
            }
        ), 409
    name = secure_filename(upload.filename)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / (name or "corpus.txt")
            upload.save(path)
            documents = load_corpus(path, source_name=name)
        with pipeline._lock:
            indexed = pipeline.retriever.index_documents(documents)
            total = pipeline.retriever.count()
        return jsonify(
            {"status": "success", "indexed": indexed, "total_documents": total}
        )
    except (ValueError, UnicodeError) as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except Exception:
        app.logger.exception("Corpus import failed")
        return jsonify(
            {
                "status": "error",
                "message": "Indexing failed; check the embedding model and server logs",
            }
        ), 503


def run():
    debug = os.getenv("FLASK_DEBUG", "0").strip().lower() in {"1", "true", "yes", "on"}
    host = os.getenv("SHAMIR_HOST", "127.0.0.1")
    port = int(os.getenv("SHAMIR_PORT", "5000"))
    app.run(debug=debug, host=host, port=port)
