"""Runtime settings for Searchery Photos. Every value can be set with an
environment variable."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env(name, default, cast=str):
    value = os.getenv(name)
    if value is None or value == "":
        return default
    return cast(value)


# Photos you upload are copied here.
UPLOAD_FOLDER = Path(_env("SEARCHERY_PHOTOS_UPLOAD_FOLDER", str(BASE_DIR / "uploaded_photos")))
# Existing photo folders to index in place, never copied or changed.
# Separate several with ":" (Mac/Linux) or ";" (Windows), e.g.
#   SEARCHERY_PHOTO_FOLDERS="~/Pictures:/media/usb/DCIM"
PHOTO_FOLDERS = [
    Path(p).expanduser() for p in _env("SEARCHERY_PHOTO_FOLDERS", "").split(os.pathsep) if p.strip()
]
DATA_FOLDER = Path(_env("SEARCHERY_PHOTOS_DATA_FOLDER", str(BASE_DIR / "data")))
MAX_UPLOAD_MB = _env("SEARCHERY_PHOTOS_MAX_UPLOAD_MB", 500, int)

# CLIP ViT-B/32: ~150M parameters, reads both photos and text. About 80 ms
# per photo on one CPU thread to index, 30 ms per search.
CLIP_MODEL = _env("SEARCHERY_PHOTOS_MODEL", "sentence-transformers/clip-ViT-B-32")
NUM_THREADS = _env("SEARCHERY_THREADS", max(1, (os.cpu_count() or 2) - 1), int)
BATCH_SIZE = _env("SEARCHERY_PHOTOS_BATCH", 16, int)

THUMB_SIZE = 480  # longest side of grid thumbnails, in pixels

# Search cut-offs, tuned on a labelled test set. CLIP similarity between a
# description and a matching photo is usually 0.25-0.33; unrelated photos
# sit around 0.18-0.24. Results under the cut-off are kept behind a
# "show more" button rather than thrown away.
MIN_TEXT_SCORE = _env("SEARCHERY_PHOTOS_MIN_SCORE", 0.235, float)
TEXT_SCORE_WINDOW = 0.04   # also keep only results within this of the best
MIN_SIMILAR_SCORE = 0.62   # photo-to-photo: same subject is usually 0.6+
MAX_WEAK_RESULTS = 60      # how many "possible matches" to offer after the strong ones

IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff", "heic", "heif"}
