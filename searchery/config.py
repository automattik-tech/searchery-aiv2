"""Runtime settings for Searchery AI.

Every value can be overridden with an environment variable, so the same code
runs on a Raspberry Pi-class box and on a workstation.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env(name, default, cast=str):
    value = os.getenv(name)
    if value is None or value == "":
        return default
    if cast is bool:
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return cast(value)


UPLOAD_FOLDER = Path(_env("SEARCHERY_UPLOAD_FOLDER", str(BASE_DIR / "uploaded_files")))
DATA_FOLDER = Path(_env("SEARCHERY_DATA_FOLDER", str(BASE_DIR / "data")))
MAX_UPLOAD_MB = _env("SEARCHERY_MAX_UPLOAD_MB", 50, int)
# Folders searched in place, never copied or changed. Separate several with
# ":" (Mac/Linux) or ";" (Windows). Subfolders are included.
WATCH_FOLDERS = [Path(p).expanduser() for p in _env("SEARCHERY_FOLDERS", "").split(os.pathsep) if p.strip()]
# How often (seconds) to look for new or changed files. 0 = only at startup.
RESCAN_SECONDS = _env("SEARCHERY_RESCAN_SECONDS", 60, int)

# --- Models (all CPU friendly) -------------------------------------------
# ~22M params, 384-dim vectors, fast on CPU.
EMBED_MODEL = _env("SEARCHERY_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
# ~22M params cross-encoder: re-scores the best candidates far more accurately
# than vector similarity alone. Set SEARCHERY_RERANK=0 to skip it.
RERANK_MODEL = _env("SEARCHERY_RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
USE_RERANKER = _env("SEARCHERY_RERANK", True, bool)
# Distilled RoBERTa trained on SQuAD 2.0: about 2x faster than roberta-base
# with nearly the same accuracy, and it knows when there is no answer.
QA_MODEL = _env("SEARCHERY_QA_MODEL", "deepset/tinyroberta-squad2")
# int8 dynamic quantisation of the QA model's linear layers: smaller and
# faster on CPU at a tiny accuracy cost.
QUANTIZE = _env("SEARCHERY_QUANTIZE", True, bool)
NUM_THREADS = _env("SEARCHERY_THREADS", max(1, (os.cpu_count() or 2) - 1), int)

# --- Chunking -------------------------------------------------------------
CHUNK_CHARS = _env("SEARCHERY_CHUNK_CHARS", 900, int)
CHUNK_OVERLAP = _env("SEARCHERY_CHUNK_OVERLAP", 150, int)

# --- Retrieval / QA -------------------------------------------------------
CANDIDATES = _env("SEARCHERY_CANDIDATES", 16, int)    # passages the re-ranker scores
QA_PASSAGES = _env("SEARCHERY_QA_PASSAGES", 5, int)   # passages read by the QA model
MIN_ANSWER_SCORE = _env("SEARCHERY_MIN_ANSWER_SCORE", 0.05, float)

ALLOWED_EXTENSIONS = {"pdf", "docx", "txt", "md", "csv", "html", "htm", "png", "jpg", "jpeg"}
