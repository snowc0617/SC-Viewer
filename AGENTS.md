# AGENTS.md — SC-Viewer 開發指南

> 本文件是 AI 助手的**唯一入口**，已合併原 `agent.md` 的完整開發規範。
> 前段是高效速查；完整技術文件請見 [`docs/`](docs/)。
>
> **版本歷史**：主 [`docs/changelog.md`](docs/changelog.md) 僅保留最近 5~10 個版本；
> 更早的記錄封存於 [`docs/changelog-archive.md`](docs/changelog-archive.md)。
> **除非排查歷史回歸 Bug，否則無需讀取封存檔。**

---

## 專案簡介

**SC-Viewer** 是一個前後端分離架構的本機漫畫管理桌面應用程式。

- **用途**：管理本機漫畫資料夾，透過封面牆瀏覽漫畫
- **運行方式**：`python run.py` → 啟動 FastAPI 後端 (port 8765) + pywebview 桌面視窗
- **當前版本**：v0.8.0-beta
- **平台**：Windows 10 / 11（後續更新計畫支援 macOS / Linux）
- **語言**：程式註解與文件使用繁體中文

## 快速指令

```bash
python run.py                              # 啟動桌面應用（後端 + pywebview）
python run.py --debug                      # 開發模式（右鍵 → Inspect 開啟 DevTools）
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765  # 僅後端（瀏覽器測試用）
python -m pytest tests/ -v                 # 執行單元測試（tests/ 目錄）
pip install -r requirements.txt            # 安裝依賴
```

- **沒有 lint、沒有 CI** — 此專案目前無自動化驗證基礎設施
- 測試框架為 pytest（`tests/` 共 **127 個**）
- 僅有的語法檢查是 ad-hoc 的 `python -m py_compile backend/module.py` 和 `node --check frontend/js/app.js`（新模組亦需 `node --check`）

## 技術架構

```
┌─────────────────────────────────────────┐
│  pywebview 桌面視窗                     │
│  ┌───────────────────────────────────┐  │
│  │  frontend/ (HTML/CSS/JS)          │  │
│  │  - index.html                     │  │
│  │  - css/style.css (6 主題)         │  │
│  │  - lang/ (zh-TW/zh-CN/en)         │  │
│  │  - js/app.js (主要邏輯)           │  │
│  │  - js/i18n.js (國際化)            │  │
│  │  - js/next-episode.js (下一話)    │  │
│  │  - js/titlebar.js (自繪標題列)    │  │
│  │  - js/tags.js (標籤系統)          │  │
│  │  - js/loading.js (載入指示)       │  │
│  │  - js/scan-progress.js (掃描進度) │  │
│  │  - js/logs.js (日誌檢視)          │  │
│  │  - js/context-menu.js (右鍵選單)  │  │
│  │  - js/motion.js (進場/退場動效)   │  │
│  │  - js/filter-panel.js (篩選面板)  │  │
│  │  - js/card-badges.js (標題徽章)   │  │
│  │  - js/app-reset.js (本地重置)     │  │
│  │  - js/ui-shell.js (外殼選單/密度) │  │
│  │  - js/cover-picker.js (內頁挑封面)│  │
│  │  - js/reader-preloader.js (預載)  │  │
│  │  - js/reader-zoom.js (縮放控制)   │  │
│  └──────────┬────────────────────────┘  │
│             │ HTTP (localhost:8765)     │
│  ┌──────────▼────────────────────────┐  │
│  │  backend/ (Python FastAPI)        │  │
│  │  - main.py (API 路由)             │  │
│  │  - scanner.py (掃描)              │  │
│  │  - scan_cache.py (掃描快取)       │  │
│  │  - page_cache.py (頁面清單快取)   │  │
│  │  - thumbnail.py (Pillow 縮圖)     │  │
│  │  - covers.py (自訂封面)           │  │
│  │  - bookmarks.py (書籤)            │  │
│  │  - settings.py (設定)             │  │
│  │  - tags.py (標籤)                 │  │
│  │  - next_episode.py (下一話)       │  │
│  │  - pdf.py (PDF 渲染)              │  │
│  │  - logging_setup.py (日誌)        │  │
│  │  - win32_window.py (Win 原生視窗) │  │
│  │  - paths.py (路徑)                │  │
│  │  - utils.py (safe_print)          │  │
│  └───────────────────────────────────┘  │
└─────────────────────────────────────────┘
```

