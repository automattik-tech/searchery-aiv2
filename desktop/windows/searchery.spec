# PyInstaller build for Searchery Desktop (Windows). Run from the repository root:
#   pyinstaller desktop\windows\searchery.spec
# then desktop\windows\build.ps1 turns dist\Searchery into Searchery-Setup.exe.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

ROOT = Path(SPECPATH).parent.parent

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
datas += collect_data_files("webview")      # JavaScript bridge and the WebView2 .NET assemblies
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

binaries = collect_dynamic_libs("webview")  # WebView2Loader.dll
binaries += collect_dynamic_libs("pythonnet")

hiddenimports = [
    "flask", "werkzeug.serving", "pypdf", "pypdfium2", "docx", "pillow_heif", "sentence_transformers",
    "PIL.ImageOps", "win_support",
    "webview.platforms.edgechromium", "webview.platforms.winforms", "clr", "clr_loader", "pythonnet",
    "searchery.engine", "searchery.models", "searchery.extract", "searchery.chunking", "searchery.config",
    "searchery_photos.library", "searchery_photos.models", "searchery_photos.config",
]

a = Analysis(
    [str(ROOT / "desktop" / "searchery_desktop.py")],
    pathex=[str(ROOT), str(ROOT / "photos"), str(ROOT / "desktop")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=[
        # Other window toolkits and things nothing here uses.
        "PyQt5", "PyQt6", "PySide2", "PySide6", "qtpy", "tkinter", "matplotlib", "IPython",
        "jupyter", "notebook", "pytest", "torchvision", "torchaudio", "tensorboard",
        "webview.platforms.qt", "webview.platforms.cef", "webview.platforms.gtk", "webview.platforms.android",
        "webview.platforms.mshtml", "gi", "torch.utils.tensorboard", "pandas",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="Searchery",
    console=False, icon=str(ROOT / "desktop" / "windows" / "searchery.ico"),
    version=str(ROOT / "desktop" / "windows" / "version_info.txt"),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="Searchery")
