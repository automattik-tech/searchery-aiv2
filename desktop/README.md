# Searchery Desktop (Linux)

Searchery AI (documents) and [Searchery Photos](https://github.com/automattik-tech/searchery-photos) in one app with its own window. Photos is linked in `photos/` as a git submodule: improve it in its own repository, then run `git submodule update --remote photos` here to pick up the changes.

- **Documents** – ask questions and search your PDFs, Word files and notes.
- **Photos** – find photos by describing them, find similar ones, browse by month.
- **Folders** – choose folders to keep searchable. New, changed and deleted files are picked up automatically while the app is open. Files are only read, never changed, moved or deleted.
- Optional: open Searchery when you log in.

Everything runs on your computer. Nothing is uploaded anywhere.

## Install

1. Download `Searchery-x86_64.AppImage`.
2. Make it executable: right-click → Properties → "Allow executing file as program", or:
   ```bash
   chmod +x Searchery-x86_64.AppImage
   ```
3. Double-click it.

The first launch downloads the AI models (about 1.1 GB, once). After that it works offline.

It needs your system's WebKitGTK library, which most desktops already have. If it's missing, Searchery tells you the command to install it (`sudo apt install gir1.2-webkit2-4.1` on Ubuntu, Debian and Mint).

## Storage

| What | Size | Where |
|---|---|---|
| The app | 354 MB | wherever you put the AppImage |
| AI models | 1.1 GB | `~/.cache/huggingface` |
| Search indexes and photo previews | about 35 KB per photo, much less for documents | `~/.local/share/searchery` |

To uninstall, delete the AppImage and those two folders, plus `~/.config/autostart/searchery.desktop` if you turned on "open when I log in".

## Build it yourself

Use Ubuntu 24.04 or newer (or another distribution with GLib 2.80+ and WebKitGTK 4.1).

```bash
sudo apt install gir1.2-webkit2-4.1 libgirepository-2.0-dev libcairo2-dev pkg-config squashfs-tools
git clone --recurse-submodules https://github.com/automattik-tech/searchery-aiv2.git && cd searchery-aiv2
python3 -m venv .venv && source .venv/bin/activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt -r photos/requirements.txt -r desktop/requirements.txt
desktop/build_appimage.sh          # → dist/Searchery-x86_64.AppImage
```

To run from source without building, use `python desktop/searchery_desktop.py`.

## How it works

`searchery_desktop.py` starts both Flask apps inside one process on private ports on 127.0.0.1, so other computers can't reach them. It then opens a window using the system's own web view through pywebview and GTK. Using the system web view instead of bundling a browser engine keeps the app about 500 MB smaller. Only one copy runs at a time, so two copies can't write to the same index.
