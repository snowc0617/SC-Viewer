# SC-Viewer 版本更新歷史

> 按時間倒序排列（最新在前）。**主檔僅保留最近 5~10 個版本**。
> 更早的版本已封存至 [`changelog-archive.md`](changelog-archive.md)；
> 除非要排查**歷史回歸 Bug**，否則無需讀取封存檔。
>
> 舊版本條目中提到的 `agent.md` 是合併前的歷史檔名，內容現已整合進 [`AGENTS.md`](../AGENTS.md)。

---

## v0.9.2-alpha — 閱讀器雙頁顯示、首頁半邊／雙邊調整與 3D 翻頁動畫

**日期**：2026-12-31（2027-01-01 QA 與資安全面加固）

### 資安加固與 QA 漏洞修復（2027-01-01）

- **高風險資安修補（S1–S3）**：
  - **[S1] 跨站本機存取防護（`backend/paths.py`、`backend/main.py`）**：收緊桌面模式預設 CORS 為 `[]`（僅允許同源，除非明確設定 `SCVIEWER_CORS_ORIGINS`）；限制 `GET /api/folders` 與 `POST /api/select-folder-path` 僅在無頭模式開放（桌面模式回 403）；中介層新增跨站狀態變更請求防護（`Origin`／`Sec-Fetch-Site` 檢查，未授權跨來源 `POST`/`PUT`/`DELETE`/`PATCH` 回 403）。
  - **[S2] 縮圖路徑穿越防護（`backend/thumbnail.py`、`backend/main.py`）**：新增 `SAFE_CACHE_ID_RE` 與 `_safe_resolve_under()` 嚴格驗證漫畫 ID 與快取路徑邊界，並強制 `/api/thumbnail/{manga_id}` 僅對書庫內有效漫畫提供縮圖。
  - **[S3] 封面標題 DOM XSS 修復（`frontend/js/app.js`、`i18n.js`、`css/style.css`、`lang/*.json`）**：將 `#cover-upload-title` 由 `innerHTML` 改為 `textContent` 搭配 CSS `white-space: pre-line` 與 `\n` 換行符；同步修正 `I18n.t()` 改用函式回傳替換值避免 `$&` 特殊字元誤替換。
- **中高風險資安與輸入驗證加固（S4–S7）**：
  - **[S4] 圖片代理與防解壓炸彈（`backend/scrapers/http_client.py`、`backend/main.py`）**：圖片代理改採嚴格點陣圖白名單（`jpeg`/`png`/`webp`/`gif`/`avif`，明文拒絕 `image/svg+xml`），回應附加 `Content-Security-Policy: default-src 'none'; sandbox`；`gzip`/`deflate` 解壓改以 `zlib.decompressobj` 受限解壓防 Gzip Bomb OOM。
  - **[S5] 上傳分塊控管與壓縮檔讀取上限（`backend/main.py`、`backend/scrapers/local_meta.py`）**：`POST /api/set-cover/{id}`（20MB）與 `POST /api/tags/import`（2MB）改為前置副檔名驗證＋分塊串流上限控管（超額即回 HTTP 413）；壓縮檔讀取改用 `open().read(max_bytes + 1)` 限制實際解壓大小。
  - **[S6] 401 認證生命週期補強（`frontend/js/app.js`、`logs.js`、`scraper-settings.js`、`scan-progress.js`、`css/style.css`）**：`Auth.onBeforePrompt` 統一停止全部背景輪詢、關閉右鍵選單與閱讀器（不重開詳情頁）並清空敏感 DOM；各輪詢器遇 `err.authRequired` 立即中止；`.auth-login-modal` `z-index` 提升至 `2600`（高於 `.context-menu` `2500`）。
  - **[S7] CSP 標頭與參數白名單驗證（`backend/main.py`、`backend/tags.py`、`frontend/js/tags.js`）**：補齊預設 `Content-Security-Policy` 標頭；`PUT /api/settings` 補齊 `theme`、`sort`、`order`、`lang`、`last_page` 嚴格驗證；標籤色碼驗證 `#RRGGBB`；標籤匯出 `window.open` 補上 `noopener,noreferrer`。
- **前後端功能性 QA 修復（B1–B6）**：
  - **[B1]** 修復 `GET /api/manga` 的 `file_type` 過濾（依真實掃描器 `type` 欄位比對並相容舊式測試旗標）。
  - **[B2]** 對 `X-Page-Filename` 標頭套用百分號編碼，解決內頁含中文／日文等非 ASCII 檔名觸發 HTTP 500。
  - **[B3]** 修復 `PUT /api/manga/{id}/rename` 遷移順序，保留新自動標籤與使用者手動標籤、同步更新自訂封面路徑、清理舊 ID 快取並修正日誌輸出（同步於 `TagManager` 補上公開 `is_auto_tag()` 消除私有 `_definitions` 跨模組存取）。
  - **[B4]** 標籤定義 CRUD 改採 Pydantic 驗證模型，區分重複名稱（409）與寫盤失敗（500），改名補齊重名檢查，並強化 `POST /api/tags/import` 結構驗證（非物件 JSON 回 400）。
  - **[B5]** 修復空書庫 `checkExistingScan()` 30 次無延遲迴圈；`loadManga()` 改採 `AbortController` + 請求序號中止過期請求；`Reader.close({ skipReturnPreview: true })` 與退場序號保護；空書庫尊重 `canChangeFolder`；補齊 `tags.js`、`next-episode.js`、`cover-picker.js`、`folder-browser.js` 非同步競態防護。
  - **[B6]** 切換書籤保留捲動位置並於「僅顯示書籤」模式下即時移出；模態框開啟時隔離背景頁快捷鍵；閱讀器右鍵不誤觸發拖曳；修復 4 處對話框按鈕鎖死 `disabled`；移除 `index.html` 空白 `<img src="">`、修復 `logs.js` 智慧捲底與 J6 降級分支、啟動主題載入傳 `persist=false`、`beforeunload` 補 `keepalive: true`；後端改名／刪除補上掃描互斥（409）、Windows 非法字元／保留裝置名阻擋與大小寫原地改名支援。
  - 新增 `tests/test_qa_security_fixes.py`（11 項回歸測試），全量 `pytest` **322 passed**。

### 新增功能

- **單頁微景深呼吸切換（Depth Crossfade）、詳情頁預設高亮「雙頁閱讀」與全模式滾輪翻頁（`frontend/js/reader-single.js`、`reader-wheel.js`、`reader-toolbar.js`、`app.js`、`backend/settings.py`、`backend/main.py`）**：
  - **單頁微景深呼吸切換動畫（`reader_single_page_anim`）**：新增獨立模組 `reader-single.js`，於單頁翻頁時在 `#reader-single-transition` 疊層播放 280ms 具方向感的微景深呼吸切換（往後翻：舊頁退後微縮並 `4px` 失焦淡出、新頁自微前景對焦淡入；往前翻：鏡像對稱），採離屏解碼就緒＋雙 `rAF` 同步開播、快速連翻／縮放即時收尾並自動尊重 `prefers-reduced-motion`；同步於後端 `SettingsManager`／`PUT /api/settings`、設定頁「閱讀器偏好」與單頁模式摺疊工具面板新增獨立開關並持久化，三語語言包同步對齊（總計 455 個鍵）。
  - **詳情頁預設高亮改為「雙頁閱讀」並移至第一位，並將「翻頁式閱讀」更名為「單頁閱讀」**：調整 `#manga-preview` 動作列，將 `#preview-read-double`（雙頁閱讀，`btn-primary`）移至最左側第一位，`#preview-read-page`（單頁閱讀）調整為次要按鈕 `btn-secondary`，並同步更新三語語言包（`preview.page_mode`、`reader.page_mode`、`reader.page`）與閱讀模式切換提示文字。
  - **設定頁「每頁顯示數量」支援自訂輸入（10～100）**：於下拉選單旁新增自訂數字輸入框（`#per-page-input`，自動夾取 `10`～`100`，支援 Enter／失焦套用並與預設下拉選單雙向同步）；`PUT /api/settings` 同步驗證 `per_page` 為 `10`～`100` 整數；修復閱讀器工具面板 4 檔圖片畫質於舊 3 欄格線中換行破版問題。
  - **全模式滑鼠滾輪翻頁與統一縮放手勢（`reader-wheel.js`）**：單頁與雙頁模式改為無修飾鍵滑鼠滾輪直接翻頁（向下＝下一頁／下一組、向上＝上一頁／上一組，並相容水平滾輪），內建 50px 觸控板累積門檻與 220ms 冷卻防連跳；長條模式維持原生平滑上下捲動瀏覽；三模式統一由 `Ctrl / Cmd / Alt + 滾輪`（含觸控板捏合）執行滑鼠指向式縮放。

