"""Searchery Photos: find your photos by describing them."""
import io
import logging
import os

from flask import Flask, abort, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename

from searchery_photos import config, models
from searchery_photos.library import PhotoLibrary, open_photo

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("searchery-photos")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024

library = PhotoLibrary(config.UPLOAD_FOLDER, config.PHOTO_FOLDERS, config.DATA_FOLDER)
BROWSER_FORMATS = {"jpg", "jpeg", "png", "webp", "gif", "bmp"}


def _photo_or_404(pid):
    photo = library.get(pid)
    if photo is None:
        abort(404)
    return photo


# --------------------------------------------------------------------- pages
@app.route("/")
def index():
    return render_template("index.html", extensions=sorted(config.IMAGE_EXTENSIONS),
                           max_mb=config.MAX_UPLOAD_MB)


@app.route("/thumb/<pid>")
def thumb(pid):
    _photo_or_404(pid)
    path = library.thumb_path(pid)
    if not path.exists():
        abort(404)
    response = send_file(path, mimetype="image/jpeg", max_age=86400)
    return response


@app.route("/photo/<pid>")
def photo(pid):
    """The original file; formats browsers can't show (HEIC, TIFF) as JPEG."""
    entry = _photo_or_404(pid)
    ext = entry["name"].rsplit(".", 1)[-1].lower()
    download = request.args.get("download") == "1"
    if ext in BROWSER_FORMATS or download:
        return send_file(entry["path"], as_attachment=download, download_name=entry["name"])
    buffer = io.BytesIO()
    open_photo(entry["path"]).save(buffer, "JPEG", quality=90)
    buffer.seek(0)
    return send_file(buffer, mimetype="image/jpeg")


@app.route("/favicon.ico")
def favicon():
    return send_file(os.path.join(app.static_folder, "img", "favicon.svg"), mimetype="image/svg+xml")


# ----------------------------------------------------------------------- API
@app.route("/api/status")
def status():
    return jsonify(library.status())


@app.route("/api/photos", methods=["GET"])
def list_photos():
    return jsonify(library.browse())


@app.route("/api/photos", methods=["POST"])
def upload_photos():
    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "No photos were sent"}), 400
    saved, rejected = [], []
    for file in files:
        name = secure_filename(os.path.basename(file.filename or ""))
        if not name or "." not in name or name.rsplit(".", 1)[1].lower() not in config.IMAGE_EXTENSIONS:
            rejected.append(file.filename)
            continue
        target = config.UPLOAD_FOLDER / name
        stem, ext = target.stem, target.suffix
        n = 1
        while target.exists():  # never overwrite: IMG_0001.jpg -> IMG_0001-1.jpg
            target = config.UPLOAD_FOLDER / f"{stem}-{n}{ext}"
            n += 1
        file.save(target)
        saved.append(target.name)
    if saved:
        library.scan()
    code = 202 if saved else 422
    return jsonify({"saved": saved, "rejected": rejected}), code


@app.route("/api/photos/<pid>", methods=["DELETE"])
def delete_photo(pid):
    ok, error = library.delete(pid)
    if not ok:
        return jsonify({"error": error}), 404 if error == "Photo not found" else 403
    return jsonify({"ok": True})


@app.route("/api/search", methods=["POST"])
def search():
    payload = request.get_json(silent=True) or {}
    query = (payload.get("query") or "").strip()[:200]
    if not query:
        return jsonify({"error": "Type what you're looking for"}), 400
    return jsonify(library.search(query))


@app.route("/api/similar/<pid>")
def similar(pid):
    result = library.similar(pid)
    if result is None:
        return jsonify({"error": "Photo not found"}), 404
    return jsonify(result)


@app.route("/api/rescan", methods=["POST"])
def rescan():
    library.scan()
    return jsonify({"ok": True}), 202


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(413)
def json_error(err):
    if request.path.startswith("/api/"):
        message = f"Upload too large (limit {config.MAX_UPLOAD_MB} MB)" if err.code == 413 else err.description
        return jsonify({"error": message}), err.code
    return err


models.warm_up()
library.scan()  # pick up photos added while the app was closed

if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", 5001)),
            debug=os.getenv("FLASK_DEBUG") == "1", use_reloader=False)
