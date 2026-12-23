"""Indexing, hybrid retrieval and question answering.

Pipeline for a question:

1. **Hybrid retrieval** over passages: dense vectors (MiniLM) and BM25
   keyword scores, merged with reciprocal-rank fusion. Dense search finds
   paraphrases; BM25 finds exact names, codes and numbers that small
   embedding models miss.
2. **Re-ranking** of the candidate pool with a small cross-encoder, which
   reads the question and the passage together.
3. **Extractive QA** on each of the best passages separately (instead of one
   giant concatenated context, which the QA model truncates), with SQuAD 2.0
   "no answer" detection.
4. **Answer fusion**: answers are scored by QA confidence weighted by
   passage relevance, duplicates are merged, and each answer keeps its exact
   source document, page and surrounding sentence.
"""
import hashlib
import json
import logging
import math
import re
import threading
import time
from collections import Counter, OrderedDict
from pathlib import Path

import numpy as np

from . import config, models
from .chunking import chunk_text, split_sentences
from .extract import EXTRACT_VERSION, extract

log = logging.getLogger(__name__)

_TOKEN = re.compile(r"[a-z0-9]+(?:['.][a-z0-9]+)*")
STOPWORDS = set(
    """a an and are as at be but by can could did do does for from had has have how i if in
    into is it its me my no not of on or our she he so than that the their them then there
    these they this to was we were what when where which who whom why will with would you
    your about after all also any been before being between both each few more most other
    out over same some such through under until up very s t just own off again further once
    here should now""".split()
)


MIN_RELEVANCE = 0.15


def _answer_key(text):
    """'The Oslo transit authority.' and 'Oslo transit authority' are one answer."""
    key = re.sub(r"\W+", " ", text.lower()).strip()
    return re.sub(r"^(the|a|an) ", "", key)


def tokenize(text):
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS]


def _sigmoid(x):
    return 1.0 / (1.0 + math.exp(-float(x)))


class BM25:
    """Keyword scoring with an inverted index.

    Each word maps to the passages that contain it, so a query only touches
    those passages instead of looping over the whole library.
    """

    def __init__(self, documents, k1=1.5, b=0.75):
        self.k1, self.n = k1, len(documents)
        vocab, term_ids, doc_ids, freqs = {}, [], [], []
        lengths = np.zeros(self.n, dtype=np.float32)
        for i, doc in enumerate(documents):
            tf = Counter(tokenize(doc))
            lengths[i] = sum(tf.values())
            term_ids.extend(vocab.setdefault(t, len(vocab)) for t in tf)
            freqs.extend(tf.values())
            doc_ids.extend([i] * len(tf))
        # Group (term, passage, count) triples by term into flat arrays;
        # a term's postings are then one slice.
        term_ids = np.array(term_ids, dtype=np.int32)
        order = np.argsort(term_ids, kind="stable")
        self.doc_ids = np.array(doc_ids, dtype=np.int32)[order]
        self.freqs = np.array(freqs, dtype=np.float32)[order]
        df = np.bincount(term_ids, minlength=len(vocab))
        self.offsets = np.concatenate([[0], np.cumsum(df)])
        self.vocab = vocab
        self.idf = np.log(1 + (self.n - df + 0.5) / (df + 0.5)).astype(np.float32)
        avg_len = float(lengths.mean()) if self.n else 0.0
        self.norm = k1 * (1 - b + b * lengths / avg_len) if avg_len else lengths

    def scores(self, query):
        out = np.zeros(self.n, dtype=np.float32)
        for term in set(tokenize(query)):
            t = self.vocab.get(term)
            if t is None:
                continue
            lo, hi = self.offsets[t], self.offsets[t + 1]
            ids, freqs = self.doc_ids[lo:hi], self.freqs[lo:hi]
            out[ids] += self.idf[t] * freqs * (self.k1 + 1) / (freqs + self.norm[ids])
        return out


