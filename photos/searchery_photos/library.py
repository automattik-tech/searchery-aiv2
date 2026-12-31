"""The photo library: finding photos, thumbnails, the CLIP index and search.

Indexing runs in a background thread, in small batches, so the app stays
usable and new photos appear as they are processed. Search works on
whatever has been indexed so far.
"""
import hashlib
import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from . import config, models

log = logging.getLogger(__name__)

try:  # iPhone photos (.heic); optional
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_SUPPORT = True
except ImportError:
    HEIF_SUPPORT = False

# Allow big panoramas, but still refuse absurd "decompression bomb" files.
Image.MAX_IMAGE_PIXELS = 250_000_000

EXIF_DATETIME_ORIGINAL = 36867
EXIF_DATETIME = 306
EXIF_MAKE, EXIF_MODEL = 271, 272
EXIF_IFD = 0x8769


def photo_id(path: Path) -> str:
    return hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:16]


def open_photo(path: Path, target=None):
    """Open a photo upright and in RGB.

    ``target`` lets JPEGs be decoded at reduced size, which is about 2.5x
    faster for phone-camera photos when only a thumbnail is needed.
    """
    img = Image.open(path)
    if target and img.format == "JPEG":
        img.draft("RGB", (target, target))
    img = ImageOps.exif_transpose(img)  # phones store rotation in EXIF
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        background = Image.new("RGB", img.size, (255, 255, 255))
        background.paste(img.convert("RGBA"), mask=img.convert("RGBA").split()[-1])
        return background
    return img.convert("RGB") if img.mode != "RGB" else img


def _exif_details(path: Path):
    """Date taken and camera, from EXIF when the photo has it."""
    taken, camera = None, None
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            raw = exif.get_ifd(EXIF_IFD).get(EXIF_DATETIME_ORIGINAL) or exif.get(EXIF_DATETIME)
            if raw:
                taken = datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S").isoformat()
            make = str(exif.get(EXIF_MAKE) or "").strip()
            model = str(exif.get(EXIF_MODEL) or "").strip()
            if model.lower().startswith(make.lower()):
                make = ""
            camera = " ".join(p for p in (make, model) if p) or None
    except Exception:
        pass
    return taken, camera


