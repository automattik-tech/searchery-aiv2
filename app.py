"""Searchery AI: semantic search and question answering over your documents."""
import logging
import os
import threading

from flask import Flask, abort, jsonify, render_template, request, send_from_directory
from werkzeug.utils import secure_filename

from searchery import config, models
from searchery.engine import SearchEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("searchery")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024

engine = SearchEngine(config.UPLOAD_FOLDER, config.DATA_FOLDER)
_indexing = {"busy": False}


def _startup():
    """Load models and catch up on files added while the app was stopped.

    Models load at the same time as indexing, so the first question after
    a long re-index does not also have to wait for them.
    """
    models.warm_up()
    _indexing["busy"] = True
    try:
        engine.sync()
    except Exception as exc:
        log.warning("Initial sync failed: %s", exc)
    finally:
        _indexing["busy"] = False


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in config.ALLOWED_EXTENSIONS


def _text_field(name, max_len=500):
    payload = request.get_json(silent=True) or request.form
    value = (payload.get(name) or "").strip()
    if not value:
        abort(400, description=f"'{name}' is required")
    return value[:max_len]


# --------------------------------------------------------------------- pages
@app.route("/")
def index():
    return render_template("index.html", extensions=sorted(config.ALLOWED_EXTENSIONS),
                           max_mb=config.MAX_UPLOAD_MB)


@app.route("/files/<path:filename>")
def uploaded_file(filename):
    name = secure_filename(filename)
    if name not in engine.docs:
        abort(404)
    return send_from_directory(config.UPLOAD_FOLDER, name)


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(os.path.join(app.static_folder, "img"), "favicon.svg",
                               mimetype="image/svg+xml")


# ----------------------------------------------------------------------- API
@app.route("/api/status")
def status():
    docs = engine.list_documents()
    return jsonify({
        "models": models.status(),
        "indexing": _indexing["busy"],
        "documents": len(docs),
        "passages": len(engine.chunks),
        "config": {
            "embed_model": config.EMBED_MODEL,
            "qa_model": config.QA_MODEL,
            "rerank_model": config.RERANK_MODEL if config.USE_RERANKER else None,
            "quantized": config.QUANTIZE,
        },
    })


@app.route("/api/documents", methods=["GET"])
def list_documents():
    return jsonify(engine.list_documents())


@app.route("/api/documents", methods=["POST"])
def upload_documents():
    files = request.files.getlist("files") or request.files.getlist("file")
    if not files:
        return jsonify({"error": "No files were sent"}), 400

    results = []
    for file in files:
        name = secure_filename(file.filename or "")
        if not name or not allowed_file(name):
            results.append({"name": file.filename, "ok": False, "error": "Unsupported file type"})
            continue
        path = config.UPLOAD_FOLDER / name
        file.save(path)
        try:
            doc = engine.add(path)
            warning = None if doc["searchable"] else "No text could be read from this file"
            results.append({"name": name, "ok": True, "document": doc, "warning": warning})
        except Exception as exc:
            log.exception("Indexing %s failed", name)
            path.unlink(missing_ok=True)
            results.append({"name": name, "ok": False, "error": f"Could not index: {exc}"})
    status_code = 200 if any(r["ok"] for r in results) else 422
    return jsonify({"results": results}), status_code


@app.route("/api/documents/<path:filename>", methods=["DELETE"])
def delete_document(filename):
    name = secure_filename(filename)  # blocks ../ path traversal
    if name not in engine.docs:
        return jsonify({"error": f"{filename} not found"}), 404
    engine.remove(name)
    (config.UPLOAD_FOLDER / name).unlink(missing_ok=True)
    return jsonify({"ok": True})


@app.route("/api/search", methods=["POST"])
def search():
    query = _text_field("query")
    payload = request.get_json(silent=True) or {}
    limit = max(1, min(int(payload.get("limit", 10)), 50))
    return jsonify(engine.search(query, limit=limit))


@app.route("/api/ask", methods=["POST"])
def ask():
    question = _text_field("question")
    return jsonify(engine.ask(question))


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(413)
def json_error(err):
    if request.path.startswith("/api/"):
        message = "File too large" if err.code == 413 else err.description
        return jsonify({"error": message}), err.code
    return err


threading.Thread(target=_startup, name="startup", daemon=True).start()

if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", 5000)),
            debug=os.getenv("FLASK_DEBUG") == "1", use_reloader=False)
