# Searchery Desktop (Linux and Windows)

Searchery AI (documents) and [Searchery Photos](https://github.com/automattik-tech/searchery-photos) in one app with its own window. Photos is linked in `photos/` as a git submodule: improve it in its own repository, then run `git submodule update --remote photos` here to pick up the changes.

- **Documents** – ask questions and search your PDFs, Word files and notes.
- **Photos** – find photos by describing them, find similar ones, browse by month.
- **Folders** – choose folders to keep searchable. New, changed and deleted files are picked up automatically while the app is open. Files are only read, never changed, moved or deleted.
- Optional: open Searchery when you log in.

Everything runs on your computer. Nothing is uploaded anywhere.

## Install on Windows

1. Download `Searchery-Setup-<version>.exe` from the repository's Releases page, or from the latest run of the **Desktop apps** workflow under Actions.
2. Double-click it. It installs for your user account only, so it doesn't need an administrator password.
3. The installer isn't code-signed yet, so Windows SmartScreen may say "Windows protected your PC". Click **More info**, then **Run anyway**.

There's also a portable `.zip`: unzip it anywhere and run `Searchery.exe`.

It needs Windows 10 or 11 (64-bit) and Microsoft Edge WebView2, which Windows 11 and up-to-date Windows 10 already have. If it's missing, Searchery offers to open the download page.

## Install on Linux

1. Download `Searchery-x86_64.AppImage` from the repository's Releases page.
2. Make it executable: right-click → Properties → "Allow executing file as program", or:
   ```bash
   chmod +x Searchery-x86_64.AppImage
   ```
3. Double-click it.

The first launch downloads the AI models (about 1.1 GB, once). After that it works offline.

It needs your system's WebKitGTK library, which most desktops already have. If it's missing, Searchery tells you the command to install it (`sudo apt install gir1.2-webkit2-4.1` on Ubuntu, Debian and Mint).

## Storage

| What | Size | Linux | Windows |
|---|---|---|---|
| The app | about 350 MB | wherever you put the AppImage | `%LOCALAPPDATA%\Programs\Searchery` |
| AI models | 1.1 GB | `~/.cache/huggingface` | `%USERPROFILE%\.cache\huggingface` |
| Search indexes and photo previews | about 35 KB per photo, much less for documents | `~/.local/share/searchery` | `%LOCALAPPDATA%\Searchery` |

To uninstall on Linux, delete the AppImage and those two folders, plus `~/.config/autostart/searchery.desktop` if you turned on "open when I log in".

To uninstall on Windows, use Settings → Apps → Installed apps → Searchery. That removes the app and its "open when I log in" entry. Delete the two data folders too if you don't want to keep your indexes and models. The app's log is at `%LOCALAPPDATA%\Searchery\logs\searchery.log`.

## Build it yourself

### Windows

Every pull request that touches the app, and every `v*` tag, builds the Windows installer and the Linux AppImage on GitHub Actions (`.github/workflows/desktop-apps.yml`), starts each once as a check, and uploads them. A tag also attaches them to a release, with one `SHA256SUMS.txt` for all the files. To build on your own Windows PC, install Python 3.12, Git and Inno Setup 6 (`winget install JRSoftware.InnoSetup`), then in PowerShell:

```powershell
git clone --recurse-submodules https://github.com/automattik-tech/searchery-aiv2.git; cd searchery-aiv2
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt -r photos\requirements.txt -r desktop\windows\requirements.txt
desktop\windows\build.ps1 -Version 1.0.0     # → dist\Searchery-Setup-1.0.0.exe and a portable .zip
```

To run from source without building, use `python desktop\searchery_desktop.py`.

### Linux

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

`searchery_desktop.py` starts both Flask apps inside one process on private ports on 127.0.0.1, so other computers can't reach them. It then opens a window using the system's own web view through pywebview: WebKitGTK on Linux, Edge WebView2 on Windows. Using the system web view instead of bundling a browser engine keeps the app about 500 MB smaller. Only one copy runs at a time, so two copies can't write to the same index.
