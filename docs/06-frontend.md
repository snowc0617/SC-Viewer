# 前端架構

> `frontend/` — 純 Vanilla JavaScript，無外部依賴。使用 Intersection Observer 實現延遲載入，CSS 變數實現多主題。

## HTML 結構 (`index.html`)

```
<body>
  ├── <header> #app-header
  │   ├── .header-left（Logo、漫畫數量、更換目錄按鈕）
  │   ├── .header-center（搜尋框，含防抖 300ms）
  │   └── .header-right（排序選單、工具列按鈕）
  ├── <main> #app-main
  │   ├── #empty-state（無目錄時顯示）
  │   ├── #manga-grid（CSS Grid 封面牆）
  │   │   └── #grid-loading-overlay（v1.5.2）
  │   ├── #restore-indicator（背景恢復中提示，v1.5.4）
  │   └── #loading-indicator（掃描中）
  ├── <footer> #app-footer（分頁控制）
  ├── #lightbox（封面預覽燈箱，z-index: 1000）
  │   └── #lightbox-loading-overlay（v1.5.2）
  ├── #manga-preview（漫畫預覽頁，z-index: 1500）
  │   └── #preview-pages-loading（v1.5.2）
  ├── #reader（漫畫閱讀器，z-index: 2000）
  │   └── #reader-loading-overlay（v1.5.2）
  ├── #cover-upload-modal（封面新增對話框，z-index: 1100）
  ├── #settings-modal（設定對話框，z-index: 1100）
  ├── #context-menu（右鍵選單，z-index: 2500，v1.5.3）
  ├── #rename-modal（重新命名對話框，z-index: 1100，v1.5.3）
  ├── #delete-modal（刪除確認對話框，z-index: 1100，v1.5.3）
  ├── #cache-clear-modal（清除快取確認對話框，v1.5.3+）
  └── #toast-container（通知提示，z-index: 2000）
```

### Z-index 分層
| 層級 | 元素 |
|------|------|
| 100 | Header（sticky） |
| 1000 | 燈箱 |
| 1100 | 封面模態框、設定模態框 |
| 1500 | 漫畫預覽頁 |
| 2000 | 閱讀器、Toast |
| 2500 | 右鍵選單（v1.5.3） |

---

## CSS 主題系統 (`style.css`)

6 種主題，以 CSS 自訂屬性實現切換：

| 主題 | Class | 主色調 | 特色 |
|------|-------|--------|------|
| 深色（預設） | `theme-dark` | 深藍黑底 + 紅色強調 | 經典暗色主題 |
| 淺色 | `theme-light` | 白底 + 藍色強調 | 清新明亮 |
| 復古 | `theme-sepia` | 米黃底 + 棕色強調 | 懷舊閱讀感 |
| 午夜藍 | `theme-midnight` | 極深藍底 + 紫色強調 | 深夜模式 |
| 森林 | `theme-forest` | 深綠底 + 綠色強調 | 自然舒適 |
| **黑白漫畫** | `theme-mono` | **純黑白 + 實線邊框** | **漫畫風格，強調線條與對比** |

### 黑白漫畫主題特色

`theme-mono` 專為漫畫閱讀設計，模擬紙本漫畫的視覺體驗：

- **純黑白配色**：`--bg-primary: #ffffff`、`--text-primary: #000000`
- **實線黑色邊框**：所有按鈕、卡片、模態框使用 `2px` 實線邊框
- **強化陰影效果**：使用硬邊陰影（`box-shadow: 4px 4px 0`）模擬漫畫网点
- **SVG 圖標強制黑色**：不使用 invert 濾鏡，確保圖標清晰可辨
- **卡片懸浮效果**：懸浮時卡片位移並加深陰影，增強互動感
- **特殊樣式元素**：
  - 標籤徽章：黑色背景 + 白色文字
  - 分頁資訊：粗邊框方塊設計
  - Toast 通知：硬邊陰影效果
  - 讀取指示器：粗邊框旋轉動畫

### CSS 變數命名規範
- `--bg-*`：背景色（primary/secondary/card/header/input/select）
- `--text-*`：文字色（primary/secondary/muted）
- `--accent*`：強調色（accent/accent-hover/accent-secondary）
- `--border-color`：邊框色
- `--shadow-*`：陰影
- `--overlay`：遮罩層
- `--toast-*`：通知提示
- `--icon-color`：SVG 圖標預設色彩（各主題獨立，v1.4.1）