## 架構備忘

- **前端後端分離但同行程**：FastAPI 在 daemon thread 中運行，pywebview 在主執行緒阻塞。所有通訊走 `localhost:8765` HTTP。
- **啟動復原掃描**：伺服器啟動時 `lifespan` handler 在背景執行非阻塞掃描恢復（讀 `settings.json` 的 `root_folder`），期間 `/api/status` 回傳 `scan_state: "restoring"`。
- **頁面縮圖快取採容量上限 LRU 持久化**（v0.7.24）：`_clean_page_thumbs_cache()` 在啟動時呼叫 `thumbnail_mgr.prune_page_thumbs()`（超過 200MB 才淘汰最舊檔案至 150MB），命中前以來源 `mtime` 驗證新鮮度。
- **前端 JS 為原生模組**（無框架）：17 個 JS 檔案以 IIFE 封裝，`apiCall()` 是統一的 fetch wrapper（FormData 上傳除外），DOM 元素引用快取在 `DOM.*` 物件中。`app.js` 約 3750 行 — 是已知的技術債巨石。**動效（進場/退場）統一由 `js/motion.js` 管理**，`window.Motion` 提供 `exit` / `enter` / `abort` / `syncScrollLock`。
- **多語言**：`frontend/lang/` 下有 zh-TW、zh-CN、en 三個 JSON 語言包（各 269 個鍵），`data-i18n` 屬性驅動前端翻譯。
- **視窗是無邊框的**（v0.7.7／v0.7.29 Windows 原生升級）：Windows 端透過 `backend/win32_window.py`（`SetCurrentProcessExplicitAppUserModelID` + 多解析度 `sclogo.ico` `WM_SETICON` + `SetWindowSubclass` 攔截 `WM_NCCALCSIZE`）保留原生視窗樣式並僅隱藏標題列高度，原生支援 Win11 貼齊列（Snap Layouts）、Aero Snap、邊緣縮放與不蓋工作列的原生最大化；前端 `#app-header` 非互動區改走 `WindowControls.start_drag()` 觸發 `WM_NCLBUTTONDOWN(HTCAPTION)`。非 Windows 平台仍以 `frameless=True` 與 `.pywebview-drag-region` 運作。
- **日誌與終端機**：`backend/logging_setup.py` 將 `_safe_print`、`uvicorn.error` 與未捕獲例外寫入 `user_config/logs/app.log`（UTF-8、2MB × 3 份輪替）；`setup_logging()` 在 `run.py` 與 FastAPI lifespan 各呼叫一次（冪等）。`run.bat`（`pythonw`）與 `build_nuitka.py`（`--windows-console-mode=disable`）已隱藏終端機視窗，無主控台下 `run.py` 透過 `log_config=None` 避開 Uvicorn `isatty()` 崩潰，前端頂欄「⋯」更多選單中的「日誌」項目可即時檢視／清除。測試未呼叫 `setup_logging()` 時 `_safe_print` 仍走終端機，避免污染使用者日誌。
- **設定與快取皆為本機檔案**：`user_config/`（JSON 持久化，含 `settings.json`、`bookmarks.json`、`scan_cache.json`、`logs/app.log` 等）、`.thumb_cache/`（JPEG 縮圖快取）。`user_config/` 與 `.thumb_cache/` **整個目錄**皆在 `.gitignore` 中（內含使用者漫畫庫的絕對路徑，不可進版控）。

## 極易踩中的陷阱

