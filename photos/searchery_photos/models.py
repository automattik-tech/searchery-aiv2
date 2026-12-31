"""Lazy, thread-safe loading of the CLIP model."""
import logging
import threading

from . import config

log = logging.getLogger(__name__)

_lock = threading.Lock()
_model = None
_error = None


def get():
    """Return the CLIP model, loading it on first use."""
    global _model, _error
    if _model is not None:
        return _model
    with _lock:
        if _model is None:
            log.info("Loading CLIP (%s)...", config.CLIP_MODEL)
            try:
                import torch
                from PIL import Image
                from sentence_transformers import SentenceTransformer

                torch.set_num_threads(config.NUM_THREADS)
                model = SentenceTransformer(config.CLIP_MODEL, device="cpu")
                # A practice run: PyTorch's one-time setup happens here, not
                # on the first real search.
                model.encode([Image.new("RGB", (64, 64))], show_progress_bar=False)
                model.encode(["warm up"], show_progress_bar=False)
                _model, _error = model, None
            except Exception as exc:
                _error = str(exc)
                raise
            log.info("CLIP ready")
    return _model


def status():
    if _model is not None:
        return "ready"
    return "error" if _error else "loading"


def warm_up():
    def run():
        try:
            get()
        except Exception as exc:
            log.warning("CLIP unavailable: %s", exc)

    threading.Thread(target=run, name="clip-warmup", daemon=True).start()
