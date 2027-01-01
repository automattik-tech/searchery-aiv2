# PyInstaller build for Searchery Desktop (Linux). Run from the repository root:
#   pyinstaller desktop/searchery.spec
# then desktop/build_appimage.sh turns dist/searchery into Searchery.AppImage.
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent

# The apps' code and web files go in as plain files, because the launcher
# imports both app.py files by path.
datas = [
    (str(ROOT / "app.py"), "."),
    (str(ROOT / "searchery"), "searchery"),
    (str(ROOT / "templates"), "templates"),
    (str(ROOT / "static"), "static"),
    (str(ROOT / "photos" / "app.py"), "photos"),
    (str(ROOT / "photos" / "searchery_photos"), "photos/searchery_photos"),
    (str(ROOT / "photos" / "templates"), "photos/templates"),
    (str(ROOT / "photos" / "static"), "photos/static"),
    (str(ROOT / "desktop" / "shell.html"), "desktop"),
]
datas += collect_data_files("webview")      # pywebview's JavaScript bridge
datas += collect_data_files("pypdfium2_raw")
datas += collect_data_files("docx")
datas += collect_data_files("kernels")      # transformers reads its python_depends.json
datas += collect_data_files("transformers", includes=["**/*.json"])
# transformers checks installed versions through package metadata.
for pkg in ("transformers", "tokenizers", "huggingface-hub", "safetensors", "tqdm", "regex", "requests",
            "packaging", "filelock", "numpy", "pyyaml", "torch", "sentence-transformers", "kernels", "pillow"):
    try:
        datas += copy_metadata(pkg)
    except Exception:  # not installed: nothing checks for it
        pass

hiddenimports = (
    ["flask", "werkzeug.serving", "webview.platforms.gtk", "pypdf", "pypdfium2", "docx",
     "pillow_heif", "sentence_transformers", "PIL.ImageOps"]
    # PyGObject's Python helpers (GLib.idle_add and friends): PyInstaller's
    # gi hook skips them when GTK typelibs aren't bundled, as here.
    + collect_submodules("gi")
)

a = Analysis(
    [str(ROOT / "desktop" / "searchery_desktop.py")],
    pathex=[str(ROOT), str(ROOT / "photos")],
    datas=datas,
    hiddenimports=hiddenimports + ["searchery.engine", "searchery.models", "searchery.extract",
                                   "searchery.chunking", "searchery.config",
                                   "searchery_photos.library", "searchery_photos.models",
                                   "searchery_photos.config"],
    excludes=[
        # Other window toolkits and things nothing here uses.
        "PyQt5", "PyQt6", "PySide2", "PySide6", "qtpy", "tkinter", "matplotlib", "IPython",
        "jupyter", "notebook", "pytest", "torchvision", "torchaudio", "tensorboard",
        "webview.platforms.qt", "webview.platforms.cef", "webview.platforms.android",
        "torch.utils.tensorboard", "scipy.spatial.cKDTree_tests", "pandas",
    ],
    noarchive=False,
)

# The window is the system's own WebKitGTK. Leave GTK, WebKit, GLib and
# their data out of the bundle so the computer's own copies are used:
# bundling them is ~150 MB and they break if they don't match the system.
SYSTEM = re.compile(
    r"(^|/)(lib(gtk|gdk|gdk_pixbuf|webkit|javascriptcore|soup|glib|gobject|gio|gmodule|girepository|"
    r"pango|cairo|harfbuzz|atk|atspi|epoxy|fontconfig|freetype|xkbcommon|wayland|X|xcb|EGL|GL|gst|"
    r"secret|enchant|icu|hyphen|manette|woff|lcms|png16|jpeg|tiff|webp|xml2|xslt|sqlite|"
    r"gcrypt|gpg|nghttp|psl|brotli|ffi|mount|blkid|selinux|pcre|dbus|systemd|z\.)[^/]*\.so"
    r"|(^|/)gi_typelibs/|(^|/)share/(icons|themes|glib-2\.0|locale)/|gdk-pixbuf|(^|/)lib/gio/)"
)
# Only top-level libraries come from the system; libraries that wheels
# ship themselves (pillow.libs/, torch/lib/, ...) live in subfolders and stay.
a.binaries = [b for b in a.binaries if "/" in b[0] or not SYSTEM.search(b[0])]
a.datas = [d for d in a.datas if not SYSTEM.search(d[0]) or d[0].startswith(("searchery", "photos", "static", "templates"))]

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="searchery", console=False, strip=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=True, upx=False, name="searchery")