1. **所有後端 `print()` 必須用 `_safe_print()`**（`from backend.utils import safe_print as _safe_print`）。Windows cp950 終端機列印日文漫畫名稱會拋 `UnicodeEncodeError`；v0.7.11 起日誌就緒後 `_safe_print()` 會同時寫入 `user_config/logs/app.log`（仍會安全輸出終端機）。
2. **漫畫 ID 用 MD5 雜湊前 12 字元**，不是 base64。base64 會超過 Windows 260 字元路徑上限。
3. **`per_page` 預設是 28**（不是常見的 20）。`settings.py` 和 `main.py` 的 Query 預設值必須一致。
4. **壓縮檔（ZIP/CBZ/RAR/CBR）絕不解壓到硬碟** — 所有圖片讀取皆透過 `zipfile.read()` / `rarfile.read()` 在記憶體中完成，用 `io.BytesIO` 傳遞。
5. **RAR 支援是可選的** — 系統若無 `unrar` 命令列工具，`rarfile` 匯入會失敗，`_RARFILE_AVAILABLE` 設為 `False`，CBR/RAR 檔案直接跳過。不要假設 RAR 一定可用。
6. **`save()` 一律回傳 boolean，且失敗要回滾** — `settings.py`、`bookmarks.py`、`covers.py` 自 v0.7.6 起不再靜默吞錯；API 端點收到 `False` 要回 500，批次流程記錄後繼續。新增 manager 時比照辦理，不要只 `_safe_print()`。
7. **縮圖一律走 `ThumbnailManager._process_and_save()`** — 封面／頁面 × 檔案／位元組／PIL 五條路徑共用同一管線（v0.7.6 修復了 `generate_from_bytes()` 對小圖塞進 400×400 方框的不一致，v0.7.23 補入原子落盤與 PIL 直通）。新增變體時不要自己寫 resize。
8. **Windows 無邊框視窗不可用 `FormBorderStyle.None` + JS 拖曳** — v0.7.29 起 Windows 改採 `frameless=False` 搭配 `backend/win32_window.py` 在 `before_show` 攔截 `WM_NCCALCSIZE` 移除原生標題列、停用 `customize.js` 的 `SetWindowPos` 拖曳，改以 `PostMessageW` → `WM_NCLBUTTONDOWN(HTCAPTION)` 拖曳，同時在啟動最前面呼叫 `SetCurrentProcessExplicitAppUserModelID` 並套用多解析度 `logo/sclogo.ico`（否則啟動時工作列會顯示 Python 預設圖示，且拉到頂端無法觸發 Win11 貼齊列）。注意 pywebview 事件回呼參數名稱必須叫 `window` 才會傳入視窗物件。

> 完整陷阱清單與歷史案例見 [`docs/09-pitfalls.md`](docs/09-pitfalls.md)。

## 技術文檔索引

| 文檔 | 說明 | 適用場景 |
|------|------|----------|
| [專案概覽](docs/01-overview.md) | 架構、檔案清單、快速指令 | 初次了解專案 |
| [後端 API](docs/02-backend-api.md) | 完整 36 個 API 端點說明 | 開發/修改 API |
| [漫畫掃描器](docs/03-scanner.md) | ID 系統、封面偵測、壓縮檔支援 | 修改掃描邏輯 |
| [縮圖與快取](docs/04-thumbnail.md) | 縮圖生成、快取管理、清理機制 | 修改縮圖行為 |
| [資料管理器](docs/05-data-managers.md) | CoverManager、BookmarkManager、SettingsManager | 修改持久化邏輯 |
| [前端架構](docs/06-frontend.md) | HTML/CSS/JS 架構、狀態管理、6 種主題、右鍵選單、標籤系統、國際化 | 修改前端功能 |
| [漫畫閱讀器](docs/07-reader.md) | 翻頁式、長條式閱讀、預覽頁 | 修改閱讀器 |
| [桌面進入點](docs/08-run-entry.md) | run.py、pywebview、生命週期、靜態路由 | 修改啟動流程 |
| [已知陷阱](docs/09-pitfalls.md) | 開發注意事項與規範 | 開發前必讀 |
| [設定檔與快取](docs/10-config.md) | user_config/ 設定檔、.thumb_cache/ 快取結構 | 了解持久化 |
| [版本歷史](docs/changelog.md) | 最近 5~10 個版本；更早的封存於 [`changelog-archive.md`](docs/changelog-archive.md) | 查閱近期變更；**僅排查歷史回歸 Bug 時**才讀封存檔 |