- **Linux NAS / Docker P3 體驗強化（非同步增量重掃、背景定時掃描、閱讀器圖片壓縮傳輸與 `PUID`/`PGID` 非 root 降權）**：
  - **非同步重掃與增量／完整雙模式（`backend/main.py`、`frontend/js/app.js`、`index.html`）**：`POST /api/rescan` 改為立即回傳 HTTP `202 Accepted` 並於背景執行（防反向代理 60 秒 504 逾時），預設走快速增量掃描（`mode=incremental`），另提供 `mode=full` 與頂欄「⋯」更多選單「完整重新掃描」項目；`_ScanState` 新增原子防重入 `try_begin()` 與 `scan_generation`／`last_scan_error`／`last_scan_mode`／`last_scan_at` 狀態快照。
  - **背景定時增量掃描（`backend/paths.py`、`backend/main.py`、`server.py`、`docker-compose.yml`）**：新增 `SCVIEWER_AUTO_SCAN_INTERVAL_MIN` 環境變數與 `--auto-scan-interval` CLI 參數（預設 `0` 停用）；於 `lifespan` 背景定期以 ScanCache v2 檢查書庫變更，無變動零寫盤直接跳過，偵測到外部增刪才背景執行增量同步。
  - **閱讀器圖片選配壓縮傳輸與 PDF 輸出 WebP／JPEG（`backend/thumbnail.py`、`backend/pdf.py`、`backend/settings.py`、`backend/main.py`、`frontend/js/reader-toolbar.js`、`app.js`、`index.html`）**：`GET /api/manga/{id}/page/{idx}` 新增 `quality=original|high|balanced|saver` 與 `fmt=auto|webp|jpeg` 參數，透過 `ThumbnailManager` 共用轉檔管線與 `.thumb_cache/page_transcode/` 磁碟快取（納入 `prune_page_thumbs()` 統一 LRU 淘汰與 `clean_orphans()` 孤兒清理），動態 GIF 與 ≤ 150KB 且未超寬之 JPEG/WebP 智慧旁路保留原檔；PDF 改由 `render_pdf_page_pil()` 直接編碼為高效率 WebP／JPEG 取代無損 PNG；閱讀器摺疊工具面板與設定頁同步新增「圖片畫質」切換並持久化 `reader_image_quality`，三語語言包補齊 10 個翻譯鍵（總計 453 個鍵 100% 對齊）。
  - **Docker 非 root 權限降權（`docker-entrypoint.sh`、`Dockerfile`、`docker-compose.yml`）**：新增 `gosu` 與 LF 換行之 `docker-entrypoint.sh`，支援 `PUID`/`PGID` 環境變數並精準修正 `/config` 與 `/cache` 擁有者不符之檔案（相容從舊版 root 升級、不拖慢萬張快取重啟且絕不觸碰 `/manga`），未設定時 100% 維持既有行為；同步補齊切換目錄 409 競態保護、`CancelledError` 狀態鎖釋放、EXIF 方向自動轉正與長條畫質切換縮放同步；新增 `tests/test_p3_nas_features.py`（10 項測試，全量 `pytest` **295 passed**）與真實 `server.py` 端對端驗證通過。

- **書架分類功能（`backend/shelves.py`、`backend/main.py`、`frontend/js/bookshelf.js`、`bookshelf-assign.js`、`context-menu.js`、`app.js`、`style.css`）**：
  - 新增 `ShelfManager`（`user_config/shelves.json`，執行緒安全 `RLock` ＋原子寫入＋P3 寫盤失敗回滾）：當漫畫目錄具備子資料夾結構（如 `資料庫/ABC/漫畫1`、`資料庫/DEF/漫畫1`）時，自動依第一層子資料夾產生預設書架（`ABC`、`DEF`）；亦支援使用者自訂書架建立、重命名與刪除，並完整整合漫畫改名遷移、刪除清理與 `/api/app/reset` 重置，絕不移動或刪除原始漫畫檔案。
  - 新增 8 組書架 REST API（`GET/POST /api/shelves`、`PUT/DELETE /api/shelves/{id}`、`GET/PUT /api/manga/{id}/shelves`、`POST/DELETE /api/shelves/{sid}/manga/{mid}`），並於 `GET /api/manga` 與 `GET /api/random` 新增 `shelf_id` 過濾參數（相容既有搜尋、標籤、書籤、排序與重複偵測）。
  - 頂欄左上角「共 X 部漫畫」旁新增「書架」按鈕（`#btn-bookshelf`）：有書架時展開下拉選單快速切換與管理，目前無書架時進入即提示「目前尚無書架」並引導輸入名稱建立；當存在書架時，卡片右鍵選單（`#ctx-add-to-shelf`）與詳情頁更多選單自動顯示「加入書架」核取對話框，即時切換收錄狀態；三語語言包同步補齊 36 個翻譯鍵（總計 443 個鍵 100% 對齊）。
- **篩選面板新增「重複漫畫」偵測與分組比對（`backend/duplicates.py`、`backend/main.py`、`frontend/js/filter-panel.js`、`app.js`、`style.css`）**：
  - 新增純邏輯重複偵測模組 `backend/duplicates.py`，採三階段並查集歸組：① 相同 DLsite 編號（`RJ`/`BJ`/`VJ`，排除明確不同話數）、② 去除漢化組／格式詞／副檔名與繁簡全半形統一後之核心標題／雙語與中文前置譯名精確比對、③ 同話數／同特殊標記下以 2-gram 倒排索引與同作者分桶進行高相似度標題比對；精準辨識話數／卷數、合集範圍與番外／總集篇且不誤拆「放課後」等詞尾漢字，避免不同集數誤報。
  - `GET /api/manga` 新增 `duplicates_only` 參數，啟用時自動將同組漫畫相鄰排列（不原地污染全域清單），並於每筆項目附帶 `duplicate_group`、`duplicate_group_size`、`duplicate_reason` 及頂層 `duplicate_groups` 計數，完整相容搜尋、書籤、標籤與格式等既有篩選組合。
  - 篩選面板第一列於「無封面」旁新增「重複漫畫」快速篩選鈕（`#fp-duplicates-btn`）與已啟用篩選 Chip；封面牆為同組卡片顯示 `#組號 · 本數` 角標、6 色柔和群組外框、命中原因與子目錄路徑 tooltip，並於視圖摘要顯示重複群組數（無重複時顯示友善空狀態）；三語語言包同步補齊 8 個翻譯鍵（總計 407 個鍵 100% 對齊）。
- **預設支援多層子資料夾遞迴掃描與快取 v2 升級（`backend/scanner.py`、`backend/scan_cache.py`、`backend/main.py`）**：
  - 掃描器改為預設遞迴走訪漫畫總資料夾（`MAX_SCAN_DEPTH = 10`，具備符號連結防循環與不越出根目錄保護）：純分類資料夾僅向下遞迴不列為 0 頁漫畫、混合資料夾（本身含圖片且底下有子作品）同時列為漫畫並繼續往下掃、完全空資料夾與純空容器直接忽略；走訪階段即快取 `(cover_path, image_count)` 避免重複 `os.scandir()`。
  - `ScanCacheManager` 升級至 `cache_version: 2`，改以完整遞迴 `relative_path` 集合與葉目錄 `mtime_ns` 捷徑（附 2 秒 racy 防護緩衝視窗）驗證：單層未變動書庫維持 1 次列舉秒開、多層分類僅走訪容器目錄、任意層級增刪漫畫自動走遞迴增量掃描，舊版 v1 快取啟動時自動觸發完整重掃升級。
  - 補齊混合資料夾在重新命名與刪除時對其下所有子漫畫路徑、ID 與關聯資料（書籤、標籤、自訂封面、簡介、縮圖與頁面快取）的級聯遷移與清理。
