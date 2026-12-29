# SC-Viewer 版本更新歷史

> 按時間倒序排列（最新在前）。**主檔僅保留最近 5~10 個版本**。
> 更早的版本已封存至 [`changelog-archive.md`](changelog-archive.md)；
> 除非要排查**歷史回歸 Bug**，否則無需讀取封存檔。
>
> 舊版本條目中提到的 `agent.md` 是合併前的歷史檔名，內容現已整合進 [`AGENTS.md`](../AGENTS.md)。

---

## 未發布 — Linux NAS / Docker P0 基礎抽離（無頭模式、目錄分離與網頁版目錄選擇器）

**日期**：2026-12-28

### 變更項目

- **環境變數與路徑集中解析（`backend/paths.py`）**：支援 `SCVIEWER_CONFIG_DIR`、`SCVIEWER_CACHE_DIR`、`SCVIEWER_MANGA_DIR`、`SCVIEWER_LOCK_MANGA_DIR`、`SCVIEWER_HEADLESS`，並保留 Windows 桌面預設行為 100% 不變
- **自訂封面遷移至持久化設定目錄（`backend/covers.py`）**：預設存放於 `user_config/custom_covers/`，`custom_covers.json` 改存相對檔名，並於載入時安全單向遷移舊版 `.thumb_cache/custom_covers/` 絕對路徑紀錄
- **純伺服器啟動器與靜態資源抽離**：將靜態檔案掛載集中至 `backend/main.py` 的 `mount_static_files()`（冪等）；新增無桌面依賴入口 `server.py` 與精簡依賴檔 `requirements-server.txt`
- **無頭模式與網頁版目錄選擇器**：新增 `GET /api/folders` 與 `POST /api/select-folder-path`（含 `SCVIEWER_MANGA_DIR` 沙盒與鎖定 403 保護），`/api/status` 回傳環境能力旗標；`POST /api/open/{id}` 改用 `subprocess.Popen` 參數清單避免 Shell 注入；前端新增 `frontend/js/folder-browser.js` 並自動隱藏桌面專屬操作與切換為瀏覽器檔案上傳
- **測試覆蓋**：新增 `tests/test_server_p0.py` 驗證環境變數、封面遷移、靜態掛載、無頭防護、目錄沙盒／鎖定與 `server.py` 無桌面依賴匯入
- **P1 安全加固、資料可靠性與長運行穩定性**：
  - 新增零依賴認證模組 `backend/auth.py` 與前端 `frontend/js/auth.js`（`SCVIEWER_AUTH_PASS` 未設時完全停用；啟用後保護 `/api/*`、改帳號或密碼皆使舊 Cookie 失效、`0o600` 原子建檔密鑰、支援 `SCVIEWER_TRUSTED_PROXIES` 反向代理來源 IP 解析、IP 滑動視窗限流含 `Retry-After`、登出屬性匹配與全域安全標頭）
  - 新增唯讀模式（`SCVIEWER_READ_ONLY` / `--read-only`）與動態 CORS 策略（無頭／認證模式預設僅同源，僅非 `*` 白名單允許 credentials）
  - 修補 `POST /api/apply-cover/{id}`（改為單次核發白名單防 LFI，無頭模式回 400）、`PUT /api/manga/{id}/rename`（阻擋非字串、`/`、`\`、`..`、控制字元、系統隱藏名稱與跨目錄）、`POST /api/open/{id}`（補齊 PDF 類型與獨立子行程啟動）及 `GET /api/folders`（過濾沙盒外符號連結、無頭模式禁選設定／快取目錄）
  - 鎖定目錄模式下執行 `POST /api/app/reset` 保留鎖定根目錄並自動觸發背景重掃，避免介面卡死
  - 所有 JSON 資料管理器加上 `threading.RLock()`、`backend.utils.atomic_write_json()` 原子寫入與完整寫盤失敗回滾契約（含 `CoverManager` 唯一暫存檔與 `os.replace` 失敗回滾）；`SettingsManager` 移除已廢棄的 `locale.getdefaultlocale()`；掃描器與目錄瀏覽器統一過濾 `@eaDir`、`#recycle`、`@Recycle`、`lost+found` 等 NAS 系統目錄
  - 前端 `auth.js`／`app.js`／`tags.js` 補齊封面上傳與標籤匯入 401 攔截、防並行 401 Toast 洗版、登出完整停止輪詢並清空 DOM、右鍵事件尊重登入框與目錄選擇器
  - `lifespan` 新增背景定期頁面縮圖 LRU 淘汰任務（支援 `SCVIEWER_PAGE_THUMB_MAX_MB` 與 `SCVIEWER_CACHE_PRUNE_INTERVAL_SEC`），並於 `tests/test_security_p1.py`（14 項）與 `tests/test_server_p0.py`（8 項）完整覆蓋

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

