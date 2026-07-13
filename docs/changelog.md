# SC-Viewer 版本更新歷史

> 按時間倒序排列（最新在前）。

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
