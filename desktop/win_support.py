"""Windows-only pieces of Searchery Desktop.

Everything here uses the standard library (ctypes, winreg, msvcrt), so the
Windows build needs no extra packages beyond pywebview.
"""
import ctypes
import msvcrt
import os
import sys
import uuid
import winreg
from ctypes import wintypes
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "Searchery"

# Microsoft's documented way to see whether the WebView2 Runtime is installed:
# https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution#detect-if-a-webview2-runtime-is-already-installed
WEBVIEW2_CLIENT = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WEBVIEW2_KEYS = (
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\\" + WEBVIEW2_CLIENT),
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\\" + WEBVIEW2_CLIENT),
    (winreg.HKEY_CURRENT_USER, r"Software\\" + WEBVIEW2_CLIENT),
)
WEBVIEW2_DOWNLOAD = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"

WEBVIEW2_MISSING = (
    "Searchery needs Microsoft Edge WebView2 to show its window.\n\n"
    "Windows 11 already has it. On Windows 10, click OK to open the download page, "
    "install the Evergreen Runtime, then open Searchery again."
)


def data_folder():
    base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Searchery"


# ---------------------------------------------------------- single instance
def lock_file(path):
    """Hold an exclusive lock on path for the life of the process, or
    return None if another copy already holds it."""
    handle = open(path, "a+")
    try:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        handle.close()
        return None
    return handle


# ----------------------------------------------------------- known folders
class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, text):
        super().__init__()
        raw = uuid.UUID(text).bytes_le
        ctypes.memmove(ctypes.byref(self), raw, len(raw))


KNOWN_FOLDERS = {
    "Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "Pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
}


def known_folder(name):
    """Where Windows really keeps Documents or Pictures. OneDrive often moves
    them out of the home folder, so ~/Documents can be the wrong place."""
    try:
        path_ptr = ctypes.c_wchar_p()
        guid = _GUID(KNOWN_FOLDERS[name])
        shell32 = ctypes.windll.shell32
        if shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path_ptr)) != 0:
            raise OSError("SHGetKnownFolderPath failed")
        try:
            return Path(path_ptr.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(path_ptr)
    except Exception:
        return Path.home() / name


# --------------------------------------------------------------- autostart
def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
        return True
    except OSError:
        return False


def set_autostart(enabled, command):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass


def launch_command(script):
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    # From source: pythonw.exe runs without a console window.
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe}" "{script}"'


# ----------------------------------------------------------------- WebView2
def webview2_available():
    for hive, path in WEBVIEW2_KEYS:
        try:
            with winreg.OpenKey(hive, path) as key:
                version, _ = winreg.QueryValueEx(key, "pv")
            if version and version != "0.0.0.0":
                return True
        except OSError:
            continue
    return False


# ------------------------------------------------------------------ dialogs
MB_OK, MB_OKCANCEL, MB_ICONERROR, MB_ICONINFORMATION, IDOK = 0x0, 0x1, 0x10, 0x40, 1


def message_box(message, error=True, ok_cancel=False):
    flags = (MB_ICONERROR if error else MB_ICONINFORMATION) | (MB_OKCANCEL if ok_cancel else MB_OK)
    return ctypes.windll.user32.MessageBoxW(None, message, "Searchery", flags) == IDOK


def explain_missing_webview2():
    if message_box(WEBVIEW2_MISSING, ok_cancel=True):
        os.startfile(WEBVIEW2_DOWNLOAD)


def quiet_output(log_file):
    """A windowed .exe has no console, so sys.stdout and sys.stderr are None
    and the model download's progress bars would crash on write. Send all
    output to a log file instead, which also helps when something goes wrong."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    log_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        if log_file.stat().st_size > 5_000_000:  # keep it from growing forever
            log_file.replace(log_file.with_suffix(".old.log"))
    except OSError:
        pass
    stream = open(log_file, "a", encoding="utf-8", buffering=1, errors="replace")
    sys.stdout = sys.stdout or stream
    sys.stderr = sys.stderr or stream