- **雙頁顯示模式與可摺疊閱讀工具面板（`frontend/js/reader-double.js`、`reader-toolbar.js`、`reader-preloader.js`）**：
  - 詳情預覽頁新增「雙頁閱讀」入口（`#preview-read-double`）；閱讀器頂欄簡化為關閉鈕、標題與可摺疊「工具 ▾」按鈕，點擊以浮動卡片展開（不擠壓漫畫畫面），統一收納三段式模式切換（`單頁` / `雙頁` / `長條`）、縮放控制、雙頁專屬設定與檔名資訊，支援點擊外部／`ESC` 優先收合與 `inert` 無障礙管理。
  - 左右雙頁緊貼中央書脊無縫對齊（0px 間隙），底部跨頁頁碼改採統一可點擊膠囊（如 `[ 2–3 ] / 20`，點擊原地展開輸入框跳頁）；並透過 `ReaderPreloader.loadPages()` 並行離屏解碼與背景預載相鄰跨頁（LRU 上限擴充至 16 張），兼顧雙頁縮放（100%～500%）、拖曳平移與末組跨頁下一話橫幅觸發。
- **首頁半邊／雙邊即時調整、閱讀方向與中央書脊黑線開關**：
  - 支援「第一頁半邊（單頁起手／封面獨立）」與「第一頁雙邊（從第 1 頁並排起手）」、「右至左（RTL，日漫順序）」與「左至右（LTR）」方向切換，以及可於設定與工具面板開關之「中央書脊黑線」（`reader_spine_shadow`，關閉後跨頁圖完全無縫銜接）。
- **設定區可折疊分類設計（`frontend/index.html`、`css/style.css`、`js/ui-shell.js`）**：
  - 將設定對話框內 6 大分類（主題色彩、瀏覽偏好、閱讀器偏好、標籤管理、中繼資料刮削、資源管理）改為原生 `<details class="settings-group">` 可折疊卡片（預設收合、非互斥可同時展開多個分類），支援平滑高度動畫（`::details-content` ＋ `interpolate-size` 漸進增強並尊重 `prefers-reduced-motion`）與鍵盤操作。
  - 對話框標題列新增「全部展開／全部收合」切換鈕（`#settings-toggle-all`，`settings.expand_all` / `settings.collapse_all` 三語對齊，總計 399 個翻譯鍵），採原生 Invoker Commands 搭配 `click` 降級並即時同步各分類開合狀態。
- **雙頁模式 3D 翻頁動畫與設定持久化**：
  - 雙頁切換時播放 420ms 3D 翻書動畫（繞書脊中線翻轉並搭配翻面明暗與落影，僅動畫化 `transform`／`opacity` 走 GPU 合成器；快速連翻與縮放時自動收尾、並自動尊重系統 `prefers-reduced-motion`）。
  - **修復首次雙頁翻頁透明框閃現**：`ReaderPreloader` 背景預載補齊主動 `img.decode()` 與 `decoded` 狀態追蹤（不再因命中快取而跳過解碼），並提供 `decodeImages()`；`ReaderDouble` 改為兩階段啟動（先於 `.is-preparing` 等待翻頁 4 張 `<img>` 解碼完成，再切 `.is-active` 並經雙 `rAF` 提交首幀紋理後才加 `.is-playing` 啟動 3D 動畫，並以 `animationend`＋600ms 保底計時器收尾）。
  - 設定對話框新增「閱讀器偏好」卡片（首頁排版、閱讀方向、3D 翻頁動畫與中央書脊黑線四項設定），後端 `backend/settings.py` 與 `PUT /api/settings` 同步持久化並進行型別與值域驗證。
  - 三語語言包（`zh-TW`、`zh-CN`、`en`）同步新增 41 個翻譯鍵（總計 397 個鍵 100% 對齊）。

### 架構重構

- **閱讀器核心自 `app.js` 模組化抽離（`frontend/js/reader.js`、`reader-prefs.js`、`reader-pages.js`、`reader-scroll.js`、`reader-interaction.js`、`reader-controls.js`、`app.js`、`index.html`）**：
  - 將原本駐留於 `app.js` 的閱讀器生命週期、6 項偏好設定、單／雙頁載入與 UI 更新、長條模式 `stripObserver`、縮放平移手勢與鍵盤／右鍵分發完整拆為 6 個獨立 IIFE 模組（各自嚴格 ≤ 500 行，遵守 J1–J8 與 G1），透過單一門面 `window.Reader` 與主程式接線。
  - 順手補強閱讀器快速連開請求序號競態防護、關閉時取消待執行之 `resize` rAF（J3）及移除未使用的 `isClickInNavZone()` 死碼；`app.js` 由 **5,232 行**瘦身至 **3,400 行**（減少 **1,832 行 / 35%**）。

### 驗證

- `python -m py_compile`、`node --check`、Node.js `reader-single.js`／`reader-wheel.js`／`reader-double.js` 純邏輯斷言測試全數通過
- `python -m pytest tests/ -v` 全部 **298 passed**（含新增 `tests/test_p3_nas_features.py`、`tests/test_shelves.py`、`tests/test_duplicates.py`、`tests/test_scanner_recursive.py` 與更新之 `tests/test_reader_double_settings.py` 單頁動畫設定與詳情頁高亮驗證）
- 真實無頭伺服器 + 瀏覽器 E2E 驗證（首頁半邊／雙邊、書脊 0px 接縫、統一頁碼膠囊與跳頁輸入、摺疊工具面板展開／ESC 收合、關閉中央書脊黑線與 3D 翻頁動畫啟閉持久化、0 Console 錯誤與 0 HTTP 4xx/5xx 失敗）全數通過

---

## v0.9.1-alpha — 刮削系統全面加固（Bangumi 來源、離線中文化／繁簡正規化、防死鎖與三層設定 UI）

**日期**：2026-12-30

### 新增與強化項目

- **Bangumi（bgm.tv）官方來源與刮削免責聲明**：
  - 新增零外部依賴 `backend/scrapers/bangumi.py`（官方公開 REST API v0 `POST /v0/search/subjects`，`type=1` 書籍／單行本），並將 `lain.bgm.tv` 納入 `/api/scraper/image-proxy` 白名單（附 `https://bgm.tv/` Referer）。
  - 強化 `backend/scrapers/dlsite.py` 的 `Accept-Language` 標頭隨介面語系（`zh-TW`／`zh-CN`／`en`）動態切換。
  - 於設定頁「中繼資料刮削」卡片頁尾與三語 `README*.md` 補齊免責聲明（僅整理本機藏書中繼資料、不下載作品正文、須遵守當地法規與目標站點條款）。
- **離線優先中文化與繁簡自動正規化（`zh_convert.py`、`ehtag_builtin.py`、`ehtag_dict.py`、`tags.py`）**：
  - 新增 `backend/scrapers/zh_convert.py`（可選依賴 Apache-2.0 純 Python `opencc-python-reimplemented`，同步加入 `requirements-server.txt` 與 `build_nuitka.py`，未安裝時優雅降級），自動對所有來源（本地檔／DLsite／Bangumi／E-Hentai）之簡介與標籤執行台灣繁體（`s2twp`）或簡體（`t2s`）統一轉換。
  - 新增 `backend/scrapers/ehtag_builtin.py`（376 條高頻同人誌離線備援字典），並於 `EhTagDictionary.ensure_ready()` 實作中文語系首次刮削自動下載完整字典（優先使用 `jsDelivr`／`raw.githubusercontent.com` 穩定鏡像避開 404，附 5 分鐘失敗冷卻保護；查無譯名一律保留英文原文）。
  - 新增 `TagManager.localize_user_tags()`（嚴守 P3 失敗回滾）與 `POST /api/scraper/localize-tags`，一鍵將既有英文或異體簡繁自訂標籤轉為目前語系並安全合併重複標記。
