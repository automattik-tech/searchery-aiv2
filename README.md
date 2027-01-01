# Searchery AI

Upload your documents, search them by meaning, and ask questions about them. Every answer comes with its source. Everything runs locally on the CPU, so you don't need a GPU.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu   # small CPU-only build
pip install -r requirements.txt
python app.py            # open http://127.0.0.1:5000
```

The first run downloads about 400 MB of models from Hugging Face. After that it works offline.
Files go in `uploaded_files/` and the index lives in `data/`. If you drop files into `uploaded_files/` yourself, they're indexed at the next start.


## Desktop app (Linux and Windows)

Searchery Desktop puts document search and [Searchery Photos](https://github.com/automattik-tech/searchery-photos) in one app with its own window, and keeps chosen folders searchable automatically. See [desktop/README.md](desktop/README.md).

## How question answering works

| Step | What happens | Model (CPU) |
|---|---|---|
| 1. Chunking | Each document is split into overlapping passages of about 900 characters, cut at sentence boundaries. PDFs keep their page numbers. | – |
| 2. Hybrid retrieval | Vector similarity and BM25 keyword scores are combined with reciprocal-rank fusion. | `all-MiniLM-L6-v2` (22M) |
| 3. Re-ranking | A cross-encoder reads the question and each of the 16 best candidate passages together. | `ms-marco-MiniLM-L-6-v2` (22M, int8) |
| 4. Reading | Extractive QA runs on each of the top 5 passages separately. It can also say there's no answer. | `tinyroberta-squad2` (82M, int8) |
| 5. Fusion | Each answer's score is its QA confidence weighted by passage relevance. Duplicate answers are merged, and agreement between passages raises the score. | – |

What changed from the original `app.py`:
- Whole documents are no longer embedded as one vector. MiniLM only reads the first ~256 tokens, so most of each file used to be invisible.
- Answers no longer come from one long glued-together context, which the QA model cut short. The old loop also ran the same QA call three times, and it credited every answer to the first document.
- The index is updated incrementally and saved to disk, so it isn't re-encoded on every upload or at startup.
- Security fixes: path traversal in delete, XSS in snippets, and the broken favicon route.

## Speed

On a Bible-sized library (about 800,000 words), a question takes about 0.3 s on 3 CPU threads, or 0.6 s on one.
- Models load while the library is indexing, and each gets a practice run, so the first question isn't slow.
- Questions keep working during indexing, using whatever has been indexed so far.
- Keyword search uses an inverted index, so its cost doesn't grow with library size.
- Repeated questions are answered from memory until the library changes.
- Hover over an answer's time to see how long each step took: search, re-rank and read.

## Configuration (environment variables)

| Variable | Default | Notes |
|---|---|---|
| `SEARCHERY_QA_MODEL` | `deepset/tinyroberta-squad2` | Use `deepset/roberta-base-squad2` for slightly better answers at about 2× the cost |
| `SEARCHERY_RERANK` | `1` | Set to `0` on very slow machines |
| `SEARCHERY_QUANTIZE` | `1` | int8 re-ranker and QA model |
| `SEARCHERY_CANDIDATES` | `16` | Passages the re-ranker scores: the slowest step. Lower is faster |
| `SEARCHERY_QA_PASSAGES` | `5` | Fewer passages give faster answers |
| `SEARCHERY_THREADS` | CPU count − 1 | |
| `SEARCHERY_MAX_UPLOAD_MB` | `50` | |
| `HOST` / `PORT` | `127.0.0.1` / `5000` | |

OCR for PNG/JPG is optional. To turn it on, install Tesseract, then run `pip install pytesseract pillow`.

## API

- `GET /api/documents` returns the document list. `POST /api/documents` uploads files (multipart `files`). `DELETE /api/documents/<name>` removes one.
- `POST /api/search` takes `{"query": "...", "limit": 10}`.
- `POST /api/ask` takes `{"question": "..."}`.
- `GET /api/status` reports whether the models are loaded and how many documents are indexed.

## Screenshots

![Ask mode](docs/ask.png)
![Search mode](docs/search.png)