> ⚠️ `docs/changelog-archive.md` 只在排查歷史回歸 Bug 時閱讀；日常開發不需要打開。

## 開發規範

> ⚠️ **強制性規範** — 所有程式碼變更必須遵守以下規則，以防止技術債累積與程式碼腐化。

### Python 後端開發規範

#### P1. 消除重複邏輯 — DRY 原則

❌ **禁止**：在 7 個 API 端點中重複漫畫查詢邏輯：
```python
manga = next((m for m in _manga_list if m["id"] == manga_id), None)
if not manga:
    raise HTTPException(status_code=404, detail="找不到指定的漫畫")
```

✅ **必須**：抽取為共用輔助函式，集中定義一次：
```python
def _get_manga_or_404(manga_id: str) -> dict:
    """在主模組中定義為模組層級私有函式"""
    manga = next((m for m in _manga_list if m["id"] == manga_id), None)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")
    return manga
```

同樣規則適用於：
- `scanner.py`：`_scan_single_folder` 與 `_scan_single_archive` 中建立 `manga_info` 的重複邏輯應抽取為 `_build_manga_info()` 輔助方法
- `thumbnail.py`：`generate` 與 `generate_from_bytes` 的圖片處理步驟應共享 `_process_and_save()` 私有方法

#### P2. 圖片處理邏輯必須一致

✅ **已於 v0.7.6 修復**：`generate_from_bytes()` 曾對寬度 ≤ 400px 的圖片使用 `img.thumbnail()`（塞進 400×400 方框），與 `generate()` 的「不處理」不一致（300×900 的細長封面會被壓成 133×400）。現在四條路徑共用 `ThumbnailManager._process_and_save()`。

✅ **必須**：新增任何縮圖變體（file/bytes、cover/page）時呼叫 `_process_and_save()`，不得自行複製縮放程式碼。縮放規則：
```python
if orig_width > max_width:
    ratio = max_width / orig_width
    new_height = int(orig_height * ratio)
    img = img.resize((max_width, new_height), Image.LANCZOS)
# else: 不做任何處理（等比例縮放僅在超出時觸發）
```

#### P3. save() 方法不可靜默吞掉錯誤

✅ **已於 v0.7.6 修復**：`settings.py`、`bookmarks.py`、`covers.py` 的 `save()` 過去只 `_safe_print()` 就吞掉 `OSError`，呼叫方無從得知。現在一律回傳 boolean。

✅ **必須**：儲存失敗必須讓呼叫方能感知：
```python
def save(self) -> bool:
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(self._settings, f, ensure_ascii=False, indent=2)
        return True
    except OSError as e:
        _safe_print(f"[settings] write failed: {e}")
        return False
```

呼叫方需檢查回傳值並做出適當處理：
- **API 端點**（設定、書籤、封面）→ 失敗回 `HTTPException(500, "…寫入失敗，請確認 user_config/ 的寫入權限與磁碟空間")`
- **批次流程**（刪除／重新命名後的關聯資料遷移）→ `_safe_print()` 記錄並繼續，不讓主操作失敗
- **寫入失敗必須回滾記憶體狀態**，避免「畫面顯示成功、重啟後消失」；`toggle()` 這類回傳狀態的方法以 `None` 表示未變更

#### P4. 檔案操作前必須檢查存在性

✅ **必須**：在任何依賴外部目錄/檔案的操作前檢查存在性：
```python
# run.py: setup_static_files()
if not frontend_dir.is_dir():
    raise RuntimeError(f"前端目錄不存在：{frontend_dir}")
```

#### P5. API 端點結構規範