### 響應式設計
- ≤900px：縮小網格欄位（minmax 140px）、搜尋框換行
- ≤600px：更小欄位（minmax 110px）、隱藏工具列標籤

---

## SVG 圖標系統（v1.4.1）

所有 UI 圖標使用 Lucide SVG 圖標（`/icon/` 目錄），透過 `<img>` 標籤載入，取代舊版 emoji。

### 圖標類別

| 類別 | 尺寸 | 用途 |
|------|------|------|
| `.icon-svg` | 1.15em | 通用圖標（按鈕、標籤） |
| `.icon-svg-sm` | 1em | 小型圖標（搜尋框圖示） |
| `.icon-hero` | 4rem | 大型圖標（空狀態、模態框） |

### 狀態變體

| 類別 | 效果 | 用途 |
|------|------|------|
| `.icon-star-inactive` | opacity: 0.35 | 書籤未啟動時的半透明星形 |
| `.icon-svg.rotated` | transform: rotate(180deg) | 排序方向箭頭（asc 向上） |

### 配色策略

```css
/* 預設：使用主題 CSS 變數 */
.icon-svg { color: var(--icon-color); }

/* 深色 / 午夜藍模式：強制白色渲染，確保清晰可見 */
body.theme-dark .icon-svg,
body.theme-midnight .icon-svg {
    filter: brightness(0) invert(1);
}

/* 黑白漫畫模式：預設黑色，但當按鈕背景為黑時智能反白 */
body.theme-mono .icon-svg {
    filter: none;
    color: #000000;
}
body.theme-mono .btn-primary .icon-svg,
body.theme-mono .reader-mode-btn .icon-svg,
body.theme-mono .btn-settings-action:hover .icon-svg /* ...等 */ {
    filter: brightness(0) invert(1);
}
```

| 主題 | `--icon-color` | filter 覆蓋 |
|------|---------------|-------------|
| 深色（預設） | `#b0b8c8` | `brightness(0) invert(1)` → 白色 |
| 淺色 | `#4a4a5a` | 無 |
| 復古 | `#6b5d4a` | 無 |
| 午夜藍 | `#7d8ca8` | `brightness(0) invert(1)` → 白色 |
| 森林 | `#9ab886` | 無 |
| **黑白漫畫** | `#000000` | **預設黑色 + 按鈕背景為黑時動態反白** |

### 可用圖標

| 檔案 | 取代 emoji | 圖示類型 |
|------|-----------|----------|
| `folder.svg` | 📂📁 | 資料夾 |
| `search.svg` | 🔍 | 搜尋 |
| `star.svg` | ⭐☆ | 書籤／星形 |
| `refresh-cw.svg` | 🔄 | 重新整理 |
| `settings.svg` | ⚙️ | 設定齒輪 |
| `arrow-down.svg` | ⬆️⬇️ | 排序箭頭 |
| `palette.svg` | 🎨 | 調色盤 |
| `list.svg` | 📋 | 清單 |
| `cache.svg` | 🗂 | 快取／資料庫 |
| `cache1.svg` | 🖼 | 檔案問題（縮圖快取） |
| `random.svg` | 🎲 | 骰子（隨機） |

### 圖標載入方式

所有圖標透過 `<img>` 標籤引用，由 `run.py` 掛載 `/icon` 靜態路由：

```html
<img src="/icon/folder.svg" class="icon-svg" alt="">
```

JS 動態生成的圖標使用 `innerHTML`：

```javascript
bookmarkIndicator.innerHTML = '<img src="/icon/star.svg" class="icon-svg" alt="">';
```

排序方向與書籤狀態切換改用 `classList` 操作，不再直接改變 `textContent`。

---

## JavaScript 應用狀態 (`app.js`)

### 設計原則
- 純 Vanilla JavaScript，無外部依賴
- 狀態集中管理（`state` 物件），UI 由狀態驅動
- 所有 API 請求經過統一錯誤處理（`apiCall()`）

### State 物件