- **設定頁刮削介面重整與模組拆分（`frontend/js/scraper-settings.js`）**：
  - 將設定頁刮削控制拆為獨立 IIFE 模組 `frontend/js/scraper-settings.js`（430 行；`scraper.js` 400 行，皆遵守 J1 ≤ 500 行），重整為清爽三層結構（置頂批次主行動列 → 四欄即時自動儲存來源晶片與字典／中文化工具列 → 預設收合之 `<details class="scraper-advanced">` 進階連線折疊區）。

### 修復項目（含 QA 全流程修復）

- **根除批次刮削中止死鎖與快速中斷（`manager.py`、`http_client.py`、`run.py`）**：將 `_batch_lock` 改為 `threading.RLock()` 並以 `_snapshot_batch_status_locked()` 消除 `cancel_batch()` 重入鎖死鎖；實作進行中 HTTP socket 強制中斷（`abort()`）與桌面視窗關閉時優雅停機，實測中止回應縮短至 ~3ms、零殘留 8765 port 佔用。
- **前端詳情頁／燈箱競態與 API 逾時防護（`app.js`、`metadata.js`、`scraper.js`）**：加入 `previewLoadSeq`／`lightboxLoadSeq`、`Motion.abort()` 與舊請求取消，並於 `apiCall()` 加入 `AbortController` 逾時機制（含 `toast.api_timeout` 三語鍵）與 `loadManga()` `finally` 狀態釋放。
- **修復 Windows 中文系統語系自動偵測（`backend/settings.py`）**：相容 Python 3.13+ Windows 長名稱（如 `Chinese (Traditional)_Taiwan`）並優先採用 Win32 `GetUserDefaultUILanguage()` LCID，修復首次開啟與重置本地資料誤退回英文介面之問題。
- **QA 捕獲修復**：補齊網頁目錄瀏覽器「上一層」按鈕缺少之 `icon/arrow-left.svg`（消除 404 破圖）；修正 `_localize_candidate()` 遇到本地 `info.json`／`galleryinfo.txt` 同時含 `raw_tags` 與 `tags` 時略過字典翻譯之問題。
- **版本與測試驗證**：同步版本號至 `v0.9.1-alpha`（FastAPI 與 `bangumi.py` UA 為 `0.9.1-alpha`、`build_nuitka.py` 與 `installer/SC-Viewer.iss` 維持純數字 `0.9.1`）；三語語言包共 356 個 key 100% 對齊；全量 `pytest` **243 passed** 與 11 項真實 Uvicorn 隔離 E2E 場景全數通過；將 `v0.7.23-alpha` 封存至 `docs/changelog-archive.md`。

---

## v0.9.0-alpha — 漫畫中繼資料刮削系統與 Linux NAS / Docker 無頭伺服器基礎抽離

**日期**：2026-12-29

### 新增功能（同人誌中繼資料刮削與作品簡介）

- **作品簡介與中繼資料管理（`backend/metadata.py`、`frontend/js/metadata.js`）**：
  - 新增 `MetadataManager`（`user_config/metadata.json`），採 `RLock` + 原子寫入與 P3 寫盤失敗回滾，並整合至漫畫改名遷移、刪除清理、`POST /api/app/reset` 與主搜尋框關鍵字檢索（同時搜尋標題與簡介）。
  - 詳情頁新增可折疊／展開的作品簡介區塊，支援內聯手動編輯（`Ctrl+Enter` 快速儲存、`ESC` 退出編輯）與刮削來源標示。
- **零外部依賴同人誌刮削引擎（`backend/scrapers/`）**：
  - 純 Python 標準庫實作 HTTP 客戶端（支援選填 HTTP/HTTPS 代理與限流偵測）、同人誌檔名清洗器（偵測 `RJ`/`BJ`/`VJ` 編號、相容「中文譯名前置＋漢化組＋活動＋`[社團 (作者)]`＋日文原標題」格式與雙邊清洗標題相似度比對）。
  - 支援本地隨附檔（`ComicInfo.xml`／`info.json`／`galleryinfo.txt`，記憶體內讀取不解壓）、DLsite（編號精準查詢與 `/suggest/` JSON 搜尋）、E-Hentai（標題搜尋、封面 SHA-1 與 `gdata` 批次 API）與 `EhTagTranslation` 線上字典快取。
- **單本互動刮削與設定頁整庫批次自動刮削**：詳情頁動作列新增「刮削」對話框（`#scrape-modal`），設定頁新增整庫批次自動刮削、來源勾選、請求間隔與選填 HTTP 代理。

### 變更項目（Linux NAS / Docker P0 基礎抽離與 P1 安全加固）

- **環境變數與路徑集中解析（`backend/paths.py`）**：支援 `SCVIEWER_CONFIG_DIR`、`SCVIEWER_CACHE_DIR`、`SCVIEWER_MANGA_DIR`、`SCVIEWER_LOCK_MANGA_DIR`、`SCVIEWER_HEADLESS`，並保留 Windows 桌面預設行為 100% 不變
- **自訂封面遷移至持久化設定目錄（`backend/covers.py`）**：預設存放於 `user_config/custom_covers/`，`custom_covers.json` 改存相對檔名，並於載入時安全單向遷移舊版 `.thumb_cache/custom_covers/` 絕對路徑紀錄
- **純伺服器啟動器與靜態資源抽離**：將靜態檔案掛載集中至 `backend/main.py` 的 `mount_static_files()`（冪等）；新增無桌面依賴入口 `server.py` 與精簡依賴檔 `requirements-server.txt`
- **無頭模式與網頁版目錄選擇器**：新增 `GET /api/folders` 與 `POST /api/select-folder-path`（含 `SCVIEWER_MANGA_DIR` 沙盒與鎖定 403 保護），`/api/status` 回傳環境能力旗標；`POST /api/open/{id}` 改用 `subprocess.Popen` 參數清單避免 Shell 注入；前端新增 `frontend/js/folder-browser.js` 並自動隱藏桌面專屬操作與切換為瀏覽器檔案上傳
- **P1 安全加固、資料可靠性與長運行穩定性**：
  - 新增零依賴認證模組 `backend/auth.py` 與前端 `frontend/js/auth.js`（`SCVIEWER_AUTH_PASS` 未設時完全停用；啟用後保護 `/api/*`、改帳號或密碼皆使舊 Cookie 失效、`0o600` 原子建檔密鑰、支援 `SCVIEWER_TRUSTED_PROXIES` 反向代理來源 IP 解析、IP 滑動視窗限流含 `Retry-After`、登出屬性匹配與全域安全標頭）
  - 新增唯讀模式（`SCVIEWER_READ_ONLY` / `--read-only`）與動態 CORS 策略（無頭／認證模式預設僅同源，僅非 `*` 白名單允許 credentials）
  - 修補 `POST /api/apply-cover/{id}`（改為單次核發白名單防 LFI，無頭模式回 400）、`PUT /api/manga/{id}/rename`（阻擋非字串、`/`、`\`、`..`、控制字元、系統隱藏名稱與跨目錄）、`POST /api/open/{id}`（補齊 PDF 類型與獨立子行程啟動）及 `GET /api/folders`（過濾沙盒外符號連結、無頭模式禁選設定／快取目錄）
  - 鎖定目錄模式下執行 `POST /api/app/reset` 保留鎖定根目錄並自動觸發背景重掃，避免介面卡死
  - 所有 JSON 資料管理器加上 `threading.RLock()`、`backend.utils.atomic_write_json()` 原子寫入與完整寫盤失敗回滾契約；`SettingsManager` 移除已廢棄的 `locale.getdefaultlocale()`；掃描器與目錄瀏覽器統一過濾 `@eaDir`、`#recycle`、`@Recycle`、`lost+found` 等 NAS 系統目錄
  - 前端 `auth.js`／`app.js`／`tags.js` 補齊封面上傳與標籤匯入 401 攔截、防並行 401 Toast 洗版、登出完整停止輪詢並清空 DOM、右鍵事件尊重登入框與目錄選擇器
  - `lifespan` 新增背景定期頁面縮圖 LRU 淘汰任務（支援 `SCVIEWER_PAGE_THUMB_MAX_MB` 與 `SCVIEWER_CACHE_PRUNE_INTERVAL_SEC`），並於 `tests/test_security_p1.py`（14 項）與 `tests/test_server_p0.py`（8 項）完整覆蓋