class PhotoLibrary:
    def __init__(self, upload_folder: Path, photo_folders, data_folder: Path):
        self.upload_folder = Path(upload_folder)
        self.photo_folders = [Path(p) for p in photo_folders]
        self.data_folder = Path(data_folder)
        self.thumb_folder = self.data_folder / "thumbs"
        for folder in (self.upload_folder, self.thumb_folder):
            folder.mkdir(parents=True, exist_ok=True)
        self._index_path = self.data_folder / "index.json"
        self._vector_path = self.data_folder / "vectors.npy"

        self._lock = threading.RLock()
        self.photos = []                                   # list of dicts
        self.vectors = np.zeros((0, 512), dtype=np.float32)
        self._positions = {}                               # id -> row
        self._scan_thread = None
        self._scan_again = False
        self.progress = {"running": False, "done": 0, "total": 0, "failed": 0}
        self._load()

    # ------------------------------------------------------------------ storage
    def _load(self):
        if not self._index_path.exists():
            return
        try:
            meta = json.loads(self._index_path.read_text())
            vectors = np.load(self._vector_path)
            if meta.get("model") != config.CLIP_MODEL or len(vectors) != len(meta["photos"]):
                log.info("Index made with another model or incomplete: rebuilding")
                return
            self.photos, self.vectors = meta["photos"], vectors.astype(np.float32)
            self._reposition()
        except Exception as exc:
            log.warning("Could not read the photo index (%s): rebuilding", exc)

    def _save(self):
        with self._lock:
            photos, vectors = self.photos, self.vectors
        tmp_index = self._index_path.with_suffix(".tmp")
        tmp_index.write_text(json.dumps({"model": config.CLIP_MODEL, "photos": photos}))
        tmp_vectors = self.data_folder / "vectors.tmp.npy"
        np.save(tmp_vectors, vectors)
        tmp_vectors.replace(self._vector_path)
        tmp_index.replace(self._index_path)

    def _reposition(self):
        self._positions = {p["id"]: i for i, p in enumerate(self.photos)}

    def _drop(self, ids):
        """Remove photos from the index (call with the lock held)."""
        ids = set(ids) & set(self._positions)
        if not ids:
            return
        keep = [i for i, p in enumerate(self.photos) if p["id"] not in ids]
        self.photos = [self.photos[i] for i in keep]
        self.vectors = self.vectors[keep]
        self._reposition()

    # ---------------------------------------------------------------- scanning
    def _discover(self):
        """Every supported photo in the upload folder and the photo folders."""
        found = {}
        skip = {self.data_folder.resolve()}
        roots = [(self.upload_folder, "upload")] + [(f, "folder") for f in self.photo_folders]
        for root, source in roots:
            if not root.is_dir():
                if source == "folder":
                    log.warning("Photo folder not found: %s", root)
                continue
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [
                    d for d in dirnames
                    if not d.startswith(".") and (Path(dirpath) / d).resolve() not in skip
                ]
                for name in filenames:
                    if name.startswith(".") or name.rsplit(".", 1)[-1].lower() not in config.IMAGE_EXTENSIONS:
                        continue
                    path = Path(dirpath) / name
                    try:
                        stat = path.stat()
                    except OSError:
                        continue
                    found[photo_id(path)] = (path, source, stat.st_size, stat.st_mtime)
        return found

    def scan(self):
        """Index new and changed photos in the background."""
        with self._lock:
            if self._scan_thread and self._scan_thread.is_alive():
                self._scan_again = True  # e.g. more uploads arrived mid-scan
                return
            self._scan_thread = threading.Thread(target=self._scan_loop, name="photo-scan", daemon=True)
            self._scan_thread.start()

    def _scan_loop(self):
        while True:
            try:
                self._scan_once()
            except Exception:
                log.exception("Photo scan failed")
            with self._lock:
                if not self._scan_again:
                    self.progress["running"] = False
                    return
                self._scan_again = False

    def _scan_once(self):
        found = self._discover()
        with self._lock:
            gone = [pid for pid in self._positions if pid not in found]
            self._drop(gone)
            known = {p["id"]: (p["size"], p["mtime"]) for p in self.photos}
        for pid in gone:
            (self.thumb_folder / f"{pid}.jpg").unlink(missing_ok=True)

        todo = [
            (pid, *info) for pid, info in found.items()
            if known.get(pid) != (info[2], info[3])
        ]
        todo.sort(key=lambda item: -item[4])  # newest files first
        self.progress = {"running": True, "done": 0, "total": len(todo), "failed": 0}
        if not todo:
            if gone:
                self._save()
            return

        model = models.get()
        last_save = time.time()
        for start in range(0, len(todo), config.BATCH_SIZE):
            batch, images = [], []
            for pid, path, source, size, mtime in todo[start:start + config.BATCH_SIZE]:
                try:
                    entry, thumb = self._prepare(pid, path, source, size, mtime)
                    batch.append(entry)
                    images.append(thumb)
                except Exception as exc:
                    log.warning("Skipping %s: %s", path, exc)
                    self.progress["failed"] += 1
            if batch:
                vectors = model.encode(images, batch_size=len(images), normalize_embeddings=True,
                                       convert_to_numpy=True, show_progress_bar=False).astype(np.float32)
                with self._lock:
                    self._drop([e["id"] for e in batch])  # changed files: replace
                    self.photos = self.photos + batch     # new list: searches keep a snapshot
                    self.vectors = np.vstack([self.vectors, vectors])
                    self._reposition()
            self.progress["done"] = min(len(todo), start + config.BATCH_SIZE)
            if time.time() - last_save > 20:
                self._save()
                last_save = time.time()
        self._save()
        log.info("Indexed %d photos (%d skipped)", len(todo) - self.progress["failed"], self.progress["failed"])

    def _prepare(self, pid, path, source, size, mtime):
        """Make the thumbnail and read the details of one photo."""
        img = open_photo(path, target=config.THUMB_SIZE * 2)
        with Image.open(path) as raw:
            full_w, full_h = raw.size
        if img.width < img.height and full_w > full_h:  # rotated by EXIF
            full_w, full_h = full_h, full_w
        img.thumbnail((config.THUMB_SIZE, config.THUMB_SIZE))
        img.save(self.thumb_folder / f"{pid}.jpg", "JPEG", quality=82)
        taken, camera = _exif_details(path)
        entry = {
            "id": pid,
            "path": str(path.resolve()),
            "name": path.name,
            "source": source,
            "size": size,
            "mtime": mtime,
            "width": full_w,
            "height": full_h,
            "taken": taken,
            "camera": camera,
            "added": time.time(),
        }
        return entry, img

    # ------------------------------------------------------------------ lookup
    def get(self, pid):
        with self._lock:
            pos = self._positions.get(pid)
            return self.photos[pos] if pos is not None else None

    def thumb_path(self, pid):
        return self.thumb_folder / f"{pid}.jpg"

    @staticmethod
    def summary(photo, score=None):
        date = photo["taken"] or datetime.fromtimestamp(photo["mtime"]).isoformat(timespec="seconds")
        out = {
            "id": photo["id"],
            "name": photo["name"],
            "width": photo["width"],
            "height": photo["height"],
            "date": date,
            "date_is_taken": bool(photo["taken"]),
            "camera": photo["camera"],
            "source": photo["source"],
            "size": photo["size"],
        }
        if score is not None:
            out["score"] = round(float(score), 4)
        return out

    def browse(self):
        with self._lock:
            photos = self.photos
        items = [self.summary(p) for p in photos]
        items.sort(key=lambda p: p["date"], reverse=True)
        return items

    def delete(self, pid):
        """Delete an uploaded photo. Photos in your own folders are never deleted."""
        photo = self.get(pid)
        if photo is None:
            return False, "Photo not found"
        if photo["source"] != "upload":
            return False, "Only uploaded photos can be deleted here; this one is in your own folder"
        Path(photo["path"]).unlink(missing_ok=True)
        self.thumb_path(pid).unlink(missing_ok=True)
        with self._lock:
            self._drop([pid])
        self._save()
        return True, None

    # ------------------------------------------------------------------ search
    def _ranked(self, scores, photos, cutoff, limit, exclude=None, min_strong=0):
        order = np.argsort(-scores)
        results, strong = [], 0
        for i in order:
            if photos[i]["id"] == exclude:
                continue
            results.append(self.summary(photos[i], scores[i]))
            if scores[i] >= cutoff:
                strong += 1
            if len(results) >= limit:
                break
        return results, max(strong, min(min_strong, len(results)))

    def search(self, query, limit=300):
        """Photos matching a description, best first.

        ``strong`` counts the confident matches; the rest are possible
        matches the page keeps behind a "show more" button.
        """
        started = time.time()
        with self._lock:
            photos, vectors = self.photos, self.vectors
        if not photos:
            return {"query": query, "results": [], "strong": 0, "elapsed": 0}
        text = models.get().encode([query], normalize_embeddings=True, convert_to_numpy=True,
                                   show_progress_bar=False)[0]
        scores = vectors @ text.astype(np.float32)
        cutoff = max(config.MIN_TEXT_SCORE, float(scores.max()) - config.TEXT_SCORE_WINDOW)
        results, strong = self._ranked(scores, photos, cutoff, limit)
        results = results[:strong + config.MAX_WEAK_RESULTS]
        return {"query": query, "results": results, "strong": strong,
                "elapsed": round(time.time() - started, 3)}

    def similar(self, pid, limit=120):
        """Photos that look like the given one."""
        with self._lock:
            photos, vectors = self.photos, self.vectors
            pos = self._positions.get(pid)
        if pos is None:
            return None
        scores = vectors @ vectors[pos]
        results, strong = self._ranked(scores, photos, config.MIN_SIMILAR_SCORE, limit,
                                       exclude=pid, min_strong=12)
        results = results[:strong + config.MAX_WEAK_RESULTS]
        return {"photo": self.summary(photos[pos]), "results": results, "strong": strong}

    # ------------------------------------------------------------------ status
    def status(self):
        with self._lock:
            count = len(self.photos)
        return {
            "photos": count,
            "indexing": dict(self.progress),
            "model": models.status(),
            "folders": [str(f) for f in self.photo_folders],
            "heic": HEIF_SUPPORT,
        }
