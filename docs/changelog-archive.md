# SC-Viewer 版本更新歷史（封存）

> **封存檔** — 收錄 v0.7.23-alpha 及更早版本的更新記錄。
> 僅在排查歷史回歸 Bug、需要查閱舊版行為時才閱讀。
> 現行版本請看 [`changelog.md`](changelog.md)。
>
> 本檔舊條目提到的 `agent.md` 是合併前的歷史檔名，內容現已整合進 [`AGENTS.md`](../AGENTS.md)。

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

---

## v0.7.21-alpha — 掃描載入動畫改為「書架抽出」純 SVG＋CSS 動畫

**日期**：2026-12-19

### 功能說明

將漫畫庫掃描與啟動恢復時的圓圈 `.spinner` 替換為更具漫畫／書架意象的「書架抽出（Bookshelf Pull）」純 SVG＋CSS 動畫：

- **適用範圍**：涵蓋手動掃描／重新掃描（`#loading-indicator`）與背景啟動恢復（`#restore-indicator`）兩處掃描指示器；封面牆、閱讀器、燈箱與預覽縮圖等一般覆蓋層維持既有 `.spinner`
- **六主題自適應**：SVG 線條採 `stroke: currentColor` 搭配 `var(--accent)`，深色／淺色／復古／午夜藍／黑曜石／黑白漫畫皆自動對應強調色
- **無障礙支援**：掃描指示器補上 `role="status"`、裝飾性 SVG 設 `aria-hidden="true"`（沿用多語言狀態文字），並在 `@media (prefers-reduced-motion: reduce)` 下停用書本動畫

### 技術決策

- **單一範本避免重複標記（AGENTS.md G5）**：於 `frontend/index.html` 定義單一 `<template id="book-loader-template">`，透過 `frontend/js/scan-progress.js` 的 `mountBookLoaders()` 冪等克隆至 `[data-book-loader]` 插槽（避開 SVG `<use>` 封閉 Shadow DOM 導致外部 CSS keyframes 失效的問題）

### 驗證

- `node --check frontend/js/scan-progress.js` 通過
- `python -m pytest tests/ -q` 全部 **105 passed**

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/index.html` | 新增 `<template id="book-loader-template">`，將 `#restore-indicator` 與 `#loading-indicator` 內的 `.spinner` 改為 `[data-book-loader]` 插槽並更新靜態資源版本參數 |
| `frontend/js/scan-progress.js` | 新增 `mountBookLoaders()` 冪等掛載書架抽出 SVG 範本 |
| `frontend/css/style.css` | 新增 `.book-loader` / `.l-pull` / `@keyframes anim-pull` 樣式與 `prefers-reduced-motion` 規則 |
| `docs/06-frontend.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 同步更新前端文檔、版本歷史與封存 v0.7.11 |

---

## v0.7.20-alpha — 新增介面內「從漫畫內頁挑選封面」功能，並修復更換封面對話框選擇器失效

**日期**：2026-12-19

### 功能說明

過去更換封面需彈出作業系統檔案對話框盲找圖片，且壓縮檔（ZIP/CBZ/RAR/CBR）與 PDF 無法直接從內頁挑選封面。本版讓使用者直接在前端 UI 視覺化挑頁設為封面，並同步修復 v0.7.19 更換封面無效的回歸問題：

- **UI 內頁縮圖挑選器**：開啟「設定／更換封面」對話框時直接載入該漫畫的內頁縮圖網格（5×3 分頁），單擊選中並顯示頁碼提示、雙擊直接套用；同時支援資料夾、壓縮檔與 PDF
- **保留外部圖片選項**：左下角保留「從本機選擇圖片」按鈕，想用電腦裡其他外部圖片時仍可走原本檔案選取流程
- **即時刷新封面快取**：套用完成後為漫畫附加 `_coverRev` 時間戳避開瀏覽器快取，封面牆與詳情頁立即顯示新封面
- **修復回歸**：修復 v0.7.19 移除 `.modal-icon` 後 `openCoverUploadModal()` 查詢 `null` 導致點擊更換封面無效的問題

### 技術決策

- **後端共用提交與記憶體寫入（AGENTS.md P1 / P3）**：`CoverManager` 抽取 `_commit_cover_tmp()` 並新增 `set_cover_bytes()`（原子替換、失敗回滾並清理不同副檔名的舊自訂封面）；`main.py` 抽取 `_finalize_custom_cover()` 與 `_apply_custom_cover_bytes()`，新增 `POST /api/manga/{manga_id}/cover-from-page`（壓縮檔維持記憶體讀取不解壓）
- **前端獨立模組（AGENTS.md J1 / J4 / J6）**：新建 `frontend/js/cover-picker.js`（IIFE、`window.CoverPicker`）管理內頁縮圖網格、分頁、選取狀態與請求序號防競態

### 驗證

- `python -m py_compile backend/covers.py backend/main.py` 與 `node --check`（`cover-picker.js` / `app.js`）通過
- 三語 JSON 與所有 JS `getElementById` 交叉檢查 0 缺失
- `python -m pytest tests/ -q` 全部 **105 passed**（含新增 `tests/test_cover_from_page.py` 2 個整合／回滾測試）

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/covers.py` | 抽取 `_commit_cover_tmp()`、新增 `set_cover_bytes()` 並清理舊副檔名封面 |
| `backend/main.py` | 抽取 `_finalize_custom_cover()` / `_apply_custom_cover_bytes()` / `_get_folder_image_list()`，新增 `POST /api/manga/{manga_id}/cover-from-page` |
| `frontend/js/cover-picker.js` | 新增獨立內頁封面挑選模組（`window.CoverPicker`） |
| `frontend/index.html`、`frontend/css/style.css`、`frontend/js/app.js` | 封面對話框整合內頁縮圖挑選與外部圖片並存、補齊 `_coverRev` 防快取與修復 `.modal-icon` 空參考 |
| `frontend/lang/{zh-TW,zh-CN,en}.json` | 新增 `cover_picker.*` 三語翻譯鍵 |
| `tests/test_cover_from_page.py` | 新增資料夾／壓縮檔內頁設封面與失敗回滾測試 |
| `docs/02-backend-api.md`、`docs/06-frontend.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 同步更新 API、前端模組與版本歷史 |

---

## v0.7.19-alpha — 前端版面與互動架構全面重構（單層融合頂欄、海報級封面牆、合併詳情頁、桌面緊湊對話框）

**日期**：2026-12-19

### 功能說明

繼 v0.7.18 完成配色與特效收斂後，本版從版面骨架與互動路徑著手消除拼裝感與多餘操作層級：

- **單層融合式頂部導覽列**：桌面無邊框模式下將 `#custom-titlebar` 視窗三鍵與 `.pywebview-drag-region` 拖曳區整合進 `#app-header` 同一層（54px），消除雙層頂欄厚重感；右側改為無邊框 Ghost Icon，低頻維護工具（重新掃描、檢視日誌）收納進 `⋯` 更多選單；搜尋框整合清除鈕、`Ctrl F` 提示與篩選開關
- **統一對齊基準線＋視圖微條（`#view-bar`）**：頂欄內層、展開的 A+ 篩選面板、已啟用篩選列、視圖微條與封面牆共用 `--container-max: 1640px`；封面牆上方新增視圖微條，提供美化**自訂排序選單**、升降冪按鈕與**三檔封面密度切換**（緊湊 148px / 標準 186px / 大封面 238px）
- **海報級封面卡片**：移除厚重外盒，統一兩行標題高度讓每排對齊；格式角標移至封面左上角毛玻璃膠囊，右上角改為可一鍵切換收藏的毛玻璃書籤星號鈕（不吃亮色封面）；不加入多餘的 hover 播放按鈕
- **合併 Lightbox 與 Preview → 單一雙欄漫畫詳情頁**：點擊封面卡片或隨機按鈕直接開啟統一詳情頁，整合閱讀模式、書籤、開啟資料夾、管理選單（更換封面／修改標題／刪除）、正式化標籤區（移除虛線預留框）、下一話推薦卡片與頁面縮圖總覽；原 `#lightbox` 精簡為純封面大圖賞析（僅在詳情頁點擊封面時開啟，`z-index: 1650`）
- **統一線條圖示與桌面緊湊對話框**：分頁改為輕量浮動膠囊，全站分頁、閱讀器與關閉鈕改用 Lucide SVG（移除 `⏮ ◀ ▶ ⏭ ✕` 字元混搭）；設定／日誌／封面／改名／刪除／清快取／重置對話框全面改為左上標題＋右上關閉的緊湊桌面抬頭，設定頁主題改以六色色塊選擇器呈現

### 技術決策

- **獨立介面外殼模組（AGENTS.md J1 / J2 / J5 / G1）**：新建 `frontend/js/ui-shell.js`（IIFE，暴露 `window.UiShell`），集中管理頂欄更多選單、自訂排序選單、詳情管理選單、封面密度切換與設定頁主題色塊同步，避免繼續堆疊 `app.js`
- **保留全部既有相容契約**：保留隱藏的 `#sort-select`、`#theme-select` 與所有 `filter-panel.js` / `tags.js` / `titlebar.js` / `logs.js` / `app-reset.js` / `motion.js` DOM 掛點；`next-episode.js` 改掛詳情頁 `#preview-next-episode` 推薦卡片並保留閱讀器底部橫幅
- **ESC／右鍵優先順序同步調整**：純大圖 `#lightbox` 位於 `#manga-preview` 之上，按一次 ESC／右鍵先關大圖回到詳情頁，再按一次才關詳情頁；無開啟模態框時按 ESC 依序關閉 `UiShell` 彈出選單與篩選面板

### 驗證

- `node --check`（`ui-shell.js` / `next-episode.js` / `app.js`）全部通過
- Python 腳本交叉比對三語 JSON 鍵值同步與所有 JS `getElementById`  literal ID 皆存在於 `index.html`（0 缺失）
- `python -m pytest tests/ -q` 全部 103 個測試通過

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/js/ui-shell.js` | 新增獨立介面外殼模組（選單生命週期、封面密度、排序與主題色塊同步） |
| `frontend/js/next-episode.js` | 詳情頁下一話改為 `#preview-next-episode` 推薦卡片並新增 `clearPreview()` |
| `frontend/index.html` | 單層融合頂欄、視圖微條、統一雙欄詳情頁、純大圖燈箱、緊湊對話框與全 Lucide SVG |
| `frontend/css/style.css` | 全面重構版面樣式與六大主題（含黑曜石與黑白漫畫高對比適配） |
| `frontend/js/app.js` | 接入 `UiShell`、合併卡片點擊直達詳情頁、封面書籤一鍵切換、純大圖燈箱與優先順序調整 |
| `frontend/lang/{zh-TW,zh-CN,en}.json` | 新增 10 組頂欄／視圖密度／詳情頁／設定分類三語翻譯鍵 |
| `docs/06-frontend.md`、`docs/changelog.md`、`docs/changelog-archive.md`、`AGENTS.md` | 更新架構文檔、版本號與封存 v0.7.9 |

---

## v0.7.18-alpha — 重新調色全部主題、移除森林主題、新增「黑曜石效果」主題，並收斂封面牆的過度特效

**日期**：2026-12-19

### 功能說明

前端畫面「土」的主因是預設配色沿用常見模板色票（深海軍藍 `#1a1a2e` ＋ 桃紅 `#e94560`）、hover 特效疊加過多、徽章彩虹化。本版只動視覺層（方案 A），不改版面結構：

- **五個主題重新調色**：
  - 深色（預設）：中性石墨灰 `#111113` ＋ 番茄紅 `#e5533a`，底色去除藍色偏，讓彩色封面成為主角
  - 淺色：中性白 `#f7f7f8` ＋ 藍 `#3b5bdb`，邊框淡化
  - 復古：米白紙 `#f3ede2` ＋ 赤陶 `#b5542c`，降低彩度
  - 午夜藍：墨水藍 `#0b0f1a` ＋ 長春花藍 `#6878f0`，去除霓虹感
  - 黑白漫畫：維持原樣
- **移除森林主題**；舊設定檔中的 `forest` 會在載入時自動回退為 `dark` 並寫回設定
- **新增「黑曜石效果」主題（`theme-obsidian`）**：近純黑底＋紫晶強調色，背景帶極淡的紫／青光暈；Header／Footer／篩選面板／模態框／預覽頁／右鍵選單／Toast 為霧面黑玻璃；卡片頂部有細高光，hover 時一道斜向反光掃過；主要按鈕為帶光澤的紫晶漸層
- **收斂特效**：
  - 封面卡片 hover 由「上浮 6px＋強調色邊框＋彩色光暈＋封面放大 1.08」改為「上浮 3px＋陰影加深」
  - 所有主題的陰影改為中性黑，不再發出彩色光暈
  - `.icon-btn` hover 不再放大、邊框改用次要文字色；`.btn-primary` hover 不再位移
- **徽章去彩虹**：8 種標題特殊徽章統一為中性低調樣式，只有「全彩」「無修」帶當前主題的強調色；ZIP/PDF 格式徽章在淺色主題下也看得見
- **深色系圖示柔化**：`filter: invert(1)` 純白 → `invert(0.78)` 淺灰，不再比文字更亮

### 技術決策

- **主題清單集中定義（J5）**：`app.js` 新增 `AVAILABLE_THEMES` / `DEFAULT_THEME` 常數，`applyTheme()` 以清單移除舊 class 並驗證輸入（J8），取代原本寫死的 class 字串
- **徽章配色改用 `color-mix()`**：以主題的 `--text-primary` / `--accent` 調出半透明底，一組規則適配全部主題，刪除淺色／復古專用的 8 組覆寫（約 60 行）；pywebview 在 Windows 使用 WebView2（Chromium），支援 `color-mix()`
- **黑曜石卡片不使用 `backdrop-filter`**：一頁 28 張卡片同時模糊會拖慢捲動，改用漸層底色模擬玻璃；反光動畫在 `prefers-reduced-motion` 時關閉
- `.manga-card` 新增 `position: relative`，供黑曜石主題的 `::after` 反光層定位

### 驗證