✅ **必須**：每個 API 端點函式遵循以下結構：
```python
@app.get("/api/endpoint")
async def endpoint_name(
    param: type = Query(default, ge=min, le=max, description="說明")
):
    """中文 docstring：說明端點用途、參數、回傳格式"""
    # 步驟 1：參數驗證與邊界檢查
    # 步驟 2：核心邏輯
    # 步驟 3：回傳標準格式 JSON
```

- 使用 FastAPI `Query`/`Path`/`File` 做參數驗證（不要手動檢查型別）
- 錯誤情況擲出 `HTTPException`（不要回傳自訂 error JSON）
- 所有端點 docstring 使用繁體中文

#### P6. 匯入順序規範

✅ **必須**：所有 Python 檔案遵循匯入順序：
```python
# 1. 標準庫
import hashlib
from pathlib import Path

# 2. 第三方庫
from PIL import Image
from fastapi import FastAPI

# 3. 本地模組
from .utils import safe_print as _safe_print
```

- 不使用 `import *`
- 可選依賴（rarfile, natsort）使用 try/except 包裹，設定 `_AVAILABLE` 標記

#### P7. 錯誤隔離模式

✅ **必須**：批量處理時，單一項目失敗不得中斷整體流程：
```python
for item in items:
    try:
        process_single(item)
    except Exception as e:
        _safe_print(f"[module] skipped bad item {item}: {e}")
        # 繼續處理下一個
```

### JavaScript 前端開發規範

#### J1. 單一檔案不得超過 500 行

❌ **現有問題**：`app.js` 約 3750 行，是所有前端邏輯的巨石 (monolith)。

✅ **必須**：新功能必須拆分為獨立 JS 檔案：
```
frontend/js/
├── app.js          # 初始化、狀態、事件綁定（~400 行 max）
├── api.js          # API 通訊層
├── grid.js         # 漫畫網格渲染
├── lightbox.js     # 燈箱與預覽頁
├── reader.js       # 漫畫閱讀器
├── settings-ui.js  # 設定對話框
└── utils.js        # 共用工具函式
```

過渡期規則：
- **修改現有功能**：可留在 `app.js` 中
- **新增功能**：必須建立新檔案，在 `index.html` 中以 `<script>` 引入
- **重構現有功能**：若修改超過 50 行，必須將該功能拆分到新檔案

#### J2. DOM 操作必須使用快取參考

❌ **禁止**：在函式內直接使用 `document.getElementById()` 查詢已快取的元素：
```javascript
// ❌ 錯誤 — DOM 物件中已有 cacheStatsText
const statsEl = document.getElementById("cache-stats-text");
```

✅ **必須**：使用 `DOM` 快取物件中已定義的參考：
```javascript
// ✅ 正確
const statsEl = DOM.cacheStatsText;
```

✅ **唯一例外**：`DOM` 物件中未快取的元素（動態生成的元素），才能使用直接查詢，但必須加上 null guard：
```javascript
const el = document.getElementById("dynamic-element");
if (!el) return;
```

#### J3. 動態建立的 Observer 必須有生命週期管理

✅ **已於 v0.7.6 修復**：`buildScrollStrip()` 過去每次呼叫都建立新的 `IntersectionObserver` 而不斷開舊的（切換閱讀模式反覆操作會持續累積）。現在以模組層級 `stripObserver` 保存，重建前與 `closeReader()` 時都會 `disconnect()`。

✅ **必須**：任何建立 Observer、EventSource、計時器的函式，必須在清理時釋放資源：
```javascript
let stripObserver = null;

function buildScrollStrip() {
    // 先斷開舊的
    if (stripObserver) stripObserver.disconnect();
    stripObserver = new IntersectionObserver(...);
}

function closeReader() {
    // 清理時斷開
    if (stripObserver) {
        stripObserver.disconnect();
        stripObserver = null;
    }
}
```

#### J4. API 請求必須透過 apiCall 統一處理

❌ **禁止**：在非特殊情況下直接使用 `fetch()`：
```javascript
// ❌ 錯誤 — 無統一錯誤處理，無 Toast 通知
const response = await fetch(`${API_BASE}/cache/stats`);
```