- **版本升版**：同步 FastAPI `version` 至 `0.9.0-alpha`、`build_nuitka.py` 與 `installer/SC-Viewer.iss` 版本號至 `0.9.0`，並將 `v0.7.22-alpha` 封存至 `docs/changelog-archive.md`。

---

## v0.8.0-beta — 進入第一次 Beta 公開測試版本（三語 README 重構與版本升版）

**日期**：2026-12-26

### 變更項目

- **升版至第一次 Beta 公開測試版本（`v0.8.0-beta`）**：同步更新 FastAPI `version`（`0.8.0-beta`）、Nuitka 編譯檔／產品版本號（`0.8.0`）與專案文檔版本資訊
- **Nuitka 輸出改名與 Inno Setup 安裝版（`SC-Viewer-0.8.0-Setup.exe`）**：將 `build_nuitka.py` 輸出執行檔改為 `SC-Viewer.exe`（同步更新 `SC-Viewer.exe.config` 並清理舊版殘留檔）；新增 `installer/SC-Viewer.iss`、`build_installer.py` 與完整對齊 Inno Setup 6.5.0+ 的繁中／簡中語言檔（`installer/languages/`），以 `PrivilegesRequired=lowest`（免管理員、免 UAC）預設安裝至 `{localappdata}\Programs\SC-Viewer`，具備固定 AppId 支援覆蓋升級與 `CloseApplications=yes`、套用 `logo/sclogo.ico` 與 `AppUserModelID`、開始功能表／可選桌面捷徑、解除安裝預設保留 `user_config/`（可選清除），並輸出至 `dist/installer/SC-Viewer-0.8.0-Setup.exe`
- **三語 README 與 GitHub 語言切換**：重構 `README.md`（繁體中文）並新增 `README.zh-CN.md`（簡體中文）與 `README.en.md`（英文），頂部提供 GitHub 原生三語切換列、安裝版與免安裝 ZIP（`SC-Viewer.exe`）快速開始指南、分類核心功能、折疊式開發者專案結構與 API 列表，以及文末 AI 輔助開發工具聲明區塊

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `README.md`、`README.zh-CN.md`、`README.en.md` | 重構為三語可切換 README，補齊安裝版／免安裝 ZIP 啟動說明與開發工具聲明 |
| `backend/main.py` | 同步 FastAPI `version` 至 `0.8.0-beta` |
| `build_nuitka.py` | 同步 `--file-version` 與 `--product-version` 至 `0.8.0`，輸出檔名改為 `SC-Viewer.exe` 與 `SC-Viewer.exe.config` |
| `installer/SC-Viewer.iss`、`installer/languages/*.isl`、`build_installer.py` | **新增**；Inno Setup 6 免 UAC 三語安裝腳本、繁／簡中語言包與自動化建置包裝腳本 |
| `AGENTS.md`、`docs/01-overview.md`、`docs/09-pitfalls.md`、`docs/changelog.md`、`docs/changelog-archive.md` | 同步版本號至 `v0.8.0-beta`、更新打包／安裝檔與陷阱 28 說明並封存 `v0.7.21-alpha` |

---

## v0.7.30-alpha — 修復大螢幕下頂部導覽列居中問題（改為滿版全寬）

**日期**：2026-12-26

### 修復項目

- **頂部導覽列取消寬度上限（`frontend/css/style.css`）**：移除 `.header-inner` 的 `max-width: var(--container-max)` 與 `margin: 0 auto`，在 2K／4K／超寬螢幕（寬度大於 `1640px`）下頂欄維持 100% 滿版寬度，使品牌與目錄按鈕固定於左上角、搜尋框維持置中、動作按鈕與視窗三鍵固定於右上角，符合桌面應用與瀏覽器使用習慣
- **桌面無邊框邊距最佳化**：為 `body.has-titlebar .header-inner` 設定 `padding-left: 18px; padding-right: 12px;`，讓視窗最小化／最大化／關閉三鍵緊貼視窗右上角且四邊留白對稱（同時避開頂緣 5px 與右上角 10px 原生縮放熱區）
- **保留內容區基準線**：`#filter-panel`、`#active-filter-bar` 與 `#app-main` 封面牆維持 `--container-max`（`1640px`）對齊

### 驗證

- `python -m py_compile backend/main.py` 與 `python -m pytest tests/ -q` 全部 **127 passed**

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/css/style.css` | 移除 `.header-inner` 的 `max-width`／水平置中，新增 `body.has-titlebar .header-inner` 桌面邊距微調 |
| `frontend/index.html` | 升版 `style.css` 靜態資源版本參數至 `v=3.7` |
| `backend/main.py` | 同步 FastAPI `version` 至 `0.7.30-alpha` |
| `docs/06-frontend.md`、`docs/01-overview.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 同步更新文檔、版本號並封存 v0.7.20 |

---

## v0.7.29-alpha — 修復 Windows 啟動工作列 Python 預設圖示並支援 Win11 頂端貼齊列

**日期**：2026-12-25

### 修復項目

解決 Windows 11 桌面模式兩項系統整合問題：

1. **啟動時 Windows 工作列改顯示專案 Logo（不再顯示 Python 預設圖示）**：
   - 啟動最前面呼叫 `SetCurrentProcessExplicitAppUserModelID("SCViewer.Desktop.App")`，讓 Windows 工作列不再將視窗歸類至 `python.exe` / `pythonw.exe`
   - 由高解析度 `logo/sclogo.png` 重新生成多解析度 `logo/sclogo.ico`（含 `16 / 24 / 32 / 48 / 64 / 128 / 256` 七種尺寸，適配各種 DPI 與 Nuitka 打包）
   - 在 `window.events.before_show` 中以 DPI 對應尺寸載入 `.ico` 並透過 `WM_SETICON`（`ICON_BIG` 與 `ICON_SMALL`）顯式套用至視窗 HWND，跨 DPI 螢幕移動時自動刷新並於視窗銷毀時釋放 `HICON`
2. **拖曳視窗至螢幕頂端支援觸發 Windows 11 貼齊列（Snap Layouts）與完整原生視窗互動**：
   - Windows 端以保留標準樣式（`WS_CAPTION | WS_THICKFRAME | WS_MAXIMIZEBOX | WS_MINIMIZEBOX | WS_SYSMENU`）＋ `comctl32.SetWindowSubclass` 攔截 `WM_NCCALCSIZE` 取代原 `FormBorderStyle.None`，隱藏原生標題列的同時保留左右下 DWM 縮放邊框、圓角、陰影與不蓋工作列的原生最大化（實測 2880×1800 200% DPI 客戶區與 `rcWork` 逐像素一致）
   - 停用 pywebview 內建 JS `SetWindowPos` 拖曳迴圈，改由 `frontend/js/titlebar.js` 在頂欄非互動區域拖曳達 3px 門檻後呼叫 `start_drag()`，以非阻塞 `PostMessageW` 派發至 GUI 執行緒執行 `ReleaseCapture() + SendMessageW(WM_NCLBUTTONDOWN, HTCAPTION)`；同步支援 Win11 貼齊列、Aero Snap、拖曳取消最大化、Win+方向鍵、頂緣 5px 縮放與 `resize` 自動同步最大化／還原按鈕圖示

### 技術決策