- `node --check frontend/js/app.js` 通過；三語 JSON 以 `json.load` 驗證通過
- `python -m pytest tests/ -q` 全部通過

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/css/style.css` | 五主題重新調色、移除 `theme-forest`、新增 `theme-obsidian` 變數與末尾「黑曜石主題特效」區段、卡片／按鈕 hover 收斂、徽章統一配色、深色系圖示濾鏡柔化 |
| `frontend/js/app.js` | 新增 `AVAILABLE_THEMES` / `DEFAULT_THEME`；`applyTheme()` 未知主題回退 |
| `frontend/index.html` | 主題選單移除森林、新增黑曜石效果；`style.css` 版本號 `v=2.4` |
| `frontend/lang/{zh-TW,zh-CN,en}.json` | `settings.theme_forest` → `settings.theme_obsidian` |
| `backend/settings.py`、`README.md` | 主題清單註解／說明更新 |
| `tests/test_app_reset.py` | 測試用主題值 `forest` → `obsidian` |
| `docs/06-frontend.md`、`docs/changelog.md`、`docs/changelog-archive.md` | 更新主題表、圖示配色、徽章配色說明；封存 v0.7.5～v0.7.8 |

---

## v0.7.17-alpha — 封面牆新增標題特殊標示徽章（全彩／無修／合集／去碼等 8 種＋單行摺疊）

**日期**：2026-12-16

### 功能說明

針對標題中包含常見屬性術語的漫畫，在封面牆卡片底部資訊列（檔案格式徽章與頁數旁）自動顯示醒目的特殊標示徽章，並確保卡片高度一致不變形：

- **8 種屬性與顯示優先順序**：
  1. **全彩**（`全彩`、`彩色版`、`カラー版`、`フルカラー`、`オールカラー`、`Full Color`）
  2. **無修**（`無修正`、`無修`、`無碼`、`步兵`、`Uncensored` 及簡體變體）
  3. **合集**（`完全版`、`合集`、`合輯`、`總集篇`、`精選集` 及簡體變體）
  4. **去碼**（`去碼`、`解碼`、`Decensored` 及簡體變體）
  5. **試閱**（`試閱`、`試讀`、`預覽`、`Sample`、`Preview` 及簡體變體）
  6. **DL版**（`DL版`、`デジタル版`、`電子版`、`Digital` 及簡體變體）
  7. **特典**（`特典`、`特別收錄`、`特別収録`、`限定版` 及簡體變體）
  8. **單行本**（`單行本`、`单行本`、`単行本`）
- **單行防變形與 `+N` 摺疊**：`.card-badges` 固定單行不換行；有 `ZIP/PDF` 格式徽章時最多顯示 2 個特殊徽章、資料夾漫畫最多顯示 3 個，超出部分自動摺疊為 `+N` 徽章並以 tooltip 顯示其餘項目
- **六主題與三語即時切換**：為深色／午夜藍／森林、淺色／復古與黑白漫畫（`theme-mono`）提供各自高對比配色，並透過 `data-i18n` 與 `data-i18n-title` 支援繁中／簡中／英文即時切換

### 技術決策

- **獨立模組拆分（AGENTS.md J1 / J5 / J8 / G1）**：新建 `frontend/js/card-badges.js`（IIFE 封裝，暴露 `window.CardBadges`），將規則表與單行上限集中定義為模組頂部常數，並透過 `partition()` 與 `createElements()` 處理優先順序與 `+N` 摺疊
- **純前端即時偵測**：直接於封面牆卡片建立時依 `manga.name` 判定，使用者修改標題後無需改動後端資料結構即可即時更新標示

### 驗證

- `node --check frontend/js/card-badges.js` 與 `node --check frontend/js/app.js` 通過
- Node 腳本驗證 30 組繁／簡／日／英標題偵測情境、優先順序、`+N` 摺疊切分與三語 JSON 翻譯鍵全數通過
- `python -m pytest tests/ -q` 全部 103 個測試通過

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/js/card-badges.js` | 新增獨立標題特殊徽章偵測、優先排序與 `+N` 摺疊渲染模組（`window.CardBadges`） |
| `frontend/js/app.js` | `createMangaCard()` 以 `.card-badges` 整合格式徽章與特殊標題徽章並傳入 `hasFormatBadge` |
| `frontend/index.html` | 引入 `js/card-badges.js` 並更新靜態資源版本號 |
| `frontend/css/style.css` | 新增單行 `.card-badges`、8 種 `.card-special-badge`、`+N` 徽章與六主題配色樣式 |
| `frontend/lang/{zh-TW,zh-CN,en}.json` | 補齊 8 種徽章與分隔符三語翻譯鍵 |
| `docs/06-frontend.md`、`docs/changelog.md` | 更新前端架構文件與版本歷史 |

---

## v0.7.16-alpha — 新增「重置所有本地資料（恢復初始狀態）」功能

**日期**：2026-12-16

### 功能說明

針對設定頁「資源管理」原本僅能清除縮圖快取的限制，新增「**重置所有本地資料（恢復初始狀態）**」功能，讓使用者可一鍵清理所有本地暫存與個人化資料，同時保證**絕對不會刪除使用者的漫畫檔案**：

- **清除範圍**：封面縮圖、頁面縮圖、自訂封面圖片與記錄、書籤、自訂標籤定義與漫畫標記對應、掃描清單快取、應用程式日誌，以及主題／語言／排序／每頁數量／漫畫目錄記憶等個人化設定
- **二次確認與即時回復**：在設定對話框「資源管理」區塊點擊「恢復初始狀態」會彈出確認對話框明確說明清理範圍與不刪漫畫保證；確認後前端自動套用預設主題與語言、清空篩選與封面牆並回到初始歡迎畫面
- **安全保護**：掃描進行中會回傳 `409 Conflict` 拒絕執行，避免與背景掃描執行緒競態

### 技術決策

- **資料管理器統一擴充（AGENTS.md P3）**：為 `SettingsManager`、`BookmarkManager`、`CoverManager`、`TagManager`、`ScanCacheManager` 新增 `reset() -> bool`，寫入失敗時完整回滾記憶體狀態（`CoverManager` 亦保留原圖）
- **共用輔助抽取（AGENTS.md P1 / G5）**：於 `backend/main.py` 抽取 `_clear_thumb_cache()` 與 `_format_bytes()` 供 `/api/cache/clear`、`/api/cache/stats` 與 `/api/app/reset` 共用
- **前端獨立模組（AGENTS.md J1 / J6）**：新建 `frontend/js/app-reset.js`（IIFE、`window.AppReset`），透過依賴注入整合 `apiCall`、退場動效（`openOverlay` / `closeOverlay`）與 `ESC`／右鍵關閉

### 驗證

- `python -m py_compile` 與 `node --check`（`app-reset.js` / `app.js`）及三語 JSON 驗證全數通過
- `python -m pytest tests/ -v` 全部 103 個測試通過（含新增 `tests/test_app_reset.py` 7 個測試，驗證各管理器回滾、完整重置、掃描中保護與漫畫檔案完好無損）

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/settings.py`、`bookmarks.py`、`covers.py`、`tags.py`、`scan_cache.py` | 各管理器新增具失敗回滾保護的 `reset() -> bool` |
| `backend/main.py` | 新增 `POST /api/app/reset`，抽取 `_clear_thumb_cache()` 與 `_format_bytes()` |
| `frontend/js/app-reset.js` | 新增獨立重置模組（`window.AppReset`） |
| `frontend/index.html`、`frontend/js/app.js` | 設定頁新增重置項目與二次確認對話框、接線與前端初始狀態同步 |
| `frontend/lang/zh-TW.json`、`zh-CN.json`、`en.json` | 補齊三語翻譯鍵 |
| `tests/test_app_reset.py` | 新增 7 個單元／整合測試 |
| `docs/02-backend-api.md`、`05-data-managers.md`、`10-config.md`、`changelog.md` | 更新技術文檔與版本紀錄 |

---

## v0.7.15-alpha — 重構篩選介面為頂部全寬可折疊面板（A+ 方案）與進階篩選

**日期**：2026-12-16

### 功能說明

針對原有 `.tag-filter-popup` 空間狹窄、捲動會蓋掉搜尋框與清除鈕、自訂／自動標籤混雜、收合後看不見已選條件等痛點，並考量直立螢幕「橫向寬度珍貴、縱向高度充裕」的使用特性，將篩選 UI 全面升級為 **A+ 方案（Header 下方全寬可折疊面板＋已啟用篩選條件列）**：

- **頂部全寬可折疊篩選面板（`#filter-panel`）**：點擊 Header 漏斗按鈕平滑展開於 Header 正下方，不壓縮封面牆欄數且可即時預覽篩選結果；按 `ESC` 可收合
- **快速篩選整合**：面板頂部整合「僅顯示書籤（與 Header 書籤鈕同步）」、「無封面」、「檔案格式（全部／資料夾／壓縮檔／PDF）」與「清除全部」
- **標籤分頁與流式 Chip 雲**：區分「全部／自訂／自動」分頁與數量、展開自動聚焦搜尋框、顯示每個標籤的漫畫數量（實線＝自訂、虛線＝自動），並支援多標籤 **`任一 (OR)` / `全部 (AND)`** 切換
- **已啟用篩選條件列（`#active-filter-bar`）**：收合面板後仍以精簡 Chip 列呈現目前生效的搜尋關鍵字、書籤、格式、無封面與標籤條件，支援單獨 `×` 移除與一鍵清除全部
- **順手修復 Bug**：解決舊版 `tags.js` 按「清除篩選」漏掉觸發 `_notifyFilterChanged()` 導致清單未重新載入的問題

### 技術決策

- **獨立模組拆分（AGENTS.md J1）**：新建 `frontend/js/filter-panel.js`（IIFE、依賴注入、DOM 快取一次），並移除 `tags.js` 舊 popup 程式碼使 `tags.js` 回到 500 行以內
- **後端相容擴充**：`GET /api/manga` 新增可選參數 `tag_mode`（預設 `or`）、`file_type`、`no_cover_only`；`GET /api/tags/definitions` 非破壞性附帶各標籤目前漫畫數 `count`
- **六主題與三語支援**：完整對應 6 種主題（含 `theme-mono` 2px 實線與反白態）及繁中／簡中／英文語言包

### 驗證

- `python -m py_compile backend/main.py` 與 `node --check`（`filter-panel.js` / `tags.js` / `app.js`）全數通過
- `python -m pytest tests/ -v` 全部 96 個測試通過（含新增 `tests/test_manga_filters.py` 4 個測試）

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/main.py` | `GET /api/manga` 新增 `tag_mode`、`file_type`、`no_cover_only`；`GET /api/tags/definitions` 回傳各標籤 `count` |
| `frontend/js/filter-panel.js` | 新增獨立篩選面板與已啟用篩選列模組（`window.FilterPanel`） |
| `frontend/js/tags.js` | 移除舊 popup 邏輯並代理至 `FilterPanel` |
| `frontend/js/app.js` | 初始化 `FilterPanel`、傳遞進階篩選參數、雙向同步搜尋／書籤與 `ESC` 關閉 |
| `frontend/index.html` | 新增 `#filter-panel` 與 `#active-filter-bar`，引入 `filter-panel.js` |
| `frontend/css/style.css` | 新增篩選面板、流式 Chip 雲、已啟用篩選列樣式、直立螢幕響應式與 `theme-mono` 覆寫 |
| `frontend/lang/{zh-TW,zh-CN,en}.json` | 新增 `filter.*` 三語翻譯鍵 |
| `tests/test_manga_filters.py` | 新增 4 個後端篩選與標籤計數單元測試 |
| `docs/02-backend-api.md`、`docs/06-frontend.md`、`docs/changelog.md` | 同步更新 API、前端模組與版本歷史文件 |

---

## v0.7.14-alpha — 隱藏啟動終端機視窗，補齊無主控台日誌與 README 錯誤導引

**日期**：2026-12-16

### 功能說明

自 v0.7.11-alpha 將日誌寫入 `user_config/logs/app.log` 並提供應用內「日誌」面板後，一般使用已不再需要終端機視窗。本版正式隱藏啟動終端機，並補齊無主控台環境下的錯誤記錄與文件引導：

- **雙擊／打包版隱藏終端機**：`run.bat` 改用 `start "" pythonw run.py` 背景啟動（找不到 `pythonw` 時自動退回 `python`）；`build_nuitka.py` 由 `--windows-console-mode=force` 改為 `--windows-console-mode=disable`
- **修正無主控台啟動崩潰**：在無終端機視窗（`sys.stdout` / `sys.stderr` 為 `None`）時，Uvicorn 預設 `LOGGING_CONFIG` 的 `ColourizedFormatter` 會呼叫 `sys.stdout.isatty()` 導致 `AttributeError` 使伺服器啟動失敗。現在改由 `configure_uvicorn_logging()` + `log_config=None` 接管
- **錯誤完整入檔**：`uvicorn.error`（啟動／綁定埠號失敗／ASGI 例外）、`sys.excepthook` / `threading.excepthook`（未捕獲例外）與 `_do_startup_scan_sync()` 的堆疊皆統一寫入 `user_config/logs/app.log`
- **README 錯誤導引**：新增「故障排除與日誌檢視」章節，說明如何透過應用內「日誌」按鈕、`user_config/logs/app.log` 與 `python run.py --debug` 排查問題

### 技術決策

- **共用同一個 `RotatingFileHandler` 實例**：`uvicorn.error` 直接共用 `scviewer` logger 的檔案 handler，避免兩個 handler 同時開啟 `app.log` 造成 Windows 輪替時檔案鎖定衝突；`uvicorn.access` 僅在終端機存在時輸出，避免圖片縮圖請求洗版日誌檔
- **提前結束 `wait_for_server()`**：若背景伺服器執行緒已提前結束（例如埠號 `8765` 被佔用），不再枯等 10 秒逾時，立即記錄並提示檢查 `app.log`
- **保留命令列除錯途徑**：直接執行 `python run.py` 或 `python run.py --debug` 時仍保留終端機即時輸出與 DevTools

### 驗證

