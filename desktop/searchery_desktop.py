"""Searchery Desktop: Searchery AI (documents) and Searchery Photos in one window.

Both apps run inside this process on private ports on 127.0.0.1, so nothing
is reachable from other computers. The window is the system's own web view
(WebKitGTK on Linux, Edge WebView2 on Windows), which keeps the download
much smaller than bundling a browser engine.
"""
import importlib.util
import json
import logging
import os
import shlex
import sys
import threading
import time
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
if IS_WINDOWS:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import win_support
else:
    import fcntl

# Where the code is: the repository when run from source, the unpacked
# bundle when run from the packaged app.
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
HOME = Path.home()
if IS_WINDOWS:
    DATA = win_support.data_folder()
    win_support.quiet_output(DATA / "logs" / "searchery.log")
else:
    DATA = Path(os.getenv("XDG_DATA_HOME") or HOME / ".local/share") / "searchery"
SETTINGS_FILE = DATA / "settings.json"
AUTOSTART_FILE = Path(os.getenv("XDG_CONFIG_HOME") or HOME / ".config") / "autostart" / "searchery.desktop"
PHOTO_RESCAN_SECONDS = 60

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("searchery.desktop")


# ------------------------------------------------------------------ settings
def load_settings():
    settings = {"document_folders": [], "photo_folders": []}
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        for key in settings:
            settings[key] = [str(p) for p in saved.get(key, []) if isinstance(p, str)]
    except FileNotFoundError:
        pass
    except Exception as exc:
        log.warning("Could not read settings (%s): starting fresh", exc)
    return settings


def save_settings(settings):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    tmp.replace(SETTINGS_FILE)