---

## v0.7.23-alpha — P0 後端預覽效能優化（多核並行縮圖、頁面清單快取、Pillow 與 PDF 管線加速）

**日期**：2026-12-20

### 功能說明

解決進入漫畫詳情頁載入前 21 頁預覽縮圖耗時 3～5 秒的後端效能瓶頸（實測 21 頁 2000×2800 高解析度 ZIP 預覽由 **3.71s → 0.57s，提速約 6.5 倍**）：

- **釋放多核並行**：將 `get_manga_page_thumb`、`get_thumbnail`、`get_manga_pages`、`get_manga_page`、`set_cover_from_page` 從 `async def` 改為同步 `def`，交由 FastAPI 執行緒池平行處理，不再阻塞單一 asyncio 事件迴圈
- **新增頁面清單 LRU 快取（`backend/page_cache.py`）**：以 `(st_mtime_ns, st_size)` 指紋自動失效，快取資料夾 `os.scandir()` 結果、壓縮檔 `natsort` 清單與 PDF 頁數，消除預覽 21 頁時重複掃目錄／重複開關壓縮檔與 `natsort`；僅快取純中繼資料、不常駐檔案句柄（避免 Windows 檔案鎖定）
- **Pillow 與 PDF 縮圖管線加速**：
  - 超大 JPEG（原寬 ≥ 4× 目標寬度）啟用 `img.draft("RGB", ...)` 以 ≥ 2× 目標寬度降採樣解碼，保持 P2 輸出尺寸 100% 一致
  - `Image.LANCZOS` 搭配 `reducing_gap=2.0` 兩段式縮放，兼顧速度與漫畫網點防摩爾紋
  - 200px 臨時頁面縮圖關閉 JPEG `optimize=True`（永久封面縮圖維持 `True`）
  - PDF 頁面縮圖經 `render_pdf_page_thumb_pil()` 直接傳 `PIL.Image` 轉存 JPEG，跳過無謂的 PNG 編解碼
- **完整併發防護**：`_process_and_save()` 改為同目錄 `.tmp` + `os.replace()` 原子落盤；`ThumbnailManager` 新增單鍵鎖 `acquire_cache_lock()`（防同縮圖重複生成）與 `worker_slot()` 併發上限節流；`backend/pdf.py` 以 `_PDF_LOCK` 序列化非執行緒安全的 PDFium 呼叫

### 技術決策

- **遵守 AGENTS.md G1 / P1 / P2**：頁面快取封裝於獨立模組 `backend/page_cache.py`（`PageListCache`），不新增 `main.py` 裸狀態變數；新增 `generate_page_thumb_from_pil()` 仍走共用 `_process_and_save()` 管線
- **快取主動失效**：於 `select_folder`、`rescan`、`reset_app` 清空 `page_cache_mgr`，於 `delete_manga`、`rename_manga` 精準失效對應路徑

### 驗證

- `python -m py_compile backend/thumbnail.py backend/pdf.py backend/page_cache.py backend/main.py` 通過
- `python -m pytest tests/ -v` 全部 **113 passed**（含新增 `tests/test_preview_perf_p0.py` 8 個快取、P2 尺寸、原子寫入、singleflight 與 21 頁併發整合測試）
- 21 頁 2000×2800 擬真雜訊 JPEG ZIP 實測：舊流程 3708.5 ms → P0 571.2 ms（**6.49× 加速**）

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/page_cache.py` | **新增**；執行緒安全 LRU 頁面清單快取（`PageListCache`、`list_folder_images`、`list_archive_images`） |
| `backend/thumbnail.py` | 新增 `acquire_cache_lock()`、`worker_slot()`、原子落盤、JPEG `draft()` 門檻保護、`reducing_gap=2.0`、頁面縮圖 `optimize=False` 與 `generate_page_thumb_from_pil()` |
| `backend/pdf.py` | 加入 `_PDF_LOCK` 保護 PDFium 執行緒安全，抽取 `_render_pdf_pil()` 並新增 `render_pdf_page_thumb_pil()` |
| `backend/main.py` | 媒體／縮圖端點改同步 `def`、接入 `page_cache_mgr` 與並行鎖護欄、清理重複查詢與未使用匯入 |
| `tests/test_preview_perf_p0.py` | **新增**；8 個 P0 快取、尺寸一致性、原子寫入與 21 頁併發測試 |
| `docs/02-backend-api.md`、`docs/04-thumbnail.md`、`docs/09-pitfalls.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 同步更新 API、縮圖管線、陷阱 27、版本歷史並封存 v0.7.13 |