```javascript
const state = {
    page: 1,              // 當前頁碼
    totalPages: 1,        // 總頁數
    total: 0,             // 漫畫總數
    searchQuery: "",      // 搜尋關鍵字
    sort: "name",         // 排序欄位（name / date_modified / file_count / random）
    order: "asc",         // 排序方向
    randomSeed: null,     // 隨機排序種子（sort=random 時產生，切換時重置）
    bookmarkFilter: false,// 書籤過濾
    theme: "dark",        // 主題名稱
    mangaItems: [],       // 當前頁漫畫資料
    loading: false,       // 載入中標記
    lightboxManga: null,  // 燈箱漫畫
    searchTimer: null,    // 搜尋防抖計時器
    perPage: 28,          // 每頁漫畫數量

    // 預覽頁狀態
    previewManga: null,
    previewPages: [],
    previewThumbPage: 0,
    PREVIEW_THUMBS_PER_PAGE: 21,  // 7×3 網格

    // 閱讀器狀態
    readerManga: null,
    readerSourceManga: null,  // 記錄閱讀器來源（返回預覽頁用，v1.4.1）
    readerPages: [],
    readerPageIndex: 0,
    readerMode: "page",   // "page" | "scroll"
    readerZoom: 1.0,
    readerPanX: 0,
    readerPanY: 0,
    readerDragging: false,
    // ...
};
```

---

## API 通訊層

```javascript
async function apiCall(endpoint, options = {})
```

- 自動前綴 `/api`
- 僅在攜帶 body 時設定 `Content-Type: application/json`
- 避免無 body 的 POST/PUT 觸發 CORS preflight
- 統一的錯誤處理與 Toast 通知
- 204/無 JSON 回應時回傳 null

---

## 核心功能模組

### 資料載入
- `loadManga(page)` — 從後端載入漫畫清單，支援分頁/搜尋/排序/書籤過濾
- 防重複請求（`state.loading` 鎖）
- 自動修正超出範圍的頁碼

### 網格渲染
- `renderGrid()` — 使用 DocumentFragment 批次插入 DOM
- `createMangaCard(manga, index)` — 建立單一卡片（封面 + 資訊 + 書籤圖示 + 壓縮檔/PDF 徽章）
- 無封面漫畫顯示特殊樣式（虛線邊框 + 新增封面提示）

### 延遲載入（Intersection Observer）
- `imageObserver` — 監控 `data-src` 屬性，進入可視區域才載入
- rootMargin: 200px（提前載入）
- `gridMutationObserver` — 自動觀測新增的圖片
- `stripObserver` — 長條閱讀模式的頁面延遲載入觀察器（rootMargin 800px、前 5 頁 eager-load）。
  `buildScrollStrip()` 重建前與 `closeReader()` 關閉時都會 `disconnect()`；**修正於 v0.7.6**，
  原本每次重建都留下一個未釋放的觀察器（切換閱讀模式反覆操作會持續累積）

### 搜尋（300ms 防抖）
- `handleSearchInput()` — 防抖計時器，等待使用者停止輸入
- `clearSearch()` — ESC 清除搜尋

### 分頁 / 排序 / 書籤過濾
- `goToPage()` / `updateSort()` / `toggleOrder()` / `toggleBookmarkFilter()`
- 變更時自動回到第一頁
- **頁碼快速跳轉（v0.7.2）**：`#page-current` 為可輸入的頁碼框，輸入數字按 Enter（或失焦）即跳轉（`handlePageInputCommit()`），超出範圍自動夾取；快捷鍵在輸入框聚焦時不觸發（`handleKeyboardShortcuts()` 的 `isInput` 防衛）
- **隨機排序（v0.6.0）**：`updateSort()` 切到 `random` 時以 `newRandomSeed()` 產生新種子（每次打開順序不同），翻頁沿用同一種子維持順序穩定；`loadManga()` 在 `sort=random` 時附加 `random_seed` 參數；`toggleOrder()` 在隨機模式下直接忽略，`order-toggle` 按鈕由 `syncOrderToggle()` 設為 `disabled`

### 主題管理
- `applyTheme(themeName)` — 切換 `body` class，持久化到後端

### 設定同步
- `loadSettings()` — 從後端載入主題/排序/per_page/頁碼
- `checkExistingScan()` — 應用重啟時檢查後端是否已有掃描結果（含重試機制，最多 5 次）