- `python -m pytest tests/ -v` 全部 92 個測試通過（含新增 2 個無主控台 Uvicorn 日誌與 `excepthook` 測試）
- 以 `sys.stdout = None; sys.stderr = None` 實測 `uvicorn.Server` 啟動與關閉無例外

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/logging_setup.py` | 新增 `configure_uvicorn_logging()`、`install_exception_hooks()` 與共用 `_create_safe_stream_handler()` |
| `backend/main.py` | 頂部匯入 `traceback`（P6），啟動恢復失敗改將完整 traceback 寫入 `_safe_print`／`app.log` |
| `run.py` | 呼叫 `install_exception_hooks()`、`configure_uvicorn_logging()`；`uvicorn.run()` 傳入 `log_config=None`；`wait_for_server()` 偵測執行緒提前結束 |
| `run.bat` | 改以 `start "" pythonw run.py %*` 無終端機啟動（找不到 `pythonw` 時退回 `python`） |
| `build_nuitka.py` | `--windows-console-mode=force` → `--windows-console-mode=disable` |
| `tests/test_logging.py` | 新增 2 個測試驗證無主控台下的 Uvicorn 日誌與未捕獲例外寫入 `app.log` |
| `README.md` | 更新啟動方式並新增「故障排除與日誌檢視」指南 |
| `docs/08-run-entry.md`、`docs/09-pitfalls.md`、`docs/10-config.md`、`docs/01-overview.md`、`AGENTS.md` | 更新啟動流程、陷阱 23、日誌來源、版本號與測試數量 |
| `docs/changelog.md`、`docs/changelog-archive.md` | 新增 v0.7.14-alpha 條目並將 v0.7.4-alpha 移入封存檔 |

---

## v0.7.13-alpha — 新增了全站關閉（退場）動效，修正背景位移、ESC 一次關閉多層與網格載入提示失效

**日期**：2026-12-11

### 功能說明

- **全站關閉動效**：v0.7.12 以前每個介面都只有進場動效，關閉一律 `display: none` 硬切。
  本版補上 9 組模態框／閱讀器／燈箱／預覽頁、右鍵選單、標籤 popup／下拉、
  5 個載入覆蓋層與「下一話」橫幅的退場動效，畫面不再瞬間消失
- **浮層補上進場**：右鍵選單、標籤 popup、載入覆蓋層原本「瞬間出現、瞬間消失」，
  現在進出成對（`popIn`／`popOut`、`fadeIn`／`fadeOut`），不會出現「秒開慢慢關」的不對稱感
- **退場手感**：模態框／燈箱／預覽頁 160ms（進場 200/250ms 的約 0.65 倍，離場比進場乾脆）、
  閱讀器 150ms（與進場一致）、浮層 100ms、載入覆蓋層 120ms；全螢幕閱讀器只淡出不縮放，
  避免縮放時邊緣露出網格縫隙
- **ESC／右鍵行為修正**：原本 `handleKeyboardShortcuts()` 與 `contextmenu` 監聽都缺少
  `break`／`return`，一次會把「燈箱 → 封面 → 改名 → 刪除 → 清快取 → 日誌 → 設定」全部關掉。
  加入退場動效後會變成多個框同時淡出，故改為**一次只關最上層**
- **Toast 退場對稱**：`fadeOut` 改為與 `slideInRight` 對稱的 `slideOutRight`，
  移除時機由固定 3000ms 改為 `2500 + 300 = 2800ms`（原本元素透明後還多佔位 200ms）
- **修復**：`#grid-loading-overlay` 是 `#manga-grid` 的子元素，`renderGrid()` 的
  `grid.innerHTML = ""` 會把它一起刪掉，導致第一次渲染後 `Loading.showGrid()` 靜默失效
  （翻頁／篩選的「載入中」提示再也不會出現）。現在重填卡片後會把覆蓋層重新掛回
- **修復**：開啟模態框時背景會左右跳一下。`body` 的 `overflow-y: auto` 會傳播到 viewport，
  鎖定背景捲動＝關掉捲軸，可用寬度多 8px，背後的封面牆、卡片寬度、Header 搜尋框全部位移
  （實測 `clientWidth` 1238→1246、卡片寬 181.66px→183px、卡片左緣不動但整排往右滑），
  關閉時再跳回來。這是舊有的版面問題，但加上退場動效後變得明顯。
  修法：`html { scrollbar-gutter: stable }`，捲軸槽永遠保留，鎖定與解鎖版面完全不動
  （實測鎖定前後網格寬 1190px、卡片寬 181.66px、搜尋框左緣 220.2px 完全相同，`scrollY` 不重置）
- **無障礙**：`prefers-reduced-motion: reduce` 時退場時長歸零，直接收合

### 技術決策

- **新增 `frontend/js/motion.js`（IIFE，`window.Motion`）**：`display: none` 無法被
  `transition` 補間，退場只能是「加 `.is-closing` → 等固定時長 → 才收合」的兩段式流程；
  封裝成模組避免 9 個 `closeXxx()` 各寫一次計時器與清理順序
- **清理一律延後到動效結束**：原本 `closeLightbox()` 第一步就 `lightboxImage.src = ""`、
  `closeMangaPreview()` 清 `innerHTML`，直接加退場會變成「內容先消失、空殼才淡出」，
  故把這些清理搬進 `Motion.exit()` 的 cleanup 回呼
- **背景捲動鎖改為重算**：`body.overflow` 的延遲解鎖會把「燈箱關閉後 150ms 才打開的預覽頁」
  一起解鎖，造成背景可捲動；改用 `Motion.syncScrollLock()` 依目前可見的 overlay 重算，
  不用計數器（不會漂移）
- **時長雙來源但同值**：CSS 的 `--motion-exit-*` 與 JS 的 `EXIT_*_MS` 必須同步，
  已在兩邊註解互指；`MODAL_SWITCH_DELAY_MS`（150ms）刻意比模態框退場（160ms）短 10ms，
  讓燈箱→預覽頁的交接重疊一格，避免中間閃一幀封面牆
- **用固定 `setTimeout` 而非 `animationend` 收尾**：背景分頁／視窗失焦時 `animationend`
  可能不觸發，元素會卡在 `.is-closing`；`Motion.exit()` 對同一元素的第二次呼叫直接忽略，
  避免連按 ESC／連點背景時動畫「淡一半又亮回來」

### 驗證

- `node --check` 全部 10 個前端 JS 模組
- Edge headless + CDP 實際載入 app 跑 21 項檢查（退場中的 computed style、收合時序、
  連按關閉、ESC 單層、捲動鎖跨視窗、reduced-motion、無 JS 例外）全部通過

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/js/motion.js` | **新增**；退場生命週期、捲動鎖同步、reduced-motion |
| `frontend/js/app.js` | `openOverlay()`／`closeOverlay()` 輔助；9 組開關改走退場；ESC／右鍵加 `break`；Toast 常數；`renderGrid()` 重新掛回載入覆蓋層 |
| `frontend/css/style.css` | 動效變數 `--motion-exit-*`、`scaleOut`／`popIn`／`popOut`／`slideOutRight`、`.is-closing` 退場規則、浮層與覆蓋層進場、reduced-motion；`html { scrollbar-gutter: stable }` 修正鎖定捲動時的版面位移 |
| `frontend/js/logs.js` | `open()`／`close()` 接入 Motion（`visible` 與輪詢立即停止，內容延後清除） |
| `frontend/js/context-menu.js` | `show()` 取消殘留退場；`hide(instant)` 走退場；捲動時直接收合 |
| `frontend/js/tags.js` | `_showPopup()`／`_hidePopup()` 統一 popup 進退場 |
| `frontend/js/loading.js` | `_show()` 取消殘留退場；`_hide()` 淡出後才收合 |
| `frontend/js/next-episode.js` | 橫幅退場；關閉閱讀器時直接收合（父層已淡出） |
| `frontend/index.html` | 引入 `js/motion.js?v=1.0`；`style.css`/`app.js` 版本號升為 2.2 |
| `docs/06-frontend.md` | 新增「動效與退場 — motion.js」章節；更新 ESC、右鍵選單、載入模組說明 |
| `docs/09-pitfalls.md` | 新增陷阱 24（`display:none` 無法過渡）、陷阱 25（`innerHTML` 清空刪掉覆蓋層）、陷阱 26（鎖定背景捲動造成 8px 位移） |
| `docs/01-overview.md`、`AGENTS.md`、`README.md` | 版本號、JS 檔案清單、J6 模態框模式更新 |

---

## v0.7.12-alpha — 整理了版本歷史與開發指南：舊版封存、AGENTS.md 整合 agent.md

**日期**：2026-12-05

### 功能說明

- **版本歷史分流**：`docs/changelog.md` 只保留最近 5~10 個版本（目前 9 個），
  v0.7.3-alpha 及更早的 24 個版本移至 [`changelog-archive.md`](changelog-archive.md)
- **開發指南合併**：原 `agent.md` 的完整開發規範（P1~P7、J1~J8、G1~G5、
  程式碼審查清單）併入 `AGENTS.md`，刪除 `agent.md`，日常只需閱讀單一入口
- **降低誤讀成本**：`AGENTS.md` 與主 changelog 都明確標示「除非排查歷史回歸 Bug，
  否則無需讀取封存檔」

### 技術決策

- **封存切點**：主檔保留 v0.7.12 ~ v0.7.4（9 個版本），封存檔從 v0.7.3 起；
  兩份檔案互相連結，歷史紀錄不刪除也不改寫
- **單一入口**：`AGENTS.md` 併入 agent.md 後仍保留前段速查（指令、陷阱、架構備忘），
  完整規範放在後段，避免 AI 助手需要載入兩份文件
- **交叉引用更新**：`README.md`、`docs/09-pitfalls.md`、`docs/01-overview.md`
  原先指向 `agent.md` 的連結改為 `AGENTS.md`；舊 changelog 條目中的 `agent.md`
  屬歷史紀錄，保留原文

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `docs/changelog.md` | 僅保留最近 9 個版本；新增本條目與封存連結 |
| `docs/changelog-archive.md` | 新增；收錄 v0.7.3-alpha ~ v0.0.0-alpha |
| `AGENTS.md` | 合併 agent.md 的完整開發規範，加入封存檔閱讀規則 |
| `agent.md` | 刪除（內容已併入 AGENTS.md） |
| `README.md`、`docs/01-overview.md`、`docs/09-pitfalls.md` | 更新連結、版本與檔案清單 |

### 相關文檔

- [版本歷史封存](changelog-archive.md) — 舊版記錄
- [AGENTS.md](../AGENTS.md) — 合併後的開發指南

---

## v0.7.11-alpha — 新增了應用程式日誌，可寫入檔案並在應用內檢視

**日期**：2026-12-05

### 功能說明

終端機介面之後會移除，但掃描、縮圖、啟動恢復等訊息仍需要保留。現在：

- 所有 `_safe_print()` 訊息寫入 `user_config/logs/app.log`（UTF-8、2MB × 3 份輪替）
- 工具列新增「日誌」按鈕（`file-text` 圖示），開啟對話框即可看到最近 300 行
- 對話框開啟期間每 2 秒自動更新，可手動「重新整理」或「清除日誌」
- 終端機輸出仍保留（且 cp950 無法編碼的字元會以 `?` 取代），不影響開發除錯

### 技術決策

- **專用 logger**：`backend/logging_setup.py` 使用 `scviewer` logger、`propagate=False`，
  不接管 root logger，避免破壞 uvicorn 自己的存取日誌
- **`_safe_print()` 就近整合**：既有 100+ 個呼叫點不用逐一改；日誌系統就緒後自動改走
  logger，未初始化（單元測試）時維持原本的終端機輸出
- **初始化時機**：`run.py` 的 `main()` 先 `setup_logging()`，FastAPI `lifespan` 再呼叫一次
  （冪等），涵蓋 `python -m uvicorn backend.main:app` 的瀏覽器測試模式
- **清除不刪檔**：Windows 無法刪除仍被 handler 開啟的 `app.log`，改為對
  `RotatingFileHandler.stream` 做 `seek(0)` + `truncate(0)`，並刪除 `.1` ~ `.3` 備份
- **讀取上限**：`GET /api/logs` 只讀檔案尾端 512KB，避免日誌很大時拖慢 API
- **前端獨立模組**：新增 `frontend/js/logs.js`（J1），以 `init/open/close` 對外，
  自動更新計時器在 `close()` 釋放（J3），請求序號避免舊回應覆蓋清除結果
- **可調整等級**：環境變數 `SCVIEWER_LOG_LEVEL`（預設 INFO）

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/logging_setup.py` | 新增日誌初始化、尾端讀取、清除與安全終端機 handler |
| `backend/utils.py` | `safe_print()` 在日誌就緒後改走 logger |
| `backend/main.py` | lifespan 初始化日誌；新增 `GET/DELETE /api/logs` |
| `run.py` | `main()` 啟動伺服器前先初始化日誌 |
| `frontend/js/logs.js` | 新增日誌檢視模組 |
| `frontend/index.html`、`frontend/css/style.css` | 工具列日誌按鈕、日誌 modal 與樣式 |
| `frontend/js/app.js` | DOM 快取、模組初始化、ESC／右鍵關閉、button 綁定 |
| `frontend/lang/*.json` | 新增 10 個日誌相關翻譯 key |
| `tests/test_logging.py` | 新增 5 個測試 |

### 相關文檔

- [後端 API](02-backend-api.md) — `/api/logs` 端點
- [前端架構](06-frontend.md) — `logs.js` 模組與 modal
- [設定檔與快取](10-config.md) — 日誌檔位置、輪替與清除
- [桌面進入點](08-run-entry.md) — `setup_logging()` 初始化時機
- [已知陷阱](09-pitfalls.md) — 陷阱 23：日誌與 `_safe_print` 的初始化順序

---

## v0.7.10-alpha — 新增了掃描進度條，掃描時可看到目前漫畫與完成比例

**日期**：2026-12-05

### 功能說明

過去啟動恢復或按下「重新掃描」時，畫面只有「掃描漫畫中…」一行字，使用者無從得知
掃描到哪一部、還剩多少（只能看終端機輸出）。現在載入指示器內新增進度條：

- 顯示 `進度 12 / 120（10%）`
- 顯示 `目前：<漫畫名稱>`（即正在處理的那一部，不是剛完成的那一部）
- 尚未列舉完項目時顯示不確定進度動畫（`正在準備掃描…`）
- 啟動恢復（`#restore-indicator`）與手動掃描（`#loading-indicator`）共用同一組 UI

### 技術決策

- **進度回報語意**：`scan()` / `scan_incremental()` 的 `progress_callback` 改為
  `(current, total, name)`，在每個項目**開始前**回報，`current` 是已完成數；
  全部結束後再回報 `(total, total, "")`，因此名稱永遠對應「正在掃描的那一部」
- **狀態封裝**：`_ScanState` 新增 `begin()` / `update()` / `snapshot()` 與
  `threading.Lock`，`GET /api/status` 新增 `scan_progress` 欄位
- **避免阻塞事件迴圈**：`/api/select-folder` 與 `/api/rescan` 的同步掃描改丟到
  `run_in_executor`，掃描期間 `/api/status` 仍可即時回應（見陷阱 22）
- **前端獨立模組**：新增 `frontend/js/scan-progress.js`（J1），以 `init/start/stop`
  對外，輪詢計時器在 `stop()` 釋放（J3）；`apiCall` 與 `tt` 由 `app.js` 注入（J4）