- **獨立 Win32 模組（AGENTS.md G1 / P4 / P6）**：新建 `backend/win32_window.py` 封裝所有 64 位元安全 ctypes 結構、AppUserModelID、多解析度圖示與 `Win32WindowController` 生命週期，非 Windows 平台安全降級為 no-op；不新增 `run.py` 全域狀態
- **完整資源釋放（J3）**：`Win32WindowController.cleanup()` 於 `WM_NCDESTROY` 移除 Subclass 並銷毀 `HICON`；`titlebar.js` 以 `clearPendingDrag()` 清理拖曳監聽器

### 驗證

- `python -m py_compile backend/win32_window.py run.py backend/main.py` 與 `node --check frontend/js/titlebar.js` 通過
- `python -m pytest tests/ -q` 全部 **127 passed**（含新增 `tests/test_win32_window.py` 8 項單元測試）
- Windows 11 真實 pywebview + WebView2 端到端實測：驗證 `SetCurrentProcessExplicitAppUserModelID`、`WM_GETICON` 大小圖示、Snap 樣式旗標、首幀原生最大化逐像素對齊 `rcWork`、還原無標題列且保留 DWM 邊框、`titlebar.js` 狀態同步與銷毀清理全數通過

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/win32_window.py` | **新增**；Windows AppUserModelID、多解析度 `WM_SETICON`、`WM_NCCALCSIZE` Subclass 與原生拖曳／縮放控制器 |
| `logo/sclogo.ico` | 由 `sclogo.png` 重製為 16～256px 多解析度 `.ico` |
| `run.py` | 整合 `set_app_user_model_id()`、`Win32WindowController`、`before_show` 掛載與 `WindowControls` 原生方法 |
| `frontend/js/titlebar.js` | 支援頂欄空白／品牌區原生拖曳（3px 門檻）、非最大化頂緣縮放、雙擊最大化與 `resize` 狀態同步 |
| `frontend/index.html` | 升版 `titlebar.js` 靜態資源版本參數至 `v=1.1` |
| `backend/main.py` | 同步 FastAPI `version` 至 `0.7.29-alpha` |
| `tests/test_win32_window.py` | **新增**；8 項多解析度圖示、`WM_NCCALCSIZE`、多螢幕座標打包與 `WindowControls` 單元測試 |
| `docs/08-run-entry.md`、`docs/09-pitfalls.md`、`docs/06-frontend.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 同步更新視窗整合文檔、陷阱 21、版本號並封存 v0.7.19 |

---

## v0.7.28-alpha — 瀏覽器全流程 QA 修復（空狀態重整防空白、搜尋清除、0 筆篩選、重複標籤、i18n 與閱讀器細節）

**日期**：2026-12-25

### 修復項目

透過真實漫畫樣本進行完整一輪瀏覽器端到端測試，共修復 11 項邏輯、顯示與互動問題：

1. **尚未選擇目錄時點擊重新掃描不再讓頁面變空白（`app.js`）**：`rescanFolder()` 改為先記錄先前的封面牆／空狀態顯示狀態，當 `/api/rescan` 失敗（如尚未選擇目錄回 400）或無回傳資料時自動還原原畫面，避免所有區塊皆被隱藏
2. **修復搜尋清除按鈕（`×`）點擊失效（`app.js`）**：`DOM.searchClear` 原直接傳入 `clearSearch` 作為事件回呼，導致 `MouseEvent` 被當成 `silent = true` 而跳過 `loadManga()`；改用箭頭函式呼叫並在 `clearSearch()` 嚴格判斷 `silent === true`
3. **修復非搜尋篩選得到 0 筆時誤顯示「尚未選擇目錄」（`app.js`、`lang/*.json`）**：新增 `hasActiveFilters()`，讓標籤／書籤／格式／無封面篩選無結果時於頂欄顯示「無搜尋結果」、主區顯示「找不到符合的漫畫」與三語提示 `grid.no_filter_match` 並隱藏選擇資料夾鈕
4. **修復詳情頁自動標籤重複渲染兩次（`tags.js`）**：`renderMangaTags()` 分離 `data.tags` 中的 `is_auto` 與使用者標籤並與 `data.auto_tags` 依名稱去重，自動標籤僅以唯讀 `.auto-tag` 顯示一次
5. **修復切換語言時設定頁動態文字與分頁標題未更新（`i18n.js`、`tags.js`、`app.js`、`index.html`）**：`I18n.applyToDOM()` 同步更新 `document.title` 與 `html[lang]`；切換語言時重呼 `loadCacheStats()` 與 `Tags.refreshSettingsList()`，並為 `.tags-manage-empty` 補上 `data-i18n="tags.no_custom"`
6. **詳情頁新增標籤輸入框支援 `Enter` 與失焦自動收合（`tags.js`、`style.css`）**：`#preview-tags-combo` 按 `Enter` 直接套用精確或首筆符合標籤，失焦／按 `Escape` 自動關閉下拉選單，並改用不透明 `--bg-select` 底色
7. **修復長條閱讀器捲到底部時頁碼停在倒數第二頁（`app.js`）**：`getScrollCurrentPageIndex()` 於捲動達底部容差（`SCROLL_END_TOLERANCE_PX`）內時直接回傳最後一頁索引，解決最後一頁高度小於視窗時顯示 `N-1 / N` 的問題
8. **調整 `obsidian`／`prism` 詳情頁背景不透明度（`style.css`）**：將兩個玻璃主題的 `.manga-preview-content` 提高至 `0.94` 不透明度（並略加深 `prism` 的 `--overlay` 至 `0.50`），兼顧霧面質感與文字可讀性，避免後方卡片與深色 `ZIP` 徽章透出干擾
9. **詳情頁子操作（更換封面／改名／刪除）保留詳情頁於底層（`app.js`）**：從 `#preview-more-menu` 開啟子對話框不再先關掉 `#manga-preview`，取消或按 `ESC`／右鍵可返回詳情頁（同步調整 `ESC` 與右鍵關閉優先順序對齊 z-index `2000 > 1700 > 1650 > 1500`）；換封面／改名成功時原地刷新詳情頁，刪除成功時自動關閉詳情頁
10. **頁碼輸入框輸入 `0` 統一夾取至第 `1` 頁（`app.js`）**：修正主頁分頁 `handlePageInputCommit()` 與閱讀器 `handleReaderPageCommit()`，非數字回退原頁、`< 1` 統一夾取為第 `1` 頁
11. **雜項與規範對齊（`backend/main.py`、`app.js`）**：同步 FastAPI OpenAPI 版本號至 `0.7.28-alpha`；`loadCacheStats()` 改用 `DOM.cacheStatsText` 與 `apiCall("/cache/stats")`（符合 AGENTS.md J2 / J4）

### 驗證