def single_instance():
    """Two copies writing one index would corrupt it, so allow only one."""
    DATA.mkdir(parents=True, exist_ok=True)
    if IS_WINDOWS:
        return win_support.lock_file(DATA / ".lock")
    handle = open(DATA / ".lock", "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return None
    return handle  # keep it open for the life of the process


# ---------------------------------------------------------------- the apps
def configure_environment(settings):
    """The two apps read their settings from environment variables when
    they're imported, so set those first."""
    os.environ.update({
        "SEARCHERY_DATA_FOLDER": str(DATA / "documents" / "index"),
        "SEARCHERY_UPLOAD_FOLDER": str(DATA / "documents" / "added"),
        "SEARCHERY_FOLDERS": os.pathsep.join(settings["document_folders"]),
        "SEARCHERY_PHOTOS_DATA_FOLDER": str(DATA / "photos" / "index"),
        "SEARCHERY_PHOTOS_UPLOAD_FOLDER": str(DATA / "photos" / "added"),
        "SEARCHERY_PHOTO_FOLDERS": os.pathsep.join(settings["photo_folders"]),
    })


def load_app(module_name, app_file, package_dir):
    """Import an app.py under its own name: both apps call their file app.py."""
    if str(package_dir) not in sys.path:
        sys.path.insert(0, str(package_dir))
    spec = importlib.util.spec_from_file_location(module_name, app_file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def serve(flask_app):
    from werkzeug.serving import make_server

    server = make_server("127.0.0.1", 0, flask_app, threaded=True)
    threading.Thread(target=server.serve_forever, name=f"http-{server.server_port}", daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/"


def _launch_command():
    if IS_WINDOWS:
        return win_support.launch_command(Path(__file__).resolve())
    # Inside an AppImage, $APPIMAGE is the .AppImage file itself.
    target = os.getenv("APPIMAGE") or sys.executable
    if getattr(sys, "frozen", False) or os.getenv("APPIMAGE"):
        return shlex.quote(target)
    return f"{shlex.quote(sys.executable)} {shlex.quote(str(Path(__file__).resolve()))}"


class Api:
    """Called from the window's JavaScript (window.pywebview.api)."""

    def __init__(self, settings, docs, photos, urls):
        self._settings = settings
        self._docs = docs
        self._photos = photos
        self._urls = urls
        self._lock = threading.Lock()

    def get_state(self):
        suggestions = {}
        for kind, name in (("document_folders", "Documents"), ("photo_folders", "Pictures")):
            path = win_support.known_folder(name) if IS_WINDOWS else HOME / name
            if path.is_dir() and str(path) not in self._settings[kind]:
                suggestions[kind] = str(path)
        return {
            **self._settings,
            "urls": self._urls,
            "suggestions": suggestions,
            "autostart": win_support.autostart_enabled() if IS_WINDOWS else AUTOSTART_FILE.exists(),
            "data_folder": str(DATA) if IS_WINDOWS else str(DATA).replace(str(HOME), "~", 1),
            "home": str(HOME),
            "sep": os.sep,
            "windows": IS_WINDOWS,
        }

    def choose_folder(self, kind):
        import webview

        picked = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER, directory=str(HOME))
        if picked:
            return self.add_folder(kind, picked[0])
        return self.get_state()

    def add_folder(self, kind, path):
        path = str(Path(path).expanduser().resolve())
        if kind in self._settings and Path(path).is_dir() and path not in self._settings[kind]:
            if path == str(HOME):
                return {**self.get_state(), "error": "Your whole home folder is too big. Choose a folder inside it."}
            if Path(path).parent == Path(path):
                return {**self.get_state(), "error": "A whole drive is too big. Choose a folder on it."}
            with self._lock:
                self._settings[kind].append(path)
                self._apply()
        return self.get_state()

    def remove_folder(self, kind, path):
        if kind in self._settings and path in self._settings[kind]:
            with self._lock:
                self._settings[kind].remove(path)
                self._apply()
        return self.get_state()

    def set_autostart(self, enabled):
        if IS_WINDOWS:
            win_support.set_autostart(bool(enabled), _launch_command())
        elif enabled:
            AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
            AUTOSTART_FILE.write_text(
                "[Desktop Entry]\nType=Application\nName=Searchery\n"
                f"Exec={_launch_command()}\nIcon=searchery\nX-GNOME-Autostart-enabled=true\n"
            )
        else:
            AUTOSTART_FILE.unlink(missing_ok=True)
        return self.get_state()

    def _apply(self):
        save_settings(self._settings)
        self._docs.engine.set_watch_folders(self._settings["document_folders"])
        self._docs.rescan()
        self._photos.library.photo_folders = [Path(p) for p in self._settings["photo_folders"]]
        self._photos.library.scan()


WEBKIT_MISSING = """Searchery needs your system's WebKitGTK library to show its window.

Install it, then open Searchery again:
  Ubuntu, Debian, Mint:  sudo apt install gir1.2-webkit2-4.1
  Fedora:                sudo dnf install webkit2gtk4.1
  Arch:                  sudo pacman -S webkit2gtk-4.1"""


def system_webview_available():
    if IS_WINDOWS:
        return win_support.webview2_available()
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gtk, WebKit2  # noqa: F401
        return True
    except (ImportError, ValueError) as exc:
        log.error("WebKitGTK not available: %s", exc)
        return False


def show_error(message):
    print(message, file=sys.stderr)
    if IS_WINDOWS:
        win_support.message_box(message)
        return
    import shutil
    import subprocess

    for cmd in (["zenity", "--error", "--no-wrap", "--title=Searchery", f"--text={message}"],
                ["kdialog", "--title", "Searchery", "--error", message],
                ["notify-send", "Searchery", message]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, check=False)
            return


def watch_photos(library):
    """Searchery Photos scans on demand; the desktop app also looks for new
    photos in the folders every minute."""
    while True:
        time.sleep(PHOTO_RESCAN_SECONDS)
        library.scan()


def smoke_test(window, urls, report_file):
    """For automated builds: check that the packaged app really starts, both
    servers answer and the window's page can call back into Python, write
    the results to report_file, then close."""
    import urllib.request

    report = {}
    for name, url in urls.items():
        try:
            with urllib.request.urlopen(url + "api/status", timeout=30) as resp:
                report[name] = resp.status
        except Exception as exc:
            report[name] = repr(exc)
    for _ in range(60):  # the shell fills in the frames once the JS bridge is ready
        try:
            frames = window.evaluate_js("[document.getElementById('documents').src, document.getElementById('photos').src]")
        except Exception as exc:
            frames = repr(exc)
        if isinstance(frames, list) and all(frames):
            break
        time.sleep(1)
    report["frames"] = frames
    report["ok"] = (all(report[n] == 200 for n in urls)
                    and isinstance(frames, list) and [f.rstrip("/") for f in frames] == [u.rstrip("/") for u in urls.values()])
    Path(report_file).write_text(json.dumps(report, indent=2), encoding="utf-8")
    window.destroy()


def main():
    lock = single_instance()
    if lock is None:
        print("Searchery is already running.", file=sys.stderr)
        if IS_WINDOWS:
            win_support.message_box("Searchery is already open. Look for its window on the taskbar.", error=False)
        return 1

    if not os.getenv("SEARCHERY_GUI") and not system_webview_available():
        if IS_WINDOWS:
            win_support.explain_missing_webview2()
        else:
            show_error(WEBKIT_MISSING)
        return 1

    if IS_WINDOWS:
        # Without Developer Mode, Windows can't make the symlinks Hugging Face's
        # cache prefers; it copies instead, which is fine, so skip the warning.
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

    settings = load_settings()
    configure_environment(settings)
    docs = load_app("searchery_documents_app", ROOT / "app.py", ROOT)
    photos = load_app("searchery_photos_app", ROOT / "photos" / "app.py", ROOT / "photos")
    threading.Thread(target=watch_photos, args=(photos.library,), name="photo-watch", daemon=True).start()

    urls = {"documents": serve(docs.app), "photos": serve(photos.app)}
    log.info("Documents at %s, photos at %s", urls["documents"], urls["photos"])

    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    window = webview.create_window(
        "Searchery", url=str(ROOT / "desktop" / "shell.html"),
        js_api=Api(settings, docs, photos, urls),
        width=1360, height=880, min_size=(860, 560),
    )
    if os.getenv("SEARCHERY_SMOKE_TEST"):
        window.events.loaded += lambda: threading.Thread(
            target=smoke_test, args=(window, urls, os.environ["SEARCHERY_SMOKE_TEST"]), daemon=True).start()
    # On Windows insist on WebView2: pywebview would otherwise fall back to
    # the old Internet Explorer engine, which can't run the apps' pages.
    gui = os.getenv("SEARCHERY_GUI") or ("edgechromium" if IS_WINDOWS else None)
    webview.start(gui=gui, private_mode=False,
                  storage_path=str(DATA / "webview"), debug=os.getenv("SEARCHERY_DEBUG") == "1")
    return 0


if __name__ == "__main__":
    if IS_WINDOWS:
        import multiprocessing

        multiprocessing.freeze_support()  # in case a library starts a worker process
    sys.exit(main())
