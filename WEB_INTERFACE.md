# SHAMIR research interface

Run `shamir serve` (or `python3 app.py` from a source checkout). Configure the
local models and index following [QUICK_START.md](QUICK_START.md).

The UI supports:

1. Importing authorized UTF-8 TXT, Markdown and JSONL source files.
2. Asking a question about the indexed corpus.
3. Reading four research layers and the synthesis with their real generation state.
4. Inspecting source passages, filenames, record lines and character offsets.
5. Exporting question, evidence, outputs, citation checks and run metadata as JSON.

All document and model output is rendered as text, never executable HTML.
Generation is withheld when no evidence passes retrieval. Layer citation failures
block synthesis, and model failures or truncated output are reported explicitly.
The interface reports configured generation separately from actual success.

The installed package includes `shamir/templates/index.html`,
`shamir/static/oracle.js`, and `shamir/static/oracle.css`, so it works outside a
Git checkout. The base installation does not download models automatically.

The server is for local single-user use; the default address is
http://127.0.0.1:5000. It does not provide accounts or shared-hosting authentication.