---

## v0.7.22-alpha — 新增「稜鏡」主題（極克制清透水晶），取代「黑白漫畫」主題

**日期**：2026-12-20

### 功能說明

以淺色光學材質風格的「**稜鏡 (`theme-prism`)**」取代原「黑白漫畫 (`theme-mono`)」，與深色系的「黑曜石 (`theme-obsidian`)」形成一明一暗的玻璃材質雙主題：

- **極克制清透水晶視覺**：冰透珍珠白底（`#eef2f8`）搭配四向極淡環境光譜色散（青／紫／粉／薄荷 6%～9%），避免與彩色漫畫封面搶奪焦點
- **高透水晶毛玻璃與微光切面**：頂部導覽列、篩選面板、已啟用篩選列、模態框、詳情頁、彈出／右鍵選單、浮動分頁與 Toast 採亮面毛玻璃與頂部純白內高光；導覽列底緣與對話框頂緣附 1px～1.5px 極淡光譜折射線
- **封面卡片 hover 色散與掃光**：卡片維持不使用 `backdrop-filter`（確保捲動流暢），hover 時滑過一道極淡青／白／粉掃光並浮現 1.5px 光譜折射外環；`@media (prefers-reduced-motion: reduce)` 下自動停用掃光
- **舊設定平滑回退**：既有 `user_config/settings.json` 若仍記錄 `"theme": "mono"`，啟動時由 `applyTheme()` 自動清理 `theme-mono` 並回退為預設 `dark` 寫回設定，不出現空白主題選項

### 技術決策

- **零全域變數／集中主題清單（AGENTS.md G1 / J2）**：僅更新 `AVAILABLE_THEMES`、CSS 主題區塊、設定頁 `#theme-select` 與色塊按鈕以及三語 JSON 鍵（`settings.theme_mono` → `settings.theme_prism`），完全沿用既有 `UiShell.syncTheme()` 與 `applyTheme()` 機制
- **沿用 `.card-cover-wrapper::after` 繪製折射外環**：hover 時改以 CSS `mask-composite: exclude` 呈現 1.5px 光譜環，不額外增加 DOM 節點

### 驗證

- `node --check frontend/js/app.js` 與 `python -m py_compile backend/settings.py` 通過
- 三語 JSON 鍵值同步與 `index.html` `data-i18n` 交叉驗證 0 缺失
- `python -m pytest tests/ -q` 全部 **105 passed**

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/css/style.css` | 移除 `theme-mono` 變數與高對比覆寫，新增 `theme-prism` 色票、「14. 稜鏡主題專屬特效」與 `prefers-reduced-motion` 規則 |
| `frontend/index.html` | `#theme-select` 與 `#settings-theme-swatches` 以 `prism` 取代 `mono`，更新 `style.css` 與 `app.js` 版本參數為 `3.2` |
| `frontend/js/app.js` | `AVAILABLE_THEMES` 以 `prism` 取代 `mono`，`applyTheme()` 補清殘留 `theme-mono` 類別 |
| `frontend/lang/{zh-TW,zh-CN,en}.json` | `settings.theme_mono` → `settings.theme_prism`（稜鏡 / 棱镜 / Prism） |
| `backend/settings.py`、`tests/test_app_reset.py`、`tests/test_managers_save.py` | 更新設定註解與測試主題範例字串為 `prism` |
| `docs/06-frontend.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md`、`README.md` | 同步更新主題文檔、版本號並封存 v0.7.12 |

> 更早的版本（v0.7.21-alpha 以前）請見 [`changelog-archive.md`](changelog-archive.md)。
