# Run a real local SHAMIR research session

Requires Python 3.12+, Ollama running locally, and enough RAM for your chosen models.
Run from the repository root:

```bash
bash setup.sh
source venv/bin/activate
cp .env.example .env  # only when you have no existing .env
```

In `.env`, set `SHAMIR_ENABLE_RAG=1` and `SHAMIR_ENABLE_LLM=1`. Download the
configured embedding and generation models, then verify them:

```bash
ollama pull nomic-embed-text
ollama pull llama3.1
shamir doctor --strict
shamir build-rag --input data/demo_corpus.jsonl
shamir serve
```

Open http://127.0.0.1:5000. Ask “What does the demo corpus say about Torah?”
The bundled notes demonstrate the software; they are not a scholarly corpus.
Import your own authorized `.txt`, `.md`, or `.jsonl` files through the interface
(up to 5 MiB each), or index larger files with the CLI:

```bash
shamir build-rag --input /path/to/sources.jsonl
shamir analyze "What do the sources say about this passage?"
shamir evaluate --input outputs/analysis_results.json
```

JSONL records contain a string `text` and an optional object `metadata`. Preserve
book, passage, author, edition, license and provenance there. Long records become
overlapping chunks with source filename, record line and exact character offsets.
Repeat imports of identical chunks are idempotent. Imports add/update chunks;
they do not remove older revisions. Use a fresh `SHAMIR_COLLECTION` for a replacement
corpus or a different embedding model, then restart the server.

## Reading the result

- `complete`: all sections generated and citation labels checked. Semantic accuracy still needs human review.
- `needs_review`: citations are missing/invalid; uncited layers cannot feed the synthesis.
- `retrieval_only`: real sources retrieved, generation explicitly disabled.
- `no_sources`: no passages passed retrieval, so interpretation is withheld.
- `failed`: local generation did not complete; inspect warnings and model availability.

The UI shows the actual passages and metadata, and exports the complete research
bundle as JSON. Each run is saved separately; `analysis_results.json` is atomically
replaced as a convenience pointer to the latest run. Bundles include source-text
hashes, timestamps, model names and citation checks. Keep outputs private when the
corpus contains private information.

## Troubleshooting

`shamir doctor --strict` exits nonzero if either configured model is absent or the
Ollama service is unreachable. It checks installed model names, not answer quality.
The API health endpoint reports configuration and document count, not model liveness.
An enabled but unavailable retriever is reported in startup warnings.

`SHAMIR_MODEL_TIMEOUT` bounds each model request (180 seconds by default).
`SHAMIR_TOP_K` requests up to eight chunks. Generation uses an 8192-token context
and at most 512 output tokens per section. `SHAMIR_MAX_DISTANCE` filters cosine
distances (default 0.55); calibrate this against labeled questions from your corpus.
This filter is a relevance heuristic, not proof of factual support.

Use `SHAMIR_LLM_MODEL` to choose another installed Ollama chat model. A tiny model
can exercise the pipeline but may fail language, evidence and citation instructions.
Use a stronger model and measured examples before trusting research output.

The server binds to localhost and has no user authentication. It is intended for
single-user local research. Shared hosting requires a separate authentication and
deployment design. No model, corpus or answer is uploaded by SHAMIR's default local
configuration. Changing `OLLAMA_HOST` changes where model requests are sent.
