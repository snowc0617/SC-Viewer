# SC-Viewer 開發指南

> 給 AI 助手（Claude 等）的專案上下文指南。下次對話開始時可參考此文件快速理解專案。

## 專案概覽

**SC-Viewer** 是一個前後端分離架構的本機漫畫管理桌面應用程式。

- **用途**：管理本機漫畫資料夾，透過封面牆瀏覽漫畫
- **運行方式**：`python run.py` → 啟動 FastAPI 後端 (port 8765) + pywebview 桌面視窗
- **當前版本**：v1.3（含長條式縮放重構）
- **平台**：Windows 11（也支援 macOS/Linux）
- **語言**：程式註解與文件使用繁體中文
- **專案 Logo**：`logo/sclogo.png`（掛載到 `/logo/sclogo.png`）

## 技術架構

```
┌─────────────────────────────────────────┐
│  pywebview 桌面視窗                       │
│  ┌───────────────────────────────────┐  │
│  │  frontend/ (HTML/CSS/JS)          │  │
│  │  - index.html                     │  │
│  │  - css/style.css (5 主題)         │  │
│  │  - js/app.js (主要邏輯)           │  │
│  └──────────┬────────────────────────┘  │
│             │ HTTP (localhost:8765)      │
│  ┌──────────▼────────────────────────┐  │
│  │  backend/ (Python FastAPI)        │  │
│  │  - main.py (API 路由)             │  │
│  │  - scanner.py (掃描)              │  │
│  │  - thumbnail.py (Pillow 縮圖)     │  │
│  │  - covers.py (自訂封面)           │  │
│  │  - bookmarks.py (書籤)            │  │
│  │  - settings.py (設定)             │  │
│  │  - utils.py (safe_print)          │  │
│  └───────────────────────────────────┘  │
└─────────────────────────────────────────┘
```

## 關鍵技術決策（注意事項）

### 1. 漫畫 ID 系統（MD5 雜湊）

❗ **非常重要**：漫畫 ID 使用 MD5 雜湊的前 12 字元，**不是** base64 編碼。

```python
# scanner.py:make_id()
raw = str(relative_path).replace("\\", "/")
return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]
```

**原因**：base64 編碼完整相對路徑（如 `E:\download\manga\長い名前のフォルダ\...`）會產生超過 260 字元的快取檔名，Windows 路徑限制導致 Pillow 儲存失敗（`FileNotFoundError`），整個掃描結果被丟棄。

⚠️ `decode_id()` 是相容性 stub，無法反向解碼（這點也寫在文件字串中）。

### 2. cp950 安全輸出（safe_print）

❗ **非常重要**：**所有**後端 `print()` 呼叫**必須使用** `_safe_print()`（從 `backend/utils.py` 導入）。

```python
from .utils import safe_print as _safe_print
_safe_print(f"[module] message with possibly non-cp950 chars")
```

**原因**：Windows 繁體中文環境的預設終端編碼是 cp950。當 print() 輸出包含日文漢字（漫畫名稱中很常見）時，會拋出 `UnicodeEncodeError`。若這發生在例外處理常式內，錯誤會向上傳播並銷毀整批掃描結果。

✅ v1.0 已將所有六個後端模組的 print() 替換為 _safe_print()。

### 3. 自訂封面系統

- 使用者可為無封面漫畫手動上傳封面圖片
- 圖片複製到 `.thumb_cache/custom_covers/` 目錄
- 對應關係記錄在 `custom_covers.json`
- 前端在燈箱中有「更換封面」按鈕（即使漫畫已有封面也能更換）
- API 端點：`POST /api/set-cover/{manga_id}`（multipart/form-data）

### 4. 應用生命週期

使用 FastAPI `lifespan` context manager（**不是**已棄用的 `@app.on_event`）：

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    _do_startup_scan()  # 啟動時恢復上次掃描
    yield