### 燈箱
- `openLightbox(manga)` / `closeLightbox()`
- 區分資料夾/壓縮檔圖示與按鈕文字
- **下一話按鈕（v0.6.1）**：`openLightbox()` 時呼叫 `NextEpisode.check(manga)` 向後端查詢 `/api/manga/{id}/next-episode`；有推薦才顯示 `#lightbox-next-episode` 按鈕（title 為候選名稱），點擊後關閉燈箱並開啟候選

### 封面新增對話框
- `openCoverUploadModal(manga)` — 同時處理「新增封面」與「更換封面」
- `handleCoverFileSelected()` — 驗證檔案類型（圖片）與大小（≤20MB）
- `confirmCoverUpload()` — FormData 上傳

---

## 事件綁定與快速鍵

### 鍵盤快捷鍵

| 快捷鍵 | 功能 |
|--------|------|
| `ESC` | 依序關閉：閱讀器 → 預覽頁 → 燈箱 → 封面模態框 → 設定 |
| `右鍵` | 與 ESC 行為完全一致（阻止瀏覽器原生右鍵選單） |
| `←` / `→` | 閱讀器翻頁/捲動，否則分頁切換 |
| `Home` / `End` | 閱讀器第一/最後頁，否則分頁第一/最後 |
| `Ctrl+F` | 聚焦搜尋框 |
| `Ctrl+R` | 重新掃描 |
| `Ctrl+Shift+O` | 更換漫畫目錄 |
| `Alt` | 閱讀器開啟時阻止預設行為（防止 Windows 選單列搶焦點） |

### beforeunload
```javascript
window.addEventListener("beforeunload", () => {
    apiCall("/settings", { method: "PUT", body: JSON.stringify({
        last_page, theme, sort, order, per_page
    })});
});
```

## 自繪標題列 — titlebar.js（v0.7.7）

`frontend/js/titlebar.js` 是遵循 J1 慣例的獨立模組。桌面模式以 pywebview 的
`frameless` 視窗執行，原生標題列被隱藏，改由 `index.html` 的 `#custom-titlebar` 提供：

```
┌────────────────────────────────────────────────────────────┐
│ [logo] SC-Viewer                     ─        □/❐        ✕ │  ← #custom-titlebar（32px）
├────────────────────────────────────────────────────────────┤
│ [大 logo] SC-Viewer  搜索框 …                                │  ← #app-header
```

- **拖曳區**：`.titlebar-drag` 帶 `.pywebview-drag-region`，由 pywebview 內建邏輯處理拖曳
  （`easy_drag=False`，所以視窗其他區域不會被誤拖）
- **視窗按鈕**：`#titlebar-min` / `#titlebar-max` / `#titlebar-close` → `window.pywebview.api.*`
- **瀏覽器模式**：沒有 `window.pywebview` 時整條標題列維持 `hidden`，由瀏覽器自己的外框負責
- **版面**：標題列為 `position: sticky; top: 0`，出現時在 `<body>` 加上 `has-titlebar`，
  `#app-header` 的 `top` 隨之改為 `--titlebar-height`，捲動時兩層不會互相遮蓋

### 狀態與校正

- `renderState()` 依 `is_maximized()` 切換圖示（`.titlebar-icon-max` / `.titlebar-icon-restore`）
  與提示文字（`titlebar.maximize` / `titlebar.restore`，三語皆有）
- `calibrate()` 在載入後與每次最大化後呼叫 `viewport_ready(innerWidth, innerHeight)`，
  修正 Windows 無邊框視窗「內容區比要求尺寸小」的落差（見 [桌面進入點](08-run-entry.md)）
- 雙擊拖曳區＝切換最大化（與原生標題列一致）

### 生命週期

- 初始化時機：`window.pywebview` 已存在則直接初始化，否則等 `pywebviewready`（只綁一次）
- 沒有 Observer／計時器，只有按鈕事件與 `setTimeout` 校正輪次（上限兩輪，不累積）

---

## 下一話推薦 — next-episode.js（v0.6.1）

`frontend/js/next-episode.js` 是遵循 J1 慣例的獨立模組，負責兩處「下一話」入口：

