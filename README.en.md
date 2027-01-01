<div align="center">

<img src="logo/sclogo.png" alt="SC-Viewer Logo" width="96" />

# SC-Viewer

**A fast, modern local manga library manager and desktop reader**

[繁體中文](README.md) | [简体中文](README.zh-CN.md) | **English**

[![Release](https://img.shields.io/github/v/release/snowc0617/SC-viewer?include_prereleases&label=Release)](https://github.com/snowc0617/SC-viewer/releases)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-blue)
![License](https://img.shields.io/badge/License-MITNC--1.0-green)

</div>

---

SC-Viewer is a desktop application for organizing and reading your local manga collection. Browse your library through a smooth cover wall with instant search, multi-dimensional filters, tag management, direct archive/PDF reading (without extracting to disk), and a responsive dual-mode reader.

> [!NOTE]
> **Platform Support**: Currently supports **Windows 10 / 11** only. Support for macOS and Linux is planned for future updates.

---

## Quick Start

### Option 1: Windows Installer or Portable ZIP (Recommended)

No Python installation or environment setup required. Download from the [**Releases page**](https://github.com/snowc0617/SC-viewer/releases):

- **Installer (`SC-Viewer-<version>-Setup.exe`)**: Per-user install with no admin/UAC prompt, installs to `%LOCALAPPDATA%\Programs\SC-Viewer` by default, supports Traditional Chinese / Simplified Chinese / English UI, Start Menu & optional Desktop shortcuts, in-place upgrades, and preserves `user_config/` on uninstall by default.
- **Portable ZIP (`.zip`)**: Extract the entire archive to any folder and double-click **`SC-Viewer.exe`** to launch.

> [!TIP]
> - The release is built in Standalone folder mode for faster startup and fewer antivirus false positives. **Keep all files in the extracted folder intact (including `SC-Viewer.exe.config`) — do not move `SC-Viewer.exe` out by itself** (creating a desktop shortcut is fine).
> - On first launch, `user_config/` (settings, bookmarks, tags, logs) and `.thumb_cache/` (thumbnail cache) are created automatically beside `SC-Viewer.exe`. Keep `user_config/` when upgrading to preserve your settings.

### Option 2: Run from Source (Developers)

Requires Python 3.10+:

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Launch the app
python run.py
```

- **Windows without console window**: Double-click `run.bat`, or run `pythonw run.py`
- **Common CLI options**:
  ```bash
  python run.py --port 9999           # Custom backend port (default: 8765)
  python run.py --debug               # Debug mode (keeps console, right-click → Inspect for DevTools)
  python run.py --window-width 1600   # Custom initial window width
  ```
- **Build Windows standalone package & installer yourself**: Install `pip install nuitka zstandard` and run `python build_nuitka.py` (outputs `dist/run.dist/SC-Viewer.exe`). With Inno Setup 6 installed, run `python build_installer.py` to build `dist/installer/SC-Viewer-<version>-Setup.exe`.

---

## Features

### 📂 Multi-Format Scanning & Fast Startup
- **Supported formats**: Folders, archives (`ZIP` / `CBZ` / `RAR` / `CBR`, read directly in memory without extraction), and `PDF` (optional `pypdfium2`)
- **Smart cover detection**: Automatically checks `cover.*` → `folder.*` → `001.*` → `01.*` → `vol.01.*` → first image
- **Multi-core scanning & caching**: Persists scan index in `user_config/scan_cache.json` for rapid startup recovery and incremental scans, paired with multi-core thumbnail generation and a persistent 200MB → 150MB LRU page-thumbnail cache

### 🖼 Cover Wall, Search & Filtering
- **Flexible browsing**: 28 items per page by default, page jump input, 3 cover density presets (Compact / Standard / Large), multiple sort modes (Name / Date Modified / Page Count / Random), and one-click random pick
- **Multi-dimensional filter panel**: Debounced instant search plus a collapsible top filter panel supporting custom/auto tags (OR / AND), bookmarks, format (Folder / Archive / PDF), and missing-cover filters
- **Tags & title badges**: Automatically parses `[...]` bracket tags from filenames, supports custom tag management and JSON import/export, and displays title metadata badges (Full Color, Uncensored, Anthology, Decensored, Preview, DL, Bonus, Tankobon, etc.)
- **In-app cover picker & custom covers**: Pick any internal page from a manga's thumbnail grid as its cover, or choose an external image from disk — persisted across rescans

### 📖 Unified Detail View & Dual-Mode Reader
- **Two-column detail & preview view**: Click any cover to view metadata, tags, next-episode recommendations, and a full page-thumbnail overview; click the detail cover to open a clean full-size lightbox
- **Paged & Long-Strip modes**: Off-screen preloading for flicker-free page turns and look-ahead preloading for vertical strips; click any thumbnail in the preview to jump straight to that page
- **Precision zoom controls**: 30%–500% zoom with a top toolbar `[ − ] [ 100% ] [ + ]` pill, `Ctrl` / `Alt` + mouse wheel, and trackpad pinch-to-zoom
- **Next-episode recommendations**: Automatically detects series and episode numbers from filenames to suggest the next volume in both the detail view and the end-of-chapter banner

### 🏷 Synopsis & Metadata Scraping
- **Multi-source metadata scraping**: Supports **Local embedded files** (`ComicInfo.xml` / `info.json` / `galleryinfo.txt`, read directly in memory without extraction), **DLsite** (`RJ`/`BJ`/`VJ` code & keyword lookup with dynamic UI-language adaptation), **Bangumi** (official public REST API v0 for tankobon & manga), and **E-Hentai** (title search, cover SHA-1 hash lookup, plus optional online **EhTagTranslation** Chinese tag dictionary)
- **Interactive single-item & batch auto-scraping**: Preview candidates and apply synopses/tags (append or replace) directly from the detail view; configure high-confidence batch auto-scraping, request delay, and optional HTTP proxy in Settings
- **Synopsis management & search**: Collapsible synopsis panel with inline editing (`Ctrl+Enter` to save), indexed alongside titles by the main search bar

### 🎨 Themes & Desktop Integration
- **6 themes & 3 UI languages**: Dark (default), Light, Sepia, Midnight Blue, Obsidian, and Prism; built-in English, Traditional Chinese, and Simplified Chinese UI
- **Windows 11 native window integration**: Frameless custom title bar retaining native window behavior — supports Win11 Snap Layouts, Aero Snap, edge resizing, and a dedicated taskbar icon
- **File operations & safe reset**: Open in system file explorer, right-click context menu for rename / change cover / delete, and a one-click local data reset in Settings (never deletes your manga files)

---

## Usage Guide

### Basic Workflow
1. Launch SC-Viewer and click **"📂 Select Manga Folder"** to pick your root manga directory.
2. Wait for automatic scanning and thumbnail generation, then browse, search, or filter your library.
3. Click a cover card to open the **Detail & Preview** view. Click any page thumbnail to jump directly to it, or start reading in **Paged** or **Long-Strip** mode.
4. To change a cover, right-click a card and choose **"Change Cover"** (or open the `⋯` menu in the detail view) to pick an internal page or a local image file.

### Keyboard & Mouse Shortcuts

| Shortcut | Action |
|----------|--------|
| `←` / `→` | Turn pages or scroll in reader; previous / next page on the library grid |
| `Home` / `End` | Jump to first / last page (or top / bottom in strip mode) |
| `+` / `-` / `0` | Zoom in / zoom out / reset to 100% in reader (supports `Ctrl` & numpad) |
| `Ctrl` + Wheel / `Alt` + Wheel / Pinch | Cursor-anchored zoom in strip mode (30%–500%) |
| `Ctrl+F` / `Cmd+F` | Focus search bar |
| `Ctrl+Shift+O` | Change manga root folder |
| `Ctrl+R` | Rescan current folder |
| `ESC` / `Right-Click` | Close overlays step-by-step (reader, dialogs, lightbox, detail view, menus) |

---

## Troubleshooting & Logs

Both the packaged `SC-Viewer.exe` and `run.bat` **hide the console window by default**. Runtime output and errors are recorded in log files:

1. **View inside the app**: Click **`⋯`** in the top-right toolbar → **`Logs`** to view the latest 300 lines (auto-refreshes every 2 seconds, with manual refresh and clear).
2. **If the app fails to start or crashes**: Open `user_config/logs/app.log` in the application folder (UTF-8 plain text, 2MB per file with up to 3 rotated backups `app.log.1`–`app.log.3`). Check for port conflicts (default `8765`) or exception tracebacks, and attach relevant snippets when reporting issues.
3. **Console debug mode (from source)**:
   ```bash
   python run.py --debug
   ```

---

## Configuration & Data Directory

Runtime data is stored alongside the application (excluded from version control):

- **`user_config/settings.json`**: User preferences (missing keys automatically fall back to defaults)

| Field | Default | Description |
|-------|---------|-------------|
| `theme` | `"dark"` | Theme: `dark` / `light` / `sepia` / `midnight` / `obsidian` / `prism` |
| `root_folder` | `null` | Root manga library path |
| `sort` | `"name"` | Sort field: `name` / `date_modified` / `file_count` / `random` |
| `order` | `"asc"` | Sort direction: `asc` / `desc` |
| `per_page` | `28` | Manga items per page |
| `last_page` | `1` | Last visited page number |
| `lang` | OS locale | UI language: `en` / `zh-TW` / `zh-CN` |

- **Other runtime files**: `user_config/` also holds `bookmarks.json`, `custom_covers.json`, `tag_definitions.json`, `manga_tags.json`, `metadata.json`, `ehtag_dict.json`, `scan_cache.json`, and `logs/app.log`. Generated thumbnails are stored in `.thumb_cache/`.

---

## For Developers

### Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python + FastAPI + Uvicorn |
| Image / Document Processing | Pillow, zipfile / rarfile (optional), pypdfium2 (optional) |
| Frontend | Vanilla HTML5 + CSS3 + JavaScript (no framework) |
| Desktop Shell & Packaging | pywebview + Win32 native window integration + Nuitka |

### Tests & Documentation

```bash
# Run full unit test suite (pytest, 127 tests)
python -m pytest tests/ -v
```

Detailed module documentation is available in [`docs/`](docs/) (Traditional Chinese: API specs, scanner, thumbnail cache, frontend architecture, reader, pitfalls, and changelog).

<details>
<summary><strong>Expand Project Structure</strong></summary>

```text
mangabu/
├── run.py                    # Desktop entry point (uvicorn + pywebview)
├── run.bat                   # Windows launcher (hides console via pythonw)
├── build_nuitka.py           # Nuitka standalone build script (outputs SC-Viewer.exe)
├── build_installer.py        # Inno Setup installer build wrapper
├── installer/                # Inno Setup script (SC-Viewer.iss) & Chinese language packs
├── requirements.txt          # Python dependencies
├── README.md                 # Traditional Chinese README
├── README.zh-CN.md           # Simplified Chinese README
├── README.en.md              # English README (this file)
├── LICENSE                   # License (MIT + NO CLAUDE License, MITNC-1.0)
├── backend/
│   ├── main.py               # FastAPI server & 36 REST API routes
│   ├── scanner.py            # Multi-core folder / archive / PDF scanner
│   ├── scan_cache.py         # Scan index cache (fast restore & incremental scan)
│   ├── page_cache.py         # Page list LRU cache
│   ├── thumbnail.py          # Pillow thumbnail generator, concurrency locks & LRU pruning
│   ├── covers.py             # Custom cover manager
│   ├── bookmarks.py          # Bookmark manager
│   ├── settings.py           # Settings manager
│   ├── tags.py               # Tag definitions & auto-tagging
│   ├── next_episode.py       # Next-episode recommendation engine
│   ├── pdf.py                # PDF page renderer (optional pypdfium2)
│   ├── logging_setup.py      # Rotating file logger
│   ├── win32_window.py       # Windows native frameless window, taskbar icon & Snap Layouts
│   ├── paths.py              # Base path resolver (source / packaged)
│   └── utils.py              # Shared utilities (safe_print)
├── frontend/
│   ├── index.html            # Main page
│   ├── css/style.css         # Stylesheet (6 themes + detail view + reader)
│   ├── js/                   # 17 vanilla JS modules (app, tags, filter-panel, reader-zoom, etc.)
│   └── lang/                 # zh-TW / zh-CN / en locale packs (269 keys each)
├── icon/                     # SVG icons (30 icons)
├── logo/                     # Application logos (png / ico / svg)
├── tests/                    # pytest unit tests (127 tests)
└── docs/                     # Technical documentation (01–10 + changelog)
```

</details>

<details>
<summary><strong>Expand Backend REST API Endpoints (36 endpoints)</strong></summary>

See [`docs/02-backend-api.md`](docs/02-backend-api.md) for full request/response schemas.

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/status` | Server status, scan progress, manga count, and root folder |
| GET | `/api/logs` | Recent application logs |
| DELETE | `/api/logs` | Clear logs and rotated backups |
| POST | `/api/select-folder` | Open native folder picker and scan |
| POST | `/api/rescan` | Full rescan of the current library |
| GET | `/api/manga` | Paginated manga list (search, sort, bookmark / tag / format filters) |
| GET | `/api/thumbnail/{manga_id}` | Cover thumbnail (JPEG) |
| POST | `/api/open/{manga_id}` | Open manga in system file explorer |
| GET | `/api/random` | Pick a random manga |
| GET | `/api/manga/{manga_id}/next-episode` | Next-episode recommendation |
| POST | `/api/set-cover/{manga_id}` | Upload custom cover (multipart/form-data) |
| POST | `/api/pick-cover/{manga_id}` | Pick and apply cover via native file dialog |
| POST | `/api/pick-cover-file/{manga_id}` | Pick cover via native dialog (returns path & preview) |
| POST | `/api/apply-cover/{manga_id}` | Apply previously picked cover |
| POST | `/api/manga/{manga_id}/cover-from-page` | Set a specific internal page as cover |
| POST | `/api/bookmark/{manga_id}` | Toggle bookmark |
| GET | `/api/bookmarks` | List bookmarked manga IDs |
| GET | `/api/settings` | Get user settings |
| PUT | `/api/settings` | Update user settings (partial update) |
| GET | `/api/manga/{manga_id}/pages` | List pages in a manga |
| GET | `/api/manga/{manga_id}/page/{page_index}` | Original page image |
| GET | `/api/manga/{manga_id}/page/{page_index}/thumb` | Page preview thumbnail (200px JPEG) |
| POST | `/api/cache/clear` | Clear thumbnail cache (preserves custom covers) |
| GET | `/api/cache/stats` | Cache statistics |
| POST | `/api/app/reset` | Reset local cache and user data (never deletes manga files) |
| GET | `/api/manga/{manga_id}/tags` | Get manga tags and auto-tags |
| POST | `/api/manga/{manga_id}/tags` | Set manga tags |
| GET | `/api/tags/definitions` | List all tag definitions |
| POST | `/api/tags/definition` | Create tag definition |
| PUT | `/api/tags/definition/{tag_id}` | Update tag definition |
| DELETE | `/api/tags/definition/{tag_id}` | Delete tag definition |
| GET | `/api/tags/export` | Export tag definitions JSON |
| POST | `/api/tags/import` | Import tag definitions |
| GET | `/api/tags/manga-ids` | Set of tagged manga IDs |
| DELETE | `/api/manga/{manga_id}` | Delete manga and associated metadata |
| PUT | `/api/manga/{manga_id}/rename` | Rename manga and migrate associated metadata |

</details>

---

## Disclaimer

> [!IMPORTANT]
> The built-in **Metadata Scraping** feature is intended strictly for organizing your personal local manga library. It only fetches public metadata (tags and synopses) and **never downloads manga images, archives, or copyrighted content**. Users are solely responsible for complying with applicable local laws and the Terms of Service and rate-limit policies of each metadata provider (DLsite, Bangumi, E-Hentai, etc.).

---

## License

This project is licensed under the **MIT + NO CLAUDE License (MITNC-1.0)** (`SPDX-License-Identifier: LicenseRef-MITNC-1.0`). See [`LICENSE`](LICENSE) for details.

---

## Development Tools

This project was developed with the assistance of the following AI tools and models:

- **Claude Code**: Deepseek v4 Pro
- **Opencode**: Deepseek v4 Pro
- **DeepSeek Harness**: Deepseek v4.1 flash
- **Antigravity**: Google Gemini 4 Neon