```

### 5. 封面提取優先順序

1. `cover.*` / `Cover.*` / `COVER.*`
2. `folder.*` / `Folder.*`
3. `001.*` / `0001.*`
4. `01.*`
5. `vol.01.*` / `vol_01.*`
6. 資料夾內第一個圖片檔（依檔名字母排序）
7. 使用者自訂封面（`custom_covers.json`）

無封面的漫畫仍會顯示（`has_cover: false`），讓使用者可以手動新增。

## 檔案清單與角色

| 檔案 | 角色 | 重要細節 |
|------|------|----------|
| `run.py` | 桌面進入點 | daemon thread 啟動 uvicorn，等待就緒後開啟 pywebview 視窗；掛載 `/logo` 靜態資源 |
| `backend/main.py` | API 路由 | 17 個 API 端點（含 manga/pages、manga/page、cache/clear、cache/stats），lifespan 啟動掃描，CORS 開放所有來源 |
| `backend/scanner.py` | 漫畫掃描 | MD5 ID、_safe_print、CoverManager 整合、每資料夾 try/except 保護；v1.2 新增壓縮檔掃描與兩段式封面偵測 |
| `backend/thumbnail.py` | 縮圖生成 | 400px 寬、JPEG 75% 品質、LANCZOS 重採樣、孤立快取清理；v1.2 新增 generate_from_bytes() 記憶體模式 |
| `backend/covers.py` | 自訂封面 | JSON 持久化、shutil.copy2 複製圖片 |
| `backend/bookmarks.py` | 書籤管理 | JSON 持久化、set 資料結構 O(1) 查詢 |
| `backend/settings.py` | 設定管理 | 預設 per_page=28、合併式載入 |
| `backend/utils.py` | 共用工具 | safe_print() 函式 |
| `frontend/index.html` | 主頁面 | SC-Viewer logo、搜尋框、網格容器、燈箱、封面模態框、設定模態框、分頁器 |
| `frontend/css/style.css` | 樣式 | 5 主題（CSS 變數）、無封面卡片樣式、設定模態框樣式、RWD |
| `frontend/js/app.js` | 前端邏輯 | 全功能：掃描、搜尋、排序、分頁、書籤、燈箱、封面新增、設定管理 |
| `logo/sclogo.png` | 應用程式 Logo | 顯示於 Header 標題與瀏覽器 favicon |

## 已知陷阱（開發時避免踩坑）

1. **不要在後端使用裸 `print()` 輸出中文** — 永遠用 `_safe_print()`
2. **不要改回 base64 ID** — 長路徑會導致 Windows 260 字元限制錯誤
3. **per_page 預設是 28**（不是 20）— `settings.py` 和 `main.py` Query 參數都要一致
4. **前端更換封面按鈕** — 必須在 `closeLightbox()` 之前儲存 manga 參考，否則 null 錯誤
5. **掃描器的錯誤隔離** — `_scan_single_folder()` 內部的例外會被 `scan()` 捕獲，確保一個壞資料夾不會導致整批掃描失敗
6. **封面模態框同時處理新增和更換** — `openCoverUploadModal()` 檢查 `manga.has_cover` 來決定 UI 文字

## 快速指令

```bash
# 啟動應用
python run.py

# 開發模式（含瀏覽器 DevTools）
python run.py --debug

# 直接啟動後端（不含桌面外殼，方便用瀏覽器測試）
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765