1. **燈箱按鈕**（`#lightbox-next-episode`）：開啟燈箱時查詢，有推薦才顯示
2. **閱讀器底部橫幅**（`#reader-next-banner`）：翻到最後一頁時顯示
   （⚠ 橫幅為初步呈現方式，後期可能改為 Toast 等，修改範圍僅限本模組與 index.html 橫幅區塊）

### 模組結構

- **IIFE 包裝**：內部狀態與方法封裝在立即執行函數內，僅以 `window.NextEpisode` 暴露公開方法
- **依賴注入**：`NextEpisode.init({ apiCall, tt, closeLightbox, openMangaPreview, closeReader })` 由 `app.js` 在 `bindEvents()` 傳入，不直接依賴 app.js 全域符號
- **錯誤隔離**：API 查詢失敗僅隱藏按鈕/橫幅，不干擾使用者
- **去重查詢**：閱讀器同一本漫畫只查詢一次（`readerCheckedMangaId` 標記），關閉閱讀器時重置

### 公開方法

| 方法 | 說明 |
|------|------|
| `init(deps)` | 快取燈箱按鈕與閱讀器橫幅 DOM 並綁定點擊事件（null guard） |
| `check(manga)` | 燈箱開啟時查詢；有推薦則顯示按鈕並以候選名稱設 title |
| `onReaderPageChange(manga, current, total)` | 閱讀器翻頁時呼叫；最後一頁顯示橫幅（文字 `reader.next_episode_banner`），其他頁隱藏。長條模式由 `updateScrollIndicator()` 捲到底部（30px 容差）時觸發 |
| `hideReaderBanner()` | 關閉閱讀器時隱藏橫幅並重置查詢狀態 |

### 與後端對應

比對邏輯（解析/匹配/評分）完全在 `backend/next_episode.py`（純 Python），前端僅負責顯示與跳轉。

---

## 標籤系統 — tags.js（v1.5）

`frontend/js/tags.js` 是遵循 J1 慣例的獨立模組，負責標籤定義管理與漫畫標籤渲染。

### 模組結構

- **IIFE 包裝**：所有內部狀態與方法封裝在立即執行函數（IIFE）內，避免全域汙染
- **公開 API**：透過 `window.Tags` 暴露公共方法
- **延遲 DOM 初始化**：`_ensureDom()` 在首次存取時填充 DOM 參考快取

### 公開方法

| 方法 | 說明 |
|------|------|
| `initSettingsPanel()` | 初始化設定面板中標籤管理 UI（渲染列表、綁定 CRUD 事件） |
| `refreshAfterFolderScan()` | 掃描後重新載入定義並重建篩選 popup |
| `renderMangaTags(mangaId, containerEl)` | 在指定容器渲染漫畫的標籤徽章（含手動標籤 + 自動標籤） |
| `_buildComboBox(mangaId)` | 在預覽頁構建 combobox 下拉選單（過濾已選 + 搜尋） |
| `_buildFilterPopup()` | 構建 Header 標籤過濾 popup（多選 + 搜尋 + 就地更新） |
| `getSelectedTagIds()` | 取得目前 Header 過濾選中的 tag_id 陣列 |
| `loadDefinitions()` | 從後端載入所有標籤定義 |
| `addTagToManga(mangaId, tagId)` | 為漫畫新增標籤 |

### Header 多標籤過濾機制

- 漏斗按鈕點擊 → `toggleFilterPopup()` 展開/折疊 popup
- popup 內含搜尋框，實時過濾列表項目
- 勾選/取消標籤僅就地更新該項目的 UI（check 符號 + selected 類別），不重建整個列表
- 選中數量以紅色圓形 badge 顯示在漏斗按鈕右上角
- `_onTagFilterChanged` → 通知 app.js 更新 `state.tagFilter` 並重新載入漫畫
- 點擊 popup 外部自動關閉

### 預覽頁標籤交互

- 手動標籤以 `tag-badge removable` 渲染，附 `×` 移除按鈕
- 自動標籤以 `tag-badge auto-tag` 渲染（虛線邊框），不可移除
- 點擊 badge → 導回首頁依照該標籤過濾（`_navigateToFilter()`）
- combobox 輸入框聚焦 → 展開下拉選單，自動過濾已加入的標籤
- 選中標籤 → 立即呼叫 API 標記漫畫，刷新徽章列表

### 設定面板標籤管理

