<div align="center">

<img src="logo/sclogo.png" alt="SC-Viewer Logo" width="96" />

# SC-Viewer

**A fast, modern local manga library manager & reader (Windows Desktop / Linux NAS & Docker Headless Server)**

[繁體中文](README.md) | [简体中文](README.zh-CN.md) | **English**

[![Release](https://img.shields.io/github/v/release/snowc0617/SC-viewer?include_prereleases&label=Release)](https://github.com/snowc0617/SC-viewer/releases)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20Linux%20%2F%20Docker-blue)
![License](https://img.shields.io/badge/License-MITNC--1.0-green)

</div>

---

SC-Viewer is an application for organizing and reading your local or NAS manga collection. Browse your library through a smooth cover wall with instant search, bookshelf organization, multi-dimensional filters, duplicate detection, direct multi-level folder / archive / PDF reading (without extracting to disk), a responsive **tri-mode reader (Double Page / Single Page / Long-Strip)**, multi-source metadata scraping, and customizable themes.

> [!NOTE]
> **Platform Support**: Native desktop builds support **Windows 10 / 11**. A **Linux NAS / Docker headless web server mode** is also available (multi-arch `linux/amd64` & `linux/arm64` prebuilt images, accessible from any browser). Native macOS desktop support is planned for future updates.

---

## Quick Start

### Option 1: Windows Installer or Portable ZIP (Recommended for Desktop)

No Python installation or environment setup required. Download from the [**Releases page**](https://github.com/snowc0617/SC-viewer/releases):

- **Installer (`SC-Viewer-<version>-Setup.exe`)**: Per-user install with no admin/UAC prompt, installs to `%LOCALAPPDATA%\Programs\SC-Viewer` by default, supports Traditional Chinese / Simplified Chinese / English UI, Start Menu & optional Desktop shortcuts, in-place upgrades, and preserves `user_config/` on uninstall by default.
- **Portable ZIP (`.zip`)**: Extract the entire archive to any folder and double-click **`SC-Viewer.exe`** to launch.

> [!TIP]
> - The release is built in Standalone folder mode for faster startup and fewer antivirus false positives. **Keep all files in the extracted folder intact (including `SC-Viewer.exe.config`) — do not move `SC-Viewer.exe` out by itself** (creating a desktop shortcut is fine).
> - On first launch, `user_config/` (settings, bookmarks, tags, shelves, metadata, custom covers, logs) and `.thumb_cache/` (thumbnail & transcoded page cache) are created automatically beside `SC-Viewer.exe`. Keep `user_config/` when upgrading to preserve your settings.

### Option 2: Deploy via Docker on Linux NAS / Server (Headless Web Mode)

Multi-architecture images (`linux/amd64` and `linux/arm64`, bundled with `unar` for RAR/CBR support and `gosu` for non-root privilege drop) are available via **GHCR** or as **offline `.tar` archives on Releases**, ready to run with [`docker-compose.yml`](docker-compose.yml):

#### A. Pull from GHCR (Recommended)

```bash
# 1. Point to your manga directory (or configure variables in a .env file)
export SCVIEWER_HOST_MANGA_DIR=/path/to/your/manga

# 2. Pull the image and start in detached mode
docker compose pull && docker compose up -d
```

#### B. Load an Offline Image Archive from Releases (`.tar` / `.tar.gz`)

Ideal for offline networks, hosts unable to reach GHCR, or NAS GUI imports. Download the `.tar` (or `.tar.gz`) image matching your CPU architecture (`amd64` / `arm64`) from the [**Releases page**](https://github.com/snowc0617/SC-viewer/releases):

```bash
# 1. Load the offline archive (both .tar and .tar.gz work; note the printed "Loaded image" name, e.g. sc-viewer:<tag>)
docker load -i sc-viewer-<version>-linux-amd64.tar

# 2. Point SCVIEWER_IMAGE to the loaded image and start directly (no docker compose pull needed)
export SCVIEWER_IMAGE=sc-viewer:<tag>
export SCVIEWER_HOST_MANGA_DIR=/path/to/your/manga
docker compose up -d
```

> [!TIP]
> On NAS interfaces such as Synology Container Manager, QNAP Container Station, or Portainer, you can also import the `.tar` file directly from the UI and create a container with `/manga`, `/config`, `/cache` mounted and port `8765` exposed.

Open `http://<host-ip>:8765` in your browser. By default, `/manga` is mounted read-only (`:ro` + `SCVIEWER_READ_ONLY=1`) with the root folder locked, and supports:

- **Optional login authentication**: Set `SCVIEWER_AUTH_PASS` to enable HttpOnly Session Cookie protection (default username is `admin`, customizable via `SCVIEWER_AUTH_USER`; changing either credential and restarting invalidates existing sessions). Add a `.env` file next to `docker-compose.yml` (or set the variables in your NAS container UI):
  ```env
  SCVIEWER_AUTH_USER=admin
  SCVIEWER_AUTH_PASS=your-strong-password
  # Recommended when serving behind an HTTPS reverse proxy:
  SCVIEWER_COOKIE_SECURE=1
  SCVIEWER_TRUSTED_PROXIES=127.0.0.1/32,172.16.0.0/12
  ```
- **Non-root `PUID` / `PGID` support**: Match your NAS share UID/GID (e.g. `1026:100` on Synology or `1000:1000` on Linux); adjusts ownership of `/config` and `/cache` only and never touches `/manga`
- **Scheduled background incremental scanning**: Set `SCVIEWER_AUTO_SCAN_INTERVAL_MIN` (e.g. `30`) to detect external additions/deletions automatically with zero disk writes when unchanged

To run the headless web server directly with Python on Linux (no desktop dependencies required):

```bash
pip install -r requirements-server.txt
python server.py --host 0.0.0.0 --port 8765 --manga-dir /path/to/manga --read-only
```

### Option 3: Run from Source (Developers)

Requires Python 3.10+:

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Launch the desktop app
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

### 📂 Recursive Multi-Format Scanning & Fast Startup
- **Supported formats**: Multi-level nested folders (recursive up to depth 10, automatically skipping empty container folders and NAS system folders like `@eaDir` / `#recycle`, with mixed-folder support), archives (`ZIP` / `CBZ` / `RAR` / `CBR`, read directly in memory without extraction), and `PDF` (optional `pypdfium2`)
- **Smart cover detection**: Automatically checks `cover.*` → `folder.*` → `001.*` → `01.*` → `vol.01.*` → first image
- **ScanCache v2 & async incremental rescans**: Persists the scan index in `user_config/scan_cache.json` for instant startup recovery; rescans run asynchronously in the background (avoiding reverse-proxy timeouts) with fast incremental updates by default plus a "Full Rescan" option in the `⋯` menu, paired with multi-core thumbnail generation and a unified LRU cache (200MB → 150MB default) for page thumbnails and transcoded pages

### 🖼 Cover Wall, Bookshelves, Search & Filtering
- **Flexible browsing**: 28 items per page by default with a **customizable items-per-page input (10–100)** in Settings, page jump input, 3 cover density presets (Compact / Standard / Large), multiple sort modes (Name / Date Modified / Page Count / Random), and one-click random pick
- **Bookshelves (auto folder shelves + custom shelves)**: Automatically generates default shelves from top-level subfolders when present, plus full support for creating, renaming, and deleting custom shelves. Switch shelves from the top-left "Shelves" button and assign titles via the right-click menu or detail view (never moves or deletes original files)
- **Multi-dimensional filter panel & duplicate detection**: Debounced instant search plus a collapsible top filter panel supporting custom/auto tags (OR / AND), bookmarks, format (Folder / Archive / PDF), missing-cover filters, and **Duplicate Manga detection** (3-stage matching by DLsite code, normalized core/bilingual title, and high-similarity 2-grams with episode/volume distinction, grouping matches side-by-side with color frames and match reasons)
- **Tags & title badges**: Automatically parses `[...]` bracket tags from filenames, supports custom tag management and JSON import/export, and displays title metadata badges (Full Color, Uncensored, Anthology, Decensored, Preview, DL, Bonus, Tankobon, etc.)
- **In-app cover picker & custom covers**: Pick any internal page from a manga's thumbnail grid as its cover, or choose an external image from disk — persisted in `user_config/custom_covers/` across rescans

### 📖 Unified Detail View & Tri-Mode Reader (Double / Single / Long-Strip)
- **Two-column detail & preview view**: Click any cover to view metadata, synopsis, tags, next-episode recommendations, and a full page-thumbnail overview; defaults to **Double Page** as the primary action alongside **Single Page**, **Long-Strip**, thumbnail jump, and a full-size cover lightbox
- **Double Page mode & 3D page-turn animation**: Seamless 0px center-spine alignment with instant toggles for **First Page Half / Spread**, **RTL (manga) / LTR** reading direction, **center spine shadow**, toggleable **3D page-turn animation**, and a unified spread page-jump pill
- **Single Page Depth Crossfade & look-ahead preloading**: Toggleable **Depth Crossfade** transition in Single Page mode (respecting `prefers-reduced-motion`), backed by off-screen decoding with a 16-image LRU preloader and strip look-ahead loading for flicker-free turns
- **Collapsible floating toolbar & remote image compression**: Simplified reader header with a floating **"Tools ▾"** panel (zero layout shift) housing mode switches, zoom controls, reader preferences, and **4 image quality presets** (Original / High / Balanced / Saver — on-the-fly WebP/JPEG transcoding with disk cache for low-bandwidth remote NAS reading; PDFs render directly to WebP/JPEG)
- **Universal wheel paging & precision zoom**: Mouse wheel turns pages directly in Single and Double Page modes (with trackpad accumulation & cooldown) while Long-Strip scrolls smoothly; all three modes share `Ctrl` / `Cmd` / `Alt` + wheel (and trackpad pinch) plus toolbar zoom controls (30%–500%)
- **Next-episode recommendations**: Automatically detects series and episode numbers from filenames to suggest the next volume in both the detail view and the end-of-chapter banner

### 🏷 Synopsis & Metadata Scraping
- **Multi-source metadata scraping**: Supports **Local embedded files** (`ComicInfo.xml` / `info.json` / `galleryinfo.txt`, read directly in memory without extraction), **DLsite** (`RJ`/`BJ`/`VJ` code & keyword lookup with dynamic UI-language adaptation), **Bangumi** (official public REST API v0 for tankobon & manga), and **E-Hentai** (title search and cover SHA-1 hash lookup)
- **Offline-first localization & Chinese normalization**: Ships with a 376-entry offline fallback dictionary and automatic **EhTagTranslation** dictionary bootstrap for Chinese locales, optional `opencc` Traditional/Simplified normalization, and one-click **existing custom tag localization** (safely merging duplicates)
- **Interactive single-item & batch auto-scraping**: Preview candidates and apply synopses/tags (append or replace) directly from the detail view; configure high-confidence batch auto-scraping (with fast instant cancellation), request delay, and optional HTTP proxy in Settings
- **Synopsis management & search**: Collapsible synopsis panel with inline editing (`Ctrl+Enter` to save), indexed alongside titles by the main search bar

### 🎨 Themes, Headless Server & Security
- **6 themes, 3 UI languages & collapsible settings**: Dark (default), Light, Sepia, Midnight Blue, Obsidian, and Prism; built-in English, Traditional Chinese, and Simplified Chinese UI; Settings organized into 6 collapsible cards with Expand All / Collapse All
- **Windows 11 native window integration**: Frameless custom title bar retaining native window behavior — supports Win11 Snap Layouts, Aero Snap, edge resizing, and a dedicated taskbar icon
- **Headless server & security hardening**: Built-in web folder browser for headless mode, optional Cookie auth, read-only mode, and directory locking; hardened with same-origin CORS and cross-site mutation guards, strict thumbnail path boundaries, raster-only image proxy allowlists, and default CSP headers
- **File operations & safe reset**: Open in system file explorer, right-click context menu for add to shelf / rename / change cover / delete, and a one-click local data reset in Settings (never deletes your manga files)

---

## Usage Guide

### Basic Workflow
1. Launch SC-Viewer and click **"📂 Select Manga Folder"** to pick your root manga directory (auto-loaded in locked Docker/NAS deployments).
2. Wait for automatic scanning and thumbnail generation, then browse, switch **Bookshelves**, search, or use the **Filter Panel** (including Duplicate Detection).
3. Click a cover card to open the **Detail & Preview** view. Click any page thumbnail to jump directly to it, or start reading in **Double Page**, **Single Page**, or **Long-Strip** mode. Use the **"Tools ▾"** panel in the reader header to adjust mode, first-page layout, reading direction, page-turn animations, zoom, and image quality.
4. Right-click any card to **"Add to Shelf"** or **"Change Cover"** (also accessible from the `⋯` menu in the detail view).

### Keyboard & Mouse Shortcuts

| Shortcut | Action |
|----------|--------|
| `←` / `→` | Turn pages or scroll in reader; previous / next page on the library grid |
| Mouse Wheel | Turn pages in Single / Double Page modes; scroll vertically in Long-Strip mode |
| `Home` / `End` | Jump to first / last page (or top / bottom in strip mode) |
| `+` / `-` / `0` | Zoom in / zoom out / reset to 100% in reader (supports `Ctrl` & numpad) |
| `Ctrl` / `Cmd` / `Alt` + Wheel / Pinch | Cursor-anchored zoom in all reader modes (30%–500% strip; 100%–500% single/double) |
| `Ctrl+F` / `Cmd+F` | Focus search bar |
| `Ctrl+Shift+O` | Change manga root folder |
| `Ctrl+R` | Incremental rescan of current folder |
| `ESC` / `Right-Click` | Close overlays step-by-step (reader tools panel, reader, dialogs, lightbox, detail view, menus) |

---

## Troubleshooting & Logs

Both the packaged `SC-Viewer.exe` and `run.bat` **hide the console window by default**. Runtime output and errors are recorded in log files:

1. **View inside the app**: Click **`⋯`** in the top-right toolbar → **`Logs`** to view recent runtime events (auto-refreshes, with manual refresh and clear).
2. **If the app fails to start or crashes**: Open `user_config/logs/app.log` in the application folder (UTF-8 plain text, 2MB per file with up to 3 rotated backups `app.log.1`–`app.log.3`). Check for port conflicts (default `8765`) or exception tracebacks, and attach relevant snippets when reporting issues.
3. **Console debug mode (from source)**:
   ```bash
   python run.py --debug
   ```

---

## Configuration & Data Directory

Runtime data is stored alongside the application (mounted to `/config` and `/cache` in Docker; excluded from version control):

- **`user_config/settings.json`**: User preferences (missing keys automatically fall back to defaults)

| Field | Default | Description |
|-------|---------|-------------|
| `theme` | `"dark"` | Theme: `dark` / `light` / `sepia` / `midnight` / `obsidian` / `prism` |
| `root_folder` | `null` | Root manga library path |
| `sort` | `"name"` | Sort field: `name` / `date_modified` / `file_count` / `random` |
| `order` | `"asc"` | Sort direction: `asc` / `desc` |
| `per_page` | `28` | Manga items per page (customizable `10`–`100`) |
| `last_page` | `1` | Last visited page number |
| `lang` | OS locale | UI language: `en` / `zh-TW` / `zh-CN` |
| `reader_double_first_single` | `true` | Double Page mode first-page layout (`true` = half/single, `false` = spread) |
| `reader_double_direction` | `"rtl"` | Double Page reading direction: `rtl` (right-to-left) / `ltr` (left-to-right) |
| `reader_page_turn_anim` | `true` | Double Page 3D page-turn animation toggle |
| `reader_single_page_anim` | `true` | Single Page Depth Crossfade transition toggle |
| `reader_spine_shadow` | `true` | Double Page center spine shadow toggle |
| `reader_image_quality` | `"original"` | Reader image transfer quality: `original` / `high` / `balanced` / `saver` |
| `scraper_sources` | `["local","dlsite","bangumi","ehentai"]` | Enabled metadata sources and priority order |
| `scraper_delay_sec` | `3.0` | Batch scraper delay between requests in seconds (`1.0`–`10.0`) |
| `scraper_proxy` | `""` | Optional HTTP/HTTPS proxy URL |

- **Other runtime files**: `user_config/` also holds `bookmarks.json`, `custom_covers.json` & `custom_covers/`, `tag_definitions.json`, `manga_tags.json`, `shelves.json`, `metadata.json`, `ehtag_dict.json`, `scan_cache.json` (v2), and `logs/app.log`. Generated thumbnails and transcoded reader pages are stored in `.thumb_cache/` (`page_thumbs/` and `page_transcode/`).
- **Linux NAS / Docker environment variables**: See [`docker-compose.yml`](docker-compose.yml) and [`docs/10-config.md`](docs/10-config.md) for the full list of path overrides, auth, trusted proxies, read-only mode, scheduled scanning, and `PUID`/`PGID` options.

---

## For Developers

### Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python + FastAPI + Uvicorn |
| Image / Document / Locale Processing | Pillow, zipfile / rarfile (optional), pypdfium2 (optional), opencc-python-reimplemented (optional) |
| Frontend | Vanilla HTML5 + CSS3 + JavaScript (no framework, 34 modules) |
| Desktop Shell, Packaging & Container | pywebview + Win32 native window integration + Nuitka + Inno Setup 6 / Docker (`python:3.11-slim` + `unar` + `gosu`) |

### Tests & Documentation

```bash
# Run full unit test suite (pytest, 322 tests)
python -m pytest tests/ -v
```

Detailed module documentation is available in [`docs/`](docs/) (Traditional Chinese: API specs, scanner, thumbnail cache, data managers, frontend architecture, reader, desktop & headless entry points, pitfalls, configuration, coding standards, and changelog).

<details>
<summary><strong>Expand Project Structure</strong></summary>

```text
mangabu/
├── run.py                    # Windows desktop entry point (uvicorn + pywebview)
├── server.py                 # Pure web server entry point (Linux NAS / Docker headless mode)
├── run.bat                   # Windows launcher (hides console via pythonw)
├── Dockerfile                # Docker image definition (python:3.11-slim + unar + gosu)
├── docker-compose.yml        # Docker Compose deployment template
├── docker-entrypoint.sh      # Non-root PUID/PGID entrypoint wrapper
├── .github/workflows/        # GitHub Actions multi-arch Docker image workflow (amd64 / arm64)
├── build_nuitka.py           # Nuitka standalone build script (outputs SC-Viewer.exe)
├── build_installer.py        # Inno Setup installer build wrapper
├── installer/                # Inno Setup script (SC-Viewer.iss) & Chinese language packs
├── requirements.txt          # Full Python dependencies (including desktop shell)
├── requirements-server.txt   # Slim server-only dependencies (no pywebview)
├── README.md                 # Traditional Chinese README
├── README.zh-CN.md           # Simplified Chinese README
├── README.en.md              # English README (this file)
├── LICENSE                   # License (MIT + NO CLAUDE License, MITNC-1.0)
├── backend/
│   ├── main.py               # FastAPI server & 60 REST API routes
│   ├── scanner.py            # Multi-core recursive folder / archive / PDF scanner
│   ├── scan_cache.py         # ScanCache v2 index cache (fast restore & recursive incremental)
│   ├── page_cache.py         # Page list LRU cache
│   ├── thumbnail.py          # Pillow thumbnails & reader transcoding, locks & unified LRU pruning
│   ├── covers.py             # Custom cover manager (persisted in user_config/custom_covers/)
│   ├── bookmarks.py          # Bookmark manager
│   ├── settings.py           # Settings manager & OS locale detection
│   ├── tags.py               # Tag definitions, auto-tagging & tag localization
│   ├── shelves.py            # Bookshelf manager (auto folder shelves + custom shelves)
│   ├── metadata.py           # Synopsis & scrape record manager
│   ├── scrapers/             # Multi-source scraper engine (Local / DLsite / Bangumi / E-Hentai / EhTag / OpenCC)
│   ├── duplicates.py         # 3-stage duplicate manga detection & grouping engine
│   ├── next_episode.py       # Next-episode recommendation engine
│   ├── pdf.py                # PDF page renderer (optional pypdfium2, direct WebP/JPEG output)
│   ├── auth.py               # Lightweight HttpOnly Cookie auth & IP rate limiter
│   ├── logging_setup.py      # Rotating file logger
│   ├── win32_window.py       # Windows native frameless window, taskbar icon & Snap Layouts
│   ├── paths.py              # Source / packaged / Docker env path & mode resolver
│   └── utils.py              # Shared utilities (safe_print, atomic_write_json)
├── frontend/
│   ├── index.html            # Main page
│   ├── css/style.css         # Stylesheet (6 themes + detail view + tri-mode reader)
│   ├── js/                   # 34 vanilla JS modules (app, reader*, bookshelf*, scraper*, auth, etc.)
│   └── lang/                 # zh-TW / zh-CN / en locale packs (458 keys each)
├── icon/                     # SVG icons (31 icons)
├── logo/                     # Application logos (png / ico / svg)
├── tests/                    # pytest unit tests (28 files, 322 tests)
└── docs/                     # Technical documentation (01–11 + changelog)
```

</details>

<details>
<summary><strong>Expand Backend REST API Endpoints (60 endpoints)</strong></summary>

See [`docs/02-backend-api.md`](docs/02-backend-api.md) for full request/response schemas.

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/auth/status` | Auth enabled state and signed-in identity (public allowlist) |
| POST | `/api/auth/login` | Verify credentials and issue HttpOnly Session Cookie (IP rate-limited) |
| POST | `/api/auth/logout` | Clear Session Cookie and sign out |
| GET | `/api/status` | Server status, scan progress, manga count, root folder, and capability flags |
| GET | `/api/logs` | Recent application logs |
| DELETE | `/api/logs` | Clear logs and rotated backups |
| GET | `/api/folders` | List server-side subdirectories (headless mode only) |
| POST | `/api/select-folder-path` | Select root manga folder by server path and scan (headless mode only) |
| POST | `/api/select-folder` | Open native folder picker and scan |
| POST | `/api/rescan` | Async background rescan (`mode=incremental` default or `mode=full`, returns 202) |
| GET | `/api/manga` | Paginated manga list (shelf, title/synopsis search, sort, bookmark / tag / format / no-cover / duplicate filters) |
| GET | `/api/thumbnail/{manga_id}` | Cover thumbnail (JPEG) |
| POST | `/api/open/{manga_id}` | Open manga in system file explorer |
| GET | `/api/random` | Pick a random manga (optional `shelf_id` scope) |
| GET | `/api/manga/{manga_id}/next-episode` | Next-episode recommendation |
| POST | `/api/set-cover/{manga_id}` | Upload custom cover (multipart/form-data) |
| POST | `/api/pick-cover/{manga_id}` | Pick and apply cover via native file dialog |
| POST | `/api/pick-cover-file/{manga_id}` | Pick cover via native dialog (returns path & preview) |
| POST | `/api/apply-cover/{manga_id}` | Apply previously allowlisted picked cover |
| POST | `/api/manga/{manga_id}/cover-from-page` | Set a specific internal page as cover |
| POST | `/api/bookmark/{manga_id}` | Toggle bookmark |
| GET | `/api/bookmarks` | List bookmarked manga IDs |
| GET | `/api/settings` | Get user settings |
| PUT | `/api/settings` | Update user settings (partial update with strict validation) |
| GET | `/api/manga/{manga_id}/pages` | List pages in a manga |
| GET | `/api/manga/{manga_id}/page/{page_index}` | Page image (supports optional `quality` & `fmt` on-the-fly transcoding) |
| GET | `/api/manga/{manga_id}/page/{page_index}/thumb` | Page preview thumbnail (200px JPEG) |
| POST | `/api/cache/clear` | Clear thumbnail & transcoded page cache (preserves custom covers) |
| GET | `/api/cache/stats` | Cache statistics |
| POST | `/api/app/reset` | Reset local cache and user data (never deletes manga files) |
| GET | `/api/manga/{manga_id}/tags` | Get manga tags and auto-tags |
| POST | `/api/manga/{manga_id}/tags` | Set manga tags |
| GET | `/api/tags/definitions` | List all tag definitions (with counts) |
| POST | `/api/tags/definition` | Create tag definition |
| PUT | `/api/tags/definition/{tag_id}` | Update tag definition |
| DELETE | `/api/tags/definition/{tag_id}` | Delete tag definition |
| GET | `/api/tags/export` | Export tag definitions JSON |
| POST | `/api/tags/import` | Import tag definitions |
| GET | `/api/tags/manga-ids` | Set of tagged manga IDs |
| DELETE | `/api/manga/{manga_id}` | Delete manga and associated metadata |
| PUT | `/api/manga/{manga_id}/rename` | Rename manga and migrate associated metadata |
| GET | `/api/manga/{manga_id}/metadata` | Get manga synopsis and scrape record |
| PUT | `/api/manga/{manga_id}/metadata` | Manually edit or clear manga synopsis |
| POST | `/api/scraper/search` | Single-item metadata search (including cover hash lookup) |
| POST | `/api/scraper/apply/{manga_id}` | Apply scraped synopsis & tags (append or replace) |
| POST | `/api/scraper/batch/start` | Start background batch auto-scraping |
| GET | `/api/scraper/batch/status` | Poll batch scraping progress and stats |
| POST | `/api/scraper/batch/cancel` | Cancel running batch scrape task |
| GET | `/api/scraper/ehtag-dict/status` | Check EhTag dictionary and OpenCC status |
| POST | `/api/scraper/ehtag-dict/update` | Update EhTagTranslation dictionary online |
| POST | `/api/scraper/localize-tags` | Batch-localize and normalize existing custom tags for the current UI language |
| GET | `/api/scraper/image-proxy` | Allowlisted, raster-validated candidate thumbnail proxy |
| GET | `/api/shelves` | List all bookshelves (auto folder shelves + custom shelves) |
| POST | `/api/shelves` | Create a custom bookshelf |
| PUT | `/api/shelves/{shelf_id}` | Rename a custom bookshelf |
| DELETE | `/api/shelves/{shelf_id}` | Delete a custom bookshelf (never deletes manga files) |
| GET | `/api/manga/{manga_id}/shelves` | Get bookshelves containing a manga |
| PUT | `/api/manga/{manga_id}/shelves` | Replace bookshelf memberships for a manga |
| POST | `/api/shelves/{shelf_id}/manga/{manga_id}` | Add a manga to a bookshelf |
| DELETE | `/api/shelves/{shelf_id}/manga/{manga_id}` | Remove a manga from a bookshelf |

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