# 安裝依賴
pip install -r requirements.txt
```

## 設定檔位置

- `settings.json` — 使用者設定（theme、root_folder、sort 等）
- `bookmarks.json` — 書籤 ID 清單
- `custom_covers.json` — 自訂封面對應表
- `.thumb_cache/` — Pillow 生成的 400px JPEG 縮圖
- `.thumb_cache/custom_covers/` — 使用者上傳的自訂封面原圖

## v1.0 完成狀態

- ✅ 所有核心功能正常運作
- ✅ 30 部漫畫測試通過（掃描 0.2 秒、全部生成縮圖）
- ✅ cp950 編碼問題已全面解決
- ✅ MD5 ID 系統穩定（無路徑過長問題）
- ✅ 自訂封面上傳與持久化功能完整
- ✅ 無已知 bug

## v1.1.0 更新內容（項目改名與 Logo 整合）

**日期**：2026-06-08

### 變更內容
- ✅ 項目正式命名為 **SC-Viewer**（原 MangaView）
- ✅ 所有前後端檔案中的「MangaView」文字替換為「SC-Viewer」
- ✅ 整合 Logo：`logo/sclogo.png` 顯示於 Header 標題左側與瀏覽器 favicon
- ✅ `run.py` 新增 `/logo` 靜態資源掛載
- ✅ 桌面視窗標題改為「SC-Viewer - 本機漫畫管理工具」

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `run.py` | 所有 MangaView → SC-Viewer；新增 `/logo` StaticFiles 掛載 |
| `frontend/index.html` | `<title>` 與 `<h1>` 改為 SC-Viewer；新增 `<link rel="icon">` favicon；整合 `<img class="app-logo">` |
| `frontend/css/style.css` | 新增 `.app-logo` 樣式（28px、flex 對齊） |
| `frontend/js/app.js` | 註解與 console.log 改為 SC-Viewer |
| `backend/*.py`（全部 8 檔） | Docstring 與 FastAPI title 改為 SC-Viewer |
| `README.md` | 所有 MangaView → SC-Viewer |
| `CLAUDE.md` | 全面改寫為 SC-Viewer |

## v1.1.1 更新內容（設置按鈕與模態框）

**日期**：2026-06-07

### 新增功能
- ✅ Web 介面 Header 工具列新增「⚙️ 設置」按鈕
- ✅ 點擊設置按鈕後，畫面中央開啟設定模態框（Settings Modal）
- ✅ 設定模態框支援 ESC 鍵關閉、點擊背景關閉、「完成」按鈕關閉
- ✅ 「🎨 主題色彩」設定從 Header 工具列移至設定模態框內
- ✅ 設定區域預留 `.settings-sections` 容器，留好接口供後續功能逐步開發

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `frontend/index.html` | 新增設置按鈕 (`#btn-settings`) 與設定模態框 (`#settings-modal`) HTML 結構；移除 Header 中的主題下拉選單，改為放置於設定模態框內的 `.settings-item` 中 |
| `frontend/css/style.css` | 新增 `.settings-modal`、`.settings-content`、`.settings-sections`、`.settings-item`、`.settings-select` 樣式 |
| `frontend/js/app.js` | 新增 `openSettingsModal()` / `closeSettingsModal()` 函式、DOM 參考、事件綁定、ESC 快捷鍵支援 |

## v1.1.2 更新內容（每頁顯示數量與資源管理）

**日期**：2026-06-08

### 新增功能
- ✅ 設定模態框新增「📋 每頁顯示數量」下拉選單（12 / 20 / 28 / 40 / 60 / 100 部可選）
- ✅ 變更每頁數量後立即生效，回到第一頁並重新載入漫畫清單
- ✅ 設定持久化：per_page 設定自動儲存到後端 `settings.json`
- ✅ 設定模態框新增「🗂 資源管理」區塊，包含縮圖快取統計與清除功能
- ✅ 快取統計顯示：開啟設定時自動顯示目前快取檔案數與總大小
- ✅ 「🗑 清除快取」按鈕：清除所有縮圖快取（保留自訂封面），含二次確認對話框
- ✅ 清除後自動更新統計數字，下次瀏覽漫畫時自動重新生成縮圖
- ✅ 後端新增 `POST /api/cache/clear` 與 `GET /api/cache/stats` 兩個 API 端點
- ✅ 前端 `state.perPage` 從硬編碼常數改為動態變數（支援運行時變更）

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `backend/main.py` | 新增 `clear_cache()` (POST /api/cache/clear) 與 `cache_stats()` (GET /api/cache/stats) 端點 |
| `frontend/index.html` | 設定模態框新增 per_page 下拉選單與資源管理區塊（快取統計 + 清除按鈕） |
| `frontend/css/style.css` | 新增 `.settings-section-divider`、`.settings-item-info`、`.settings-item-desc`、`.btn-settings-action` 樣式 |
| `frontend/js/app.js` | 新增 `updatePerPage()` / `loadCacheStats()` / `clearCache()` 函式；`state.perPage` 改為動態變數；`loadSettings()` 新增 per_page 載入；`openSettingsModal()` 新增快取統計載入 |

### v1.1.2 Bug 修復（2026-06-08）

| Bug | 原因 | 修復方式 |
|-----|------|----------|
| 每頁顯示數量選單無效 | `updatePerPage()` 呼叫 `loadManga()` 時，`state.loading` 可能卡在 `true`，導致 `loadManga()` 開頭直接 `return` | 在 `updatePerPage()` 呼叫 `loadManga()` 前重設 `state.loading = false` |
| 縮圖快取永遠顯示「計算中…」 | `apiCall()` 對 GET 請求自動附加 `Content-Type: application/json` 標頭，可能觸發 CORS preflight 或導致回應 content-type 檢查失敗而回傳 `null`；`loadCacheStats()` 對 `null` 未做 else 處理 | `loadCacheStats()` 改用直接 `fetch()` 呼叫（不含多餘標頭），簡化錯誤處理路徑 |

### v1.1.2 二次修復（2026-06-08）— 防禦性重構

| 變更 | 說明 |
|------|------|
| 所有設定相關 DOM 操作改用 `document.getElementById()` | 不再依賴快取的 `DOM.*` 參考，每次直接取值，避免參考為 null 導致靜默失敗 |
| 所有 DOM 操作加入 null guard | `if (!el) return;` 確保元素不存在時不會拋錯 |
| `updatePerPage()` 同步化 | 從 async 改為同步函式，`loadManga()` 背景執行無需 await |
| `beforeunload` 補上 `per_page` | 關閉視窗時一併儲存 per_page 設定 |

## v1.1.3 更新內容（內建漫畫閱讀器）

**日期**：2026-06-09

### 新增功能
- ✅ 燈箱預覽中新增「📖 閱讀」按鈕，可直接在應用內逐頁瀏覽漫畫
- ✅ 全新全螢幕漫畫閱讀器介面：
  - **圖片顯示**：圖片自動適應視窗大小（object-fit: contain），黑色背景沉浸體驗
  - **導覽控制**：懸浮左右箭頭按鈕、底部分頁控制列（第一頁/上一頁/下一頁/最後一頁）
  - **點擊翻頁**：畫面左側 30% 區域點擊為上一頁，右側 30% 為下一頁
  - **頁碼顯示**：底部顯示「目前頁碼 / 總頁數」，頂部顯示當前圖片檔名
- ✅ 完整鍵盤快捷鍵支援：
  - `←` / `→`：上一頁 / 下一頁
  - `Home` / `End`：第一頁 / 最後一頁
  - `ESC`：關閉閱讀器
- ✅ 後端新增兩個 API 端點：
  - `GET /api/manga/{id}/pages`：取得漫畫資料夾內所有圖片列表（依檔名排序）
  - `GET /api/manga/{id}/page/{index}`：提供指定頁面的原始圖片檔案

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `backend/main.py` | 新增 `get_manga_pages()` (GET /api/manga/{id}/pages) 與 `get_manga_page()` (GET /api/manga/{id}/page/{index}) 端點 |
| `frontend/index.html` | 燈箱新增「📖 閱讀」按鈕；新增閱讀器模態框 (`#reader`) 含頂部列、圖片區域、導覽按鈕、底部控制列 |
| `frontend/css/style.css` | 新增閱讀器全域樣式：`.reader`、`.reader-topbar`、`.reader-viewport`、`.reader-nav-zone`、`.reader-nav-btn`、`.reader-bottombar`、`.reader-page-counter` 等 |
| `frontend/js/app.js` | 新增閱讀器狀態 (`readerManga`, `readerPages`, `readerPageIndex`)；新增 `openReader()` / `closeReader()` / `loadReaderPage()` / `updateReaderUI()` / `readerNavigate()` 函式；新增 DOM 參考與事件綁定；更新鍵盤快捷鍵支援閱讀器 |

### 閱讀器使用方式
1. 點擊漫畫封面 → 開啟燈箱預覽
2. 點擊「📖 閱讀」按鈕 → 進入全螢幕閱讀器
3. 使用鍵盤方向鍵、底部按鈕、或點擊畫面左右側翻頁
4. 按 ESC 或點擊 ✕ 關閉閱讀器

## v1.1.4 更新內容（長條式閱讀模式）

**日期**：2026-06-10

### 新增功能
- ✅ 閱讀器新增兩種閱讀模式，可隨時切換：
  - **翻頁式 (📄)**：原有模式，一次顯示一頁，左右翻頁
  - **長條式 (📜)**：所有頁面垂直排列，Alt+滾輪縮放圖片、滾輪/捲軸/鍵盤瀏覽
- ✅ 頂部工具列新增模式切換按鈕，一鍵在兩種模式間切換
- ✅ 長條模式特色：
  - **滾輪自然捲動**：滑鼠滾輪直接捲動頁面，流暢瀏覽
  - **Alt+滾輪縮放**：按住 Alt 搭配滾輪縮放圖片（30%~500%，v1.3 重構為 wrapper 寬度控制），雙擊重設；≥100% 滑鼠指向式、<100% 畫面中心式；防止 Alt 鍵觸發 Windows 選單焦點轉移
  - **拖曳平移**：任意縮放倍率下皆可拖曳捲動畫面（游標 grab/grabbing），直接對應 viewport scroll 位置
  - **延遲載入**：使用 Intersection Observer，只載入可見區域附近的圖片，節省記憶體
  - **進度指示器**：底部顯示目前捲動到的頁碼位置
  - **進度指示器**：底部顯示目前捲動到的頁碼位置
  - **鍵盤支援**：← → 上下捲動 300px、Home/End 跳到頂端/底部
  - **雙擊重設**：雙擊圖片恢復原始大小
- ✅ 翻頁模式不受影響，所有原有功能（縮放、拖曳、翻頁）完整保留

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `frontend/index.html` | 新增模式切換按鈕 (`#reader-mode-toggle`)；新增長條容器 (`#reader-strip`)；底欄新增捲動進度指示器 (`#reader-scroll-indicator`)；頁碼導覽區加上包裝 (`#reader-page-nav`) |
| `frontend/css/style.css` | 新增 `.reader-mode-btn`、`.reader-strip`、`.reader-strip-img`、`.reader-strip-placeholder`、`.reader-viewport.scroll-mode`、`.reader-page-nav`、`.reader-scroll-indicator` 樣式 |
| `frontend/js/app.js` | 新增 `readerMode` 狀態；新增 `applyReaderMode()`、`toggleReaderMode()`、`buildScrollStrip()`、`applyScrollZoom()`、`updateScrollIndicator()` 函式；更新 `openReader()`、`closeReader()`、`handleReaderWheel()`、鍵盤快捷鍵；新增模式切換與捲動事件綁定 |
| `CLAUDE.md` | 更新版本號與 v1.1.4 更新內容 |

### 閱讀器操作方式
| 操作 | 翻頁模式 | 長條模式 |
|------|----------|----------|
| 滾輪 | 縮放（滑鼠指向式） | 自然捲動（Alt+滾輪 = ≥100% 滑鼠指向式縮放，<100% 中心縮放） |
| ← → | 翻頁 | 上下捲動 300px |
| Home / End | 第一頁 / 最後頁 | 捲到頂 / 捲到底 |
| 點擊左/右側 | 翻頁 | 無作用（自然捲動） |
| 拖曳 | 放大時平移圖片 | 任意倍率皆可拖曳捲動（grab 游標） |
| 雙擊圖片 | 重設縮放 | 重設縮放 |
| ESC | 關閉閱讀器 | 關閉閱讀器 |

## v1.2 更新內容（壓縮檔漫畫支援）

**日期**：2026-06-11

### 新增功能
- ✅ 直接讀取壓縮檔（ZIP/CBZ、RAR/CBR）：不需解壓到硬碟，完整在記憶體中操作
- ✅ 掃描器自動偵測 `.zip`, `.cbz`, `.rar`, `.cbr` 檔案，視為一部漫畫
- ✅ 兩段式封面偵測機制（`get_cover_filename()`）：
  - **階段一（精準打擊）**：Regex 比對 cover.* / 01.* / vol.01.* 等常見封面命名
  - **階段二（終極防線）**：使用 `natsort` 自然排序所有圖片，取第一張作為封面
- ✅ 縮圖直接從記憶體生成（`generate_from_bytes()`），絕不寫入暫存檔
- ✅ 縮圖快取以壓縮檔 MD5 + mtime 比對，避免重複開啟壓縮檔
- ✅ 內建閱讀器完整支援壓縮檔：從記憶體列出頁面清單，按需逐頁讀取
- ✅ 系統開啟功能：壓縮檔使用 `os.startfile()` 以預設程式（漫畫閱讀器）開啟
- ✅ 前端卡片顯示壓縮檔格式徽章（ZIP/CBZ/RAR/CBR），燈箱資訊區分資料夾與壓縮檔
- ✅ RAR/CBR 需要安裝 `unrar` 命令列工具，未安裝時自動跳過並顯示警告

### 核心設計決策

#### 1. 記憶體操作（嚴禁解壓到硬碟）

所有壓縮檔操作均透過 `zipfile.read()` / `rarfile.read()` 將位元組讀入記憶體，
透過 `io.BytesIO` 傳遞給 Pillow 處理。縮圖生成後直接寫入 `.thumb_cache`，
原始圖片絕不落地。

```python
# scanner.py: _scan_single_archive()
cover_bytes = zf.read(cover_name)                           # bytes in memory
self.thumbnail_mgr.generate_from_bytes(cover_bytes, manga_id)  # → cache
```

#### 2. 通用封面尋找函數（`get_cover_filename()`）

獨立於類別的純函數，同時服務「實體資料夾」和「壓縮檔」兩種場景：

```python
def get_cover_filename(file_list: list[str]) -> Optional[str]:
    # 階段一：Regex 比對（只看 basename，忽略路徑前綴）
    for pattern in COVER_PRIORITY_PATTERNS:
        for fname in file_list:
            if pattern.match(os.path.basename(fname)):
                return fname
    # 階段二：natsort 自然排序
    imgs = [f for f in file_list if ext(f) in IMG_EXTS]
    return natsort.natsorted(imgs)[0] if imgs else None
```

#### 3. 壓縮檔內建閱讀器支援

閱讀器 API (`/api/manga/{id}/pages`、`/api/manga/{id}/page/{index}`)
完整支援壓縮檔：

- `get_manga_pages`：從壓縮檔 namelist 過濾圖片 + natsort 排序後回傳頁面清單
- `get_manga_page`：從壓縮檔記憶體讀取指定頁面，以 `Response(content=bytes)` 回傳

#### 4. 漫畫類型欄位（`type`）

中繼資料新增 `type` 欄位，值為 `"folder"` 或 `"archive"`。
前端根據此欄位調整 UI：
- 卡片：壓縮檔顯示 `📦` 圖示與格式徽章
- 燈箱：壓縮檔按鈕改為「📦 開啟壓縮檔」
- 詳細資訊：顯示「（壓縮檔）」標記

### 修改檔案

| 檔案 | 變更內容 |
|------|----------|
| `requirements.txt` | 新增 `rarfile>=4.1`、`natsort>=8.4.0` 依賴 |
| `backend/scanner.py` | 新增 `get_cover_filename()` 通用封面偵測；新增 `ARCHIVE_EXTENSIONS` 常數；`_find_cover()` 改為使用 `get_cover_filename()`；新增 `_scan_single_archive()` 壓縮檔掃描；`scan()` 新增壓縮檔收集迴圈；漫畫中繼資料新增 `type` 欄位 |
| `backend/thumbnail.py` | 新增 `generate_from_bytes(data, manga_id)` 從記憶體生成縮圖 |
| `backend/main.py` | 新增 `_get_archive_image_list()` 與 `_read_archive_file_bytes()` 輔助函式；`open_manga_folder` 支援壓縮檔 `os.startfile()`；`get_manga_pages` 支援壓縮檔頁面清單；`get_manga_page` 支援壓縮檔頁面記憶體讀取；`get_thumbnail` 支援壓縮檔縮圖重新生成 |
| `frontend/js/app.js` | `openLightbox()` 區分資料夾/壓縮檔圖示與文字；`openMangaFolder()` 區分 toast 訊息；`createMangaCard()` 新增壓縮檔格式徽章 |
| `frontend/css/style.css` | 新增 `.card-archive-badge` 樣式 |
| `CLAUDE.md` | 新增 v1.2 更新內容 |

### 已知限制

- **RAR/CBR**：需要作業系統安裝 `unrar` 命令列工具（Windows 可安裝 WinRAR）
- **壓縮檔內建閱讀器效能**：大型壓縮檔（100+ 頁）每次翻頁需解壓單一檔案，略有延遲
- **不支援 7z/CB7**：目前未實作 py7zr 支援
- **壓縮檔內檔案大小**：`get_manga_pages` 回傳的 `size_bytes` 對壓縮檔固定為 0（無法精確取得解壓後大小）

## v1.2.1 更新內容（更換漫畫目錄按鈕 + apiCall 修復）

**日期**：2026-06-11

### 新增功能
- ✅ Header 左側（Logo 旁邊）新增「📂 更換目錄」按鈕，一鍵切換到其他漫畫總資料夾
- ✅ 按鈕放置於 `.header-left` 區塊，緊鄰漫畫數量顯示（`#header-count`），視覺上與 Logo/名稱屬同一群組
- ✅ 更換目錄後自動掃描新資料夾，無需重啟應用程式
- ✅ 若取消選擇或 API 回應異常，自動恢復為原來的漫畫清單
- ✅ 新增鍵盤快捷鍵 `Ctrl+Shift+O` 直接開啟目錄選擇對話框

### Bug 修復
| Bug | 原因 | 修復方式 |
|-----|------|----------|
| `apiCall()` 對所有請求（含無 body 的 POST/GET）自動附加 `Content-Type: application/json` 標頭 | 可能觸發不必要的 CORS preflight，或導致某些環境下請求異常 | `apiCall()` 只對攜帶 body 的請求設定 `Content-Type: application/json`；無 body 的 POST（如 `/select-folder`、`/rescan`、`/open/{id}` 等）不再強制附加此標頭 |
| `selectAndScanFolder()` 在 apiCall 回傳 null 時 UI 卡在空白狀態 | 只處理了 `cancelled` 與成功兩種情況，null 未處理 | 簡化分支邏輯，非成功路徑一律恢復先前 UI 狀態 |

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `frontend/index.html` | 從 Header 工具列移除 `#btn-change-folder`；改為放置於 `.header-left` 區塊（Logo 與漫畫數量旁邊） |
| `frontend/css/style.css` | 新增 `.header-change-folder-btn` 樣式（透明背景、圓角邊框、hover 效果） |
| `frontend/js/app.js` | `apiCall()` 改為僅在攜帶 body 時設定 Content-Type；`selectAndScanFolder()` 簡化分支邏輯，增加 null guard |
| `CLAUDE.md` | 更新 v1.2.1 變更內容 |

## v1.3 更新內容（長條式閱讀縮放重構）

**日期**：2026-06-12

### 動機

v1.1.4 / v1.2 的長條式縮放使用 CSS `transform: scale()` + `transformOrigin` + `paddingBottom`/`paddingRight`
實現，存在以下根本性問題：

- `transform: scale()` 不影響佈局尺寸，scrollable 區域維持原始大小
- 用 padding 延伸 scrollable 區域需要精確測量自然高度/寬度，時機難以掌握
- `transformOrigin` 與 flex 容器的 `align-items` 互相干擾
- 拖曳時螢幕像素需除以縮放倍率才能正確換算，且 padding 誤差導致範圍受限
- 各種 edge case（縮放低於 100%、圖片延遲載入、視窗縮放）不斷產生新 bug

### 重構方案

**從 `transform: scale()` 切換為設定 wrapper 實際寬度**，讓瀏覽器原生 overflow 捲動處理一切：

| 舊方案 | 新方案 |
|--------|--------|
| `transform: scale()` 在 strip 上 | 直接在 `.reader-strip-wrapper` 設定 `width: viewportWidth × zoom` |
| `paddingBottom` / `paddingRight` 延伸 scroll 區域 | 原生 `overflow-x: auto` + `overflow-y: auto` |
| `transformOrigin` 控制縮放錨點 | 調整 `scrollLeft` / `scrollTop` 補償：`(scroll + anchor) × ratio - anchor` |
| 拖曳需除以縮放倍率換算 | 直接對應 viewport scroll 位置，無需換算 |

### 修改檔案

| 檔案 | 變更內容 |
|------|----------|
| `frontend/css/style.css` | `.reader-viewport.scroll-mode`：`overflow-x: hidden` → `overflow-x: auto` |
| `frontend/js/app.js` | 重寫 `applyScrollZoom()`：改為設定 wrapper 寬度 + 圖片填滿；`handleReaderWheel()` 簡化長條分支；`buildScrollStrip()` 預設 `align-items: center`；`img.onload` 套用當前縮放至新載入的 wrapper；移除 `readerStripNaturalHeight`/`readerStripNaturalWidth` 狀態；`readerDragStart()` 長條拖曳不再限於縮放狀態 |
| `CLAUDE.md` | 更新版本號與 v1.3 變更內容 |

### 核心設計決策

#### 1. Wrapper 控制佈局，圖片填滿容器

```javascript
// applyScrollZoom(newZoom, anchorX, anchorY)
const scaledW = Math.round(vp.clientWidth * newZoom);
wrappers.forEach(w => { w.style.width = `${scaledW}px`; });
images.forEach(img => {
    img.style.width = "100%";
    img.style.maxWidth = "none";
});
```

Wrapper 的寬度直接決定佈局尺寸，圖片設為 `width: 100%` 填滿 wrapper。
瀏覽器自動計算正確的 `scrollWidth`/`scrollHeight`，overflow 捲動完全原生。

#### 2. 對齊模式動態切換

- **> 100%**：`align-items: flex-start` — scrollLeft=0 即圖片左緣，可向右捲動
- **≤ 100%**：`align-items: center` — 圖片置中，視覺平衡

在 100% 交界處 wrapper 恰好填滿 viewport，center 與 flex-start 視覺上無差異，切換無畫面跳動。

#### 3. 縮放錨點策略

- **≥ 100%**：錨點 = 滑鼠位置 `(mx, my)` — 滑鼠指向式精準縮放
- **< 100%**：錨點 = viewport 中心 — 以畫面中央為基準縮小，保持平衡

#### 4. 強制佈局重算

設定 wrapper 寬度後、調整 scroll 位置前，呼叫 `void vp.offsetWidth` 強制瀏覽器
reflow，確保 `scrollWidth` 反映新的 wrapper 尺寸後再設定 scroll 位置。

#### 5. 延遲載入圖片自動套用縮放

`img.onload` 回調中檢查當前縮放狀態，自動為新載入的圖片套用對應的 wrapper 寬度：

```javascript
if (Math.abs(state.readerZoom - 1.0) >= 0.01 && state.readerMode === "scroll") {
    const zoomedW = Math.round(DOM.readerViewport.clientWidth * state.readerZoom);
    wrapper.style.width = `${zoomedW}px`;
    img.style.width = "100%";
    img.style.maxWidth = "none";
}
```

### 已棄用的程式碼

| 棄用項目 | 原因 |
|----------|------|
| `state.readerStripNaturalHeight` / `readerStripNaturalWidth` | 新方案不再需要測量自然尺寸 |
| `DOM.readerStrip.style.transform` | 不再使用 CSS transform 縮放 |
| `DOM.readerStrip.style.transformOrigin` | 不再需要 transform-origin |
| `DOM.readerStrip.style.paddingBottom` / `paddingRight` | 原生 overflow 取代 padding hack |
| `applyScrollZoom(originXPct)` 舊簽名 | 改為 `applyScrollZoom(newZoom, anchorX, anchorY)` |
| `readerDragStart` 中 `zoom <= 1.01 return` | 長條拖曳不再限於縮放狀態，任何倍率皆可拖曳 |