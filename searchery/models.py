"""Lazy, thread-safe loading of the three small CPU models."""
import logging
import threading

from . import config

log = logging.getLogger(__name__)

_lock = threading.Lock()
_models = {}
_errors = {}


def _configure_torch():
    import torch

    torch.set_num_threads(config.NUM_THREADS)
    return torch


def _load_embedder():
    _configure_torch()
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(config.EMBED_MODEL, device="cpu")


def _load_reranker():
    from sentence_transformers import CrossEncoder

    torch = _configure_torch()
    # Passages are ~200 tokens, so 256 covers question + passage.
    model = CrossEncoder(config.RERANK_MODEL, device="cpu", max_length=256)
    if config.QUANTIZE:
        try:
            # In place: newer sentence-transformers won't take a swapped model.
            torch.ao.quantization.quantize_dynamic(
                model.model, {torch.nn.Linear}, dtype=torch.qint8, inplace=True
            )
            log.info("Re-ranker quantised to int8")
        except Exception as exc:
            log.warning("Re-ranker quantisation skipped: %s", exc)
    return model


class ExtractiveReader:
    """Find answer spans in passages with a SQuAD 2.0-style model.

    Does what the old ``question-answering`` pipeline did (removed in
    transformers 5), but scores all passages in a single batched forward
    pass and returns the "no answer" probability for each passage.
    """

    def __init__(self, model, tokenizer):
        self.model, self.tokenizer = model, tokenizer

    def __call__(self, question, contexts, top_k=3, max_answer_len=48, max_seq_len=384, stride=128):
        import torch

        enc = self.tokenizer(
            [question] * len(contexts), contexts,
            truncation="only_second", max_length=max_seq_len, stride=stride,
            return_overflowing_tokens=True, return_offsets_mapping=True,
            padding=True, return_tensors="pt",
        )
        sample_map = enc.pop("overflow_to_sample_mapping").tolist()
        offsets = enc.pop("offset_mapping").tolist()
        inputs = {k: v for k, v in enc.items() if k in ("input_ids", "attention_mask", "token_type_ids")}
        with torch.inference_mode():
            out = self.model(**inputs)
        start_p = torch.softmax(out.start_logits, dim=-1).numpy()
        end_p = torch.softmax(out.end_logits, dim=-1).numpy()

        spans = [[] for _ in contexts]
        null = [1.0 for _ in contexts]
        for f, sample in enumerate(sample_map):
            seq = enc.sequence_ids(f)
            ctx = [i for i, s in enumerate(seq) if s == 1]
            if not ctx:
                continue
            null[sample] = min(null[sample], float(start_p[f][0] * end_p[f][0]))
            starts = sorted(ctx, key=lambda i: -start_p[f][i])[:20]
            ends = sorted(ctx, key=lambda i: -end_p[f][i])[:20]
            for s in starts:
                for e in ends:
                    if e < s or e - s + 1 > max_answer_len:
                        continue
                    a, b = offsets[f][s][0], offsets[f][e][1]
                    spans[sample].append({
                        "answer": contexts[sample][a:b], "start": a, "end": b,
                        "score": float(start_p[f][s] * end_p[f][e]),
                    })

        results = []
        for sample, cands in enumerate(spans):
            best = {}
            for c in sorted(cands, key=lambda c: -c["score"]):
                best.setdefault((c["start"], c["end"]), c)
            preds = list(best.values())[:top_k]
            preds.append({"answer": "", "start": 0, "end": 0, "score": null[sample]})
            results.append(sorted(preds, key=lambda c: -c["score"]))
        return results


def _load_qa():
    torch = _configure_torch()
    from transformers import AutoModelForQuestionAnswering, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(config.QA_MODEL)
    model = AutoModelForQuestionAnswering.from_pretrained(config.QA_MODEL)
    model.eval()
    if config.QUANTIZE:
        try:
            model = torch.ao.quantization.quantize_dynamic(
                model, {torch.nn.Linear}, dtype=torch.qint8
            )
            log.info("QA model quantised to int8")
        except Exception as exc:  # unsupported CPU/backend: run in fp32
            log.warning("Quantisation skipped: %s", exc)
    return ExtractiveReader(model, tokenizer)


def _practice(name, model):
    """Run one tiny input through a fresh model.

    PyTorch sets up thread pools and memory on the first run, which can add
    seconds; doing it here keeps that cost off the first real question.
    """
    try:
        if name == "embedder":
            model.encode(["warm up"], show_progress_bar=False)
        elif name == "reranker":
            model.predict([("warm up", "warm up text")], show_progress_bar=False)
        elif name == "qa":
            model("What is this?", ["This is a warm up."])
    except Exception as exc:
        log.warning("Warm-up run for %s failed: %s", name, exc)


_LOADERS = {"embedder": _load_embedder, "reranker": _load_reranker, "qa": _load_qa}


def get(name):
    if name in _models:
        return _models[name]
    with _lock:
        if name not in _models:
            log.info("Loading %s model...", name)
            try:
                model = _LOADERS[name]()
                _practice(name, model)
                _models[name] = model
                _errors.pop(name, None)
            except Exception as exc:
                _errors[name] = str(exc)
                raise
            log.info("%s model ready", name)
    return _models[name]


def try_get(name):
    """Return the model, or ``None`` if it cannot be loaded (e.g. offline)."""
    try:
        return get(name)
    except Exception as exc:
        log.warning("%s unavailable: %s", name, exc)
        return None


def status():
    names = ["embedder", "qa"] + (["reranker"] if config.USE_RERANKER else [])
    return {
        name: "ready" if name in _models else ("error" if name in _errors else "loading")
        for name in names
    }


def warm_up():
    """Load every model in the background so the first query is fast."""

    def run():
        for name in ["embedder", "qa"] + (["reranker"] if config.USE_RERANKER else []):
            try_get(name)

    threading.Thread(target=run, name="model-warmup", daemon=True).start()