✅ **必須**：所有 API 請求透過 `apiCall()`：
```javascript
// ✅ 正確
const stats = await apiCall("/cache/stats");
```

✅ **唯一例外**：`FormData` 上傳（`confirmCoverUpload`）因無法設定 JSON Content-Type，可使用直接 fetch。其他所有情況必須用 `apiCall`。

#### J5. 魔術數字必須定義為命名常數

❌ **禁止**：在邏輯中直接使用未命名的數字：
```javascript
// ❌ 到處散落的魔術數字
if (state.readerZoom <= 1.01) { ... }
let newZoom = Math.min(5.0, state.readerZoom + 0.15);
setTimeout(() => { ... }, 3000);
DOM.readerViewport.scrollBy({ top: 300 });
```

✅ **必須**：在檔案頂部定義命名常數（與現有 `DEFAULT_PER_PAGE`、`SEARCH_DEBOUNCE_MS` 風格一致）：
```javascript
const ZOOM_STEP = 0.15;
const ZOOM_MIN = 0.3;
const ZOOM_MAX = 5.0;
const ZOOM_RESET_THRESHOLD = 1.01;
const TOAST_DURATION_MS = 3000;
const KEYBOARD_SCROLL_PX = 300;
const COVER_FILE_MAX_SIZE = 20 * 1024 * 1024;
const STRIP_EAGER_COUNT = 5;
```

#### J6. 模態框操作必須遵循統一模式

✅ **必須**：所有模態框的開/關函式遵循相同結構（v0.7.13 起關閉一律走退場動效）：
```javascript
function openXxxModal() {
    // 1. 初始化/重設狀態
    // 2. 設定 DOM 內容
    // 3. DOM.xxx.style.display = "flex";
    // 4. openOverlay(DOM.xxx);          // 取消殘留退場 + 同步背景捲動鎖
}

function closeXxxModal() {
    closeOverlay(DOM.xxx, () => {
        // 以下清理一律延後到退場動效結束後才執行：
        // 1. DOM.xxx.style.display = "none";
        // 2. 清除圖片 src（釋放資源）
        // 3. 清除相關 state 屬性
        // 4. 斷開 Observer/計時器
        //    背景捲動鎖不需要手動處理，closeOverlay() 內會 syncScrollLock()
    });
}
```

- **清理不能提前**：先清 `src`／`innerHTML` 再播退場，會看到「內容先消失、空殼才淡出」
- **不要用裸賦值鎖 `body.overflow`**：`display: none` 無法被 `transition` 補間，
  退場是「加 `.is-closing` → 等時長 → 才收合」的兩段式流程，
  解鎖若用裸賦值會把之後開啟的模態框一起解鎖（詳見 `docs/09-pitfalls.md` 陷阱 24）
- **鎖定捲動時版面必須完全不動**：`body` 的 `overflow-y` 會傳播到 viewport，關掉捲軸會讓
  整頁寬 8px、背景一起位移。`style.css` 的 `html` 規則已有 `scrollbar-gutter: stable`，
  不要移除（陷阱 26）
- 新增 overlay／浮層時，退場時長請沿用 `window.Motion` 的 `EXIT_*_MS` 常數，
  不要另外寫魔術數字

#### J7. 狀態變更必須透過集中式函式

❌ **禁止**：在多處直接修改 `state` 物件的屬性：
```javascript
// ❌ 散落在各處的原始賦值
state.page = 1;
state.totalPages = data.total_pages;
```

✅ **必須**：透過 `loadManga()` 等資料載入函式統一更新狀態。若需要部分更新，必須在函式內部完成所有相關狀態的同步更新，不允許跨函式散落的賦值。

#### J8. 參數驗證防禦性程式設計

