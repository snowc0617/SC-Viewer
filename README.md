<div align="center">

<img src="logo/sclogo.png" alt="SC-Viewer Logo" width="96" />

# SC-Viewer

**流暢的本機漫畫管理與閱讀應用程式（Windows 桌面版 / Linux NAS & Docker 無頭伺服器）**

**繁體中文** | [简体中文](README.zh-CN.md) | [English](README.en.md)

[![Release](https://img.shields.io/github/v/release/snowc0617/SC-viewer?include_prereleases&label=Release)](https://github.com/snowc0617/SC-viewer/releases)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20Linux%20%2F%20Docker-blue)
![License](https://img.shields.io/badge/License-MITNC--1.0-green)

</div>

---

SC-Viewer 是一款專為本機與 NAS 漫畫庫打造的漫畫管理與閱讀工具。透過封面牆快速瀏覽、搜尋、篩選、書架分類與重複漫畫偵測，支援多層子資料夾、壓縮檔與 PDF 直接閱讀（無需解壓），並提供流暢的**三模式閱讀器（雙頁／單頁／長條式）**、多來源中繼資料刮削與多主題介面。

> [!NOTE]
> **平台支援**：原生桌面版支援 **Windows 10 / 11**；同時提供 **Linux NAS / Docker 無頭 Web 伺服器模式**（支援 `linux/amd64` 與 `linux/arm64` 多架構預建映像，可透過任意裝置瀏覽器存取）。macOS 原生桌面版規劃於後續更新中推出。

---

## 快速開始

### 方式一：下載 Windows 安裝版或免安裝 ZIP（桌面版推薦）

無需安裝 Python 或任何環境依賴，前往 [**Releases 頁面**](https://github.com/snowc0617/SC-viewer/releases) 擇一下載：

- **安裝版（`SC-Viewer-<version>-Setup.exe`）**：免系統管理員權限、不跳 UAC，預設安裝至 `%LOCALAPPDATA%\Programs\SC-Viewer`，支援繁中／簡中／英文精靈、開始功能表與可選桌面捷徑、覆蓋升級，解除安裝時預設保留 `user_config/`。
- **免安裝 ZIP（`.zip`）**：將壓縮檔完整解壓至任意資料夾後，雙擊執行 **`SC-Viewer.exe`** 即可啟動。

> [!TIP]
> - 打包版本採用獨立資料夾（Standalone）模式，啟動快速且不易觸發防毒軟體誤報。**請保留資料夾內所有檔案結構（含 `SC-Viewer.exe.config`），勿將 `SC-Viewer.exe` 單獨移出執行**（可建立桌面捷徑）。
> - 首次啟動時會在程式同層自動建立 `user_config/`（設定、書籤、標籤、書架、簡介、自訂封面、日誌）與 `.thumb_cache/`（縮圖與轉檔快取）。更新版本時只要保留 `user_config/` 即可延續個人設定。

### 方式二：透過 Docker 部署至 Linux NAS / 伺服器（無頭 Web 模式）

專案支援 `linux/amd64` 與 `linux/arm64` 多架構映像（內建 `unar` 支援 RAR/CBR 與 `gosu` 非 root 降權），提供 **GHCR 線上拉取**與 **Releases 離線 `.tar` 映像檔匯入**兩種方式，搭配 [`docker-compose.yml`](docker-compose.yml) 即可啟動：

#### A. 從 GHCR 線上拉取（推薦）

```bash
# 1. 設定漫畫目錄（或於同目錄建立 .env 檔設定環境變數）
export SCVIEWER_HOST_MANGA_DIR=/path/to/your/manga

# 2. 拉取映像並於背景啟動
docker compose pull && docker compose up -d
```

#### B. 從 Releases 下載離線映像檔（`.tar` / `.tar.gz`）

適合無法存取 GHCR、離線內網環境，或習慣於 NAS 圖形介面匯入映像的使用者。前往 [**Releases 頁面**](https://github.com/snowc0617/SC-viewer/releases) 下載對應主機 CPU 架構（`amd64` / `arm64`）的 `.tar`（或 `.tar.gz`）離線映像檔：

```bash
# 1. 匯入離線映像檔（.tar 與 .tar.gz 皆可直接匯入；記下輸出的 Loaded image 名稱，如 sc-viewer:<tag>）
docker load -i sc-viewer-<version>-linux-amd64.tar

# 2. 指定剛匯入的映像名稱與漫畫目錄，直接啟動（免執行 docker compose pull）
export SCVIEWER_IMAGE=sc-viewer:<tag>
export SCVIEWER_HOST_MANGA_DIR=/path/to/your/manga
docker compose up -d
```

> [!TIP]
> 使用 Synology Container Manager、QNAP Container Station 或 Portainer 等 NAS 介面時，也可直接透過「從檔案匯入映像」上傳該 `.tar` 檔建立容器（掛載 `/manga`、`/config`、`/cache` 並映射埠號 `8765`）。

啟動後以瀏覽器開啟 `http://<主機IP>:8765` 即可使用。預設掛載漫畫目錄為唯讀（`:ro` + `SCVIEWER_READ_ONLY=1`）並鎖定根目錄，亦支援：

- **可選登入認證**：設定 `SCVIEWER_AUTH_PASS` 後自動啟用 HttpOnly Session Cookie 登入保護（預設帳號為 `admin`，可透過 `SCVIEWER_AUTH_USER` 自訂；修改帳號或密碼並重啟容器後，舊 Session 會自動失效）。在 `docker-compose.yml` 同目錄建立 `.env`（或於 NAS 容器介面填入環境變數）即可啟用：
  ```env
  SCVIEWER_AUTH_USER=admin
  SCVIEWER_AUTH_PASS=your-strong-password
  # 若透過 HTTPS 反向代理對外提供服務，建議同時設定：
  SCVIEWER_COOKIE_SECURE=1
  SCVIEWER_TRUSTED_PROXIES=127.0.0.1/32,172.16.0.0/12
  ```
- **非 root 權限降權**：設定 `PUID` / `PGID`（如 Synology `1026:100`、一般 Linux `1000:1000`），僅調整 `/config` 與 `/cache` 擁有者，絕不觸碰 `/manga`
- **背景定時增量掃描**：設定 `SCVIEWER_AUTO_SCAN_INTERVAL_MIN`（如 `30`），無變動時零寫盤跳過，偵測到外部新增／刪除才自動背景同步

若想在 Linux 直接以 Python 執行純 Web 伺服器（不需桌面依賴）：

```bash
pip install -r requirements-server.txt
python server.py --host 0.0.0.0 --port 8765 --manga-dir /path/to/manga --read-only
```

### 方式三：從原始碼執行（開發者）

需先安裝 Python 3.10+：

```bash
# 1. 安裝相依套件
pip install -r requirements.txt

# 2. 啟動桌面應用程式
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

### 📂 多格式遞迴掃描與極速啟動
- **支援格式**：多層子資料夾（預設遞迴掃描至多 10 層，自動略過空分類資料夾與 `@eaDir` / `#recycle` 等 NAS 系統目錄，並相容混合資料夾）、壓縮檔（`ZIP` / `CBZ` / `RAR` / `CBR`，記憶體直讀不解壓）與 `PDF`（可選依賴 `pypdfium2`）
- **智能封面提取**：自動依序偵測 `cover.*` → `folder.*` → `001.*` → `01.*` → `vol.01.*` → 第一張圖片
- **ScanCache v2 與非同步增量重掃**：掃描清單持久化於 `user_config/scan_cache.json`，二次啟動自動秒開恢復；重新掃描改為非同步背景執行（防反向代理逾時），預設走快速增量掃描，頂欄「⋯」選單另提供「完整重新掃描」；搭配多核縮圖生成與頁面縮圖／轉檔快取統一 LRU 淘汰（預設 200MB → 150MB）

### 🖼 封面牆瀏覽、書架分類、搜尋與篩選
- **靈活版面**：預設每頁 28 部漫畫，設定頁支援下拉選單與**自訂每頁顯示數量（10～100）**；提供頁碼跳轉、三檔封面密度切換（緊湊／標準／大圖）、多種排序（名稱／修改日期／頁數／隨機）與一鍵隨機挑書
- **書架分類（資料夾自動書架 + 自訂書架）**：當漫畫總目錄下有子資料夾時自動依第一層子資料夾生成預設書架；亦可自由建立、重命名與刪除自訂書架，透過頂欄左上角「書架」快速切換，並在卡片右鍵選單或詳情頁透過「加入書架」歸類（絕不移動或刪除原始檔案）
- **多維篩選面板與重複漫畫偵測**：即時防抖搜尋，搭配頂部可折疊篩選面板，可組合篩選自訂／自動標籤（OR / AND）、書籤、檔案格式（資料夾／壓縮檔／PDF）、無封面項目與**重複漫畫偵測**（三階段比對：相同 DLsite 編號／核心標題與雙語前置譯名／高相似度 2-gram，自動區分話數與卷數並以同組相鄰色框與命中原因呈現）
- **標籤與標題徽章**：自動解析檔名中的 `[...]` 標籤並支援自訂標籤管理及匯入匯出；卡片自動標示全彩、無修、合集、去碼、試閱、DL版、特典、單行本等徽章
- **內頁挑封面與自訂封面**：可直接從漫畫內頁縮圖網格挑選任一頁設為封面，或選用本機外部圖片，原圖持久化存放於 `user_config/custom_covers/` 且跨掃描保留

### 📖 統一詳情頁與三模式閱讀器（雙頁／單頁／長條式）
- **雙欄詳情預覽頁**：點擊封面進入詳情頁，集中檢視封面、資訊、簡介、標籤、下一話推薦與頁面縮圖總覽；預設主行動為**雙頁閱讀**，並提供**單頁閱讀**、**長條式閱讀**、縮圖直跳與封面大圖燈箱
- **雙頁閱讀與 3D 翻頁動畫**：左右雙頁 0px 無縫緊貼對齊，支援即時切換**首頁半邊／雙邊**、**右至左（RTL，日漫）／左至右（LTR）**閱讀方向、**中央書脊黑線陰影**開關、可開關之 **3D 翻書動畫**與跨頁統一頁碼膠囊點擊跳頁
- **單頁微景深切換與長條前瞻預讀**：單頁模式內建可開關之**微景深呼吸切換動畫（Depth Crossfade）**並自動尊重 `prefers-reduced-motion`；搭配離屏解碼與 16 張 LRU 相鄰預載、長條前瞻預讀，消除翻頁閃爍
- **可摺疊閱讀工具面板與遠端畫質壓縮**：閱讀器頂欄簡化為「工具 ▾」浮動面板（不擠壓畫面），集中調整模式、縮放、單／雙頁偏好與 **4 檔圖片傳輸畫質**（原圖／高畫質／均衡／省流，自動轉檔 WebP／JPEG 並快取，遠端 NAS 閱讀大幅節省流量；PDF 亦直出高效率 WebP／JPEG）
- **全模式滾輪翻頁與精準縮放**：單頁／雙頁支援無修飾鍵滑鼠滾輪直接翻頁（內建觸控板累積門檻與防連跳冷卻），長條模式維持自然平滑捲動；三模式統一以 `Ctrl`/`Cmd`/`Alt` + 滾輪（含觸控板雙指捏合）與面板控制組進行 30%～500% 縮放
- **下一話自動推薦**：依檔名自動解析系列與話數，於詳情頁及讀完最後一頁時提供下一話快速跳轉

### 🏷 作品簡介與中繼資料刮削
- **多來源中繼資料刮削**：支援 **本地隨附檔**（`ComicInfo.xml` / `info.json` / `galleryinfo.txt`，記憶體直讀不解壓）、**DLsite**（`RJ`/`BJ`/`VJ` 編號與關鍵字，自動隨介面語言調整語系）、**Bangumi**（官方公開 REST API v0，適用單行本與一般漫畫）以及 **E-Hentai**（標題搜尋、封面 SHA-1 以圖搜圖）
- **離線優先中文化與繁簡正規化**：內建 376 條高頻同人誌離線備援字典，中文語系自動引導下載完整 **EhTagTranslation** 字典；搭配可選 `opencc` 自動統一繁簡體，並提供一鍵**中文化既有自訂標籤**（自動合併重複標籤）
- **單本預覽套用與整庫批次自動刮削**：詳情頁內建互動搜尋、候選預覽與標籤追加／覆蓋套用；設定頁提供高信心度保守批次自動刮削（支援即時快速中止）、請求間隔與選填 HTTP 代理伺服器
- **作品簡介管理與檢索**：詳情頁支援長文折疊／展開與內聯手動編輯（`Ctrl+Enter` 快速儲存），主搜尋框同步檢索標題與作品簡介

### 🎨 主題外觀、無頭伺服器與系統安全
- **六種主題、三語介面與折疊式設定頁**：深色（預設）、淺色、復古、午夜藍、黑曜石、稜鏡；內建繁體中文、簡體中文、英文三語切換；設定對話框採 6 大可折疊分類卡片（支援「全部展開／全部收合」）
- **Windows 11 原生視窗體驗**：無邊框自繪融合頂欄並保留原生視窗樣式，支援 Win11 頂端貼齊列（Snap Layouts）、Aero Snap、四邊縮放與專屬工作列圖示
- **無頭伺服器與資安加固**：無頭模式內建網頁版目錄選擇器、可選 Cookie 登入認證、唯讀模式與目錄鎖定；全域強化同源 CORS 與跨站狀態變更防護、縮圖路徑邊界防穿越、圖片代理白名單與 CSP 安全標頭
- **檔案管理與安全重置**：一鍵以系統檔案總管開啟、右鍵選單快速加入書架／改名／換封面／刪除；設定頁提供一鍵重置本地暫存與設定（絕不刪除漫畫本體）

---

## 使用指南

### 基本流程
1. 啟動後點擊 **「📂 選擇漫畫資料夾」**，選擇你的漫畫總目錄（Docker / NAS 鎖定模式啟動即自動載入）。
2. 等待自動掃描與縮圖生成完成，即可在封面牆瀏覽、切換**書架**、搜尋與使用多維**篩選面板**（含重複漫畫偵測）。
3. 點擊封面卡片開啟 **漫畫詳情預覽頁**，點擊頁面縮圖直接跳頁，或選擇 **「雙頁閱讀」／「單頁閱讀」／「長條式閱讀」** 開始閱讀；閱讀時點擊頂欄 **「工具 ▾」** 即可快速切換模式、首頁排版、閱讀方向、翻頁動畫、縮放與圖片畫質。
4. 想更換封面或整理分類時，可對卡片按右鍵選 **「加入書架」** 或 **「更換封面」**（亦可於詳情頁右上角 `⋯` 選單開啟）。

### 鍵盤與滑鼠快捷鍵

| 操作 | 功能 |
|------|------|
| `←` / `→` | 閱讀器翻頁或捲動；主頁切換上一頁／下一頁 |
| 滑鼠滾輪 | 單頁／雙頁模式直接翻頁；長條模式上下捲動 |
| `Home` / `End` | 跳至第一頁／最後一頁（長條模式為捲至頂部／底部） |
| `+` / `-` / `0` | 閱讀器放大／縮小／重設為 100%（支援 `Ctrl` 與小鍵盤） |
| `Ctrl` / `Cmd` / `Alt` + 滾輪 / 雙指捏合 | 閱讀器全模式游標指向縮放（長條 30%～500%，單頁／雙頁 100%～500%） |
| `Ctrl+F` / `Cmd+F` | 聚焦搜尋框 |
| `Ctrl+Shift+O` | 更換漫畫根目錄 |
| `Ctrl+R` | 增量重新掃描目前目錄 |
| `ESC` / `滑鼠右鍵` | 依層級逐層關閉閱讀器工具面板、閱讀器、對話框、大圖燈箱、詳情頁與選單 |

---

## 故障排除與日誌檢視

打包版 `SC-Viewer.exe` 與 `run.bat` 預設**會隱藏終端機視窗**，執行狀態與錯誤皆寫入日誌檔：

1. **在應用程式內檢視**：點擊右上角工具列 **「⋯」** → **「日誌」**，即可即時檢視最近執行紀錄（支援自動更新與清除）。
2. **無法啟動或閃退時**：開啟程式目錄下的 `user_config/logs/app.log`（UTF-8 純文字，單檔上限 2MB，最多保留 3 份輪替備份 `app.log.1` ~ `app.log.3`），可查看埠號佔用（預設 `8765`）或例外堆疊；回報問題時建議附上相關片段。
3. **終端機除錯模式（原始碼執行）**：
   ```bash
   python run.py --debug
   ```

---

## 設定與資料目錄

程式執行期資料統一存放於同層目錄（Docker 模式掛載至 `/config` 與 `/cache`，不進入版本控制）：

- **`user_config/settings.json`**：使用者設定（缺少欄位會自動補齊預設值）

| 欄位 | 預設值 | 說明 |
|------|--------|------|
| `theme` | `"dark"` | 主題：`dark` / `light` / `sepia` / `midnight` / `obsidian` / `prism` |
| `root_folder` | `null` | 漫畫總目錄路徑 |
| `sort` | `"name"` | 排序方式：`name` / `date_modified` / `file_count` / `random` |
| `order` | `"asc"` | 排序方向：`asc` / `desc` |
| `per_page` | `28` | 每頁顯示數量（可自訂 `10`～`100`） |
| `last_page` | `1` | 上次瀏覽頁碼 |
| `lang` | 依系統語系 | 介面語言：`zh-TW` / `zh-CN` / `en` |
| `reader_double_first_single` | `true` | 雙頁模式首頁半邊顯示（`true` 單頁起手／`false` 雙頁起手） |
| `reader_double_direction` | `"rtl"` | 雙頁閱讀方向：`rtl`（右至左，日漫）／`ltr`（左至右） |
| `reader_page_turn_anim` | `true` | 雙頁模式 3D 翻頁動畫開關 |
| `reader_single_page_anim` | `true` | 單頁模式微景深呼吸切換動畫開關 |
| `reader_spine_shadow` | `true` | 雙頁模式中央書脊黑線陰影顯示開關 |
| `reader_image_quality` | `"original"` | 閱讀器圖片傳輸畫質：`original` / `high` / `balanced` / `saver` |
| `scraper_sources` | `["local","dlsite","bangumi","ehentai"]` | 中繼資料刮削啟用來源與優先順序 |
| `scraper_delay_sec` | `3.0` | 批次刮削請求間隔秒數（`1.0`～`10.0`） |
| `scraper_proxy` | `""` | 選填 HTTP/HTTPS 代理伺服器 URL |

- **其他執行期檔案**：`user_config/` 內另包含 `bookmarks.json`（書籤）、`custom_covers.json` 與 `custom_covers/`（自訂封面）、`tag_definitions.json`（標籤定義）、`manga_tags.json`（標籤對應）、`shelves.json`（書架定義與歸屬）、`metadata.json`（作品簡介與刮削紀錄）、`ehtag_dict.json`（EhTag 翻譯字典快取）、`scan_cache.json`（掃描快取 v2）與 `logs/app.log`（日誌）；縮圖與閱讀頁轉檔快取則存放於 `.thumb_cache/`（含 `page_thumbs/` 與 `page_transcode/`）。
- **Linux NAS / Docker 環境變數**：完整環境變數表（路徑覆寫、認證、反向代理、唯讀、定時掃描與 `PUID`/`PGID`）請參閱 [`docker-compose.yml`](docker-compose.yml) 與 [`docs/10-config.md`](docs/10-config.md)。

---

## 開發者資訊

### 技術棧

| 層級 | 技術 |
|------|------|
| 後端 | Python + FastAPI + Uvicorn |
| 圖片／文件／語系處理 | Pillow、zipfile / rarfile（可選）、pypdfium2（可選）、opencc-python-reimplemented（可選） |
| 前端 | 原生 HTML5 + CSS3 + Vanilla JavaScript（無框架，34 個模組） |
| 桌面外殼、打包與容器 | pywebview + Win32 原生視窗整合 + Nuitka + Inno Setup 6 / Docker（`python:3.11-slim` + `unar` + `gosu`） |

### 測試與技術文檔

```bash
# 執行全部單元測試（pytest，322 項）
python -m pytest tests/ -v
```

完整模組與架構說明請參閱 [`docs/`](docs/) 目錄（包含 API 規格、掃描器、縮圖快取、資料管理器、前端架構、閱讀器、無頭與桌面入口、已知陷阱、設定與開發規範）。

<details>
<summary><strong>展開檢視專案結構</strong></summary>

```text
mangabu/
├── run.py                    # Windows 桌面應用進入點（uvicorn + pywebview）
├── server.py                 # 純 Web 伺服器進入點（Linux NAS / Docker 無頭模式）
├── run.bat                   # Windows 雙擊啟動（透過 pythonw 隱藏終端機）
├── Dockerfile                # Docker 映像定義（python:3.11-slim + unar + gosu）
├── docker-compose.yml        # Docker Compose 部署範例
├── docker-entrypoint.sh      # 非 root PUID/PGID 降權入口腳本
├── .github/workflows/        # GitHub Actions 多架構 Docker 映像建置（amd64 / arm64）
├── build_nuitka.py           # Nuitka standalone 打包腳本（輸出 SC-Viewer.exe）
├── build_installer.py        # Inno Setup 安裝檔建置腳本
├── installer/                # Inno Setup 腳本（SC-Viewer.iss）與繁／簡中語言檔
├── requirements.txt          # 完整 Python 依賴（含桌面外殼）
├── requirements-server.txt   # 純伺服器精簡依賴（無 pywebview）
├── README.md                 # 繁體中文說明（本文件）
├── README.zh-CN.md           # 簡體中文說明
├── README.en.md              # 英文說明
├── LICENSE                   # 授權條款（MIT + NO CLAUDE License, MITNC-1.0）
├── backend/
│   ├── main.py               # FastAPI 伺服器與 60 個 API 路由
│   ├── scanner.py            # 資料夾（遞迴）／壓縮檔／PDF 多核掃描
│   ├── scan_cache.py         # ScanCache v2 掃描清單快取（快速恢復／遞迴增量）
│   ├── page_cache.py         # 頁面清單 LRU 快取
│   ├── thumbnail.py          # Pillow 縮圖與閱讀頁壓縮轉檔、併發保護與統一 LRU 淘汰
│   ├── covers.py             # 自訂封面管理（持久化至 user_config/custom_covers/）
│   ├── bookmarks.py          # 書籤管理
│   ├── settings.py           # 使用者設定管理與系統語系偵測
│   ├── tags.py               # 標籤系統、自動標籤與既有標籤中文化
│   ├── shelves.py            # 書架分類管理（資料夾預設書架 + 自訂書架）
│   ├── metadata.py           # 作品簡介與刮削紀錄管理
│   ├── scrapers/             # 多來源刮削引擎（本地檔 / DLsite / Bangumi / E-Hentai / EhTag / OpenCC）
│   ├── duplicates.py         # 三階段重複漫畫偵測與分組引擎
│   ├── next_episode.py       # 下一話推薦引擎
│   ├── pdf.py                # PDF 頁面渲染（可選 pypdfium2，直出 WebP/JPEG）
│   ├── auth.py               # 輕量 HttpOnly Cookie 認證與 IP 限流
│   ├── logging_setup.py      # 輪替檔案日誌
│   ├── win32_window.py       # Windows 原生無邊框視窗、工作列圖示與貼齊列
│   ├── paths.py              # 開發／打包／Docker 環境變數路徑與模式解析
│   └── utils.py              # 共用工具（safe_print、atomic_write_json）
├── frontend/
│   ├── index.html            # 前端主頁面
│   ├── css/style.css         # 樣式表（6 主題 + 詳情頁 + 三模式閱讀器）
│   ├── js/                   # 34 個原生 JS 模組（app、reader*、bookshelf*、scraper*、auth 等）
│   └── lang/                 # zh-TW / zh-CN / en 語言包（各 458 個鍵）
├── icon/                     # SVG 圖標（31 款）
├── logo/                     # 應用程式 Logo（png / ico / svg）
├── tests/                    # pytest 單元測試（28 檔，322 項）
└── docs/                     # 技術文檔（01~11 + changelog）
```

</details>

<details>
<summary><strong>展開檢視後端 REST API 端點一覽（60 個）</strong></summary>

完整參數與回應格式請見 [`docs/02-backend-api.md`](docs/02-backend-api.md)。

| 方法 | 端點 | 說明 |
|------|------|------|
| GET | `/api/auth/status` | 認證啟用狀態與登入身分（公開白名單） |
| POST | `/api/auth/login` | 驗證帳密並簽發 HttpOnly Session Cookie（含 IP 限流） |
| POST | `/api/auth/logout` | 清除 Session Cookie 登出 |
| GET | `/api/status` | 伺服器狀態、掃描進度、漫畫數量、根目錄與環境能力旗標 |
| GET | `/api/logs` | 取得最近應用程式日誌 |
| DELETE | `/api/logs` | 清除日誌與輪替備份 |
| GET | `/api/folders` | 列出伺服器端目錄子資料夾（僅無頭模式） |
| POST | `/api/select-folder-path` | 以伺服器端路徑選取漫畫根目錄並掃描（僅無頭模式） |
| POST | `/api/select-folder` | 系統對話框選擇漫畫根目錄並掃描 |
| POST | `/api/rescan` | 非同步背景重新掃描（預設增量 `mode=incremental`／完整 `mode=full`，回傳 202） |
| GET | `/api/manga` | 漫畫清單（分頁、書架、標題與簡介搜尋、排序、書籤／標籤／格式／無封面／重複漫畫過濾） |
| GET | `/api/thumbnail/{manga_id}` | 封面縮圖（JPEG） |
| POST | `/api/open/{manga_id}` | 以系統檔案總管開啟漫畫 |
| GET | `/api/random` | 隨機選取一部漫畫（支援 `shelf_id` 範圍） |
| GET | `/api/manga/{manga_id}/next-episode` | 下一話推薦 |
| POST | `/api/set-cover/{manga_id}` | 上傳自訂封面（multipart/form-data） |
| POST | `/api/pick-cover/{manga_id}` | 原生對話框選封面並直接套用 |
| POST | `/api/pick-cover-file/{manga_id}` | 原生對話框選封面（僅回傳路徑與預覽） |
| POST | `/api/apply-cover/{manga_id}` | 套用前一步核發白名單的封面 |
| POST | `/api/manga/{manga_id}/cover-from-page` | 將指定內頁設為自訂封面 |
| POST | `/api/bookmark/{manga_id}` | 切換書籤狀態 |
| GET | `/api/bookmarks` | 書籤 ID 列表 |
| GET | `/api/settings` | 取得使用者設定 |
| PUT | `/api/settings` | 更新使用者設定（部分更新與嚴格驗證） |
| GET | `/api/manga/{manga_id}/pages` | 漫畫頁面清單 |
| GET | `/api/manga/{manga_id}/page/{page_index}` | 頁面圖片（支援 `quality` 與 `fmt` 選配即時壓縮轉檔） |
| GET | `/api/manga/{manga_id}/page/{page_index}/thumb` | 頁面預覽縮圖（200px JPEG） |
| POST | `/api/cache/clear` | 清除縮圖與轉檔快取（保留自訂封面） |
| GET | `/api/cache/stats` | 快取統計資訊 |
| POST | `/api/app/reset` | 重置本地暫存與個人化資料（不刪漫畫檔） |
| GET | `/api/manga/{manga_id}/tags` | 漫畫標籤與自動標籤 |
| POST | `/api/manga/{manga_id}/tags` | 設定漫畫標籤 |
| GET | `/api/tags/definitions` | 所有標籤定義（含漫畫數） |
| POST | `/api/tags/definition` | 新增標籤定義 |
| PUT | `/api/tags/definition/{tag_id}` | 修改標籤定義 |
| DELETE | `/api/tags/definition/{tag_id}` | 刪除標籤定義 |
| GET | `/api/tags/export` | 匯出標籤定義 JSON |
| POST | `/api/tags/import` | 匯入標籤定義 |
| GET | `/api/tags/manga-ids` | 已標記漫畫 ID 集合 |
| DELETE | `/api/manga/{manga_id}` | 刪除漫畫及關聯資料 |
| PUT | `/api/manga/{manga_id}/rename` | 重新命名漫畫並遷移關聯資料 |
| GET | `/api/manga/{manga_id}/metadata` | 取得作品簡介與刮削來源紀錄 |
| PUT | `/api/manga/{manga_id}/metadata` | 手動編輯或清空作品簡介 |
| POST | `/api/scraper/search` | 單本中繼資料刮削搜尋（含封面以圖搜圖） |
| POST | `/api/scraper/apply/{manga_id}` | 套用單本刮削結果（追加／覆蓋標籤） |
| POST | `/api/scraper/batch/start` | 啟動整庫批次自動刮削背景任務 |
| GET | `/api/scraper/batch/status` | 查詢批次刮削進度與結果統計 |
| POST | `/api/scraper/batch/cancel` | 中止進行中的批次刮削任務 |
| GET | `/api/scraper/ehtag-dict/status` | 查詢 EhTag 字典與 OpenCC 狀態 |
| POST | `/api/scraper/ehtag-dict/update` | 線上更新 EhTagTranslation 字典 |
| POST | `/api/scraper/localize-tags` | 依目前介面語系批次中文化與正規化既有自訂標籤 |
| GET | `/api/scraper/image-proxy` | 受白名單與點陣圖驗證保護的候選封面縮圖代理 |
| GET | `/api/shelves` | 取得所有書架清單（預設資料夾書架 + 自訂書架） |
| POST | `/api/shelves` | 建立新的自訂書架 |
| PUT | `/api/shelves/{shelf_id}` | 重新命名自訂書架 |
| DELETE | `/api/shelves/{shelf_id}` | 刪除自訂書架（不刪除漫畫檔案） |
| GET | `/api/manga/{manga_id}/shelves` | 取得指定漫畫所屬書架清單 |
| PUT | `/api/manga/{manga_id}/shelves` | 覆蓋設定指定漫畫所屬書架 |
| POST | `/api/shelves/{shelf_id}/manga/{manga_id}` | 將指定漫畫加入單一書架 |
| DELETE | `/api/shelves/{shelf_id}/manga/{manga_id}` | 將指定漫畫移出單一書架 |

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