def _fingerprint(path: Path):
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class SearchEngine:
    def __init__(self, upload_folder: Path, data_folder: Path):
        self.upload_folder = Path(upload_folder)
        self.data_folder = Path(data_folder)
        self.upload_folder.mkdir(parents=True, exist_ok=True)
        self.data_folder.mkdir(parents=True, exist_ok=True)
        self._meta_path = self.data_folder / "index.json"
        self._vec_path = self.data_folder / "embeddings.npy"
        self._lock = threading.RLock()

        self.docs = {}      # filename -> metadata
        self.chunks = []    # [{"doc", "page", "text"}]
        self.vectors = np.zeros((0, 0), dtype=np.float32)
        self._bm25 = None
        self._version = 0               # bumped on every change; keys the cache
        self._cache = OrderedDict()     # recent questions -> results
        self._load()

    # ------------------------------------------------------------------ storage
    def _load(self):
        if not self._meta_path.exists():
            return
        try:
            meta = json.loads(self._meta_path.read_text())
            vectors = np.load(self._vec_path) if self._vec_path.exists() else None
            if meta.get("embed_model") != config.EMBED_MODEL:
                log.info("Embedding model changed: rebuilding the index")
                return
            if meta.get("extract_version") != EXTRACT_VERSION:
                log.info("Text extraction improved: re-reading all documents")
                return
            if vectors is None or len(vectors) != len(meta["chunks"]):
                log.warning("Index files out of step: rebuilding")
                return
            self.docs, self.chunks, self.vectors = meta["docs"], meta["chunks"], vectors
            self._bm25 = None
        except Exception as exc:
            log.warning("Could not read the index (%s): rebuilding", exc)

    def _save(self):
        meta = {"embed_model": config.EMBED_MODEL, "extract_version": EXTRACT_VERSION, "docs": self.docs, "chunks": self.chunks}
        tmp_meta = self._meta_path.with_suffix(".json.tmp")
        tmp_meta.write_text(json.dumps(meta))
        with open(self._vec_path.with_suffix(".tmp"), "wb") as fh:
            np.save(fh, self.vectors)
        tmp_meta.replace(self._meta_path)
        self._vec_path.with_suffix(".tmp").replace(self._vec_path)

    def _bm25_index(self):
        if self._bm25 is None:
            self._bm25 = BM25([c["text"] for c in self.chunks])
        return self._bm25

    # ----------------------------------------------------------------- indexing
    def sync(self):
        """Index new or changed files in the upload folder; drop missing ones.

        Files are read and embedded without holding the lock, so search and
        questions keep working (on what is indexed so far) during a long
        re-index of a big library.
        """
        on_disk = {
            p.name: p for p in self.upload_folder.iterdir()
            if p.is_file() and p.suffix.lower().lstrip(".") in config.ALLOWED_EXTENSIONS
        }
        with self._lock:
            for name in list(self.docs):
                if name not in on_disk:
                    self._remove(name)
            known = {name: doc.get("sha1") for name, doc in self.docs.items()}
        for name, path in sorted(on_disk.items()):
            try:
                if known.get(name) != _fingerprint(path):
                    self.add(path, save=False)
            except Exception as exc:
                log.warning("Could not index %s: %s", name, exc)
        with self._lock:
            self._save()
            self._bm25_index()

    def add(self, path: Path, save=True):
        path = Path(path)
        sections = extract(path)
        new_chunks = []
        for text, page in sections:
            for piece in chunk_text(text, config.CHUNK_CHARS, config.CHUNK_OVERLAP):
                new_chunks.append({"doc": path.name, "page": page, "text": piece})

        vectors = None
        if new_chunks:
            embedder = models.get("embedder")
            vectors = embedder.encode(
                [c["text"] for c in new_chunks],
                batch_size=32,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            ).astype(np.float32)

        with self._lock:
            self._remove(path.name)
            if vectors is not None:
                self.vectors = vectors if self.vectors.size == 0 else np.vstack([self.vectors, vectors])
                # A new list, so a search running right now keeps a
                # consistent snapshot of the old one.
                self.chunks = self.chunks + new_chunks
            pages = sorted({p for _, p in sections if p})
            self.docs[path.name] = {
                "name": path.name,
                "type": path.suffix.lower().lstrip("."),
                "size": path.stat().st_size,
                "sha1": _fingerprint(path),
                "chunks": len(new_chunks),
                "pages": pages[-1] if pages else None,
                "words": sum(len(c["text"].split()) for c in new_chunks),
                "added": time.time(),
                "searchable": bool(new_chunks),
            }
            self._changed()
            if save:
                self._save()
                self._bm25_index()  # build now, not on the next question
            return self.docs[path.name]

    def _remove(self, name):
        if name not in self.docs:
            return
        keep = [i for i, c in enumerate(self.chunks) if c["doc"] != name]
        self.chunks = [self.chunks[i] for i in keep]
        self.vectors = self.vectors[keep] if len(keep) else np.zeros((0, 0), dtype=np.float32)
        del self.docs[name]
        self._changed()

    def remove(self, name):
        with self._lock:
            self._remove(name)
            self._save()
            self._bm25_index()

    def _changed(self):
        self._bm25 = None
        self._version += 1
        self._cache.clear()

    def _cached(self, key, compute):
        """Answer repeated queries instantly until the library changes."""
        with self._lock:
            key = (self._version,) + key
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key], True
        result = compute()
        with self._lock:
            if key[0] == self._version:
                self._cache[key] = result
                while len(self._cache) > 64:
                    self._cache.popitem(last=False)
        return result, False

    def list_documents(self):
        with self._lock:
            return sorted(self.docs.values(), key=lambda d: d["added"], reverse=True)

    # ---------------------------------------------------------------- retrieval
    def _retrieve(self, query, pool=None, timings=None):
        """Return ``[(passage, relevance 0..1)]`` best first."""
        pool = pool or config.CANDIDATES
        timings = {} if timings is None else timings
        started = time.time()
        with self._lock:
            if not self.chunks:
                return []
            chunks, vectors, bm25 = self.chunks, self.vectors, self._bm25_index()

        rrf = np.zeros(len(chunks), dtype=np.float32)
        dense = None
        embedder = models.try_get("embedder")
        if embedder is not None and vectors.size:
            q = embedder.encode([query], normalize_embeddings=True, convert_to_numpy=True)[0]
            dense = vectors @ q.astype(np.float32)
            for rank, idx in enumerate(np.argsort(-dense)[: pool * 2]):
                rrf[idx] += 1.0 / (60 + rank)
        keyword = bm25.scores(query)
        if keyword.max() > 0:
            ranked = [i for i in np.argsort(-keyword)[: pool * 2] if keyword[i] > 0]
            for rank, idx in enumerate(ranked):
                rrf[idx] += 1.0 / (60 + rank)

        candidates = [int(i) for i in np.argsort(-rrf)[:pool] if rrf[i] > 0]
        timings["search"] = round(time.time() - started, 3)
        if not candidates:
            return []
        started = time.time()

        reranker = models.try_get("reranker") if config.USE_RERANKER else None
        if reranker is not None:
            logits = reranker.predict(
                [(query, chunks[i]["text"]) for i in candidates],
                batch_size=16,
                show_progress_bar=False,
            )
            # ms-marco logits are harsh (a clear keyword match can sit near
            # -3); a shifted, softened sigmoid gives a readable 0..1 scale.
            scored = [(i, _sigmoid((s + 2) / 3)) for i, s in zip(candidates, logits)]
        elif dense is not None:
            scored = [(i, float(max(dense[i], 0.0))) for i in candidates]
        else:
            top = float(keyword.max()) or 1.0
            scored = [(i, float(keyword[i]) / top) for i in candidates]
        timings["rerank"] = round(time.time() - started, 3)
        scored.sort(key=lambda x: x[1], reverse=True)
        return [(chunks[i], score) for i, score in scored]

    def search(self, query, limit=10):
        """Document search: best passage per document."""
        return self._cached(("search", query, limit), lambda: self._search(query, limit))[0]

    def _search(self, query, limit):
        terms = sorted(set(tokenize(query)), key=len, reverse=True)
        results, seen = [], {}
        for chunk, score in self._retrieve(query, pool=max(config.CANDIDATES, limit * 3)):
            if results and score < MIN_RELEVANCE:
                break  # everything after this is noise
            name = chunk["doc"]
            if name in seen:
                results[seen[name]]["matches"] += 1
                continue
            seen[name] = len(results)
            results.append({
                "document": name,
                "type": self.docs.get(name, {}).get("type"),
                "page": chunk["page"],
                "score": round(score, 4),
                "snippet": _best_snippet(chunk["text"], terms),
                "matches": 1,
            })
            if len(results) >= limit:
                break
        return {"query": query, "terms": terms, "results": results}

    # -------------------------------------------------------------------- Q & A
    def ask(self, question, max_answers=3):
        started = time.time()
        result, hit = self._cached(("ask", question, max_answers),
                                   lambda: self._ask(question, max_answers))
        result = dict(result, cached=hit)
        result["elapsed"] = round(time.time() - started, 2)
        log.info("ask %.2fs %s", result["elapsed"],
                 "(cached)" if result["cached"] else result["timings"])
        return result

    def _ask(self, question, max_answers):
        started = time.time()
        timings = {}
        retrieved = self._retrieve(question, timings=timings)
        passages = [p for p in retrieved[: config.QA_PASSAGES] if p[1] >= MIN_RELEVANCE] or retrieved[:1]
        sources = [self._passage(chunk, score) for chunk, score in passages]

        def done(answers):
            return {"question": question, "answers": answers, "sources": sources,
                    "timings": timings, "elapsed": round(time.time() - started, 2)}

        qa = models.try_get("qa")
        if qa is None or not passages:
            return done([])

        read_started = time.time()
        contexts = [chunk["text"] for chunk, _ in passages]
        raw = qa(question, contexts, top_k=3, max_answer_len=48, max_seq_len=384, stride=128)
        timings["read"] = round(time.time() - read_started, 3)

        merged = {}
        for (chunk, relevance), predictions in zip(passages, raw):
            null_score = max((p["score"] for p in predictions if not p["answer"].strip()), default=0.0)
            for p in predictions:
                text = p["answer"].strip().strip(",;:")
                if not text or p["score"] < null_score or p["score"] < config.MIN_ANSWER_SCORE:
                    continue
                # Confidence is mostly the reader's, tempered by how relevant
                # the passage it came from is.
                combined = p["score"] * (0.4 + 0.6 * relevance)
                key = _answer_key(text)
                entry = merged.get(key)
                if entry is None or combined > entry["confidence"]:
                    support = entry["support"] if entry else 0
                    merged[key] = {
                        "answer": text,
                        "confidence": combined,
                        "document": chunk["doc"],
                        "page": chunk["page"],
                        **_context(chunk["text"], p["start"], p["end"]),
                        "support": support,
                    }
                merged[key]["support"] += 1

        answers = []
        for a in merged.values():
            # Several passages agreeing on the same answer is a strong signal.
            a["confidence"] = round(min(1.0, a["confidence"] * (1 + 0.15 * (a["support"] - 1))), 4)
            answers.append(a)
        answers.sort(key=lambda a: a["confidence"], reverse=True)
        return done(answers[:max_answers])

    def _passage(self, chunk, score):
        return {"document": chunk["doc"], "page": chunk["page"],
                "score": round(score, 4), "text": chunk["text"]}