- `node --check`（`app.js`、`tags.js`、`i18n.js`）、`python -m py_compile backend/main.py` 與三語 JSON 驗證全數通過
- `python -m pytest tests/ -q` 全部 **119 passed**
- 本機瀏覽器實測（空狀態與 22 本真實 ZIP 漫畫樣本）：11 項修復全數驗證通過，0 Console 錯誤、0 異常網路請求

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/js/app.js` | 修復重整空狀態空白、清除搜尋、0 筆篩選提示、長條末頁頁碼、頁碼輸入夾取、詳情頁子對話框流程與 ESC/右鍵層級、語言切換刷新與 `loadCacheStats` 規範對齊 |
| `frontend/js/tags.js` | 詳情頁自動標籤去重、`#preview-tags-combo` 支援 `Enter` 與失焦收合、`refreshSettingsList` 語系刷新 |
| `frontend/js/i18n.js` | `applyToDOM()` 同步 `document.title` 與 `html[lang]`，升級 `LANG_ASSET_VERSION` 至 `1.2` |
| `frontend/css/style.css` | 提高 `obsidian`／`prism` 詳情頁底色不透明度與 `.preview-tags-dropdown` 實色底 |
| `frontend/index.html` | 補上 `tags.no_custom` 的 `data-i18n` 並升級靜態資源版本參數 |
| `frontend/lang/{zh-TW,zh-CN,en}.json` | 新增 `grid.no_filter_match` 三語翻譯鍵 |
| `backend/main.py` | 同步 FastAPI `version` 至 `0.7.28-alpha` |
| `docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 更新版本號與封存 v0.7.18 |

---

## v0.7.27-alpha — 初始歡迎畫面新增三語趣味隨機 i18n 文案

**日期**：2026-12-21

### 功能說明

將使用者初始開啟應用程式（尚未選擇漫畫目錄）時顯示的標題 `empty.title`（原「尚未選擇漫畫目錄」）升級為依語言獨立設計的趣味多句文案，每次啟動或切換語言時隨機呈現：

- **繁體中文（`zh-TW`）**：5 句（含「你的學習資料呢？」、「阿偉你又在玩電動喔，休息一下吧，去看個本子好不好？」、「你本子借我看一下，我請你吃統一布丁」、「幫我撐十秒，順便去選個漫畫資料夾」、「颱風就是要看本子啊」）
- **簡體中文（`zh-CN`）**：5 句（含「这里只有滚木」、「已购买，小孩爱看」、「你这本子保熟吗？」、「此处应有本」、「V我50个G看看实力」）
- **英文（`en`）**：5 句（含 `"It's as empty as the Void."`、`"No sauce? My pasta is dry."`、`"It's dangerous to go alone! Pick a folder."`、`"Zero manga found. Literally unreadable."`、`"Pick the folder, Shinji."`）

### 技術決策

- **通用陣列隨機翻譯機制（`frontend/js/i18n.js`）**：於 `I18n` 新增 `_resolveEntry(raw, randomFn)`，讓語言包 JSON 原生支援「字串陣列」條目並在 `t()`／`applyToDOM()` 時隨機挑選一項；同時為 `/lang/*.json` 加上版本查詢參數（`LANG_ASSET_VERSION`）避免桌面 WebView2 讀到舊快取
- **排版與重置復原**：`.empty-state h2` 補上 `max-width: 680px` 與 `line-height: 1.45` 讓較長趣味句在窄視窗自然換行；`handleAppResetComplete()` 同步確保選擇目錄按鈕顯示與空狀態標題重新套用

### 驗證

- `node --check`（`i18n.js` / `app.js`）通過
- Node.js 自動化驗證（三語 JSON 結構與 15 句文案逐字核對、陣列隨機抽取、邊界防禦與語言切換 DOM 更新）全部通過
- `python -m pytest tests/ -q` 全部 **119 passed**

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/lang/zh-TW.json`、`zh-CN.json`、`en.json` | 將 `empty.title` 改為各 5 句三語趣味隨機文案陣列 |
| `frontend/js/i18n.js` | 新增 `_resolveEntry()` 支援陣列型翻譯條目隨機挑選與語言檔版本參數 |
| `frontend/css/style.css` | `.empty-state h2` 補上 `max-width: 680px` 與 `line-height: 1.45` |
| `frontend/js/app.js` | `handleAppResetComplete()` 確保重置回歡迎畫面時顯示選資料夾鈕並刷新 i18n |
| `frontend/index.html` | 升版 `style.css`、`i18n.js`、`app.js` 靜態資源版本參數 |
| `docs/06-frontend.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 更新國際化文檔、版本號並封存 v0.7.17 |

---

## v0.7.26-alpha — 強化長條式閱讀縮放控制（工具列按鈕、Ctrl/觸控板縮放與精準錨點修正）

**日期**：2026-12-21

### 功能說明

全面升級長條式閱讀（並同步惠及翻頁式）的縮放互動與穩定性，解決原先缺乏直覺操作入口與縮放位移 Bug 的問題：

- **頂部工具列常駐縮放控制組（`#reader-zoom-controls`）**：於閱讀器頂欄新增 `[ − ] [ 100% ] [ + ]` 控制膠囊（取代原本隱藏的百分比徽章），長條模式支援 **30%～500%** 自由縮放、點擊百分比即可一鍵重設回 100%，達上下限自動停用按鈕
- **完整手勢與鍵盤支援**：
  - 長條模式新增 **`Ctrl + 滾輪`**（與 `Cmd + 滾輪`）及筆電**觸控板雙指捏合（pinch-to-zoom）**連續平滑縮放，同時向下相容既有 `Alt + 滾輪`；於整個 `#reader` 層攔截 `Ctrl/Cmd + 滾輪` 防止桌面 WebView2 誤縮放整頁 UI
  - 閱讀器開啟時新增鍵盤 **`+` / `=` 放大、`-` / `_` 縮小、`0` 重設為 100%**（含 `Ctrl`/`Cmd` 組合與小鍵盤）
- **修正長條縮放核心 Bug 與效能**：
  - 改以 CSS 變數 `--scroll-zoom-width` 與 `.is-zoomed-in`（`width: max-content`）控制全頁寬度，縮放為 **O(1)** DOM 更新且延遲載入的新頁面自動繼承當前倍率
  - **修復重設回 100% 時被彈回第 1 頁頂端**的問題（原實作強制 `scrollTop = 0`），現在所有縮放與雙擊重設皆按比例保留目前閱讀位置
  - **修復跨 100% 縮放的水平偏移錯誤**，精準換算 `≤ 100%` 置中與 `> 100%` 靠左的水平基準點
  - 視窗大小改變（`resize`）時以 rAF 節流同步重算縮放寬度並維持當前頁位；`.reader-viewport.scroll-mode` 加入 `scrollbar-gutter: stable` 避免垂直捲軸顯隱造成寬度跳動

### 技術決策

- **獨立縮放模組（AGENTS.md J1 / J3 / J5 / G1）**：新建 `frontend/js/reader-zoom.js`（IIFE，`window.ReaderZoom`）承擔長條寬度計算、錨點數學公式、觸控板捏合識別、resize 重算與控制列同步，並以純函式設計支援 Node.js 直接驗證
- **三語同步**：於 `zh-TW.json`、`zh-CN.json`、`en.json` 補齊縮放按鈕與操作提示翻譯鍵

### 驗證

- `node --check`（`reader-zoom.js` / `app.js`）通過
- Node.js 自動化單元測試（三語鍵值、倍率夾取／步進、滑鼠滾輪 vs 觸控板捏合、跨 100% 水平錨點、重設回 100% 保留垂直頁位、CSS 變數／resize 重算與控制列狀態同步）全部通過
- `python -m pytest tests/ -q` 全部 **119 passed**

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/js/reader-zoom.js` | **新增**；獨立閱讀器縮放與長條佈局控制模組（`window.ReaderZoom`） |
| `frontend/index.html` | 閱讀器頂欄新增 `#reader-zoom-controls`（`−` / `100%` / `+`），引入 `reader-zoom.js` 並升版靜態資源參數 |
| `frontend/css/style.css` | 新增縮放控制膠囊樣式；長條模式改用 `--scroll-zoom-width`、`.is-zoomed-in` 與 `scrollbar-gutter: stable` |
| `frontend/js/app.js` | 接入 `ReaderZoom`，整合 `Ctrl/Cmd/Alt + 滾輪`、鍵盤 `+/- /0`、工具列按鈕、雙擊原地重設與視窗 resize 同步 |
| `frontend/lang/zh-TW.json`、`zh-CN.json`、`en.json` | 補齊 `reader.zoom_*` 翻譯鍵 |
| `docs/06-frontend.md`、`docs/07-reader.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 同步更新文檔、版本號並封存 v0.7.16 |

---

## v0.7.25-alpha — 消除閱讀器翻頁／捲動短暫閃出「載入中」並加入雙模式預載

**日期**：2026-12-20

### 功能說明

修復閱讀中（不論翻頁式或長條式）只要翻動就會短暫閃出載入提示／佔位畫面的體驗問題，同步消除封面牆與詳情頁快取命中時的短暫載入閃爍：

- **延遲顯示載入覆蓋層（`loading.js`）**：為 `showReader`、`showGrid`、`showLightbox`、`showPreview` 引入 **180ms 延遲顯示門檻（`DEFAULT_DELAY_MS`）**。本機檔案或快取命中在 180ms 內完成時直接取消計時器、完全不閃出覆蓋層與 120ms 退場動畫；真正耗時的載入（如 NAS、大圖、PDF 即時渲染）才會平滑顯示載入提示（`showRestore` 維持立即顯示）
- **翻頁模式無閃爍切換＋相鄰頁預載（`reader-preloader.js`）**：
  - 改採離屏 `Image` + `decode()` 解碼完成後再原子切換 `#reader-image`，並以請求序號隔離快速連翻競態；切換前舊頁保持穩定不閃黑，首次開啟或關閉以 `removeAttribute("src")` 與 `visibility` 避開破圖閃爍
  - 每頁載入完成後於背景自動預載相鄰頁（`+1 / +2 / -1 / +3`）並以 12 筆 LRU 快取維持解碼結果，正常閱讀翻頁達成零延遲秒切
- **長條模式大邊界前瞻預讀＋延遲佔位提示**：
  - `IntersectionObserver` 預載邊界由固定 `800px` 升級為動態 `Math.max(2800, 3 × viewportHeight) px 0px`，初始立即載入由 5 頁增至 6 頁，並於捲動時主動前瞻預讀當前頁前 6 頁／後 1 頁
  - 單頁佔位圖示（`.reader-strip-placeholder`）改為預設透明，載入超過 **220ms** 或失敗時才淡入顯示，消除翻動時的佔位閃爍；圖片就緒後以 `.loaded` 覆寫 `aspect-ratio: auto`，橫向跨頁不再留白
  - 切換至長條模式或關閉閱讀器時立即取消進行中翻頁請求與佔位計時器，杜絕覆蓋層殘留

### 技術決策

- **獨立預載模組（AGENTS.md J1 / J3 / J5 / G1）**：新建 `frontend/js/reader-preloader.js`（IIFE，`window.ReaderPreloader`）承擔翻頁離屏解碼、LRU 快取與長條前瞻／計時器生命週期管理，避免繼續堆疊 `app.js`
- **零全域變數與完整資源釋放**：`loading.js` 以 `WeakMap` 追蹤待顯示計時器；`reader-preloader.js` 集中追蹤長條佔位計時器並於重建／切換模式／關閉閱讀器時全數清除

### 驗證

- `node --check`（`loading.js` / `reader-preloader.js` / `app.js`）全部通過
- Node.js 模組行為測試（5 項情境：快圖零閃爍、慢圖 180ms 顯示、連翻競態隔離、LRU 快取秒命中＋預載、長條延遲佔位與計時器釋放）全部通過
- `python -m pytest tests/ -q` 全部 **119 passed**

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/js/loading.js` | 新增 180ms 延遲顯示門檻（`DEFAULT_DELAY_MS`）、`WeakMap` 計時器取消與 `instant` 立即收合參數 |
| `frontend/js/reader-preloader.js` | **新增**；翻頁離屏解碼＋LRU 相鄰預載、長條動態預載邊界／前瞻預讀與 220ms 延遲佔位管理 |
| `frontend/js/app.js` | 接入 `ReaderPreloader`，修正 `loadReaderPage`、`buildScrollStrip`、`updateScrollIndicator`、`applyReaderMode`、`closeReader` 與 `openLightbox` 載入流程 |
| `frontend/css/style.css` | 長條佔位預設透明，`.is-loading-slow` / `.is-error` 淡入、`.loaded` 重設 `aspect-ratio: auto` |
| `frontend/index.html` | 引入 `reader-preloader.js`、移除 `#reader-image` 空 `src` 並升版靜態資源參數 |
| `docs/06-frontend.md`、`docs/07-reader.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 同步更新前端與閱讀器文檔、版本號並封存 v0.7.15 |

---

## v0.7.24-alpha — P1 大庫與啟動效能優化（頁面縮圖 LRU 持久化、多核單次 scandir 掃描、整合快速恢復輪詢）

**日期**：2026-12-20

### 功能說明

針對百部以上資料夾漫畫庫的冷掃描速度、重開後二次預覽秒開以及啟動恢復空等進行全面 P1 優化：

- **頁面縮圖 LRU 持久化＋來源過期驗證（P1-1）**：
  - 啟動不再全數清空 `.thumb_cache/page_thumbs/`，改以高／低水位（200 MB → 150 MB）執行單次 `os.scandir()` LRU 淘汰並順手清掉異常殘留 `.tmp`
  - 每次命中頁面縮圖皆以來源 `mtime`（ZIP/PDF 比對檔案本身；資料夾同時取資料夾與圖片兩者較新時間）驗證新鮮度，外部換檔／刪頁自動重算，並以 24 小時節流 `os.utime()` 避開 Windows NTFS 預設關閉 `atime` 的限制
- **百部漫畫冷掃描多核提速（P1-2）**：
  - 合併 `_find_cover()` 與 `_count_images()` 為單次 `os.scandir()` 的 `_inspect_folder_images()`，每部資料夾漫畫從 9 次目錄列舉（1 次 scandir + 8 次 glob）降至 **1 次**
  - `MangaScanner` 改採 Map-Reduce 多執行緒架構（`SCAN_MAX_WORKERS = min(4, cpu_count)`）：Worker 僅做純 I/O 與封面縮圖，主執行緒依原順序提交 `_manga_list` 與自動標籤，兼顧 SSD 提速、HDD/NAS 防磁頭抖動、順序確定與零鎖競爭
  - `TagManager` 新增 `batch_ensure_auto_definition()` 與帶 P3 失敗回滾的 `save_definitions()`，首次掃描大量 `[標籤]` 時 `tag_definitions.json` 從寫入上百次降為**僅寫入 1 次**
- **啟動恢復輪詢整合與提速（P1-3）**：
  - `ScanProgress` 改用串列 `setTimeout`（取代 `setInterval`）並支援自訂 `pollIntervalMs` 與 `onIdle` 回呼
  - `app.js` 將 `RESTORE_POLL_INTERVAL_MS` 由 1500ms 縮短為 **250ms**，且與 `ScanProgress` 整併為單一輪詢器，消除雙輪詢重複請求與潛在重疊

### 驗證

- `python -m py_compile`（`thumbnail.py` / `tags.py` / `scanner.py` / `main.py`）與 `node --check`（`scan-progress.js` / `app.js`）全部通過
- `python -m pytest tests/ -q` 全部 **119 passed**（含新增 `tests/test_perf_p1.py` 6 個 LRU、mtime 過期重算、無 glob 單次 scandir、多執行緒掃描確定順序／單次寫盤與批次標籤回滾測試）

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/thumbnail.py` | 新增 `PAGE_THUMB_CACHE_MAX_BYTES` / `TARGET_BYTES` / `TOUCH_INTERVAL_SEC`、`is_page_thumb_fresh()`、`touch_page_thumb()`、`prune_page_thumbs()` |
| `backend/main.py` | `_clean_page_thumbs_cache()` 改呼叫 LRU 淘汰；`get_manga_page_thumb()` 補齊來源 `mtime` 驗證與節流觸摸 |
| `backend/tags.py` | 新增 `batch_ensure_auto_definition()` 與具 P3 回滾的 `save_definitions()` |
| `backend/scanner.py` | 新增單次 scandir `_inspect_folder_images()`、Map-Reduce `_prepare_*_item()` / `_commit_prepared_item()` / `_run_scan_tasks()` 與批次落盤 `tag_definitions.json` |
| `frontend/js/scan-progress.js`、`frontend/js/app.js`、`frontend/index.html` | 串列 `setTimeout`、`pollIntervalMs`/`onIdle` 整併單一輪詢，恢復間隔縮短至 250ms，升版靜態資源參數 |
| `tests/test_perf_p1.py` | **新增**；6 個 P1 單元與整合測試 |
| `docs/03-scanner.md`、`docs/04-thumbnail.md`、`docs/10-config.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 同步更新掃描器、縮圖 LRU、快取文檔與版本歷史，封存 v0.7.14 |

> 更早的版本（v0.7.23-alpha 以前）請見 [`changelog-archive.md`](changelog-archive.md)。
