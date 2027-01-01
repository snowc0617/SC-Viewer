<div align="center">

<img src="logo/sclogo.png" alt="SC-Viewer Logo" width="96" />

# SC-Viewer

**流暢的本機漫畫管理與閱讀桌面應用程式**

**繁體中文** | [简体中文](README.zh-CN.md) | [English](README.en.md)

[![Release](https://img.shields.io/github/v/release/snowc0617/SC-viewer?include_prereleases&label=Release)](https://github.com/snowc0617/SC-viewer/releases)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-blue)
![License](https://img.shields.io/badge/License-MITNC--1.0-green)

</div>

---

SC-Viewer 是一款專為本機漫畫庫打造的桌面管理工具。透過封面牆快速瀏覽、搜尋、篩選與分類本機漫畫，支援資料夾、壓縮檔與 PDF 直接閱讀（無需解壓），並提供流暢的雙模式閱讀器與多主題介面。

> [!NOTE]
> **平台支援**：目前僅支援 **Windows 10 / 11**，macOS 與 Linux 支援將於後續更新中推出。

---

## 快速開始

### 方式一：下載 Windows 安裝版或免安裝 ZIP（推薦）

無需安裝 Python 或任何環境依賴，前往 [**Releases 頁面**](https://github.com/snowc0617/SC-viewer/releases) 擇一下載：

- **安裝版（`SC-Viewer-<version>-Setup.exe`）**：免系統管理員權限、不跳 UAC，預設安裝至 `%LOCALAPPDATA%\Programs\SC-Viewer`，支援繁中／簡中／英文精靈、開始功能表與可選桌面捷徑、覆蓋升級，解除安裝時預設保留 `user_config/`。
- **免安裝 ZIP（`.zip`）**：將壓縮檔完整解壓至任意資料夾後，雙擊執行 **`SC-Viewer.exe`** 即可啟動。

> [!TIP]
> - 打包版本採用獨立資料夾（Standalone）模式，啟動快速且不易觸發防毒軟體誤報。**請保留資料夾內所有檔案結構（含 `SC-Viewer.exe.config`），勿將 `SC-Viewer.exe` 單獨移出執行**（可建立桌面捷徑）。
> - 首次啟動時會在程式同層自動建立 `user_config/`（設定、書籤、標籤、日誌）與 `.thumb_cache/`（縮圖快取）。更新版本時只要保留 `user_config/` 即可延續個人設定。

### 方式二：從原始碼執行（開發者）

需先安裝 Python 3.10+：

```bash
# 1. 安裝相依套件
pip install -r requirements.txt

# 2. 啟動應用程式
python run.py
```

- **Windows 無終端機黑窗啟動**：直接雙擊 `run.bat`，或執行 `pythonw run.py`
- **常用啟動參數**：
  ```bash
  python run.py --port 9999           # 自訂後端埠號（預設 8765）
  python run.py --debug               # 開發模式（保留終端機，右鍵 → Inspect 開啟 DevTools）
  python run.py --window-width 1600   # 自訂初始視窗寬度
  ```
- **自行打包 Windows 版**：安裝 `pip install nuitka zstandard` 後執行 `python build_nuitka.py`，產物位於 `dist/run.dist/`（執行檔為 `SC-Viewer.exe`）；若已安裝 Inno Setup 6，接著執行 `python build_installer.py` 即可輸出安裝檔 `dist/installer/SC-Viewer-<version>-Setup.exe`。

---

## 核心功能

### 📂 多格式掃描與極速啟動
- **支援格式**：實體資料夾、壓縮檔（`ZIP` / `CBZ` / `RAR` / `CBR`，記憶體直讀不解壓）與 `PDF`（可選依賴 `pypdfium2`）
- **智能封面提取**：自動依序偵測 `cover.*` → `folder.*` → `001.*` → `01.*` → `vol.01.*` → 第一張圖片
- **多核掃描與快取**：掃描清單持久化於 `user_config/scan_cache.json`，第二次啟動自動快速恢復或增量更新；搭配多核縮圖生成與頁面縮圖 LRU 快取（200MB → 150MB）

### 🖼 封面牆瀏覽、搜尋與篩選
- **靈活版面**：預設每頁 28 部漫畫，支援頁碼跳轉、三檔封面密度切換（緊湊／標準／大圖）、多種排序（名稱／修改日期／頁數／隨機）與一鍵隨機挑書
- **多維篩選面板**：即時防抖搜尋，搭配頂部可折疊篩選面板，可組合篩選自訂／自動標籤（OR / AND）、書籤、檔案格式（資料夾／壓縮檔／PDF）與無封面項目
- **標籤與標題徽章**：自動解析檔名中的 `[...]` 標籤並支援自訂標籤管理及匯入匯出；卡片自動標示全彩、無修、合集、去碼、試閱、DL版、特典、單行本等徽章
- **內頁挑封面與自訂封面**：可直接從漫畫內頁縮圖網格挑選任一頁設為封面，或選用本機外部圖片，立即生效且跨掃描保留

### 📖 統一詳情頁與雙模式閱讀器
- **雙欄詳情預覽頁**：點擊封面進入詳情頁，集中檢視封面、資訊、標籤、下一話推薦與頁面縮圖總覽；點擊詳情頁封面可開啟純大圖燈箱
- **翻頁式／長條式雙模式**：內建翻頁離屏預載與長條前瞻預讀，消除翻頁閃爍；預覽頁點擊縮圖即可直接跳頁閱讀
- **精準縮放控制**：支援 30%～500% 自由縮放，提供頂部工具列 `[ − ] [ 100% ] [ + ]` 控制組、`Ctrl`/`Alt` + 滾輪與筆電觸控板雙指捏合縮放
- **下一話自動推薦**：依檔名自動解析系列與話數，於詳情頁及讀完最後一頁時提供下一話快速跳轉

### 🏷 作品簡介與中繼資料刮削
- **多來源中繼資料刮削**：支援 **本地隨附檔**（`ComicInfo.xml` / `info.json` / `galleryinfo.txt`，記憶體直讀不解壓）、**DLsite**（`RJ`/`BJ`/`VJ` 編號與關鍵字，自動隨介面語言調整語系）、**Bangumi**（官方公開 REST API v0，適用單行本與一般漫畫）以及 **E-Hentai**（標題搜尋、封面 SHA-1 以圖搜圖，搭配可選線上更新之 **EhTagTranslation** 中文標籤字典）
- **單本預覽套用與整庫批次自動刮削**：詳情頁內建互動搜尋、候選預覽與標籤追加／覆蓋套用；設定頁提供高信心度保守批次自動刮削、請求間隔與選填 HTTP 代理伺服器
- **作品簡介管理與檢索**：詳情頁支援長文折疊／展開與內聯手動編輯（`Ctrl+Enter` 快速儲存），主搜尋框同步檢索標題與作品簡介

### 🎨 主題外觀與系統整合
- **六種主題與三語介面**：深色（預設）、淺色、復古、午夜藍、黑曜石、稜鏡；內建繁體中文、簡體中文、英文介面切換
- **Windows 11 原生視窗體驗**：無邊框自繪融合頂欄並保留原生視窗樣式，支援 Win11 頂端貼齊列（Snap Layouts）、Aero Snap、四邊縮放與專屬工作列圖示
- **檔案管理與安全重置**：一鍵以系統檔案總管開啟、右鍵選單快速改名／換封面／刪除；設定頁提供一鍵重置本地暫存與設定（絕不刪除漫畫本體）

---

## 使用指南

### 基本流程
1. 啟動後點擊 **「📂 選擇漫畫資料夾」**，選擇你的漫畫總目錄。
2. 等待自動掃描與縮圖生成完成，即可在封面牆瀏覽、搜尋與篩選漫畫。
3. 點擊封面卡片開啟 **漫畫詳情預覽頁**，點擊頁面縮圖直接跳頁，或選擇 **「翻頁式」／「長條式」** 開始閱讀。
4. 想更換封面時，可對卡片按右鍵選 **「更換封面」**（或在詳情頁右上角 `⋯` 選單開啟），直接從漫畫內頁挑選或從電腦選擇外部圖片。

### 鍵盤與滑鼠快捷鍵

| 操作 | 功能 |
|------|------|
| `←` / `→` | 閱讀器翻頁或捲動；主頁切換上一頁／下一頁 |
| `Home` / `End` | 跳至第一頁／最後一頁（長條模式為捲至頂部／底部） |
| `+` / `-` / `0` | 閱讀器放大／縮小／重設為 100%（支援 `Ctrl` 與小鍵盤） |
| `Ctrl` + 滾輪 / `Alt` + 滾輪 / 雙指捏合 | 閱讀器長條模式游標指向縮放（30%～500%） |
| `Ctrl+F` / `Cmd+F` | 聚焦搜尋框 |
| `Ctrl+Shift+O` | 更換漫畫根目錄 |
| `Ctrl+R` | 重新掃描目前目錄 |
| `ESC` / `滑鼠右鍵` | 依層級逐層關閉閱讀器、對話框、大圖燈箱、詳情頁與選單 |

---

## 故障排除與日誌檢視

打包版 `SC-Viewer.exe` 與 `run.bat` 預設**會隱藏終端機視窗**，執行狀態與錯誤皆寫入日誌檔：

1. **在應用程式內檢視**：點擊右上角工具列 **「⋯」** → **「日誌」**，即可即時檢視最近 300 筆執行紀錄（支援自動更新與清除）。
2. **無法啟動或閃退時**：開啟程式目錄下的 `user_config/logs/app.log`（UTF-8 純文字，單檔上限 2MB，最多保留 3 份輪替備份 `app.log.1` ~ `app.log.3`），可查看埠號佔用（預設 `8765`）或例外堆疊；回報問題時建議附上相關片段。
3. **終端機除錯模式（原始碼執行）**：
   ```bash
   python run.py --debug
   ```

---

## 設定與資料目錄

程式執行期資料統一存放於同層目錄（不進入版本控制）：

- **`user_config/settings.json`**：使用者設定（缺少欄位會自動補齊預設值）

| 欄位 | 預設值 | 說明 |
|------|--------|------|
| `theme` | `"dark"` | 主題：`dark` / `light` / `sepia` / `midnight` / `obsidian` / `prism` |
| `root_folder` | `null` | 漫畫總目錄路徑 |
| `sort` | `"name"` | 排序方式：`name` / `date_modified` / `file_count` / `random` |
| `order` | `"asc"` | 排序方向：`asc` / `desc` |
| `per_page` | `28` | 每頁顯示數量 |
| `last_page` | `1` | 上次瀏覽頁碼 |
| `lang` | 依系統語系 | 介面語言：`zh-TW` / `zh-CN` / `en` |

- **其他執行期檔案**：`user_config/` 內另包含 `bookmarks.json`（書籤）、`custom_covers.json`（自訂封面）、`tag_definitions.json`（標籤定義）、`manga_tags.json`（標籤對應）、`metadata.json`（作品簡介與刮削紀錄）、`ehtag_dict.json`（EhTag 翻譯字典快取）、`scan_cache.json`（掃描快取）與 `logs/app.log`（日誌）；縮圖快取則存放於 `.thumb_cache/`。

---

## 開發者資訊

### 技術棧

| 層級 | 技術 |
|------|------|
| 後端 | Python + FastAPI + Uvicorn |
| 圖片／文件處理 | Pillow、zipfile / rarfile（可選）、pypdfium2（可選） |
| 前端 | 原生 HTML5 + CSS3 + Vanilla JavaScript（無框架） |
| 桌面外殼與打包 | pywebview + Win32 原生視窗整合 + Nuitka |

### 測試與技術文檔

```bash
# 執行全部單元測試（pytest，127 項）
python -m pytest tests/ -v
```

完整模組與架構說明請參閱 [`docs/`](docs/) 目錄（包含 API 規格、掃描器、縮圖快取、前端架構、閱讀器、已知陷阱與版本歷史）。

<details>
<summary><strong>展開檢視專案結構</strong></summary>

```text
mangabu/
├── run.py                    # 桌面應用進入點（uvicorn + pywebview）
├── run.bat                   # Windows 雙擊啟動（透過 pythonw 隱藏終端機）
├── build_nuitka.py           # Nuitka standalone 打包腳本（輸出 SC-Viewer.exe）
├── build_installer.py        # Inno Setup 安裝檔建置腳本
├── installer/                # Inno Setup 腳本（SC-Viewer.iss）與繁／簡中語言檔
├── requirements.txt          # Python 依賴
├── README.md                 # 繁體中文說明（本文件）
├── README.zh-CN.md           # 簡體中文說明
├── README.en.md              # 英文說明
├── LICENSE                   # 授權條款（MIT + NO CLAUDE License, MITNC-1.0）
├── backend/
│   ├── main.py               # FastAPI 伺服器與 36 個 API 路由
│   ├── scanner.py            # 資料夾／壓縮檔／PDF 多核掃描
│   ├── scan_cache.py         # 掃描清單快取（快速恢復／增量掃描）
│   ├── page_cache.py         # 頁面清單 LRU 快取
│   ├── thumbnail.py          # Pillow 縮圖生成、併發保護與頁面縮圖 LRU 淘汰
│   ├── covers.py             # 自訂封面管理
│   ├── bookmarks.py          # 書籤管理
│   ├── settings.py           # 使用者設定管理
│   ├── tags.py               # 標籤系統與自動標籤
│   ├── next_episode.py       # 下一話推薦引擎
│   ├── pdf.py                # PDF 頁面渲染（可選 pypdfium2）
│   ├── logging_setup.py      # 輪替檔案日誌
│   ├── win32_window.py       # Windows 原生無邊框視窗、工作列圖示與貼齊列
│   ├── paths.py              # 開發／打包路徑解析
│   └── utils.py              # 共用工具（safe_print）
├── frontend/
│   ├── index.html            # 前端主頁面
│   ├── css/style.css         # 樣式表（6 主題 + 詳情頁 + 閱讀器）
│   ├── js/                   # 17 個原生 JS 模組（app、tags、filter-panel、reader-zoom 等）
│   └── lang/                 # zh-TW / zh-CN / en 語言包（各 269 個鍵）
├── icon/                     # SVG 圖標（30 款）
├── logo/                     # 應用程式 Logo（png / ico / svg）
├── tests/                    # pytest 單元測試（127 項）
└── docs/                     # 技術文檔（01~10 + changelog）
```

</details>

<details>
<summary><strong>展開檢視後端 REST API 端點一覽（36 個）</strong></summary>

完整參數與回應格式請見 [`docs/02-backend-api.md`](docs/02-backend-api.md)。

| 方法 | 端點 | 說明 |
|------|------|------|
| GET | `/api/status` | 伺服器狀態、掃描進度、漫畫數量與根目錄 |
| GET | `/api/logs` | 取得最近應用程式日誌 |
| DELETE | `/api/logs` | 清除日誌與輪替備份 |
| POST | `/api/select-folder` | 系統對話框選擇漫畫根目錄並掃描 |
| POST | `/api/rescan` | 完整重新掃描目前目錄 |
| GET | `/api/manga` | 漫畫清單（分頁、搜尋、排序、書籤／標籤／格式過濾） |
| GET | `/api/thumbnail/{manga_id}` | 封面縮圖（JPEG） |
| POST | `/api/open/{manga_id}` | 以系統檔案總管開啟漫畫 |
| GET | `/api/random` | 隨機選取一部漫畫 |
| GET | `/api/manga/{manga_id}/next-episode` | 下一話推薦 |
| POST | `/api/set-cover/{manga_id}` | 上傳自訂封面（multipart/form-data） |
| POST | `/api/pick-cover/{manga_id}` | 原生對話框選封面並直接套用 |
| POST | `/api/pick-cover-file/{manga_id}` | 原生對話框選封面（僅回傳路徑與預覽） |
| POST | `/api/apply-cover/{manga_id}` | 套用前一步選定的封面 |
| POST | `/api/manga/{manga_id}/cover-from-page` | 將指定內頁設為自訂封面 |
| POST | `/api/bookmark/{manga_id}` | 切換書籤狀態 |
| GET | `/api/bookmarks` | 書籤 ID 列表 |
| GET | `/api/settings` | 取得使用者設定 |
| PUT | `/api/settings` | 更新使用者設定 |
| GET | `/api/manga/{manga_id}/pages` | 漫畫頁面清單 |
| GET | `/api/manga/{manga_id}/page/{page_index}` | 頁面原始圖片 |
| GET | `/api/manga/{manga_id}/page/{page_index}/thumb` | 頁面預覽縮圖（200px JPEG） |
| POST | `/api/cache/clear` | 清除縮圖快取（保留自訂封面） |
| GET | `/api/cache/stats` | 快取統計資訊 |
| POST | `/api/app/reset` | 重置本地暫存與個人化資料（不刪漫畫檔） |
| GET | `/api/manga/{manga_id}/tags` | 漫畫標籤與自動標籤 |
| POST | `/api/manga/{manga_id}/tags` | 設定漫畫標籤 |
| GET | `/api/tags/definitions` | 所有標籤定義 |
| POST | `/api/tags/definition` | 新增標籤定義 |
| PUT | `/api/tags/definition/{tag_id}` | 修改標籤定義 |
| DELETE | `/api/tags/definition/{tag_id}` | 刪除標籤定義 |
| GET | `/api/tags/export` | 匯出標籤定義 JSON |
| POST | `/api/tags/import` | 匯入標籤定義 |
| GET | `/api/tags/manga-ids` | 已標記漫畫 ID 集合 |
| DELETE | `/api/manga/{manga_id}` | 刪除漫畫及關聯資料 |
| PUT | `/api/manga/{manga_id}/rename` | 重新命名漫畫並遷移關聯資料 |

</details>

---

## 免責聲明

> [!IMPORTANT]
> 本專案內建之「中繼資料刮削」功能僅供個人整理本機漫畫庫使用，僅擷取公開的作品簡介與標籤資訊，**不會下載任何漫畫圖片、壓縮檔或受著作權保護之正文內容**。使用者應自行遵守所在地之法律法規及各中繼資料來源網站（DLsite、Bangumi、E-Hentai 等）之服務條款與存取頻率規範，相關使用責任由使用者自行承擔。

---

## 授權條款

本專案採用 **MIT + NO CLAUDE License (MITNC-1.0)**（`SPDX-License-Identifier: LicenseRef-MITNC-1.0`），詳見 [`LICENSE`](LICENSE)。

---

## 開發工具

本專案在開發過程中採用以下 AI 工具與模型進行輔助開發：

- **Claude Code**：Deepseek v4 Pro
- **Opencode**：Deepseek v4 Pro
- **DeepSeek Harness**：Deepseek v4.1 flash
- **Antigravity**：Google Gemini 4 Neon
