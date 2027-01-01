# SC-Viewer 專案概覽

> 給開發人員的專案上下文入口。本文件提供整體架構理解，詳細技術內容請參閱對應模組文檔。

## 專案簡介

**SC-Viewer** 是一個前後端分離架構的本機漫畫管理桌面應用程式。

- **用途**：管理本機漫畫資料夾，透過封面牆瀏覽漫畫
- **運行方式**：`python run.py` → 啟動 FastAPI 後端 (port 8765) + pywebview 桌面視窗
- **當前版本**：v0.9.2-alpha（閱讀器單頁微景深／雙頁 3D 翻頁與模組化重構＋遞迴掃描 v2、重複漫畫偵測、書架分類＋中繼資料刮削與離線優先中文化＋Linux NAS / Docker P0–P3 無頭伺服器與全面資安加固；含非同步增量重掃、背景定時掃描、閱讀器圖片轉檔壓縮、`PUID`/`PGID` 非 root 降權、可選 Cookie 認證與唯讀模式、三語 README、Windows 11 原生無邊框／貼齊列、雙玻璃主題、內頁挑封面與本地資料重置）
- **平台**：Windows 10 / 11（後續更新計畫支援 macOS / Linux）
- **語言**：程式註解與文件使用繁體中文
- **專案 Logo**：`logo/sclogo.png`（掛載到 `/logo/sclogo.png`）、`logo/sclogo.ico`（exe 與視窗圖示）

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
│  │  - js/metadata.js (作品簡介)      │  │
│  │  - js/scraper.js (單本刮削)       │  │
│  │  - js/scraper-settings.js (設定)  │  │
│  │  - js/filter-panel.js (篩選面板)  │  │
│  │  - js/card-badges.js (標題徽章)   │  │
│  │  - js/ui-shell.js (外殼選單/密度) │  │
│  │  - js/cover-picker.js (內頁挑封面)│  │
│  │  - js/folder-browser.js (目錄選擇)│  │
│  │  - js/auth.js (登入認證)         │  │
│  │  - js/reader-preloader.js (預載)  │  │
│  │  - js/reader-single.js (單頁景深) │  │
│  │  - js/reader-double.js (雙頁翻書) │  │
│  │  - js/reader-wheel.js (滾輪翻頁)  │  │
│  │  - js/reader-toolbar.js (摺疊工具)│  │
│  │  - js/reader-zoom.js (縮放控制)   │  │
│  │  - js/reader-scroll.js (長條模式) │  │
│  │  - js/reader-prefs.js (閱讀器偏好)│  │
│  │  - js/reader-pages.js (頁面呈現)  │  │
│  │  - js/reader-interaction.js (互動)│  │
│  │  - js/reader-controls.js (快捷鍵) │  │
│  │  - js/reader.js (閱讀器主協調器)  │  │
│  │  - js/loading.js (載入指示)       │  │
│  │  - js/scan-progress.js (掃描進度) │  │
│  │  - js/logs.js (日誌檢視)          │  │
│  │  - js/app-reset.js (本地重置)     │  │
│  │  - js/context-menu.js (右鍵選單)  │  │
│  │  - js/bookshelf.js (書架管理)     │  │
│  │  - js/bookshelf-assign.js (加書架)│  │
│  │  - js/motion.js (進場/退場動效)   │  │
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
│  │  - shelves.py (書架分類)          │  │
│  │  - metadata.py (作品簡介/中繼資料)│  │
│  │  - scrapers/ (同人誌刮削引擎)     │  │
│  │  - next_episode.py (下一話)       │  │
│  │  - duplicates.py (重複漫畫偵測)   │  │
│  │  - pdf.py (PDF 渲染)              │  │
│  │  - logging_setup.py (日誌)        │  │
│  │  - win32_window.py (Win 原生視窗) │  │
│  │  - paths.py (路徑)                │  │
│  │  - utils.py (safe_print)          │  │
│  └───────────────────────────────────┘  │
└─────────────────────────────────────────┘
```

## 檔案清單與角色

| 檔案 | 角色 | 重要細節 |
|------|------|----------|
| `run.py` | 桌面進入點 | daemon thread 啟動 uvicorn，等待就緒後開啟 pywebview 視窗（Windows 端結合 `win32_window.py` 實作原生無邊框、工作列圖示與 Win11 貼齊列；非 Windows 沿用 frameless）；靜態資源掛載委派給 `backend.main.mount_static_files()` |
| `server.py` | 純 Web 伺服器進入點 | 無頭模式／Linux NAS／Docker 啟動入口（預設 `0.0.0.0:8765`），不匯入 `pywebview` 與 Windows 原生視窗模組，支援 `--manga-dir`、`--config-dir`、`--cache-dir`、`--lock-manga-dir` |
| `requirements-server.txt` | 純伺服器依賴 | 不含 `pywebview` 與 `pytest`，供 Linux NAS／Docker 映像精簡安裝 |
| `Dockerfile` / `docker-compose.yml` / `.dockerignore` | Docker 部署設定 | 以 `python:3.11-slim` + `unar`（RAR/CBR 支援）建置無頭伺服器映像，掛載 `/manga`、`/config`、`/cache`，並內建 `/api/auth/status` 健康檢查 |
| `.github/workflows/docker.yml` | Docker 雲端建置工作流 | GitHub Actions 建置 `linux/amd64` + `linux/arm64` 多架構映像並推送至 GHCR，手動觸發時另支援匯出離線 `.tar.gz` Artifact |
| `run.bat` | Windows 啟動檔 | 雙擊以 `pythonw run.py` 無終端機啟動（找不到 `pythonw` 時退回 `python`） |
| `build_nuitka.py` | 打包腳本 | Nuitka standalone 編譯（輸出 `SC-Viewer.exe` 與 `SC-Viewer.exe.config`）；隱藏主控台視窗（`--windows-console-mode=disable`）、清理執行期個人資料、可選依賴條件式納入、exe 圖示 |
| `build_installer.py` | 安裝檔腳本 | 搭配 `installer/SC-Viewer.iss` 與 Inno Setup 6 將 `dist/run.dist/` 封裝為免管理員安裝檔 `dist/installer/SC-Viewer-<version>-Setup.exe` |
| `installer/SC-Viewer.iss` | Inno Setup 腳本 | 免 UAC（`PrivilegesRequired=lowest`）、預設安裝至 `{localappdata}\Programs\SC-Viewer`、三語精靈、覆蓋升級與卸載保留 `user_config/` |
| `backend/main.py` | API 路由 | 60 個 API 端點（含 `shelves/*`、`manga/{id}/shelves`、`metadata`、`scraper/*`、`scraper/localize-tags`、`auth/*`、`folders`、`select-folder-path`、`cover-from-page`、`app/reset`、`manga/pages`、`next-episode`、`cache/*`、`logs`），lifespan 三階段恢復（快取 → 增量 → 完整）與定期縮圖 LRU 淘汰，媒體／縮圖端點多核並行 |
| `backend/scanner.py` | 漫畫掃描 | MD5 ID、`_safe_print`、單次 `os.scandir()` + Map-Reduce 多執行緒掃描、壓縮檔與 PDF 支援、自動標籤批次寫入 |
| `backend/page_cache.py` | 頁面清單快取 | 執行緒安全 LRU 快取（資料夾／壓縮檔／PDF 頁面清單），以 `(st_mtime_ns, st_size)` 指紋自動失效（v0.7.23） |
| `backend/thumbnail.py` | 縮圖生成 | 400px 封面縮圖、200px 頁面縮圖、LANCZOS + `reducing_gap=2.0`、JPEG `draft()`、原子寫入、單鍵鎖／併發節流與 200MB→150MB 頁面縮圖 LRU 淘汰 |
| `backend/tags.py` | 標籤管理 | TagManager 雙檔案架構、`is_auto` 自動標籤支援、批次建立／寫入（含自訂與自動標籤）、`localize_user_tags()` 批次中文化與重複標籤安全合併（P3 回滾）、CRUD + 匯出匯入 |
| `backend/shelves.py` | 書架管理 | ShelfManager，結合頂層子資料夾自動推導預設書架（`is_auto: true`）與自訂書架 CRUD、`user_config/shelves.json` 持久化（支援手動追加與排除）、改名遷移、刪除清理與 P3 寫盤失敗回滾 |
| `backend/metadata.py` | 作品中繼資料 | MetadataManager，JSON 持久化漫畫簡介與刮削紀錄（`user_config/metadata.json`），支援改名遷移、刪除清理與寫盤失敗回滾 |
| `backend/scrapers/` | 中繼資料刮削引擎 | 核心純標準庫＋可選 Apache-2.0 `opencc-python-reimplemented`（`zh_convert.py`，未安裝優雅降級）；含檔名清洗與相似度比對、本地 `ComicInfo.xml`/`info.json`/`galleryinfo.txt` 記憶體讀取、DLsite（RJ/BJ/VJ＋關鍵字，動態匹配介面語系）、Bangumi（`bgm.tv` 官方 REST API v0）、E-Hentai（封面 SHA-1＋`gdata` API）、內建高頻離線字典（`ehtag_builtin.py`）、EhTagTranslation 自動引導下載字典（`ehtag_dict.py`）與 `ScrapeManager` 單本／批次／既有標籤中文化調度 |
| `backend/covers.py` | 自訂封面 | JSON 持久化、檔案複製與記憶體位元組寫入（`set_cover` / `set_cover_bytes`），失敗回滾 |
| `backend/bookmarks.py` | 書籤管理 | JSON 持久化、set 資料結構 O(1) 查詢 |
| `backend/settings.py` | 設定管理 | 預設 `per_page=28`、`scraper_sources=["local","dlsite","bangumi","ehentai"]`、OS 語系偵測（POSIX 環境變數 → Windows Win32 LCID `GetUserDefaultUILanguage()` → `locale.getlocale()` 長名稱相容）、合併式載入與重置重偵測 |
| `backend/next_episode.py` | 下一話推薦 | 標題解析/精確匹配/模糊降級/評分，純邏輯模組（v0.6.1） |
| `backend/duplicates.py` | 重複漫畫偵測 | 三階段重複偵測（DLsite 編號／核心標題與雙語前置譯名／2-gram 高相似度）與同組相鄰排序，純邏輯模組 |
| `backend/scan_cache.py` | 掃描清單快取 | 漫畫中繼資料 + 頂層名稱持久化，啟動/換庫快速恢復與增量掃描（v0.7.0） |
| `backend/pdf.py` | PDF 渲染 | pypdfium2 可選依賴，`_PDF_LOCK` 執行緒安全保護、頁數取得、頁面 PNG 與直通 PIL 縮圖渲染（記憶體內，不落地） |
| `backend/logging_setup.py` | 應用程式日誌 | UTF-8 輪替檔案日誌（2MB×3）、安全終端機輸出、尾端讀取與清除（v0.7.11） |
| `backend/win32_window.py` | Windows 原生視窗 | `AppUserModelID`、多解析度 `WM_SETICON`、`WM_NCCALCSIZE` Subclass 與 `HTCAPTION` 原生拖曳／Win11 貼齊列整合（v0.7.29） |
| `backend/paths.py` | 路徑與模式解析 | `get_base_dir()`、`get_config_dir()`、`get_cache_dir()`、`get_manga_dir()`、`is_headless()`、`is_manga_dir_locked()`、`is_read_only()`、`get_cors_origins()`、`get_trusted_proxies()`、`get_port()`、`get_page_thumb_max_mb()`、`get_cache_prune_interval_sec()` |
| `backend/auth.py` | 輕量認證模組 | 零外部依賴 HMAC-SHA256 HttpOnly Session Cookie、改帳密指紋自動失效、`0o600` 原子密鑰、受信任反向代理來源 IP 解析與 IP 滑動視窗限流（未設定 `SCVIEWER_AUTH_PASS` 時停用） |
| `backend/utils.py` | 共用工具 | `safe_print()`（日誌就緒後寫入 app.log，未就緒時安全列印）與 `atomic_write_json()`（同目錄暫存檔 → `fsync` → `os.replace()` 原子寫入） |
| `frontend/index.html` | 主頁面 | 單層融合頂欄、頂部篩選面板、封面牆、統一雙欄詳情頁、純大圖燈箱、封面對話框、設定/日誌/改名/刪除/清快取/重置模態框、閱讀器、浮動分頁膠囊 |
| `frontend/css/style.css` | 樣式 | 6 主題（深色／淺色／復古／午夜藍／黑曜石／稜鏡）、SVG 圖標系統、篩選面板、標題徽章、詳情頁、閱讀器與 RWD |
| `frontend/js/app.js` | 前端邏輯 | 主程式：掃描、搜尋、排序、分頁、書籤、詳情頁、燈箱、設定管理、語言切換（閱讀器核心已拆出，透過 `window.Reader` 協調） |
| `frontend/js/i18n.js` | 國際化 | 語言載入、DOM 翻譯、參數替換與陣列隨機多句支援（v0.7.27） |
| `frontend/js/tags.js` | 標籤前端 | 詳情頁標籤徽章渲染、標籤選擇器下拉選單與設定頁標籤 CRUD |
| `frontend/js/metadata.js` | 作品簡介前端 | 詳情頁簡介載入、長文折疊／展開與內聯手動編輯儲存 |
| `frontend/js/scraper.js` | 單本刮削對話框 | 詳情頁單本搜尋／以圖搜圖／候選預覽套用對話框（支援本地檔／DLsite／Bangumi／E-Hentai；遵守 J1 ≤ 1500 行） |
| `frontend/js/scraper-settings.js` | 刮削設定與批次控制 | 設定頁「中繼資料刮削」來源勾選、請求間隔與代理儲存、EhTag 線上＋離線備援字典狀態與更新、「中文化既有標籤」一鍵轉換、整庫批次自動刮削與串列輪詢（遵守 J1 ≤ 1500 行） |
| `frontend/js/filter-panel.js` | 篩選面板 | 頂部全寬可折疊多維篩選面板與已啟用篩選條件列（v0.7.15） |
| `frontend/js/card-badges.js` | 標題徽章 | 漫畫標題特殊標示偵測與單行 `+N` 摺疊徽章渲染（v0.7.17） |
| `frontend/js/ui-shell.js` | 外殼互動 | 頂欄／排序／詳情彈出選單管理、三檔封面密度切換與主題色塊同步（v0.7.19） |
| `frontend/js/cover-picker.js` | 內頁挑封面 | 封面對話框內載入漫畫內頁縮圖網格（5×3 分頁）供直接選設封面（v0.7.20） |
| `frontend/js/folder-browser.js` | 網頁目錄選擇器 | 無頭／Docker 模式下瀏覽伺服器端目錄並選取漫畫根目錄（取代 `tkinter`） |
| `frontend/js/auth.js` | 登入認證前端 | 僅在後端啟用 `SCVIEWER_AUTH_PASS` 時顯示不可略過登入框與頂欄登出項目 |
| `frontend/js/reader-preloader.js` | 閱讀器預載 | 單頁／雙頁離屏解碼＋16 筆 LRU 相鄰預載、長條大邊界前瞻預讀與 220ms 延遲佔位（v0.7.25） |
| `frontend/js/reader-single.js` | 單頁微景深切換 | 單頁模式微景深呼吸切換（Depth Crossfade）疊層動畫引擎、快速連翻收尾與 `prefers-reduced-motion` 適配 |
| `frontend/js/reader-double.js` | 雙頁閱讀與翻頁動畫 | 雙頁跨頁配對、首頁半邊／雙邊即時切換、右至左／左至右方向與可關閉之 3D 翻頁動畫引擎 |
| `frontend/js/reader-wheel.js` | 閱讀器滾輪翻頁 | 三模式統一滾輪手勢協調（單頁／雙頁滾輪翻頁含觸控板累積與冷卻防連跳、長條自然捲動、`Ctrl/Alt + 滾輪` 縮放） |
| `frontend/js/reader-toolbar.js` | 閱讀器摺疊工具面板 | 將閱讀器模式、縮放、畫質與單頁／雙頁選項（首頁／方向／翻頁動畫／中央書脊黑線）收納為可摺疊浮動面板 |
| `frontend/js/reader-zoom.js` | 閱讀器縮放 | O(1) CSS 變數長條縮放、精準錨點換算、觸控板雙指捏合與頂部縮放控制組（v0.7.26） |
| `frontend/js/reader-scroll.js` | 長條閱讀模式 | 長條式內容建置、`stripObserver` 延遲載入生命週期管理（J3）、精準頁碼追蹤、進度更新與畫質重建 |
| `frontend/js/reader-prefs.js` | 閱讀器偏好設定 | 集中管理 6 項閱讀器偏好（首頁半邊／方向／翻頁動畫／書脊黑線／圖片畫質）之驗證、持久化與設定頁表單綁定 |
| `frontend/js/reader-pages.js` | 單／雙頁頁面呈現 | 單頁／雙頁載入、翻頁動畫協調、底部導覽與頁碼膠囊 UI 更新，以及純函式導覽／跳頁計算 |
| `frontend/js/reader-interaction.js` | 閱讀器縮放與手勢 | 縮放／平移狀態、滾輪翻頁與指向式縮放、拖曳平移、雙擊重設與視窗 resize rAF 節流 |
| `frontend/js/reader-controls.js` | 閱讀器按鈕與快捷鍵 | 導覽按鈕／點擊區／頁碼跳轉綁定、工具面板接線、Alt 焦點恢復及閱讀器鍵盤／右鍵分發 |
| `frontend/js/reader.js` | 閱讀器主協調器 | 閱讀器唯一對外門面（`window.Reader`），封裝開啟／關閉生命週期、模式切換與全子模組協調（遵守 J1 ≤ 1500 行） |
| `frontend/js/loading.js` | 載入模組 | 區域性載入覆蓋層（180ms 延遲顯示防閃爍）與啟動恢復指示 |
| `frontend/js/scan-progress.js` | 掃描進度條 | 串列 `setTimeout` 輪詢 `/api/status` 顯示目前漫畫與進度、掛載書架抽出 SVG 動畫 |
| `frontend/js/logs.js` | 日誌檢視 | 頂欄「⋯」選單內的「日誌」項目、日誌 modal、自動更新/重新整理/清除（v0.7.11） |
| `frontend/js/app-reset.js` | 本地重置 | 一鍵清除所有本地暫存與個人化資料的二次確認流程（v0.7.16） |
| `frontend/js/context-menu.js` | 右鍵選單 | 漫畫卡片右鍵操作選單（加入書架／修改標題／更換封面／刪除） |
| `frontend/js/bookshelf.js` | 書架管理前端 | 頂欄左上角「書架」切換選單、無書架建立引導對話框與自訂書架建立／重命名／刪除（遵守 J1 ≤ 1500 行） |
| `frontend/js/bookshelf-assign.js` | 加入書架對話框 | 右鍵選單／詳情頁「加入書架」核取清單對話框，即時切換漫畫所屬書架（遵守 J1 ≤ 1500 行） |
| `frontend/js/next-episode.js` | 下一話推薦 | 詳情頁下一話推薦卡片（`#preview-next-episode`）與閱讀器底部橫幅 |
| `frontend/js/titlebar.js` | 自繪標題列 | 融合頂欄原生拖曳（3px 門檻）、非最大化頂緣縮放與最小化／最大化／關閉三鍵同步（v0.7.7 / v0.7.29） |
| `frontend/js/motion.js` | 動效模組 | 全站 overlay 的進場／退場生命週期、背景捲動鎖同步、`prefers-reduced-motion`（v0.7.13） |
| `tests/` | 單元測試 | pytest，298 個測試（27 個測試檔：含 `test_p3_nas_features`、`test_shelves`、`test_duplicates`、`test_scanner_recursive`、`test_reader_double_settings`、`test_locale_detect`、`test_localization`、`test_metadata_manager`、`test_filename_parser`、`test_scrapers`、`test_scraper_api` 及既有 16 個測試檔） |
| `frontend/lang/zh-TW.json` | 繁體中文語言包 | 455 個 key |
| `frontend/lang/zh-CN.json` | 簡體中文語言包 | 455 個 key |
| `frontend/lang/en.json` | 英文語言包 | 455 個 key |
| `user_config/settings.json` | 應用設定 | 主題、語言、排序、刮削來源／延遲／代理等偏好（v0.5.4-alpha 整合至 `user_config/`） |
| `user_config/shelves.json` | 書架定義與歸屬 | 自訂書架列表與漫畫手動加入／排除對應表（執行期資料，不進版控） |
| `user_config/metadata.json` | 作品簡介與刮削紀錄 | 漫畫 ID → 簡介、來源與刮削時間戳（執行期資料，不進版控） |
| `user_config/ehtag_dict.json` | EhTag 翻譯字典快取 | 線上更新快取之 E-Hentai 標籤中文譯名索引（執行期資料，不進版控） |
| `user_config/tag_definitions.json` | 標籤定義 | 可匯出/匯入 |
| `user_config/manga_tags.json` | 漫畫標籤對應 | 漫畫 ID → 標籤 ID 對應表 |
| `user_config/scan_cache.json` | 掃描清單快取 | 漫畫中繼資料 + 頂層名稱，供啟動快速恢復（v0.7.0；執行期資料，不進版控） |
| `user_config/logs/app.log` | 應用程式日誌 | UTF-8、2MB × 3 份輪替；由「⋯」更多選單「日誌」檢視／清除（v0.7.11；執行期資料，不進版控） |
| `logo/sclogo.png` | 應用程式 Logo | 頂欄品牌圖示與瀏覽器 favicon |
| `logo/sclogo.ico` | 視窗與 exe 圖示 | 16～256px 多解析度 `.ico`，供標題欄、工作列與執行檔圖示使用（v0.7.29 重製） |
| `icon/*.svg` | SVG 圖標 | 31 款 Lucide 圖標 |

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

## 相關文檔

- [後端 API](02-backend-api.md) — 完整的 36 個 REST API 端點說明
- [漫畫掃描器](03-scanner.md) — ID 系統、封面偵測、壓縮檔支援
- [縮圖與快取](04-thumbnail.md) — 縮圖生成、快取策略
- [資料管理器](05-data-managers.md) — CoverManager、BookmarkManager、SettingsManager
- [前端架構](06-frontend.md) — HTML/CSS/JS 架構、狀態管理
- [漫畫閱讀器](07-reader.md) — 單頁、雙頁、長條式閱讀、預覽頁
- [桌面進入點](08-run-entry.md) — run.py、pywebview、生命週期
- [已知陷阱](09-pitfalls.md) — 開發注意事項與規範
- [設定檔與快取](10-config.md) — 設定檔位置與快取結構
- [開發規範與審查清單](11-coding-standards.md) — P1–P7、J1–J8、G1–G5 完整程式碼範例與提交檢查清單
- [版本歷史](changelog.md) — 最近 5~10 個版本；更早記錄見 [changelog-archive.md](changelog-archive.md)（僅排查歷史回歸 Bug 時查閱）