# ------------------------------------------------------------------- helpers
def _best_snippet(text, terms, width=320):
    """Pick the sentence window with the most query-term hits."""
    if len(text) <= width:
        return text
    sentences = split_sentences(text) or [text]
    best, best_hits = 0, -1
    for i, sentence in enumerate(sentences):
        lower = sentence.lower()
        hits = sum(lower.count(t) for t in terms)
        if hits > best_hits:
            best, best_hits = i, hits
    snippet = sentences[best]
    j = best + 1
    while j < len(sentences) and len(snippet) + len(sentences[j]) < width:
        snippet += " " + sentences[j]
        j += 1
    if len(snippet) > width:
        snippet = snippet[:width].rsplit(" ", 1)[0]
        j = len(sentences) + 1  # force trailing ellipsis
    prefix = "… " if best > 0 else ""
    suffix = " …" if j <= len(sentences) - 1 or j > len(sentences) else ""
    return prefix + snippet + suffix


def _context(text, start, end, radius=200):
    """Return the text around an answer, cut at word boundaries."""
    before = text[max(0, start - radius):start]
    after = text[end:end + radius]
    if start - radius > 0:
        before = "… " + before.split(" ", 1)[-1]
    if end + radius < len(text):
        after = after.rsplit(" ", 1)[0] + " …"
    return {"before": before, "highlight": text[start:end], "after": after}