- 僅顯示 `is_auto: false` 的使用者自訂標籤
- 支援內聯編輯（點擊 ✎ → 替換為 input + ✓ / ✕）
- 支援刪除（直接呼叫 DELETE API，無二次確認）
- 管理區超過 4 行時啟用 auto-scroll
- 匯入/匯出透過瀏覽器原生下載/上傳機制

### 與 app.js 的整合點

- `loadManga()` — 載入漫畫後呼叫 `refreshAfterFolderScan()` 更新定義
- `openMangaPreview()` — 呼叫 `renderMangaTags()` + `_buildComboBox()`
- `openSettingsModal()` — 呼叫 `initSettingsPanel()`
- `bindEvents()` — 設定 `window._onTagFilterChanged` 和 `window._onTagNavigateToFilter` 回調
- `rescanFolder()` / `selectAndScanFolder()` / `handleRenameSubmit()` / `handleDeleteConfirm()` — 掃描後呼叫 `refreshAfterFolderScan()`

---

## 載入模組 — loading.js（v1.5.2）

`frontend/js/loading.js` 是遵循 J1 慣例的獨立模組，負責區域性載入覆蓋層的控制。

### API

```js
window.Loading = {
    show(el), hide(el),       // 泛用顯示/隱藏
    showGrid(), hideGrid(),   // 封面牆載入覆蓋層
    showReader(), hideReader(), // 閱讀器翻頁覆蓋層
    showLightbox(), hideLightbox(), // 燈箱圖片載入覆蓋層
    showPreview(), hidePreview(), // 預覽頁縮圖區載入覆蓋層
};
```

### 覆蓋層位置

| 覆蓋層 | 目標元素 | 觸發場景 |
|--------|---------|---------|
| `#grid-loading-overlay` | `#manga-grid` 內部 | 翻頁、排序、搜尋、標籤過濾 (API 請求中) |
| `#reader-loading-overlay` | `#reader-viewport` 內部 | 閱讀器翻頁 (圖片載入中) |
| `#lightbox-loading-overlay` | `.lightbox-image-wrapper` 內部 | 燈箱封面圖片載入中 |
| `#preview-pages-loading` | `.preview-pages-section` 內部 | 預覽頁取得頁面列表時 |

### 設計決策
- 使用**靜態 DOM 元素**（預先在 HTML 中定義），僅透過 `display` 切換，避免重複建立/銷毀
- 封面牆載入僅在網格已有內容時顯示（`state.mangaItems.length > 0 && grid 可見`），避免初始載入時閃爍
- 閱讀器覆蓋層使用半透明黑底（`rgba(0,0,0,0.88)`），取代舊有的圖片透明度降低做法

---

## 右鍵選單模組 — context-menu.js（v1.5.3）

`frontend/js/context-menu.js` 是遵循 J1 慣例的獨立模組，在漫畫卡片上提供自訂右鍵操作選單。

### 模組結構

- **IIFE 包裝**：暴露 `window.ContextMenu` API
- **延遲選單初始化**：`_ensureMenu()` 在首次呼叫 `show()` 時才查詢 DOM

### 公開方法

| 方法 | 說明 |
|------|------|
| `init(callbacks)` | 初始化選單事件，傳入 `{ onRename, onCoverChange, onDelete }` 回調 |
| `show(mangaId, x, y)` | 在指定座標顯示選單，自動貼齊視窗邊界 |
| `hide()` | 隱藏選單，清除當前漫畫 ID |

### 選單關閉行為

- 點擊選單外部區域
- ESC 鍵
- 頁面捲動（`scroll` 事件，capture 模式防止位置錯位）

### 與 app.js 的整合

```javascript
// initApp() 中初始化
ContextMenu.init({
    onRename: (mangaId) => { /* openRenameModal */ },
    onCoverChange: (mangaId) => { /* openCoverUploadModal */ },
    onDelete: (mangaId) => { /* handleDeleteManga */ },
});

// createMangaCard() 中綁定右鍵事件
card.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    ContextMenu.show(manga.id, e.clientX, e.clientY);
});
```

---

## 重新命名與刪除對話框（v1.5.3）

### 重新命名對話框