✅ **必須**：所有接受外部參數的函式加入基本驗證：
```javascript
function openLightbox(manga) {
    if (!manga || !manga.id) {
        console.error("[Lightbox] invalid manga object");
        return;
    }
    // ...
}

async function toggleBookmark(mangaId) {
    if (!mangaId || typeof mangaId !== "string") {
        console.error("[Bookmark] invalid mangaId");
        return false;
    }
    // ...
}
```

### 通用規範（前後端皆適用）

#### G1. 不可為新功能新增全域變數

- **後端**：新狀態變數必須封裝在類別或現有 manager 中，不可再新增 `main.py` 模組層級變數
- **前端**：新模組使用 IIFE 或區塊作用域封裝，不可再汙染全域命名空間

#### G2. 修改現有功能前先閱讀對應文檔

- 修改 API → 先讀 `docs/02-backend-api.md`
- 修改掃描器 → 先讀 `docs/03-scanner.md` + `docs/09-pitfalls.md`
- 修改閱讀器 → 先讀 `docs/07-reader.md`
- 修改前端 → 先讀 `docs/06-frontend.md`
- 查閱過往變更 → 先讀 `docs/changelog.md`

#### G3. 所有變更必須更新對應文檔

| 變更類型 | 需更新的文檔 |
|----------|-------------|
| 新增/修改 API | `docs/02-backend-api.md` |
| 修改掃描邏輯 | `docs/03-scanner.md` |
| 修改縮圖行為 | `docs/04-thumbnail.md` |
| 修改持久化 | `docs/05-data-managers.md` |
| 修改前端功能 | `docs/06-frontend.md` |
| 修改閱讀器 | `docs/07-reader.md` |
| 修改啟動流程 | `docs/08-run-entry.md` |
| 發現新陷阱 | `docs/09-pitfalls.md` |
| 新增設定/快取 | `docs/10-config.md` |
| 任何功能變更 | `docs/changelog.md`（在頂部新增版本條目；主檔超過 10 個版本時，將最舊的移到 `docs/changelog-archive.md`） |

#### G4. 提交訊息規範

- 使用繁體中文
- 格式：`<動詞>了<內容>` 或 `<名詞>：<說明>`
- 範例：`新增了長條式閱讀功能`、`修復了縮圖快取永遠顯示計算中的問題`

#### G5. 禁止複製貼上程式碼

- 如果需要使用現有邏輯，**重構為共用函式**後再引用
- 3 行以上的重複邏輯即視為需重構的技術債
- 不允許「先複製再重構」的做法 — 重構必須在複製之前

---

## 程式碼審查檢查清單

每次提交前自我檢查：

### 後端檢查
- [ ] 所有 `print()` 使用 `_safe_print()`
- [ ] API 端點使用 FastAPI 參數驗證（Query/Path/File）
- [ ] 錯誤情況擲出 `HTTPException`（非自訂 JSON）
- [ ] 無重複的邏輯區塊（與現有程式碼比對）
- [ ] `save()` 方法回傳 boolean 或擲出例外
- [ ] 檔案操作前有存在性檢查
- [ ] 圖片處理邏輯與現有行為一致
- [ ] 匯入順序正確（標準 → 第三方 → 本地）

### 前端檢查
- [ ] 新功能拆分到獨立 JS 檔案（非繼續堆在 app.js）新檔案需要用到舊檔案的邏輯時，直接從舊檔案 import 進來使用。這能確保技術債不再繼續膨脹。
- [ ] 使用 `DOM.*` 快取參考（非直接 `getElementById`）
- [ ] Observer/計時器有生命週期管理（建立 + 銷毀）
- [ ] API 請求使用 `apiCall()`（非裸 `fetch()`）
- [ ] 魔術數字定義為常數
- [ ] 模態框開/關遵循統一模式（`openOverlay()` / `closeOverlay()`，清理延後到退場結束）
- [ ] 參數有基本驗證
- [ ] 無新增全域變數

### 文檔更新
- [ ] 對應的 `docs/*.md` 已更新
- [ ] `docs/changelog.md` 已新增版本條目
- [ ] 若新增跨模組引用，AGENTS.md 或 doc 交叉引用已更新
