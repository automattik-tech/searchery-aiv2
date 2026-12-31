# Searchery Photos

Find any photo by describing it: "dog on the beach", "birthday cake", "snowy mountains". You don't need tags or captions. It runs entirely on your computer's CPU, and your photos never leave it.

![Search](docs/search.jpg)

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
python app.py            # open http://127.0.0.1:5001
```

The first start downloads the CLIP model (about 600 MB). After that it works offline.

### Search photos you already have, without copying them

```bash
SEARCHERY_PHOTO_FOLDERS=~/Pictures python app.py
```

Separate several folders with `:` on Mac/Linux or `;` on Windows. Subfolders are included. These photos are only read: the app never changes, moves or deletes them. Photos you add with the **Add photos** button are copied into `uploaded_photos/`.

## What it does

- **Search by description.** Confident matches are shown first. Weaker ones sit behind a "Show more possible matches" button, so a search for something you don't have says so instead of showing random photos.
- **Find similar photos** from any photo in the viewer.
- **Browse by month**, using the date each photo was taken (from the camera's EXIF data, or the file date).
- **A full-screen viewer** with arrow-key navigation, date taken, camera and size.
- **Drag and drop** photos anywhere on the page.
- **Formats:** JPEG, PNG, WebP, GIF, BMP, TIFF and iPhone HEIC. Sideways phone photos are shown upright.

## How it works

[CLIP](https://openai.com/research/clip) (ViT-B/32, about 150M parameters) turns both photos and text into vectors in the same space. A description and a photo of the same thing end up close together.

- **Indexing:** each photo is opened at reduced size, given a thumbnail, and encoded once. That's about 0.1 s per photo on one CPU thread, so roughly 15–20 minutes for 10,000 photos on a weak laptop. It runs in the background, and photos appear as they're processed.
- **Searching:** your words are encoded (about 30 ms) and compared with every photo vector.

On a 200-photo test set with 10 categories, natural searches such as "someone holding a fish" and "cutting wood with a power tool" got all 10 of their top 10 results right.

## Configuration (environment variables)

| Variable | Default | Notes |
|---|---|---|
| `SEARCHERY_PHOTO_FOLDERS` | – | Folders to index in place |
| `SEARCHERY_PHOTOS_MIN_SCORE` | `0.235` | Raise for stricter searches, lower to see more |
| `SEARCHERY_THREADS` | CPU count − 1 | |
| `SEARCHERY_PHOTOS_MAX_UPLOAD_MB` | `500` | Per upload request |
| `HOST` / `PORT` | `127.0.0.1` / `5001` | Runs next to Searchery AI (port 5000) |

## Limits

- CLIP isn't good at reading text in photos, so "receipt from Walmart" finds receipts but won't match the store name.
- It doesn't recognise specific people. "Mom at the beach" finds beach photos with people, not your mom.
- Searches work best in English.