- 複用 `cover-upload-modal` CSS 類別
- 輸入框預填目前名稱、自動 focus + select
- Enter 提交 / ESC 取消
- 提交後自動觸發 `loadManga(1)` + 標籤刷新

### 刪除確認對話框

- 自訂模態框（非瀏覽器 `confirm()`），與其他模態框風格一致
- 顯示漫畫名稱，紅色危險按鈕
- ESC / 右鍵 / 點擊背景均可關閉
- 刪除完成後自動觸發 `loadManga(1)` + 標籤刷新

### 輔助函式 `findMangaById(mangaId)`

```javascript
function findMangaById(mangaId) {
    // 依序搜尋：state.mangaItems → state.lightboxManga → state.previewManga
}
```

用於 ContextMenu 回調中根據 ID 定位漫畫物件（右鍵選單僅傳遞 ID 不傳遞完整物件）。

---

## 背景恢復輪詢機制（v1.5.4）

### 流程

```
initApp() → loadSettings() → checkExistingScan()
  ├── 後端已就緒 → loadManga(1)
  ├── scan_state === "restoring" → showRestore() + startRestorePolling()
  └── 輪詢偵測到 idle → stopRestorePolling() → loadManga(1)
```

### loadManga 中的狀態檢查

```javascript
if (data.status === "restoring") {
    Loading.showRestore();
    startRestorePolling();
    return;
}
```

### 輪詢生命週期管理（遵守 J3）

```javascript
let _restorePollTimer = null;
const RESTORE_POLL_INTERVAL_MS = 1500;

function startRestorePolling() {
    stopRestorePolling();  // 先清除舊計時器
    _restorePollTimer = setInterval(async () => {
        const status = await apiCall("/status");
        if (status.scan_state === "idle") {
            stopRestorePolling();
            Loading.hideRestore();
            await loadManga(1);
        }
    }, RESTORE_POLL_INTERVAL_MS);
}
```

### 輪詢中斷時機

- `beforeunload`：視窗關閉前釋放計時器
- `selectAndScanFolder()` / `rescanFolder()`：使用者手動觸發掃描時中斷

### Loading.js 擴充

```javascript
showRestore: function () { _show("restore-indicator"); },
hideRestore: function () { _hide("restore-indicator"); },
```

---

## 國際化模組 — i18n.js（v0.5.4-alpha）

`frontend/js/i18n.js` 是遵循 J1 慣例的獨立 IIFE 模組，提供多語言支援。

### 支援語言

| 代碼 | 語言 | 語言包路徑 |
|------|------|-----------|
| `zh-TW` | 繁體中文 | `frontend/lang/zh-TW.json` |
| `zh-CN` | 簡體中文 | `frontend/lang/zh-CN.json` |
| `en` | English | `frontend/lang/en.json` |

### 公開 API

```javascript
window.I18n = {
    load: async function(lang),   // 載入語言包（含 DOM 更新）
    t: function(key, params),     // 翻譯，找不到回傳 null（非 raw key）
    getLang: function(),          // 目前語言代碼
    applyToDOM: function(),       // 掃描 [data-i18n] 替換 DOM（僅在有翻譯時）
};
```

### JS 動態文字整合

`app.js` 與 `tags.js` 均使用 `_tt(key, params, fallback)` 輔助函式包裝：

```javascript
function _tt(key, params, fallback) {
    if (window.I18n && typeof window.I18n.t === "function") {
        var v = window.I18n.t(key, params);
        if (v !== null) return v;
    }
    return fallback || key;
}
```

- `t()` 找不到 key 時回傳 `null`，`_tt()` 退回使用 fallback（原始中文）
- 確保語言檔載入失敗時 UI 不會顯示 raw key
- **189 個 key** 覆蓋所有 user-visible 文字（settings、header、grid、lightbox、reader、modals、toast、tags）

### 語言偵測流程

後端啟動時透過 `locale.getdefaultlocale()` 自動偵測 OS 語言，寫入 `user_config/settings.json`。
前端載入設定後以 `I18n.load()` 載入對應語言包，用戶可在設定面板手動切換。

---

## 相關文檔

- [後端 API](02-backend-api.md) — API 端點
- [漫畫閱讀器](07-reader.md) — 閱讀器與預覽頁詳細設計
- [已知陷阱](09-pitfalls.md) — 前端 null guard 策略