- **三語翻譯**：新增 `loading.scan_progress`、`loading.scan_current`、
  `loading.scan_preparing`

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/scanner.py` | `scan()` / `scan_incremental()` 進度回呼帶入目前項目名稱 |
| `backend/main.py` | `_ScanState` 進度快照；`/api/status` 回傳 `scan_progress`；select/rescan 改用執行緒 |
| `frontend/js/scan-progress.js` | 新增掃描進度條模組 |
| `frontend/js/app.js` | 注入進度模組，掃描/恢復流程啟停進度條 |
| `frontend/index.html`、`frontend/css/style.css` | 進度條 DOM 與樣式；版本 `1.9 → 2.0` |
| `frontend/lang/*.json` | 新增 3 個進度相關翻譯 key |
| `tests/test_scan_progress.py` | 新增 4 個測試 |

### 相關文檔

- [漫畫掃描器](03-scanner.md) — 進度回報時機與語意
- [後端 API](02-backend-api.md) — `scan_progress` 欄位
- [前端架構](06-frontend.md) — `scan-progress.js` 模組與整合點
- [已知陷阱](09-pitfalls.md) — 陷阱 22：async 端點的阻塞掃描

---

## v0.7.9-alpha — 移除了 Header 的標題文字，品牌只留在標題列

**日期**：2026-10-27

### 功能說明

上一版移除 Header 的大 logo 後，紅色的 `SC-Viewer` 標題文字仍與標題列重複。現在整段
`h1.app-title` 一併移除，Header 左側只留「目錄狀態／漫畫數量」與更換目錄按鈕，
品牌識別完全交給自繪標題列。

### 技術決策

- **Header 回歸工具列本分**：左側只剩 `#header-count` 狀態文字與 `📁` 按鈕，視覺第一落點
  回到搜尋框，而不是重複的品牌名
- **連帶刪除死 CSS**：`.app-title` 主規則與 `max-width: 768px` 的縮放規則一併移除，
  全專案已無 `app-title` 引用（以 `grep` 確認）
- **瀏覽器模式**：直接開 `localhost:8765` 時標題列是隱藏的，頁面上不會再出現任何
  `SC-Viewer` 字樣，只剩 favicon 與 `<title>`

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/index.html` | 移除 `h1.app-title`；CSS 版本 `1.8 → 1.9` |
| `frontend/css/style.css` | 刪除 `.app-title` 與其響應式規則 |
| `docs/01-overview.md`、`agent.md` | 版本 → v0.7.9 |

### 相關文檔

- [前端架構](06-frontend.md) — 自繪標題列與 Header 的層級

---

## v0.7.8-alpha — 移除了 Header 的大 logo

**日期**：2026-10-27

### 功能說明

自繪標題列（v0.7.7）左側已有專案 logo，Header 再放一顆 28px 的大 logo 顯得重複，
因此移除 `#app-header` 內的 `.app-logo`，只保留 `SC-Viewer` 標題文字；不再使用的
`.app-logo` CSS 規則一併刪除。

### 技術決策

- **只拿掉圖、保留字**：標題列的 `SC-Viewer` 是 0.75rem 次要色（品牌列），Header 的是
  1.4rem 主色（內容區標題），視覺層級不同，不視為重複
- **瀏覽器模式會完全沒有 logo**：直接開 `localhost:8765` 時標題列是隱藏的，只剩 favicon。
  桌面模式則由標題列 logo、視窗圖示（`logo/sclogo.ico`）與 exe 圖示呈現品牌

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/index.html` | 移除 `.app-logo` img；CSS 版本 `1.7 → 1.8` |
| `frontend/css/style.css` | 刪除 `.app-logo` 規則 |
| `docs/01-overview.md` | 版本 → v0.7.8；`index.html` 說明改為「自繪標題列…」 |
| `agent.md` | 版本 → v0.7.8 |

### 相關文檔

- [前端架構](06-frontend.md) — 自繪標題列與 Header 的層級

---

## v0.7.7-alpha — 新增了自繪標題列，隱藏 Windows 原生標題列

**日期**：2026-10-27

### 功能說明

Windows 的原生標題列外觀與這個封面牆應用不搭，現在改為無邊框視窗 + 自繪標題列：

- **原生標題列消失**：`create_window(frameless=True)`，不再有系統標題列與邊框
- **自繪標題列（32px）**：左側專案 logo + `SC-Viewer`，右側最小化／最大化（還原）／關閉；
  配色沿用主題變數（6 種主題自動跟隨），關閉鈕 hover 為 Windows 慣例的紅色
- **拖曳**：標題列左側為 `.pywebview-drag-region`，視窗其他區域不受影響（`easy_drag=False`）；
  雙擊標題列切換最大化
- **開場即貼齊工作區**：等同最大化，但不會蓋住工作列
- **瀏覽器模式不受影響**：直接開 `localhost:8765` 測試時沒有 `window.pywebview`，
  整條標題列維持 `hidden`，由瀏覽器自己的外框負責

### 技術決策

- **不用 `maximized=True`**：實測無邊框表單最大化後視窗矩形變成 `(0,0,2880,1800)`，
  連工作列一起蓋住（工作區只到 1736），且最大化狀態下 `pywebviewMoveWindow` 拖曳失效。
  改由 `WindowControls` 以工作區矩形 `move + resize` 模擬，狀態自己記。
- **內容區落差補償**：Windows 建立無邊框視窗時，內容區比要求尺寸小約 13×36 CSS px（200% DPI），
  造成「貼齊」仍留一圈縫。前端載入後回報 `innerWidth / innerHeight`，`viewport_ready()`
  量出差距補在後續 `resize()` 上並重貼一次；量到 >200px 視為時機不對則忽略。
- **工作區座標用邏輯像素**：`SPI_GETWORKAREA` 回傳物理像素，除以 `GetDpiForSystem()/96`；
  每次最大化則由前端傳 `screen.avail*`（CSS 像素），多螢幕也正確。
- **js_api 只暴露公開方法**：`WindowControls` 以底線開頭的成員不會被 pywebview 暴露，
  對外只有 `minimize` / `toggle_maximize` / `close_window` / `is_maximized` / `viewport_ready`。
- **遵循 J1**：標題列邏輯獨立為 `frontend/js/titlebar.js`（IIFE + `window.TitleBar`），
  不塞進 `app.js`；按鈕提示走 i18n（`titlebar.*`，三語 193 keys）。
- **驗證方式**：以 `evaluate_js()` 模擬點擊三顆按鈕，確認 JS → pywebview → WinForms 整條鏈
  （最小化 `IsIconic`、還原、再次最大化貼齊、關閉後視窗消失）與視窗矩形皆正確。

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `run.py` | 新增 `_get_primary_work_area()` 與 `WindowControls`；`create_window` 改為 `frameless=True` + `js_api` + 工作區矩形；`easy_drag=False` |
| `frontend/js/titlebar.js` | **新檔案** — 自繪標題列模組（拖曳區、三顆按鈕、狀態圖示、貼齊校正） |
| `frontend/index.html` | 新增 `#custom-titlebar` 區塊（三顆按鈕的 SVG）、引入 `titlebar.js`、CSS 版本 `1.6 → 1.7` |
| `frontend/css/style.css` | 新增 `.custom-titlebar` 系列樣式（`--titlebar-height`、hover、`has-titlebar` 時 `#app-header` 的 sticky 位移） |
| `frontend/lang/*.json` | 三語新增 `titlebar.minimize` / `maximize` / `restore` / `close`（189 → 193 keys） |
| `docs/08-run-entry.md` | 啟動流程更新；新增「無邊框視窗與自繪標題列」（工作區、落差補償、js_api 表、已知限制） |
| `docs/06-frontend.md` | 新增 titlebar.js 模組章節（版面、狀態、校正、生命週期） |
| `docs/09-pitfalls.md` | 新增陷阱 21（無邊框視窗最大化與內容區落差） |
| `docs/01-overview.md`、`agent.md` | 版本 → v0.7.7、架構圖補 `titlebar.js`、檔案清單更新 |
| `AGENTS.md` | 架構備忘補無邊框視窗；新增陷阱 8；JS 檔數 6 → 7 |

### 相關文檔

- [桌面進入點](08-run-entry.md) — 無邊框視窗與 `WindowControls`
- [前端架構](06-frontend.md) — titlebar.js
- [已知陷阱](09-pitfalls.md) — 陷阱 21

---

## v0.7.6-alpha — 修復了三項長期技術債：縮圖一致性、儲存失敗感知、Observer 洩漏

**日期**：2026-10-27

### 功能說明

把 `agent.md` 中列為「現有 Bug／現有問題」的三條規範落實在程式碼裡：

1. **縮圖四條路徑統一（P2）**：`generate()`／`generate_from_bytes()`／`generate_page_thumb()`／`generate_page_thumb_from_bytes()` 過去各自複製一份縮放邏輯，其中 `generate_from_bytes()` 對寬度 ≤ 400px 的圖片用 `img.thumbnail()` 塞進 400×400 方框 —— 同一張 300×900 的細長封面，放在資料夾會得到 300×900、放在壓縮檔卻變成 133×400。現在全部走 `_process_and_save()`：模式轉換 → 僅在寬度超出時等比例縮小 → JPEG 落盤。
2. **儲存失敗不再靜默（P3）**：`settings`／`bookmarks`／`covers` 的 `save()` 改為回傳 boolean，寫入失敗時回滾記憶體狀態。API 端點（`PUT /api/settings`、`POST /api/bookmark/{id}`、三個封面端點）失敗回 500 並附中文原因；`/api/select-folder` 額外回傳 `settings_saved` 旗標；刪除／重新命名的關聯資料遷移僅記錄警告，不讓主操作失敗。
3. **長條閱讀 Observer 生命週期（J3）**：`buildScrollStrip()` 每次重建都建立新的 `IntersectionObserver` 而不斷開舊的，反覆切換閱讀模式會持續累積。改為模組層級 `stripObserver`，重建前與 `closeReader()` 時都 `disconnect()`。

### 技術決策

- **封面寫入改為「先寫暫存檔、存檔成功再 `os.replace`」**：原本 `shutil.copy2` 直接覆蓋正式檔名，若隨後的對應表寫入失敗，使用者原有封面已被新圖取代且無法復原
- **`remove_cover()` 改為「先改對應表、成功才刪檔」**：反向操作在寫入失敗時會留下「記錄還在、檔案已消失」的不一致狀態
- **`toggle()` 以 `None` 表示失敗**：它必須回傳切換後的狀態，用 `False` 會與「已取消書籤」混淆
- **根目錄設定寫入失敗不阻斷掃描**：`/api/select-folder` 的主要產物是漫畫清單，`root_folder` 沒存到只是下次啟動不會自動恢復，故以旗標回報而非 500
- **以 monkeypatch 模擬磁碟滿**：新增 20 個迴歸測試鎖住「回傳 False／None + 狀態回滾」，不需要真的把磁碟寫滿

### Bug 修復

- 縮圖：細長封面在壓縮檔與資料夾中尺寸不一致（見上）
- 封面：設定封面時若對應表寫入失敗，舊封面圖已被覆蓋而無法還原
- 封面：`remove_cover()` 未收錄該 ID 時改為幂等回傳 `True`，刪除漫畫時不再產生無謂警告
- 前端：長條閱讀模式反覆切換會累積未釋放的 `IntersectionObserver`

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/thumbnail.py` | 新增 `_to_rgb()`／`_resize_to_width()`／`_process_and_save()`，四條路徑改為共用 |
| `backend/settings.py` | `save()`／`set()`／`set_bulk()` 回傳 bool |
| `backend/bookmarks.py` | `save()`／`add()`／`remove()` 回傳 bool 並回滾；`toggle()` 回傳 `bool \| None` |
| `backend/covers.py` | `save()` 回傳 bool；`set_cover()` 暫存檔 + `os.replace`、失敗回滾並回傳 `None`；`remove_cover()` 先改表後刪檔 |
| `backend/main.py` | 端點檢查回傳值並回 500；`_apply_custom_cover` 重拋 `HTTPException`；select-folder 回傳 `settings_saved`；刪除／改名遷移改為記錄警告 |
| `frontend/js/app.js` | 模組層級 `stripObserver`；`buildScrollStrip()`／`closeReader()` 皆 disconnect |
| `tests/test_thumbnail_consistency.py` | **新檔案** — 8 個縮圖一致性測試 |
| `tests/test_managers_save.py` | **新檔案** — 12 個儲存失敗／回滾測試 |
| `agent.md` | P2／P3／J3 改為「已於 v0.7.6 修復」並補上呼叫方規範；架構圖補齊新模組；版本 → v0.7.6 |
| `AGENTS.md` | 陷阱 6／7 改為現行規則；測試清單 6 檔 81 個 |
| `docs/01-overview.md` | 版本、測試清單（61 → 81）、架構圖同步 |
| `docs/02`、`04`、`05`、`06` | API 500 行為與 `settings_saved`、共用縮圖管線、`save()` 契約與回滾流程、`stripObserver` 生命週期 |
| `icon/arrow-big-right.svg` | **移除** — 全專案無引用 |

### 相關文檔

- [縮圖與快取](04-thumbnail.md) — 共用管線與縮放規則
- [資料管理器](05-data-managers.md) — `save()` 契約、回滾與 API 對應
- [前端架構](06-frontend.md) — Observer 生命週期管理

---

## v0.7.5-alpha — 補齊了版控忽略規則並同步了文件版本

**日期**：2026-10-27

### 功能說明

收尾 v0.5.5 ~ v0.7.4 累積的未提交成果，修正三處會造成實際風險或誤導的落差：

- **執行期資料不再可能誤入版控**：`user_config/` 過去在 `.gitignore` 中逐檔列舉，漏了 v0.7.0 新增的 `scan_cache.json`（內含使用者漫畫庫的絕對路徑），一次 `git add -A` 即洩漏。改為整個目錄忽略，日後新增任何 JSON 都自動涵蓋
- **Nuitka 編譯失敗報告不進版控**：`nuitka-crash-report.xml` 為編譯失敗時留在工作目錄的診斷檔（含建置環境路徑），已加入 `.gitignore`
- **桌面進入點輸出統一走 `_safe_print()`**：`run.py` 原有 6 處（含本批新增 1 處）裸 `print()`，與規範第 1 條牴觸；訊息含中文路徑與全形符號，cp950 終端機下有 `UnicodeEncodeError` 風險，已全部替換
- **文件版本號同步**：`agent.md`、`docs/01-overview.md` 停留在 v0.6.1；API 端點數、主題數、語言包 key 數、圖標數、測試檔案清單均為舊值，一併校正

### 技術決策

- `.gitignore` 以目錄為單位忽略 `user_config/`，而非繼續逐檔列舉 — 逐檔列舉的失效模式已經實際發生一次，且新增設定檔時沒有任何機制提醒補登
- `run.py` 的 `_safe_print` 由 `backend.utils` 匯入，與後端模組共用同一實作（不複製貼上）
- 版本號以 changelog 最新條目為單一真相來源；文件中的計數以實測值為準（`pytest --collect-only`、`grep -c '@app\\.'`、`json` 葉節點計數）

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `.gitignore` | `user_config/` 改為整目錄忽略（原本逐檔列舉，漏 `scan_cache.json`）；新增 `nuitka-crash-report.xml` |
| `run.py` | 7 處 `print()` 改為 `_safe_print()`，新增 `backend.utils` 匯入 |
| `agent.md` | 版本 v0.6.1 → v0.7.5、API 端點數 25+ → 32、changelog 連結範圍更新 |
| `docs/01-overview.md` | 版本、API 端點數（17 → 32）、主題數（5 → 6）、語言包 key 數（179 → 189）、圖標數（16 → 31）、測試清單、新增模組列（`scan_cache.py`／`pdf.py`／`paths.py`／`build_nuitka.py`／`run.bat`／`scan_cache.json`／`sclogo.ico`） |
| `docs/changelog.md` | v0.6.1 測試數 30 → 43（與同節表格一致）；新增本條目 |
| `AGENTS.md` | 測試清單 2 檔 → 4 檔 61 個（實測 `test_scanner_incremental` 為 5 個，另補 `test_scan_cache` 10、`test_restore_paths` 3）；`user_config/` 說明改為整目錄忽略 |
| `README.md` | 「五種主題」→「六種主題」（實際 6 個選項） |

### 相關文檔

- [已知陷阱](09-pitfalls.md) — `_safe_print` 規範與 cp950 風險
- [設定檔與快取](10-config.md) — `user_config/` 內容與版控策略

---

## v0.7.4-alpha — 視窗標題欄與工作欄套用了專案 logo

**日期**：2026-08-16

### 功能說明

執行中的應用程式視窗（標題欄左上角小圖示與工作欄大圖示）改為使用 `logo/sclogo.ico`，取代原先 pywebview 的預設圖示，與 exe 圖示、網頁 favicon 一致。

### 技術決策

- pywebview 6.x 的 `webview.create_window()` 無 `icon` 參數，但 `webview.start()` 支援 `icon`，會存入 `_state['icon']`；Windows 的 winforms 渲染器於建立視窗時讀取並設定 `Form.Icon`，同時涵蓋標題欄（ICON_SMALL）與工作欄（ICON_BIG）圖示
- 路徑沿用 `PROJECT_ROOT / "logo" / "sclogo.ico"`（與靜態掛載同款解析），Nuitka 編譯後亦有效；檔案缺失時退回 `None` 不影響啟動

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `run.py` | `webview.start()` 傳入 `icon=logo/sclogo.ico`（存在時） |

---

## v0.7.3-alpha — 改善了打包腳本的個人資料保護與可選依賴評估

**日期**：2026-08-16

### 功能說明

打包流程（`build_nuitka.py`）重整，確保發布 ZIP 不含開發者個人資料，並補上歷次更新累積的打包缺口：

- **個人資料清理**：編譯成功後自動刪除產物內執行期產生的 `user_config/`（settings/bookmarks/tags/scan_cache）與 `.thumb_cache/`（封面、縮圖、頁面快取）。兩者皆由 exe 首次執行自動建立，若打包環境曾執行過 run.exe 測試會殘留個人設定（如 root_folder），直接壓 ZIP 即洩漏
- **可選依賴條件式納入**：`rarfile` / `natsort` 依打包環境是否安裝動態決定是否打包（未安裝時印出警告，產物自動降級：不支援 RAR/CBR、退回基本排序）
- **exe 圖示**：套用 `logo/sclogo.ico` 作為執行檔圖示（原本停留在註解）

### 技術決策

- 清理動作放在 `main()` 編譯成功後、發布訊息之前，故 `python build_nuitka.py` 一氣呵成即可發布，不依賴人工手動刪除
- `rarfile`/`natsort` 在原始碼中皆為 try/except 保護的可選依賴（`_RARFILE_AVAILABLE` 模式），故以 `importlib.util.find_spec()` 偵測後條件式加入 `--include-package`，避免打包環境缺少時編譯失敗，也避免硬塞未安裝套件
- `--include-data-dir=frontend=frontend` 整目錄複製，故歷次更新新增的 `next-episode.js` 等前端檔會自動納入，無需逐檔列出

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `build_nuitka.py` | 新增 `clean_runtime_data()` / `check_optional_packages()`、編譯成功後清理個人資料目錄、rarfile/natsort 條件式打包、啟用 exe 圖示 |

---

## v0.7.2-alpha — 新增了頁碼快速跳轉與精準進度顯示

**日期**：2026-08-16

### 功能說明

在大量分頁或長篇漫畫中快速定位頁面：

- **首頁分頁列**：「X / Y 頁（共 Z 部）」的 X 改為可輸入的頁碼框，輸入頁碼按 Enter（或失焦）即跳轉，超出範圍自動夾取
- **翻頁式閱讀**：底部「X / Y」的 X 同樣可輸入跳轉（按 Enter 或失焦）
- **長條式閱讀**：捲動時底部指示器改為顯示**精準**的目前頁碼（依各頁區塊位置計算，取代原先的比例估算），拖動捲動條時即時更新

### 技術決策

- 頁碼框使用 `input[type=number]`（隱藏 spinner），Enter 提交後失焦觸發 `change` 統一走提交處理；輸入無效時回復為目前頁碼
- 長條模式以 `.reader-strip-wrapper[data-page-index]` 的 `offsetTop` 比對捲動位置計算目前展示頁（+1px 容差處理壓線），不再依捲動比例換算
- 閱讀器全域快捷鍵（←/→/Home/End）在頁碼輸入框聚焦時不觸發，保留原生游標移動行為

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `frontend/index.html` | 首頁分頁 X 與閱讀器頁碼計數改為可輸入 input |
| `frontend/js/app.js` | `updatePagination()` / `updateReaderUI()` 改用 input；新增 `handlePageInputCommit()` / `handleReaderPageCommit()`；新增 `getScrollCurrentPageIndex()` 精準頁碼計算；快捷鍵輸入框聚焦防衛 |
| `frontend/css/style.css` | 新增 `.page-current-input` / `.reader-page-input` 樣式（含隱藏 spinner） |
| `frontend/lang/zh-TW.json` | 新增 `footer.page_jump_hint` |
| `frontend/lang/zh-CN.json` | 同上 |
| `frontend/lang/en.json` | 同上 |
| `docs/07-reader.md` | 翻頁式導覽新增頁碼輸入、長條式進度指示器改為精準計算 |
| `docs/06-frontend.md` | 分頁章節新增頁碼快速跳轉說明 |

---

## v0.7.1-alpha — 改善了封面新增/更換的檔案選擇流程

**日期**：2026-08-16

### 功能說明

為漫畫新增或更換封面時，檔案對話框現在會直接開啟在該漫畫的資料夾（而非使用者預設位置）。無封面時選取圖片後立即套用並更新封面縮圖；更換封面時保留「預覽 → 確認」步驟，確認後才套用。

### 技術決策

- HTML `<input type="file">` 無法設定初始目錄（瀏覽器安全限制），封面選擇流程改用後端 tkinter 原生對話框（與 `/api/select-folder` 相同模式）
- 共用 `_ask_open_filename()` / `_manga_initialdir()`：以漫畫 `full_path` 作為 `initialdir`（壓縮檔/PDF 取其父目錄），對話框標題可經由 Query `title` 以 i18n 本地化
- 將 `set_cover` 的套用邏輯抽出為共用 `_apply_custom_cover()`（格式/大小驗證 → CoverManager 儲存 → 縮圖重生成 → 更新中繼資料），`set-cover`、`pick-cover`、`apply-cover` 三端點共用
- 無封面流程：`POST /api/pick-cover/{manga_id}` 選取即套用；更換封面流程：`POST /api/pick-cover-file/{manga_id}` 僅回傳路徑 + base64 預覽資料 → 前端預覽 → `POST /api/apply-cover/{manga_id}` 套用
- 前端原生對話框不可用時（如 tkinter 缺失）退回原 HTML 檔案選擇流程

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/main.py` | 抽出 `_apply_custom_cover()` 共用邏輯與 `_ask_open_filename()` / `_manga_initialdir()` 對話框 helper、新增 `POST /api/pick-cover/{manga_id}`、`POST /api/pick-cover-file/{manga_id}`、`POST /api/apply-cover/{manga_id}` 端點 |
| `frontend/js/app.js` | `triggerFileSelect()`：無封面走 pick-cover 直接套用、更換封面走 pick-cover-file + 預覽；`confirmCoverUpload()` 分流 apply-cover（路徑）與 set-cover（FormData）；抽出 `handleCoverApplySuccess()` 共用成功處理 |
| `frontend/lang/zh-TW.json` | 更新 `modal.cover_add_desc`、新增 `modal.cover_pick_title` |
| `frontend/lang/zh-CN.json` | 同上 |
| `frontend/lang/en.json` | 同上 |
| `docs/02-backend-api.md` | 新增 pick-cover / pick-cover-file / apply-cover 端點說明與 API 表格列 |

---

## v0.7.0-alpha — 新增了掃描清單快取與啟動加速

**日期**：2026-08-16

### 功能說明

解決 NAS/SMB 環境下「第二次啟動依然很慢」的問題。過去即使縮圖已快取，
每次啟動仍會對整個漫畫庫執行完整重新掃描（每部漫畫約 10 次網路往返），
400 部漫畫在 20ms RTT 下即約 80 秒。現在完整掃描結果會持久化到本機，
第二次啟動僅需一次頂層列舉驗證，即可近乎即時恢復。

- **掃描清單快取（manifest）**：`user_config/scan_cache.json` 儲存漫畫中繼資料 + 頂層項目名稱
- **快速恢復**：啟動時以單次 `os.scandir` 比對頂層名稱集合，一致即直接載入，跳過完整重掃
- **增量掃描**：頂層有新增/刪除時不再全部重掃，只掃描新增的項目、剔除已刪除的項目，未變更的沿用快取（`scan_incremental()`）
- **選擇資料夾同樣走三階段恢復**：切回舊庫時直接從快取恢復（秒開），無需完整重掃；`_restore_manga_list_for_root()` 為啟動與 select-folder 共用的三階段路徑（快取 → 增量 → 完整）
- **縮圖惰性過期驗證**：封面 mtime 僅在縮圖被實際請求時比對，過期才重新生成
- **掃描器單次列舉**：原本三次 `iterdir()` 收集頂層項目合併為一次 scandir（`collect_root_entries()`）
- **自動標籤批次寫入**：`manga_tags.json` 從「每部漫畫寫一次」改為「整個掃描結束後一次」，且僅在有變更時寫入
- 應用程式內重新命名/刪除漫畫會同步更新快取

### 技術決策

- 頂層名稱收集規則與掃描器共用 `collect_root_entries()`，避免過濾條件不一致造成每次啟動誤判為「已變更」
- 頂層有增刪時自動走增量掃描（`scan_incremental()`），無需捨棄快取全部重掃；手動「重新掃描」仍為完整掃描
- 外部直接修改資料夾內容（非頂層增刪）不被偵測，需手動「重新掃描」— 換取啟動速度的取捨
- 漫畫中繼資料新增 `source_mtime` 欄位供惰性驗證使用

### Bug 修復

- **無封面卡片顯示 `_tt(...)` 字面文字**：`createMangaCard()` 的無封面佔位 HTML 在 i18n 批次替換時把 `_tt("card.click_add_cover", ...)` 誤嵌入 innerHTML 字串（陷阱 18 同類），導致無封面卡片顯示原始程式碼文字並因超長溢出被裁切、視覺歪斜。已改為字串拼接（`'+ _tt(...) +'`），Playwright 驗證文字恢復翻譯結果且無溢出（scrollWidth == clientWidth）

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/scan_cache.py` | **新檔案** — ScanCacheManager（讀寫/驗證/恢復/修剪） |
| `backend/scanner.py` | `collect_root_entries()` 單次列舉、`source_mtime` 欄位、`_flush_auto_tags()` 批次寫入、`scan_incremental()` 增量掃描、`top_level_names` 屬性 |
| `backend/tags.py` | 新增 `batch_set_manga_tags()` / `save_mappings()` |
| `backend/main.py` | 啟動三階段恢復（快取 → 增量 → 完整）與 select-folder 共用 `_restore_manga_list_for_root()`、掃描後儲存 manifest、縮圖惰性過期驗證、rename/delete 同步快取 |
| `frontend/js/app.js` | **Bug 修復** — 無封面卡片 `_tt()` 字面文字改為字串拼接 |
| `tests/test_scan_cache.py` | **新檔案** — 10 個單元測試 |
| `tests/test_scanner_incremental.py` | **新檔案** — 6 個增量掃描單元測試 |
| `tests/test_restore_paths.py` | **新檔案** — 3 個三階段恢復路徑測試 |
| `docs/03-scanner.md` | 掃描清單快取、批次寫入、掃描流程更新 |
| `docs/10-config.md` | `scan_cache.json` 結構說明 |

### 相關文檔

- `docs/03-scanner.md` — 掃描清單快取機制與限制
- `docs/10-config.md` — `scan_cache.json` 格式

---

## v0.6.1-alpha — 新增了下一話推薦

**日期**：2026-08-15

### 功能說明

在燈箱開啟漫畫資訊時，後端會依檔名解析系列與話數，從漫畫庫中找出
「最可能為下一話」的項目；有明確推薦時燈箱會顯示「下一話」按鈕，
點擊即可直接開啟該候選，適合追連載/續作的使用者。

- 閱讀器**翻到最後一頁**時，底部也會浮現「下一話」推薦橫幅，點擊「開啟」直接進入候選（橫幅為初步呈現方式，後期可能改為其他提示形式；長條式為捲到底部時觸發，30px 容差）
- 四階段管線：標題解析 → 精確系列匹配（N+1 優先）→ 模糊續作降級 → 評分
- 支援阿拉伯/中文/全形/羅馬數字、`上/中/下`、`前編/後編`、合輯範圍（`1+2`、`1-3`、`Ⅰ-Ⅲ` 取最大值）
- 副標題區塊（`~...~`，每話不同）不參與系列比對，不會阻斷序號匹配
- 尾段格式詞（`全彩`、`フルカラー版` 等）與「+附加內容」（`＋聖女アフター特別収録`）剝離，不阻斷序號與系列比對
- 方括號內順序關鍵字（`[前編]`、`【后編】`、`[第3話]`）保留為實質文字，其餘方括號（漢化組等）仍視為標籤剝離
- 模糊降級路徑防護：候選序號未超前（`1~2 After → 2`）或候選已被當前標題涵蓋（後日談本 → 舊本）時拒絕，不誤推
- 排除日期、年份、章節碼（`t27`、`第11回`）、日文漢字（「一宮」的「一」）等混淆數字
- 找不到明確下一話時回傳 `null`（不誤推），評分低於 60 不推薦

### 技術決策

- **純邏輯模組**：`backend/next_episode.py` 無 I/O、無 FastAPI 依賴，輸入輸出皆為標準型別，可直接以 pytest 測試
- **首卷無序號 → 續集**：當前無序號時，同系列序號最小的候選視為下一話（Level 2，85 分）
- **雙語標題**：`｜`/`_` 統一為分段符，匹配時任一分段命中即算；日文與中文翻譯標題不做跨語匹配（保守不誤推）
- **錯誤隔離**：候選解析與推薦計算失敗僅 `_safe_print()` 並回傳 `found: false`，不讓端點 500
- **測試框架**：首次導入 pytest（`tests/test_next_episode.py`，43 個測試）

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/next_episode.py` | **新檔案** — 標題解析/匹配/評分純邏輯模組 |
| `backend/main.py` | 新增 `GET /api/manga/{id}/next-episode` 端點 |
| `frontend/index.html` | 燈箱新增 `#lightbox-next-episode` 按鈕、閱讀器新增 `#reader-next-banner` 橫幅、引入 next-episode.js |
| `frontend/js/next-episode.js` | **新檔案** — 燈箱按鈕 + 閱讀器橫幅模組（IIFE + 依賴注入） |
| `frontend/js/app.js` | `openLightbox()`/`updateReaderUI()`/`closeReader()` 接線、`bindEvents()` 初始化模組 |
| `frontend/css/style.css` | 新增 `.reader-next-banner` 橫幅樣式 |
| `icon/arrow-right.svg` | **新檔案** — 下一話按鈕圖示（Lucide arrow-right） |
| `frontend/lang/zh-TW.json` | 新增 `lightbox.next_episode`、`reader.next_episode_banner`、`reader.next_episode_open` |
| `frontend/lang/zh-CN.json` | 同上（簡體） |
| `frontend/lang/en.json` | 同上（英文） |
| `tests/test_next_episode.py` | **新檔案** — 43 個單元測試（解析 + 匹配 + 邊界 + 副標題/全彩/＋収録/序號倒退防護/方括號順序詞） |
| `tests/conftest.py` | **新檔案** — 專案根目錄加入 sys.path |
| `requirements.txt` | 新增 `pytest>=8.0` |

### 相關文檔

- `docs/02-backend-api.md` — next-episode 端點章節
- `docs/06-frontend.md` — next-episode.js 模組與燈箱按鈕說明
- `docs/07-reader.md` — 讀完最後一頁的下一話推薦橫幅
- `docs/09-pitfalls.md` — 陷阱 20：檔名數字解析的誤判情境

---

## v0.6.0-alpha — 新增了隨機排序

**日期**：2026-08-15

### 功能說明

首頁排序下拉選單新增「隨機排序」選項，適合「不知道要看什麼」時隨機挑選。

- 每次切換到「隨機排序」（或啟動時沿用此排序）都會產生**新的種子**，
  因此每次打開隨機排序時，每部漫畫在首頁的出現順序都不同
- 翻頁時沿用同一種子，順序穩定不重複、不遺漏（後端以種子驅動 shuffle，非每次請求重新隨機）
- 隨機排序下「升冪/降冪」按鈕自動禁用（順序無方向之分）

### 技術決策

- **種子來源**：前端產生 31 位元整數種子並隨每個 `/api/manga` 請求以 `random_seed` 傳遞；
  後端 `random.Random(seed).shuffle()` 產生**確定性**順序。種子不持久化到 `settings.json`
  （僅持久化排序模式），確保每次開啟順序不同
- **分頁穩定性**：隨機排序基於過濾後清單的穩定排列再切片分頁，同一種子下翻頁不會重複/遺漏
- **避免污染全域清單**：`items = _manga_list` 為同一引用，shuffle 前必須 `list()` 複製，
  防止原地打亂影響其他排序模式

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/main.py` | `/api/manga` 新增 `random_seed` Query；排序分支新增 `sort=random` |
| `backend/settings.py` | `sort` 註解更新為含 `random` |
| `frontend/index.html` | 排序下拉新增 `random` 選項 |
| `frontend/js/app.js` | `state.randomSeed`、`newRandomSeed()`、`syncOrderToggle()`、`updateSort()`/`toggleOrder()`/`loadSettings()` 隨機分支 |
| `frontend/css/style.css` | `.icon-btn:disabled` 樣式 |
| `frontend/lang/zh-TW.json` | 新增 `header.sort_random_opt` |
| `frontend/lang/zh-CN.json` | 同上（簡體） |
| `frontend/lang/en.json` | 同上（英文） |

### 相關文檔

- `docs/02-backend-api.md` — `/api/manga` 參數表新增 `random_seed`
- `docs/06-frontend.md` — 排序區塊新增隨機排序行為說明
- `docs/10-config.md`、`docs/05-data-managers.md` — `sort` 合法值清單

---

## v0.5.5-alpha — 新增了 PDF 漫畫閱讀支援

**日期**：2026-08-13

### 功能說明

漫畫根目錄下的 `.pdf` 檔案現在會被掃描為一部漫畫，可在內建閱讀器
（翻頁式 / 長條式 / 頁面縮圖 / 預覽頁）中直接閱讀。

- 新增 `type: "pdf"` 漫畫類型，封面取自 PDF 第一頁
- 每頁於後端記憶體中即時渲染為 PNG 圖片（不寫入硬碟），瀏覽器 HTTP 快取加速翻回頁
- 閱讀器前端**零修改**（沿用既有圖片流程），僅卡片/燈箱/預覽頁新增 PDF 型別圖示與標籤

### 技術決策

- **PDF 渲染函式庫**：選用 `pypdfium2`（Apache-2.0 / BSD-3-Clause 授權），
  因本專案可能閉源/開源公開散布，PyMuPDF 的 AGPL 授權有限制故不採用
- **可選依賴模式**：與 rarfile 相同，未安裝 pypdfium2 時自動跳過 PDF 檔案，不影響核心功能
- **渲染參數**：閱讀頁面最大寬度 1600px、倍率上限 2.0（`backend/pdf.py` 常數），
  防止超大頁面吃爆記憶體

### 修改檔案

| 檔案 | 變更 |
|------|------|
| `backend/pdf.py` | **新檔案** — PDF 頁數取得與頁面渲染輔助（可選依賴 + 命名常數） |
| `backend/scanner.py` | `PDF_EXTENSIONS`、`_scan_single_pdf()`、掃描流程收集 PDF |
| `backend/main.py` | pages/page/thumb/thumbnail 端點新增 PDF 分支；rename 保留 `.pdf` 副檔名 |
| `requirements.txt` | 新增 `pypdfium2>=4.30` |
| `build_nuitka.py` | 打包 `pypdfium2` 套件與 pdfium 原生 DLL |
| `frontend/js/app.js` | 卡片/燈箱/預覽頁/開啟按鈕的 PDF 型別分支 |
| `frontend/lang/zh-TW.json` | 新增 `card.pdf`、`lightbox.open_pdf`、`toast.pdf_opened`、`label.pdf` |
| `frontend/lang/zh-CN.json` | 同上（簡體） |
| `frontend/lang/en.json` | 同上（英文） |
| `icon/file-text.svg` | **新檔案** — PDF 型別圖示（Lucide file-text） |

### 相關文檔

- `docs/03-scanner.md` — PDF 支援章節
- `docs/02-backend-api.md` — 頁面端點 PDF 行為
- `docs/07-reader.md` — PDF 閱讀機制說明
- `docs/09-pitfalls.md` — 陷阱 19：PDF 可選依賴與授權注意

---

## v0.5.4-alpha — 底層性能優化：非同步啟動、快速封面偵測與前端輪詢

**日期**：2026-07-11

### 策略一：後端非同步生命周期（Async Lifespan）

**問題**：啟動時同步阻塞 FastAPI 伺服器，SMB/NAS 讀取緩慢時觸發啟動逾時。

**修復**：
- 將啟動掃描移至 `asyncio.create_task()` 背景任務，伺服器毫秒級啟動
- 新增 `_ScanState` 封裝類別（IDLE / RESTORING / SCANNING）
- `_do_startup_scan_sync()` 透過 `loop.run_in_executor()` 在背景執行緒執行
- `/api/status` 新增 `scan_state` 欄位
- `/api/manga` 在 RESTORING 狀態回傳 `{ "status": "restoring", ... }`
- `/api/select-folder` 與 `/api/rescan` 設置 SCANNING 狀態標記
- 修正陷阱 #14：移除 `_clean_page_thumbs_cache()` 內重複的 `import shutil`

### 策略二：掃描器快速封面偵測

**問題**：無封面漫畫使用 `Path.glob()` 逐副檔名遍歷，SMB/NAS 上產生多次 RTT。

**修復**：
- `_find_cover()` 改用 `os.scandir()` 單次遍歷
- early exit：最多檢查 60 個項目、收集 15 張圖片即停止
- 使用 `with os.scandir()` 確保檔案控制代碼正確釋放

### 策略三：前端狀態輪詢與載入提示

**問題**：後端改為背景掃描後，前端需在資料就緒前顯示提示並自動重載。

**修復**：
- `#restore-indicator` 載入提示（spinner + 「正在從 NAS 載入漫畫庫，請稍候...」）
- `loading.js` 新增 `showRestore()` / `hideRestore()`
- `app.js` 新增 `startRestorePolling()` / `stopRestorePolling()`（1.5 秒間隔）
- `loadManga()` 偵測 `status === "restoring"` 時自動啟動輪詢
- `checkExistingScan()` 偵測 `scan_state === "restoring"` 時啟動輪詢
- `selectAndScanFolder()` / `rescanFolder()` 中斷輪詢
- `beforeunload` 釋放輪詢計時器

### 其他修復
- 啟動時視窗自動最大化（`maximized=True`）
- 長條式閱讀器右上角顯示當前頁面檔名
- 預覽頁換頁按鈕在淺色主題下改為主題色，解決不可見問題
- 清除快取確認從瀏覽器 `confirm()` 改為自訂模態框
- 右鍵選單新增「更換封面」快捷選項
- 用戶設定檔整合至 `user_config/` 資料夾
- 多語言支援（繁體中文 / 簡體中文 / English），自動偵測 OS locale
- 設定面板新增語言選擇區塊

### 修改檔案
| 檔案 | 變更 |
|------|------|
| `backend/main.py` | `asyncio`、`_ScanState`、async lifespan、scan_state API、修正重複 import；settings PUT 新增 `lang` |
| `backend/scanner.py` | `_find_cover()` 重構為 scandir + early exit |
| `backend/settings.py` | 新增 `_detect_os_lang()`、`lang` 預設值；路徑改為 `user_config/` |
| `backend/bookmarks.py` | 路徑改為 `user_config/` |
| `backend/covers.py` | 路徑改為 `user_config/` |
| `backend/tags.py` | 路徑改為 `user_config/` |
| `frontend/index.html` | `#restore-indicator`、`#cache-clear-modal`、`#ctx-change-cover`、語言選擇器、`data-i18n`、`i18n.js` |
| `frontend/js/i18n.js` | **新檔案** — 國際化模組（IIFE，`window.I18n`） |
| `frontend/js/loading.js` | `showRestore()` / `hideRestore()` |
| `frontend/js/app.js` | 恢復輪詢、cache-clear-modal、scroll mode 檔名顯示、ContextMenu onCoverChange、I18n 整合 |
| `frontend/js/context-menu.js` | 新增 `_onCoverChange` / `_handleCoverChange` |
| `frontend/lang/zh-TW.json` | **新檔案** — 繁體中文語言包 |
| `frontend/lang/zh-CN.json` | **新檔案** — 簡體中文語言包 |
| `frontend/lang/en.json` | **新檔案** — 英文語言包 |
| `frontend/css/style.css` | 預覽頁換頁按鈕主題色修復 |
| `icon/languages.svg` | **新檔案** — 語言選擇圖標 |
| `run.py` | `maximized=True`；新增 `/lang` 靜態路由 |
| `.gitignore` | 更新為 `user_config/` 目錄 |


---

## 文檔維護 — 代碼審查與技術債追蹤

**日期**：2026-07-09

### 代碼審查結果（依 agent.md 審查清單）

#### 已知技術債（優先處理）

| 優先級 | 項目 | 檔案 | 規範 |
|--------|------|------|------|
| 🔴 | `generate_from_bytes()` 對小圖片使用 `thumbnail()`，與 `generate()` 行為不一致 | `thumbnail.py:150` | P2 |
| 🔴 | `buildScrollStrip()` 每次建立新 Observer 不斷開舊的（記憶體洩漏） | `app.js:1697` | J3 |
| 🔴 | `loadCacheStats()` 使用 `fetch()` 而非 `apiCall()`；未用 `DOM.cacheStatsText` | `app.js:1033,1037` | J2, J4 |
| 🟡 | `app.js` 2718 行，超出 500 行限制 | `app.js` | J1 |
| 🟡 | `save()` 方法靜默吞掉 OSError（`bookmarks.py`, `settings.py`, `covers.py`） | 3 個檔案 | P3 |
| 🟡 | 7+ 端點重複漫畫查詢邏輯，`_find_manga()` 未全面採用 | `main.py` | P1 |
| 🟡 | 多處直接存取 `tag_mgr._definitions` 私有成員 | `main.py`, `scanner.py` | P1 |
| 🟡 | `import shutil` 在 `main.py` 中重複匯入 | `main.py:11,130` | P6 |
| 🟢 | 魔術數字未定義為常數（zoom、scroll、timeout 等） | `app.js` 多處 | J5 |
| 🟢 | 模組間通訊使用 `window._xxx` 全域回調橋接 | `app.js`, `tags.js` | G1 |

#### 文檔修正

| 修正項目 |
|----------|
| `09-pitfalls.md`：4 處 `CLAUDE.md` → `agent.md`；新增陷阱 #12~#16 |
| `02-backend-api.md`：補上 `DELETE /api/manga/{id}` 和 `PUT /api/manga/{id}/rename`；修正標籤 API 回應格式（`tags` 非 `manual_tags`）；修正 `tag_ids` 參數名稱 |
| `06-frontend.md`：新增 context-menu.js 模組文檔、重新命名/刪除對話框文檔；更新 Tags API 整合說明至當前實作 |
| `agent.md`：修正 API 端點數量（17+ → 25+）；更新前端架構文檔說明 |
| `README.md`：`CLAUDE.md` → `agent.md` |

---

## v0.5.3-alpha — 右鍵選單、漫畫刪除與重新命名

**日期**：2026-07-07

### 新增功能

#### 右鍵選單
- 漫畫卡片右鍵點擊 → 彈出選單（修改標題、刪除漫畫）
- 選單自動貼齊視窗邊界、點擊外部/ESC/捲動關閉

#### 燈箱按鈕重組
- 按鈕分割為兩行：閱讀 | 開啟資料夾 | 加入書籤 / 更換封面 | 修改標題 | 刪除漫畫
- 圖示更換：閱讀 → `book-open.svg`、更換封面 → `square-plus.svg`
- 刪除按鈕紅色固定色（`#ef4444`），不跟隨主題

#### 漫畫刪除
- `DELETE /api/manga/{id}` — 刪除資料夾/壓縮檔，清除書籤、標籤、自訂封面、縮圖快取
- 前端 confirm 確認對話框

#### 漫畫重新命名
- `PUT /api/manga/{id}/rename` — 檔案系統重新命名 + 自動標籤重偵測 + 關聯資料遷移
- 重新命名模態框：顯示當前名稱、輸入新名稱、Enter 提交
- 書籤/標籤/自訂封面自動從舊 ID 遷移到新 ID

### 修改檔案
| 檔案 | 變更 |
|------|------|
| `backend/main.py` | `DELETE /api/manga/{id}` + `PUT /api/manga/{id}/rename` + `_migrate_manga_data` |
| `frontend/js/context-menu.js` | 新增 — 右鍵選單模組（IIFE，`window.ContextMenu`） |
| `frontend/js/app.js` | 卡片右鍵事件、燈箱按鈕處理、rename/delete 函式、ContextMenu 初始化 |
| `frontend/index.html` | 右鍵選單 + 重新命名模態框 + 燈箱按鈕重組 + `context-menu.js` 腳本 |
| `frontend/css/style.css` | 右鍵選單樣式、`.btn-danger` 紅色按鈕、`.lightbox-actions-secondary`、`.rename-input` |

### 設計修正（同版本）
- 修改標題模態框輸入欄與按鈕間距過近 → `.rename-input` 新增 `margin-bottom: 16px`
- 刪除確認從瀏覽器 `confirm()` 改為自訂模態框（與修改標題/封面一致風格）
- 重新命名/刪除模態框加入 ESC / 右鍵關閉邏輯

---
## v0.5.2-alpha — 區域性 Loading 動畫與 Bug 修復

**日期**：2026-07-07

### Bug 修復
| Bug | 原因 | 修復 |
|-----|------|------|
| 壓縮檔掃描自動標籤無效 | `_scan_single_archive` 僅呼叫 `_parse_auto_tags`（不寫入 json） | 改為 `_apply_auto_tags()`，與資料夾掃描邏輯一致 |

### 新增功能：區域性 Loading 動畫
| 載入位置 | 觸發場景 | 實作 |
|----------|---------|------|
| 封面牆網格 | 翻頁、排序、搜尋、標籤過濾 | `#grid-loading-overlay` spinner 覆蓋層 |
| 閱讀器 | 翻頁載入圖片 | `#reader-loading-overlay` 黑底 spinner |
| 燈箱 | 封面圖片載入 | `.lightbox-image-wrapper` spinner |
| 預覽頁 | 取得頁面列表 | `.preview-pages-section` spinner |

### 設計決策
- 使用**靜態 DOM 元素**預先內嵌於 HTML，僅以 `display` 切換，避免重複建立/銷毀 DOM
- 封面牆載入僅在網格已有內容時顯示（`state.mangaItems.length > 0 && grid 可見`）
- 閱讀器改為 spinner 覆蓋層（`rgba(0,0,0,0.88)`），取代舊有僅調整透明度 \(0.3\) 的做法
- 獨立 `loading.js` 模組（IIFE，`window.Loading`），符合 J1 規範

### 修改檔案
| 檔案 | 變更 |
|------|------|
| `frontend/js/loading.js` | 新增 — Loading 覆蓋層控制模組 |
| `frontend/index.html` | 4 個 loading overlay 元素 + `<script src="loading.js">` |
| `frontend/css/style.css` | 4 種 loading overlay 樣式 + `.lightbox-image-wrapper` |
| `frontend/js/app.js` | `loadManga`/`openLightbox`/`openMangaPreview`/`loadReaderPage`/`closeReader`/`closeLightbox` 六處整合 |
| `backend/scanner.py` | `_scan_single_archive` 修正 `_parse_auto_tags` → `_apply_auto_tags` |

---

## v0.5.1-alpha — 標籤系統 UX 優化與 Bug 修復

**日期**：2026-07-06

### Bug 修復
| Bug | 原因 | 修復 |
|-----|------|------|
| 啟動後漏斗按鈕無法互動，需先開啟設定 | 點擊事件僅在 `bindSettingsEvents()` 綁定 | 拆分 `_bindCoreEvents()`，`buildFilterPopup()` 惰性綁定 |

### 設計優化
- 標籤顏色跟隨主題 `var(--accent)`，移除顏色選擇器
- 篩選 popup 整合進漏斗按鈕，支援多標籤複選 + 搜尋輸入框
- popup 選中後就地更新 UI（不再大規模重建 DOM）
- 設定區滾動條移至內部區塊，保留圓角
- 預覽頁改為 combobox 輸入框 + 下拉選單
- 刪除標籤無 confirm 對話框；管理區超過 4 行 auto-scroll

### 新增功能
- 自動標籤（`[...]`）變為真正可篩選標籤（`is_auto`，管理區隱藏，不匯出）
- Header 多標籤過濾（`tag_ids` 逗號分隔，OR 邏輯）
- 預覽頁點擊 badge → 導回首頁依該標籤過濾
- 設定模態框加入滾動條

### 修改檔案
| 檔案 | 變更 |
|------|------|
| `backend/tags.py` | `is_auto` 欄位、`ensure_auto_definition()`、匯出排除 |
| `backend/scanner.py` | `tag_manager` 參數、`_apply_auto_tags()` |
| `backend/main.py` | `tag_ids` OR 過濾、Scanner 傳入 `tag_manager` |
| `frontend/js/tags.js` | `_bindCoreEvents()` 惰性綁定、popup 就地更新+搜尋+排序、combobox、badge 導航 |
| `frontend/js/app.js` | `tagFilter` 陣列、`_onTagNavigateToFilter`、auto-refresh filter |
| `frontend/index.html` | popup/combobox/search 元素 |
| `frontend/css/style.css` | popup/combobox 樣式、`var(--accent)` 標籤色、滾動區修正 |

---

## v0.5.0-alpha — 標籤系統

**日期**：2026-07-06

### 新增功能
- ✅ **自動標籤提取**：掃描漫畫時從資料夾／壓縮檔名稱中的 `[xxx]` 自動提取預設標籤
- ✅ **標籤管理**：設定中新增「標籤管理」區塊，支援自訂標籤的新增／編輯／刪除／匯出／匯入
- ✅ **漫畫標記**：預覽頁標籤區域正式啟用，可為漫畫標記自訂標籤，點擊標籤徽章移除
- ✅ **標籤過濾**：Header 搜尋框旁新增漏斗圖示按鈕 + 下拉選單，依標籤過濾漫畫
- ✅ **標籤持久化**：雙檔案架構 — `tag_definitions.json`（可匯出） + `manga_tags.json`（不可匯出）

### 核心設計

#### 雙檔案分離
| 檔案 | 內容 | 可匯出 |
|------|------|--------|
| `tag_definitions.json` | `[{id, name, color}]` | 是 |
| `manga_tags.json` | `{"manga_id": ["tag_id"]}` | 否 |

#### 自動標籤提取
掃描器從檔名中的 `[...]` 解析標籤（例如 `[黒本君] 作品名 [無修正]` → `["黒本君", "無修正"]`），黑名單過濾純數字與無意義標籤。

#### 前端模組化（遵循 J1）
`tags.js` → IIFE + `window.Tags` API：`initSettingsPanel()`, `renderMangaTags()`, `addTagToManga()` 等。

### 新增 API（9 個端點）

| 方法 | 端點 | 說明 |
|------|------|------|
| `GET` | `/api/manga/{id}/tags` | 漫畫標記標籤 + 自動標籤 |
| `POST` | `/api/manga/{id}/tags` | 設定漫畫標記（覆蓋式） |
| `GET` | `/api/tags/definitions` | 所有標籤定義 |
| `POST` | `/api/tags/definition` | 新增標籤 |
| `PUT` | `/api/tags/definition/{id}` | 修改標籤 |
| `DELETE` | `/api/tags/definition/{id}` | 刪除標籤 |
| `GET` | `/api/tags/export` | 匯出 JSON |
| `POST` | `/api/tags/import` | 匯入 JSON |
| `GET` | `/api/tags/manga-ids` | 有標記的漫畫 ID |

### API 變更
- `GET /api/manga` 新增 `tag_id` 查詢參數

### 修改檔案
| 檔案 | 變更 |
|------|------|
| `backend/tags.py` | **新檔案** — TagManager |
| `backend/main.py` | `tag_mgr` 實例 + 9 個 API + tag_id 過濾 |
| `backend/scanner.py` | `_parse_auto_tags()` + manga_info 新增 `auto_tags` |
| `frontend/js/tags.js` | **新檔案** — 獨立標籤模組 |
| `frontend/js/app.js` | state/DOM/事件：標籤過濾 + 預覽頁標籤 + 設定面板整合 |
| `frontend/index.html` | 漏斗按鈕 + 標籤過濾下拉 + 預覽頁標籤區 + 設定標籤管理 + `tags.js` 引入 |
| `frontend/css/style.css` | ~140 行標籤系統樣式 |

---

## v0.4.1-alpha — 閱讀器退出流程優化、UI 圖標現代化與深色模式修復

**日期**：2026-06-29

### Bug 修復
| Bug | 原因 | 修復方式 |
|-----|------|----------|
| 關閉閱讀器時跳出「找不到圖片」Toast 錯誤 | `closeReader()` 設定 `DOM.readerImage.src = ""` 觸發 `onerror` 回調 | 設定 `src` 前先清除 `DOM.readerImage.onerror = null` |
| 深色／午夜藍模式下 SVG 圖標難以辨識 | SVG `currentColor` 在 `<img>` 標籤內無法可靠繼承 | 深色模式以 `filter: brightness(0) invert(1)` 強制白色渲染 |

### 新增功能
- ✅ 右鍵動作視為 ESC 鍵：依優先順序關閉閱讀器 → 預覽頁 → 燈箱 → 封面模態框 → 設定
- ✅ 從預覽頁進入閱讀器後退出，自動返回預覽頁（ESC / 右鍵 / ✕ 按鈕）
- ✅ UI 圖標現代化：替換 emoji 為 Lucide SVG 圖標（11 款），支援 5 種主題自動配色
- ✅ 新增 `cache1.svg` 取代設定中快取區塊 emoji、`random.svg` 取代隨機按鈕 emoji
- ✅ CSS 變數 `--icon-color` 控制圖標顏色，各主題獨立設定
- ✅ `run.py` 新增 `/icon` 靜態路由掛載

### SVG 圖標對照

| SVG 圖標 | 取代的 emoji | 使用位置 |
|----------|-------------|----------|
| `folder.svg` | 📂 / 📁 | 更換目錄按鈕、空狀態、選擇資料夾按鈕、燈箱開啟按鈕 |
| `search.svg` | 🔍 | 搜尋框圖示 |
| `star.svg` | ⭐ / ☆ | 書籤過濾按鈕、燈箱書籤按鈕、卡片書籤指示器 |
| `refresh-cw.svg` | 🔄 | 重新掃描按鈕 |
| `settings.svg` | ⚙️ | 設定按鈕、設定模態框大圖標 |
| `arrow-down.svg` | ⬆️⬇️ | 排序方向（asc 時 CSS rotate 180°） |
| `palette.svg` | 🎨 | 設定中「主題色彩」標籤 |
| `list.svg` | 📋 | 設定中「每頁顯示數量」標籤 |
| `cache.svg` | 🗂 | 設定中「資源管理」分隔標籤 |
| `cache1.svg` | 🖼 | 設定中「縮圖快取」標籤 |
| `random.svg` | 🎲 | 隨機選擇漫畫按鈕 |

### 核心設計決策

#### 閱讀器返回預覽頁機制
```javascript
// openReader() 記錄來源漫畫
state.readerSourceManga = manga;

// closeReader() 檢查來源，若有則返回預覽頁
if (sourceManga) {
    setTimeout(() => openMangaPreview(sourceManga), 50);
}
```

#### 右鍵 = ESC 的關閉順序
與鍵盤 ESC 完全一致：閱讀器（有 break 中斷）→ 預覽頁（有 break）→ 燈箱/封面/設定（一次全關）。

#### SVG 圖標樣式架構
```
.icon-svg         → 1.15em 通用圖標（`color: var(--icon-color)`）
.icon-svg-sm      → 1em 小型圖標（搜尋框等）
.icon-hero        → 4rem 大型圖標（空狀態、模態框）
.icon-star-inactive → opacity: 0.35（書籤未啟動）
.icon-svg.rotated → rotate(180deg)（排序方向）
deep-theme filter  → brightness(0) invert(1)（強制白色）
```

#### --icon-color 主題值
| 主題 | 值 | 對比度 |
|------|-----|--------|
| 深色（預設） | `#b0b8c8` | 淺灰藍，深色背景輔助 filter |
| 淺色 | `#4a4a5a` | 對應 text-secondary |
| 復古 | `#6b5d4a` | 對應 text-secondary |
| 午夜藍 | `#7d8ca8` | 灰藍色，輔助 filter |
| 森林 | `#9ab886` | 對應 text-secondary |

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `frontend/js/app.js` | `state` 新增 `readerSourceManga`；`closeReader()` 修復 onerror + 返回預覽頁邏輯；`openReader()` 記錄來源；`bindEvents()` 新增 `contextmenu` 事件；排序圖示改為 `classList.toggle("rotated")`；書籤過濾/燈箱書籤/卡片書籤改為 `innerHTML` SVG |
| `frontend/index.html` | 11 處 emoji 替換為 `<img src="/icon/xxx.svg">` 圖標（Header、空狀態、燈箱、設定模態框） |
| `frontend/css/style.css` | 新增 `.icon-svg` / `.icon-svg-sm` / `.icon-hero` 圖標類別；`.icon-star-inactive` / `.rotated` 狀態類別；`--icon-color` 變數到 5 個主題；深色/午夜藍模式 `filter` 強制白色渲染；`.icon-btn.active .icon-star-inactive` 書籤啟動規則 |
| `run.py` | 新增 `/icon` 靜態路由掛載（`app.mount("/icon", ...)`） |

---

## v0.4.0-alpha — 漫畫內容預覽頁

**日期**：2026-06-19

### 新增功能
- ✅ 點擊燈箱「📖 閱讀」後新增中間預覽頁，不再直接進入閱讀器
- ✅ 預覽頁上半部：封面大圖（240px）、標題、檔案資訊、🏷 標籤預留區
- ✅ 預覽頁下半部：頁面縮圖網格（21 張/頁，7×3 對稱），點擊縮圖直接跳轉翻頁式到該頁
- ✅ 縮圖網格支援分頁導覽（⏮ ◀ 頁碼 ▶ ⏭）
- ✅ 兩種閱讀模式按鈕：📄 翻頁式閱讀、📜 長條式閱讀
- ✅ 後端新增 `GET /api/manga/{id}/page/{index}/thumb` 頁面縮圖 API（200px 寬、JPEG 60% 品質）
- ✅ 頁面縮圖快取於 `.thumb_cache/page_thumbs/`，每次應用啟動時自動清理
- ✅ `openReader()` 重構為 `openReader(manga, options?)`，支援 `{ mode, pageIndex }` 可選參數
- ✅ ESC 關閉順序更新：閱讀器 → 預覽頁 → 燈箱 → 封面模態框 → 設定
- ✅ pywebview 改為 `private_mode=True` 解決 WebView2 持久快取導致舊版 JS 被載入的問題
- ✅ `clean_orphans()` 擴充清理 page_thumbs 孤立檔案
- ✅ 快取統計 (`/api/cache/stats`) 與清除 (`/api/cache/clear`) 納入 page_thumbs 目錄

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `backend/thumbnail.py` | 新增 `PAGE_THUMB_WIDTH` / `PAGE_THUMB_QUALITY` 常數；新增 `page_thumb_dir` property；新增 `get_page_thumb_cache_path()` / `generate_page_thumb()` / `generate_page_thumb_from_bytes()` 三個方法；擴充 `clean_orphans()` 清理 page_thumbs |
| `backend/main.py` | 新增 `_clean_page_thumbs_cache()` 啟動清理函式；`_do_startup_scan()` 開頭呼叫清理；新增 `GET /api/manga/{id}/page/{index}/thumb` 端點（支援實體資料夾與壓縮檔）；`cache_stats()` 統計納入 page_thumbs 子目錄 |
| `run.py` | `webview.start()` 改為 `private_mode=True` 解決快取問題 |
| `frontend/index.html` | 新增 `#manga-preview` 模態框：封面圖、標題、標籤預留區、模式按鈕、縮圖網格、分頁控制 |
| `frontend/css/style.css` | 新增 ~130 行樣式：`.manga-preview`、`.preview-header`、`.preview-cover`、`.preview-info`、`.preview-tags-area`、`.preview-mode-actions`、`.preview-pages-grid`、`.preview-page-thumb`、`.preview-pages-pagination` 等 |
| `frontend/js/app.js` | State 新增 `previewManga` / `previewPages` / `previewThumbPage` / `PREVIEW_THUMBS_PER_PAGE`；DOM 新增 14 個預覽頁元素參考；新增 `openMangaPreview()` / `closeMangaPreview()` / `renderPreviewThumbnails()` / `navigatePreviewThumbs()`；重構 `openReader(manga, options)` 支援可選參數；燈箱「閱讀」按鈕改呼叫 `openMangaPreview()`；ESC 鍵加入 preview 層級；新增預覽頁事件綁定 |

### 核心設計決策

#### 頁面縮圖獨立快取與自動清理
- 頁面縮圖使用獨立快取目錄 `.thumb_cache/page_thumbs/`
- 檔案命名格式 `{manga_id}_{page_index}.jpg`
- 每次啟動時自動清除（`_clean_page_thumbs_cache()`），避免累積大量垃圾檔案
- 封面縮圖不受影響（保留在 `.thumb_cache/`）

#### 頁面縮圖 API 參數
- 寬度：200px（封面縮圖 400px 的一半）
- JPEG 品質：60%（封面縮圖 75%）
- 瀏覽器快取：24 小時

#### openReader 參數化重構
```javascript
// 舊簽名
async function openReader(manga)
// 新簽名
async function openReader(manga, options = {})
// options.mode: "page"（預設）| "scroll"
// options.pageIndex: 0（預設，0-based）
```

#### 使用者流程變更
```
舊：點擊封面 → 燈箱 → 點擊「閱讀」→ 直接進入翻頁式閱讀器
新：點擊封面 → 燈箱 → 點擊「閱讀」→ 預覽頁 → 翻頁式/長條式
```

### 已知限制
- **頁面縮圖僅供預覽**：200px 寬度不足以閱讀文字，僅供辨識頁面內容
- **壓縮檔頁面縮圖效能**：大型壓縮檔首次生成縮圖時需逐頁解壓
- **標籤功能**：預覽頁已預留 `preview-tags-area` 區塊，顯示「🏷 標籤功能開發中」佔位文字

---

## v0.3.0-alpha — 長條式閱讀縮放重構

**日期**：2026-06-12

### 動機

v0.1.4-alpha / v1.2 的長條式縮放使用 CSS `transform: scale()` + `transformOrigin` + `paddingBottom`/`paddingRight` 實現，存在根本性問題：
- `transform: scale()` 不影響佈局尺寸
- 用 padding 延伸 scrollable 區域需要精確測量自然高度/寬度
- `transformOrigin` 與 flex 容器的 `align-items` 互相干擾
- 拖曳時螢幕像素需除以縮放倍率才能正確換算

### 重構方案

**從 `transform: scale()` 切換為設定 wrapper 實際寬度**：

| 舊方案 | 新方案 |
|--------|--------|
| `transform: scale()` 在 strip 上 | `.reader-strip-wrapper` 設定 `width: viewportWidth × zoom` |
| `paddingBottom` / `paddingRight` 延伸 scroll | 原生 `overflow-x: auto` + `overflow-y: auto` |
| `transformOrigin` 控制縮放錨點 | 調整 `scrollLeft` / `scrollTop` 補償 |
| 拖曳需除以縮放倍率換算 | 直接對應 viewport scroll 位置 |

### 核心設計決策
1. **Wrapper 控制佈局**：圖片 `width: 100%` 填滿 wrapper，瀏覽器原生計算 scrollWidth/scrollHeight
2. **對齊模式動態切換**：>100% flex-start，≤100% center
3. **縮放錨點策略**：≥100% 滑鼠指向式，<100% 畫面中心式
4. **強制佈局重算**：`void vp.offsetWidth` 確保 scrollWidth 反映新尺寸
5. **延遲載入圖片自動套用縮放**：`img.onload` 回調中檢查當前縮放狀態

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `frontend/css/style.css` | `.reader-viewport.scroll-mode`：`overflow-x: hidden` → `overflow-x: auto` |
| `frontend/js/app.js` | 重寫 `applyScrollZoom()`；簡化 `handleReaderWheel()`；移除 `readerStripNaturalHeight` 等棄用狀態 |

### 已棄用的程式碼
| 棄用項目 | 原因 |
|----------|------|
| `state.readerStripNaturalHeight` / `readerStripNaturalWidth` | 不再需要測量自然尺寸 |
| `DOM.readerStrip.style.transform` | 不再使用 CSS transform |
| `DOM.readerStrip.style.transformOrigin` | 不再需要 |
| `DOM.readerStrip.style.paddingBottom` / `paddingRight` | 原生 overflow 取代 |
| `applyScrollZoom(originXPct)` 舊簽名 | 改為 `applyScrollZoom(newZoom, anchorX, anchorY)` |
| `readerDragStart` 中 `zoom <= 1.01 return` | 長條拖曳不再限於縮放狀態 |

---

## v0.2.1-alpha — 更換漫畫目錄按鈕 + apiCall 修復

**日期**：2026-06-11

### 新增功能
- ✅ Header 左側（Logo 旁邊）新增「📂 更換目錄」按鈕
- ✅ 更換目錄後自動掃描新資料夾，無需重啟
- ✅ 若取消選擇或 API 回應異常，自動恢復為原來的漫畫清單
- ✅ 新增鍵盤快捷鍵 `Ctrl+Shift+O` 直接開啟目錄選擇對話框

### Bug 修復
| Bug | 原因 | 修復方式 |
|-----|------|----------|
| `apiCall()` 對所有請求自動附加 `Content-Type: application/json` | 觸發不必要的 CORS preflight | 只對攜帶 body 的請求設定 Content-Type |
| `selectAndScanFolder()` API 異常時 UI 卡在空白 | null 未處理 | 非成功路徑一律恢復先前 UI 狀態 |

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `frontend/index.html` | 將更換目錄按鈕移至 `.header-left` 區塊 |
| `frontend/css/style.css` | 新增 `.header-change-folder-btn` 樣式 |
| `frontend/js/app.js` | `apiCall()` 改為僅在攜帶 body 時設定 Content-Type；`selectAndScanFolder()` 增加 null guard |

---

## v0.2.0-alpha — 壓縮檔漫畫支援

**日期**：2026-06-11

### 新增功能
- ✅ 直接讀取壓縮檔（ZIP/CBZ、RAR/CBR）：不需解壓到硬碟，完整在記憶體中操作
- ✅ 掃描器自動偵測 `.zip`, `.cbz`, `.rar`, `.cbr` 檔案
- ✅ 兩段式封面偵測機制（`get_cover_filename()`）
- ✅ 縮圖直接從記憶體生成（`generate_from_bytes()`）
- ✅ 內建閱讀器完整支援壓縮檔
- ✅ 系統開啟功能：壓縮檔使用 `os.startfile()` 以預設程式開啟
- ✅ 前端卡片顯示壓縮檔格式徽章

### 核心設計決策

#### 記憶體操作（嚴禁解壓到硬碟）
```python
cover_bytes = zf.read(cover_name)
self.thumbnail_mgr.generate_from_bytes(cover_bytes, manga_id)
```

#### 兩段式封面偵測
1. **階段一**：Regex 比對 cover.* / 01.* / vol.01.* 等常見封面命名
2. **階段二**：natsort 自然排序所有圖片，取第一張作為封面

#### 漫畫類型欄位（`type`）
中繼資料新增 `type` 欄位，值為 `"folder"` 或 `"archive"`。

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `requirements.txt` | 新增 `rarfile>=4.1`、`natsort>=8.4.0` |
| `backend/scanner.py` | 新增 `get_cover_filename()`、`ARCHIVE_EXTENSIONS`、`_scan_single_archive()` |
| `backend/thumbnail.py` | 新增 `generate_from_bytes()` |
| `backend/main.py` | 新增 `_get_archive_image_list()`、`_read_archive_file_bytes()` |
| `frontend/js/app.js` | `openLightbox()` / `openMangaFolder()` 區分資料夾/壓縮檔；新增格式徽章 |
| `frontend/css/style.css` | 新增 `.card-archive-badge` 樣式 |

### 已知限制
- **RAR/CBR**：需要作業系統安裝 `unrar` 命令列工具
- **壓縮檔內建閱讀器效能**：大型壓縮檔（100+ 頁）每次翻頁需解壓單一檔案
- **不支援 7z/CB7**：目前未實作 py7zr 支援
- **壓縮檔內檔案大小**：`get_manga_pages` 回傳的 `size_bytes` 對壓縮檔固定為 0

---

## v0.1.4-alpha — 長條式閱讀模式

**日期**：2026-06-10

### 新增功能
- ✅ 閱讀器新增兩種閱讀模式：翻頁式 (📄) 與 長條式 (📜)
- ✅ 長條模式：所有頁面垂直排列，Alt+滾輪縮放圖片、滾輪/捲軸/鍵盤瀏覽
- ✅ 延遲載入（Intersection Observer）
- ✅ 進度指示器
- ✅ 雙擊重設縮放
- ✅ 翻頁模式不受影響

### 操作對照表
| 操作 | 翻頁模式 | 長條模式 |
|------|----------|----------|
| 滾輪 | 縮放（滑鼠指向式） | 自然捲動（Alt+滾輪縮放） |
| ← → | 翻頁 | 上下捲動 300px |
| Home / End | 第一頁 / 最後頁 | 捲到頂 / 捲到底 |
| 點擊左/右側 | 翻頁 | 無作用 |
| 拖曳 | 放大時平移圖片 | 任意倍率皆可拖曳 |
| 雙擊圖片 | 重設縮放 | 重設縮放 |
| ESC | 關閉閱讀器 | 關閉閱讀器 |

---

## v0.1.3-alpha — 內建漫畫閱讀器

**日期**：2026-06-09

### 新增功能
- ✅ 燈箱新增「📖 閱讀」按鈕
- ✅ 全新全螢幕漫畫閱讀器（翻頁式）
- ✅ 圖片自動適應視窗大小（object-fit: contain）
- ✅ 懸浮左右箭頭按鈕、底部分頁控制列
- ✅ 點擊翻頁（左側 30% / 右側 30%）
- ✅ 鍵盤快捷鍵：← → Home End ESC
- ✅ 後端新增 `GET /api/manga/{id}/pages` 與 `GET /api/manga/{id}/page/{index}`

---

## v0.1.2-alpha — 每頁顯示數量與資源管理

**日期**：2026-06-08

### 新增功能
- ✅ 每頁顯示數量下拉選單（12 / 20 / 28 / 40 / 60 / 100）
- ✅ 縮圖快取統計與清除功能
- ✅ 後端新增 `POST /api/cache/clear` 與 `GET /api/cache/stats`
- ✅ 前端 `state.perPage` 從硬編碼改為動態變數

### Bug 修復
| Bug | 原因 | 修復方式 |
|-----|------|----------|
| 每頁顯示數量選單無效 | `state.loading` 卡在 `true` | `updatePerPage()` 呼叫前重設 `state.loading = false` |
| 快取統計顯示「計算中…」 | `apiCall()` 對 GET 附加 Content-Type | `loadCacheStats()` 改用直接 `fetch()` |

### 防禦性重構
- 設定相關 DOM 操作改用 `document.getElementById()`
- 所有 DOM 操作加入 null guard
- `updatePerPage()` 同步化
- `beforeunload` 補上 `per_page`

---

## v0.1.1-alpha — 設置按鈕與模態框

**日期**：2026-06-07

### 新增功能
- ✅ Header 新增「⚙️ 設置」按鈕
- ✅ 設定模態框（ESC 關閉、點擊背景關閉、「完成」關閉）
- ✅ 主題設定移至模態框內
- ✅ 預留 `.settings-sections` 容器供後續擴充

### 修改檔案
| 檔案 | 變更內容 |
|------|----------|
| `frontend/index.html` | 新增設置按鈕與模態框 HTML |
| `frontend/css/style.css` | 新增設定模態框相關樣式 |
| `frontend/js/app.js` | 新增 `openSettingsModal()` / `closeSettingsModal()` |

---

## v0.1.0-alpha — 項目改名與 Logo 整合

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
| `run.py` | MangaView → SC-Viewer；新增 `/logo` StaticFiles 掛載 |
| `frontend/index.html` | `<title>` 與 `<h1>` 改為 SC-Viewer；新增 favicon 與 Logo |
| `frontend/css/style.css` | 新增 `.app-logo` 樣式 |
| `frontend/js/app.js` | 註解與 console.log 改為 SC-Viewer |
| `backend/*.py`（全部 8 檔） | Docstring 與 FastAPI title 改為 SC-Viewer |
| `README.md` | MangaView → SC-Viewer |

---

## v0.0.0-alpha — 初始版本

**日期**：2026-06

### 完成狀態
- ✅ 所有核心功能正常運作
- ✅ 30 部漫畫測試通過（掃描 0.2 秒、全部生成縮圖）
- ✅ cp950 編碼問題已全面解決（safe_print）
- ✅ MD5 ID 系統穩定（無路徑過長問題）
- ✅ 自訂封面上傳與持久化功能完整
- ✅ 無已知 bug

### 初始功能集
- 漫畫目錄掃描與封面提取
- 5 主題切換
- 封面牆瀏覽（CSS Grid + 延遲載入）
- 搜尋、排序、分頁
- 書籤管理
- 燈箱預覽
- 自訂封面上傳
- 設定持久化
