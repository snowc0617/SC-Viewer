# 前端架構

> `frontend/` — 純 Vanilla JavaScript，無外部依賴。使用 Intersection Observer 實現延遲載入，CSS 變數實現多主題。

## HTML 結構 (`index.html`)

```
<body>
  ├── <header> #app-header（v0.7.19 單層融合式頂欄，54px；v0.7.30 改為滿版全寬，桌面模式左右緊貼視窗邊緣）
  │   ├── .header-left（品牌與桌面拖曳區 .titlebar-drag、整合目錄切換與計數 #btn-change-folder、書架切換鈕 #btn-bookshelf）
  │   ├── .header-center（整合式搜尋膠囊：搜尋框、清除鈕、Ctrl F 提示、篩選開關 #btn-tag-filter）
  │   └── .header-right（彈性拖曳區、Ghost Icon：書籤／隨機／更多選單⋯（重掃・日誌）／設定、桌面視窗三鍵 #custom-titlebar）
  ├── <section> #filter-panel（頂部全寬可折疊篩選面板，對齊 --container-max）
  ├── #active-filter-bar（已啟用篩選條件列）
  ├── <main> #app-main
  │   ├── #view-bar（視圖微條：摘要、自訂排序選單、升降冪、三檔封面密度切換）
  │   ├── #empty-state（無目錄時顯示）
  │   ├── #manga-grid（海報級 CSS Grid 封面牆）
  │   │   └── #grid-loading-overlay（v1.5.2）
  │   ├── #restore-indicator（背景恢復中提示，含書架抽出動畫與掃描進度條）
  │   └── #loading-indicator（掃描中，含書架抽出動畫與掃描進度條）
  ├── <footer> #app-footer（輕量浮動分頁膠囊，全 Lucide SVG）
  ├── #manga-preview（統一雙欄漫畫詳情頁，z-index: 1500，合併原 Lightbox + Preview）
  │   └── #preview-pages-loading
  ├── #lightbox（純封面大圖賞析燈箱，z-index: 1650，由詳情頁點封面開啟）
  │   └── #lightbox-loading-overlay
  ├── #cover-upload-modal / #settings-modal / #logs-modal / #rename-modal / #delete-modal / #cache-clear-modal / #app-reset-modal / #bookshelf-modal / #bookshelf-delete-modal / #shelf-assign-modal（緊湊桌面對話框，z-index: 1700）
  ├── #reader（漫畫閱讀器，z-index: 2000）
  │   └── #reader-loading-overlay
  ├── #toast-container（通知提示，z-index: 2400）
  └── #context-menu（右鍵選單，z-index: 2500）
```

### Z-index 分層
| 層級 | 元素 |
|------|------|
| 200 | 單層融合頂欄 `#app-header`（sticky） |
| 400 | 頂欄／視圖／詳情彈出選單（`.popover-menu`） |
| 1500 | 統一雙欄漫畫詳情頁 `#manga-preview` |
| 1650 | 純封面大圖賞析燈箱 `#lightbox`（浮於詳情頁之上） |
| 1700 | 設定、日誌、封面、改名、刪除、清快取、重置、網頁目錄選擇器對話框 |
| 2000 | 漫畫閱讀器 `#reader` |
| 2200 | 登入驗證對話框 `#auth-login-modal`（啟用 `SCVIEWER_AUTH_PASS` 時顯示，不可略過） |
| 2400 | Toast 通知 |
| 2500 | 右鍵選單 `#context-menu` |

---

## CSS 主題系統 (`style.css`)

6 種主題，以 CSS 自訂屬性實現切換（v0.7.18 移除森林新增黑曜石；v0.7.22 移除黑白漫畫新增稜鏡）：

| 主題 | Class | 主色調 | 特色 |
|------|-------|--------|------|
| 深色（預設） | `theme-dark` | 中性石墨灰 `#101012` + 番茄紅 `#e5533a` | 底色不帶藍色偏，讓封面成為畫面主角 |
| 淺色 | `theme-light` | 中性白 `#f6f6f8` + 藍 `#3b5bdb` | 清爽明亮，邊框淡化 |
| 復古 | `theme-sepia` | 米白紙 `#f3ede2` + 赤陶 `#b5542c` | 紙本閱讀感，降低彩度 |
| 午夜藍 | `theme-midnight` | 墨水藍 `#0b0f19` + 長春花藍 `#6878f0` | 深夜模式 |
| **黑曜石效果** | `theme-obsidian` | **近純黑 `#07070a` + 紫晶 `#8b5cf6`** | **紫／青光暈背景、霧面玻璃浮層、卡片 hover 反光掃過** |
| **稜鏡** | `theme-prism` | **冰透白 `#eef2f8` + 光譜藍紫 `#5268f7`** | **極克制清透水晶，對應黑曜石的淺色光學材質主題** |

- 主題清單集中在 `app.js` 的 `AVAILABLE_THEMES` / `DEFAULT_THEME` 常數；`applyTheme()` 收到未知名稱（例如舊設定檔的 `forest`、`mono`）會回退為 `dark` 並寫回設定。新增主題需同步 `style.css`、`index.html` 的 `#theme-select` 與色塊按鈕，以及三語 `settings.theme_*` 翻譯鍵。
- **視覺原則（v0.7.18）**：陰影只用中性黑（不發彩色光暈）；卡片 hover 只保留「上浮 3px＋陰影加深」，不再疊加強調色邊框與封面放大；`.icon-btn` / `.btn-primary` hover 不再縮放或位移；強調色保留給 `.active` 狀態與主要按鈕。

### 黑曜石主題特色（v0.7.18）

配色變數在「主題 5」區塊，質感規則集中在 `style.css` 末尾的「黑曜石主題特效」區段：

- **背景**：`body` 疊三層極淡的 `radial-gradient`（紫／青），`background-attachment: fixed`
- **玻璃浮層**：Header、Footer、篩選面板、模態框、預覽頁、右鍵選單、Toast 使用 `backdrop-filter: blur() saturate()` + 頂部 1px 內陰影高光
- **卡片反光**：`.manga-card::after` 斜向高光帶，hover 時 `translateX(-120% → 120%)` 掃過一次；`prefers-reduced-motion` 時關閉。為此 `.manga-card` 新增 `position: relative`
- **效能限制**：封面卡片**不使用** `backdrop-filter`（一頁 28 張同時模糊會拖慢捲動），只用漸層底色模擬玻璃
- **主要按鈕**：紫晶漸層 + 內陰影光澤

### 稜鏡主題特色（v0.7.22）

配色變數在「主題 6」區塊，光學質感規則集中在 `style.css` 末尾的「14. 稜鏡主題專屬特效 (`theme-prism`)」區段，採**極克制清透水晶**路線，與暗色的「黑曜石」成對互補：

- **背景**：冰透珍珠白 `#eef2f8` 疊四向極淡 `radial-gradient`（青／紫／粉／薄荷，透明度 6%～9%），`background-attachment: fixed`，不干擾彩色漫畫封面
- **高透水晶浮層**：Header、篩選面板、已啟用篩選列、模態框、詳情頁、彈出選單、右鍵選單、分頁膠囊與 Toast 使用 `backdrop-filter: blur() saturate()` ＋ 頂部純白內高光線；Header 底緣與模態框頂緣帶一條 1px～1.5px 極淡光譜折射線
- **卡片 hover 折射與掃光**：維持不對封面卡片套用 `backdrop-filter`（顧及捲動效能）；hover 時 `.card-cover-wrapper::before` 滑過一道極淡青／白／粉虹彩掃光（`prefers-reduced-motion` 時停用），`.card-cover-wrapper::after` 以 CSS `mask-composite: exclude` 浮現 1.5px 極克制光譜折射環
- **主要按鈕**：藍紫水晶漸層＋頂緣內高光與柔和投影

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

/* 深色 / 午夜藍 / 黑曜石：渲染成淺灰（約 #c7c7c7），v0.7.18 起不再用純白 invert(1) */
body.theme-dark .icon-svg,
body.theme-midnight .icon-svg,
body.theme-obsidian .icon-svg {
    filter: brightness(0) invert(0.78);
}
```

| 主題 | `--icon-color` | filter 覆蓋 |
|------|---------------|-------------|
| 深色（預設） | `#a1a1aa` | `brightness(0) invert(0.78)` → 淺灰 |
| 淺色 | `#52525b` | 無 |
| 復古 | `#685947` | 無 |
| 午夜藍 | `#8d9ab5` | `brightness(0) invert(0.78)` → 淺灰 |
| 黑曜石效果 | `#a2a0b6` | `brightness(0) invert(0.78)` → 淺灰 |
| **稜鏡** | `#4e566d` | 無（淺色系高對比冷灰藍） |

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

    // 註：閱讀器運行時狀態與 6 項偏好已全數抽離至 reader.js / reader-prefs.js / reader-interaction.js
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
- 內建 `AbortController` 逾時保護（預設 `DEFAULT_API_TIMEOUT_MS = 20000`、長任務可覆寫 `options.timeoutMs`，`<= 0` 停用逾時），並支援外部 `options.signal` 轉發；逾時計時器與監聽器一律於 `finally` 釋放（遵守 J3）
- 統一的錯誤處理與 Toast 通知（區分逾時與主動取消）
- 204/無 JSON 回應時回傳 null

---

## 核心功能模組

### 資料載入
- `loadManga(page)` — 從後端載入漫畫清單，支援分頁/搜尋/排序/書籤過濾
- 防重複請求（`state.loading` 鎖）
- 自動修正超出範圍的頁碼

### 網格渲染
- `renderGrid()` — 使用 DocumentFragment 批次插入 DOM
- `createMangaCard(manga, index)` — 建立單一卡片（封面 + 資訊 + 書籤圖示 + 壓縮檔/PDF 徽章 + 標題特殊標示徽章）
- 無封面漫畫顯示特殊樣式（虛線邊框 + 新增封面提示）
- **標題特殊標示徽章（`card-badges.js`，v0.7.17）**：獨立 IIFE 模組（`window.CardBadges`），於 `createMangaCard()` 建立 `.card-meta` 時偵測漫畫標題中的 8 種常見術語，依優先順序（`全彩` → `無修` → `合集` → `去碼` → `試閱` → `DL版` → `特典` → `單行本`）在 `.card-badges`（檔案格式徽章／頁數旁）渲染對應標示：
  - **全彩**（`.card-badge-full-color`）：`全彩`、`彩色版`、`カラー版`、`フルカラー`、`オールカラー`、`Full Color`
  - **無修**（`.card-badge-uncensored`）：`無修正`、`无修正`、`無修`、`无修`、`無碼`、`无码`、`步兵`、`Uncensored`
  - **合集**（`.card-badge-collection`）：`完全版`、`合集`、`合輯`、`總集篇`、`精選集` 等
  - **去碼**（`.card-badge-decensored`）：`去碼`、`去码`、`解碼`、`解码`、`Decensored`
  - **試閱**（`.card-badge-sample`）：`試閱`、`試讀`、`預覽`、`Sample`、`Preview` 等
  - **DL版**（`.card-badge-dl`）：`DL版`、`デジタル版`、`電子版`、`Digital` 等
  - **特典**（`.card-badge-bonus`）：`特典`、`特別收錄`、`特別収録`、`限定版` 等
  - **單行本**（`.card-badge-tankobon`）：`單行本`、`单行本`、`単行本`
  - **單行防變形與 `+N` 摺疊**：`.card-badges` 採 `flex-wrap: nowrap; overflow: hidden;`，有 ZIP/PDF 格式徽章時最多顯示 2 個特殊徽章、資料夾漫畫最多顯示 3 個，超出時以 `.card-badge-more`（`+N`）摺疊並在 tooltip 列出其餘完整項目；支援 `data-i18n` 三語即時切換
  - **配色（v0.7.18 起）**：所有 `.card-special-badge` 統一為中性低調樣式（`color-mix()` 以 `--text-primary` 調半透明底），只有「全彩」「無修」帶強調色（`--accent` 16% 底＋`--accent-hover` 字），自動適配全部六種主題。舊版「8 色彩虹＋淺色／復古專用覆寫」已移除

### 延遲載入（Intersection Observer）
- `imageObserver` — 監控 `data-src` 屬性，進入可視區域才載入
- rootMargin: 200px（提前載入）
- `gridMutationObserver` — 自動觀測新增的圖片
- `stripObserver` — 長條閱讀模式的頁面延遲載入觀察器（v0.7.25 起採動態垂直邊界 `Math.max(2800, 3 × viewportHeight) px 0px`、前 6 頁 eager-load，並搭配 `ReaderPreloader.preloadStripAround()` 前瞻預讀）。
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

### 統一漫畫詳情頁與純大圖燈箱（v0.7.19；v0.9.1-alpha 競態加固）
- `openMangaPreview(manga)` / `closeMangaPreview()` — 點擊封面卡片或隨機鈕直接開啟雙欄詳情頁，整合閱讀模式（雙頁／單頁／長條）、書籤、開啟資料夾／壓縮檔／PDF、`⋯` 更多管理選單（更換封面／修改標題／刪除）、正式化標籤區、下一話推薦卡片（`#preview-next-episode`）與頁面縮圖總覽；開啟時先呼叫 `Motion.abort()`、中止前一個 `/pages` 請求、推進單調序號 `previewLoadSeq` 並立即清空舊頁面與標籤容器，回應回來前再次核對序號與漫畫 ID，避免慢速回應或延遲退場回呼錯亂狀態
- `openLightbox(manga)` / `closeLightbox()` — 精簡為純封面大圖賞析，僅在詳情頁點擊左側封面時開啟（`z-index: 1650` 浮於詳情頁之上，點擊任意處／ESC／右鍵關閉即回到詳情頁），同樣具備 `Motion.abort()` 與 `lightboxLoadSeq` 競態防護

### 介面外殼互動模組 — ui-shell.js（v0.7.19）
- 獨立 IIFE 模組（`window.UiShell`），透過 `UiShell.init({ onSortChange, onThemeChange })` 注入依賴
- 負責頂欄更多選單（`#more-menu`）、視圖微條自訂排序選單（`#sort-menu`）、詳情頁更多管理選單（`#preview-more-menu`）的開關與外部點擊／捲動／ESC 收合
- 負責三檔封面密度切換（`compact: 148px` / `normal: 186px` / `large: 238px`，更新 `--card-min-w`）與設定頁主題色塊選擇器同步
- 負責設定對話框可折疊分類（6 個頂層 `<details class="settings-group">`，預設收合、非互斥可多開，搭配 CSS `::details-content` ＋ `interpolate-size` 平滑展開動畫）的頂部「全部展開／全部收合」按鈕（`#settings-toggle-all`，優先採原生 Invoker Commands `command="--toggle-all"` 並提供 `click` 降級，監聽頂層 `toggle` 同步 `aria-expanded`）

### 封面新增／內頁挑選對話框 — cover-picker.js（v0.7.20）
- `openCoverUploadModal(manga)` — 同時處理「新增封面」與「更換封面」，開啟後由獨立模組 `frontend/js/cover-picker.js`（`window.CoverPicker`）載入該漫畫內頁縮圖（5×3 分頁，每頁 15 張）
- 點擊縮圖選中該頁、雙擊立即套用，呼叫 `POST /api/manga/{id}/cover-from-page`；資料夾、壓縮檔與 PDF 皆支援
- 左下角保留「從本機選擇圖片」作為次要選項（走原本 `pick-cover-file` / FormData 上傳流程），套用成功後附加 `_coverRev` 時間戳避開瀏覽器快取並即時刷新封面牆與詳情頁封面

---

## 事件綁定與快速鍵

### 鍵盤快捷鍵

| 快捷鍵 | 功能 |
|--------|------|
| `ESC` | 依 z-index 由高到低一次只關最上層（v0.7.13 / v0.7.28）：閱讀器 → 對話框（封面／改名／刪除／重置／清快取／日誌／設定）→ 純大圖燈箱 → 詳情頁 → 彈出選單 → 篩選面板 |
| `右鍵` | 與 ESC 行為完全一致（阻止瀏覽器原生右鍵選單） |
| `←` / `→` | 閱讀器翻頁/捲動，否則分頁切換 |
| `Home` / `End` | 閱讀器第一/最後頁，否則分頁第一/最後 |
| `+` / `-` / `0` | 閱讀器放大／縮小／重設為 100%（支援 `Ctrl`/`Cmd` 組合與小鍵盤，v0.7.26） |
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

## 自繪標題列 — titlebar.js（v0.7.7 / v0.7.29）

`frontend/js/titlebar.js` 是遵循 J1 慣例的獨立模組。桌面模式下原生標題列已隱藏，
視窗三鍵融合在單層頂欄 `#app-header` 最右側的 `#custom-titlebar`：

- **Windows 原生拖曳與貼齊列（v0.7.29）**：偵測 `has_native_drag() === true` 後，於 `#app-header`
  非互動區域（品牌區、彈性留白與頂欄背景，排除按鈕、搜尋框、彈出選單與三鍵）按下左鍵並移動達
  `DRAG_THRESHOLD_PX`（3px）時呼叫 `window.pywebview.api.start_drag()`，交由 Win32 原生
  `WM_NCLBUTTONDOWN(HTCAPTION)` 拖曳，支援 Win11 頂端貼齊列、Aero Snap 與拖曳取消最大化。
- **非最大化頂緣縮放**：視窗未最大化時，頂欄最上方 `TOP_RESIZE_EDGE_PX`（5px）顯示對應縮放游標，
  按下即呼叫 `start_resize("top" | "top-left" | "top-right")`（左／右／下三邊由 DWM 原生處理）。
- **非 Windows 平台**：沿用 `.pywebview-drag-region` 與 `viewport_ready()` 外框補償。
- **視窗按鈕**：`#titlebar-min` / `#titlebar-max` / `#titlebar-close` → `window.pywebview.api.*`
- **瀏覽器模式**：沒有 `window.pywebview` 時 `#custom-titlebar` 維持 `hidden`，由瀏覽器外框負責。

### 狀態與同步

- `renderState()` 依 `is_maximized()` 切換圖示（`.titlebar-icon-max` / `.titlebar-icon-restore`）
  與提示文字（`titlebar.maximize` / `titlebar.restore`，三語皆有）。
- 監聽 `window` 的 `resize` 事件（80ms 防抖）呼叫 `syncState()`，確保使用者透過 Win11 貼齊列、
  Aero Snap、拖曳取消最大化或 `Win+方向鍵` 改變視窗狀態後，最大化／還原按鈕圖示即時同步。
- 雙擊 `#app-header` 非互動區域＝切換最大化（與原生標題列一致）。

### 生命週期

- 初始化時機：`window.pywebview` 已存在則直接初始化，否則等 `pywebviewready`（只綁一次）。
- 拖曳門檻監聽器由 `clearPendingDrag()` 統一於觸發拖曳、`mouseup` 或 `blur` 時解除綁定（J3），不殘留。

---

## 下一話推薦 — next-episode.js（v0.6.1 / v0.7.19）

`frontend/js/next-episode.js` 是遵循 J1 慣例的獨立模組，負責兩處「下一話」入口：

1. **詳情頁推薦卡片**（`#preview-next-episode`）：開啟統一雙欄詳情頁時查詢，有推薦才顯示（v0.7.19 自原燈箱按鈕整合移入）
2. **閱讀器底部橫幅**（`#reader-next-banner`）：翻到最後一頁時顯示
   （⚠ 橫幅為初步呈現方式，後期可能改為 Toast 等，修改範圍僅限本模組與 index.html 橫幅區塊）

### 模組結構

- **IIFE 包裝**：內部狀態與方法封裝在立即執行函數內，僅以 `window.NextEpisode` 暴露公開方法
- **依賴注入**：`NextEpisode.init({ apiCall, tt, closeLightbox, openMangaPreview, closeReader })` 由 `app.js` 在 `bindEvents()` 傳入，不直接依賴 app.js 全域符號
- **錯誤隔離**：API 查詢失敗僅隱藏卡片/橫幅，不干擾使用者
- **去重查詢**：閱讀器同一本漫畫只查詢一次（`readerCheckedMangaId` 標記），關閉閱讀器時重置

### 公開方法

| 方法 | 說明 |
|------|------|
| `init(deps)` | 快取詳情頁推薦卡片與閱讀器橫幅 DOM 並綁定點擊事件（null guard） |
| `check(manga)` | 詳情頁開啟時查詢；有推薦則顯示推薦卡片並顯示候選標題 |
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

### Header 頂部篩選面板 — filter-panel.js（v0.7.15，A+ 方案）

為兼顧直立與橫向螢幕，原本狹窄的 `.tag-filter-popup` 已重構為獨立模組 `frontend/js/filter-panel.js`（IIFE 封裝，暴露 `window.FilterPanel`），由兩部分組成：

1. **頂部可折疊全寬篩選面板（`#filter-panel`）**：位於 `#app-header` 正下方，透過 CSS Grid `grid-template-rows: 0fr → 1fr` 平滑展開，不壓縮封面牆寬度，且展開時下方封面牆仍可即時預覽篩選結果：
   - **第一列（快速篩選）**：書籤切換（與 Header 星星雙向同步）、無封面切換、重複漫畫切換（`#fp-duplicates-btn`）、檔案格式分段按鈕（全部／資料夾／壓縮檔／PDF）、清除全部與收合鈕
   - **第二列（標籤工具列）**：標籤分類頁籤（全部／自訂／自動，含數量）、標籤搜尋框（展開自動聚焦、附清除鈕與 `ESC` 清除）、多標籤比對切換（`任一 (OR)`／`全部 (AND)`）
   - **第三列（標籤流式 Chip 雲）**：獨立捲動區（`max-height: min(32vh, 240px)`，窄視窗 `min(38vh, 300px)`），顯示各標籤漫畫數，實線區分自訂標籤、虛線區分自動標籤，已選與數量高者優先排序
2. **已啟用篩選條件列（`#active-filter-bar`）**：有任意條件生效（搜尋關鍵字／書籤／格式／無封面／重複漫畫／標籤）時顯示，面板收合後仍可一眼看到目前條件並逐一點擊 `×` 移除，多標籤時亦可直接點擊切換 OR / AND。
   - **重複漫畫視覺辨識**：啟用「重複漫畫」時，相同群組的漫畫於封面牆相鄰排列，每張卡片顯示分組角標（`.card-dup-badge`，如 `#1 · 2`）與 6 色循環群組框線提示，hover 可檢視命中原因（相同作品編號／標題相同／標題高度相似）與子目錄相對路徑；視圖摘要顯示重複群組總數，無重複時呈現專屬正向空狀態提示。

- **快捷鍵**：無其他模態框開啟時按 `ESC` 可收合 `#filter-panel`
- **六主題相容**：全走 CSS 變數，並支援 `theme-obsidian` 與 `theme-prism` 毛玻璃浮層適配
- **`tags.js` 職責精簡**：移除原 Header popup 邏輯，改專注於詳情頁標籤區與設定頁標籤管理，`loadDefinitions()` 與詳情頁點擊標籤改為同步通知 `FilterPanel`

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

## 載入模組 — loading.js（v1.5.2；v0.7.25 新增延遲顯示防閃爍）

`frontend/js/loading.js` 是遵循 J1 慣例的獨立模組，負責區域性載入覆蓋層的控制。

- **延遲顯示門檻（`DEFAULT_DELAY_MS = 180`）**：`showGrid`、`showReader`、`showLightbox`、`showPreview` 預設延遲 180ms 才顯示覆蓋層；本機或快取命中若於門檻內完成，`_hide()` 會直接取消待顯示計時器，徹底消除「每次翻頁閃一下載入中」的視覺雜訊。
- **立即顯示例外**：`showRestore()` 維持 `0ms` 立即顯示（背景啟動恢復掃描期間主畫面隱藏，需即時呈現進度）。
- **立即收合選項**：`hide(el, instant)` 與各 `hide*(instant)` 支援傳入 `true` 跳過淡出（例如切換閱讀模式或關閉閱讀器時）。

### API

```js
window.Loading = {
    DEFAULT_DELAY_MS: 180,
    show(el, delayMs), hide(el, instant),       // 泛用顯示/隱藏
    showGrid(), hideGrid(instant),              // 封面牆載入覆蓋層（180ms 延遲）
    showReader(), hideReader(instant),          // 閱讀器翻頁覆蓋層（180ms 延遲）
    showLightbox(), hideLightbox(instant),      // 燈箱圖片載入覆蓋層（180ms 延遲）
    showPreview(), hidePreview(instant),        // 預覽頁縮圖區載入覆蓋層（180ms 延遲）
    showRestore(), hideRestore(instant),        // 啟動恢復中提示（0ms 立即）
};
```

## 閱讀器預載模組 — reader-preloader.js（v0.7.25）

`frontend/js/reader-preloader.js`（IIFE，暴露 `window.ReaderPreloader`）集中管理閱讀器各模式的預載與防閃爍邏輯：

- **單頁／雙頁模式**：`loadPage()` 與 `loadPages()`（並行載入雙頁）以離屏 `Image` + `decode()` 與共用請求序號（`pageLoadSeq`）隔離快速連翻，就緒後才原子替換畫面；`preloadAround()`／`preloadUrls()` 於當前頁完成後自動預載相鄰頁並維護 16 筆 LRU 參考快取。
- **長條模式**：`computeStripRootMargin()` 動態提供 ≥ 2800px（或 3× 視窗高度）的預載邊界，`preloadStripAround()` 隨捲動頁碼主動預讀前 6 頁／後 1 頁；`triggerStripWrapper()` / `finishStripWrapper()` 管理單頁 220ms 延遲佔位計時器，並於 `clearStripTimers()` / `clearAll()` 統一釋放（遵循 J3）。

## 閱讀器單頁微景深切換模組 — reader-single.js

`frontend/js/reader-single.js`（IIFE，暴露 `window.ReaderSingle`）負責單頁模式的微景深呼吸切換（Depth Crossfade）翻頁動畫：

- 翻頁時依方向於 `#reader-single-transition` 疊層同步渲染舊頁與新頁（下一頁：舊頁退後微縮小＋`4px` 失焦淡出、新頁自微前景對焦淡入；上一頁：鏡像對稱呼吸），時長 280ms。
- 透過 `ReaderPreloader.decodeImages()` 與雙 `requestAnimationFrame` 提交首幀紋理後再開播，快速連翻／縮放／視窗大小變更時立即 `cancelTransition()` 收尾，並可於設定頁（`reader_single_page_anim`）或摺疊工具面板獨立開關，同時尊重系統 `prefers-reduced-motion`。

## 閱讀器雙頁顯示模組 — reader-double.js

`frontend/js/reader-double.js`（IIFE，暴露 `window.ReaderDouble`）專責管理雙頁模式跨頁配對、槽位對齊與 3D 翻頁動畫：

- **跨頁計算純函式**：`buildSpreads()`、`findSpreadIndexForPage()`、`getSpreadSlots()`、`getDirectionalStep()`、`computeFlipPlan()`、`computeContainedSize()` 與 `getSpreadPreloadIndices()` 封裝首頁半邊／雙邊與 RTL／LTR 邏輯並支援 Node.js 單元測試。
- **書脊零間隙與 3D 翻頁動畫**：靜態雙頁透過 CSS `container-type: size` 與 `--page-ar` 使左右頁自動等高緊貼中央書脊（中央書脊黑線陰影可透過 `reader_spine_shadow` 關閉）；翻頁時於 `#reader-flip-layer` 疊加 420ms 3D 翻書動畫（僅動畫化 `transform` 與 `opacity` 走合成器），支援快速連翻即時 `cancelFlip()` 收尾、於設定頁關閉（`reader_page_turn_anim`）及尊重系統 `prefers-reduced-motion`。

## 閱讀器滑鼠滾輪翻頁模組 — reader-wheel.js

`frontend/js/reader-wheel.js`（IIFE，暴露 `window.ReaderWheel`）統一協調三種閱讀模式的滑鼠滾輪與觸控板手勢：

- `Ctrl / Cmd / Alt + 滾輪`（含觸控板捏合）：三模式皆執行滑鼠指向式縮放。
- 單頁與雙頁模式（無修飾鍵）：滾輪垂直上下翻頁（向下下一頁／下一組，向上上一頁／上一組）並支援水平傾斜滾輪，內建 50px 觸控板累積門檻與 220ms 冷卻防連跳。
- 長條模式（無修飾鍵）：維持瀏覽器原生平滑上下捲動瀏覽。

## 閱讀器摺疊工具面板模組 — reader-toolbar.js

`frontend/js/reader-toolbar.js`（IIFE，暴露 `window.ReaderToolbar`）管理閱讀器頂欄的可摺疊浮動工具面板（`#reader-tools-toggle`／`#reader-tools-panel`）：

- 預設收合，頂欄僅保留關閉鈕、漫畫標題與精簡狀態按鈕（如 `雙頁 · 100% | 工具 ▾`），避免功能按鈕擁擠。
- 展開時以 CSS Grid `0fr → 1fr` 浮動顯示於頂欄右下（不擠壓漫畫畫面），統一收納閱讀模式、縮放、雙頁首頁半邊／雙邊、閱讀方向、3D 翻頁動畫、中央書脊黑線開關與目前頁檔名；支援點擊外部／按 `ESC` 優先收合，並以 `inert` 避免鍵盤聚焦收合中元件。

## 閱讀器縮放模組 — reader-zoom.js（v0.7.26）

`frontend/js/reader-zoom.js`（IIFE，暴露 `window.ReaderZoom`）集中管理長條模式縮放佈局與雙模式頂部縮放控制組（`#reader-zoom-controls`）：

- **O(1) CSS 變數佈局**：透過 `#reader-strip` 上的 `--scroll-zoom-width` 與 `.is-zoomed` / `.is-zoomed-in` 控制全部頁面寬度，延遲載入的新頁自動繼承當前縮放倍率，且 `handleScrollResize()` 於視窗縮放時同步重算。
- **精準錨點與多入口**：`computeScrollAnchors()` 正確處理置中／靠左偏移與重設回 100% 時保留垂直閱讀位置；`computeWheelZoom()` 區分滑鼠步進（±15%）與觸控板雙指捏合；`syncControls()` 同步頂部 `[ − ] [ 100% ] [ + ]` 顯示、高亮與邊界禁用狀態。

## 閱讀器核心協調模組群 — reader.js 及 5 個核心子模組

閱讀器核心邏輯已由 `app.js` 完整抽離為 6 個遵循 J1（各自 ≤ 1500 行）的獨立 IIFE 模組，`app.js` 僅透過單一門面 `window.Reader`（於 `bindEvents()` 呼叫 `Reader.init(...)`）接線：

- **`reader.js`（`window.Reader`）**：唯一對外門面，封裝 `open()`、`close()`（退場清理與返回預覽頁）、`isOpen()`、`setMode()`、請求序號防連開競態及設定／語系／快捷鍵代理。
- **`reader-prefs.js`（`window.ReaderPrefs`）**：管理 6 項閱讀器偏好設定的驗證、URL 畫質參數組裝、`/api/settings` 同步、重置與設定頁表單綁定。
- **`reader-pages.js`（`window.ReaderPages`）**：負責單頁／雙頁載入、動畫協調、導覽與頁碼膠囊 UI 更新，以及 `resolveNavigation()`／`resolveEdge()`／`resolvePageJump()` 純函式計算。
- **`reader-scroll.js`（`window.ReaderScroll`）**：專責長條模式建置、`stripObserver` 生命週期釋放（J3）、精準頁碼追蹤、進度更新與畫質切換重建。
- **`reader-interaction.js`（`window.ReaderInteraction`）**：管理縮放／平移狀態、滾輪翻頁與縮放、拖曳平移、雙擊重設與視窗 `resize` rAF 節流（關閉時自動取消）。
- **`reader-controls.js`（`window.ReaderControls`）**：綁定導覽按鈕／點擊區／頁碼跳轉／摺疊工具列／Alt 焦點恢復，並統一分發閱讀器開啟時的鍵盤快捷鍵與右鍵關閉邏輯。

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
- **v0.7.13**：`show` 前會 `Motion.abort()`、`hide` 走 `Motion.exit(EXIT_OVERLAY_MS)`，
  顯示淡入、結束淡出，消除載入完成瞬間的硬切
- **v0.7.13 修復**：`#grid-loading-overlay` 是 `#manga-grid` 的子元素，會被 `renderGrid()`
  的 `grid.innerHTML = ""` 一起刪掉，導致第一次渲染後 `showGrid()` 靜默失效。
  現在 `renderGrid()` 重填卡片後會把它重新掛回（詳見 [09-pitfalls.md](09-pitfalls.md) 陷阱 25）

---

## 動效與退場 — motion.js（v0.7.13）

`frontend/js/motion.js` 是遵循 J1 慣例的獨立模組，統一管理全站 overlay 的**進場與退場**。
v0.7.12 以前只有進場動效，關閉一律 `display = "none"` 硬切；原因是 **`display` 無法被
`transition`／`animation` 補間**，元素一旦 `display: none` 就立刻離開版面，退場不可能只靠 CSS。

### API

```js
window.Motion = {
    EXIT_MODAL_MS, EXIT_READER_MS, EXIT_POPUP_MS, EXIT_OVERLAY_MS, EXIT_BANNER_MS,
    exit(root, cleanup, duration),  // 加 .is-closing → 等時長 → 才 cleanup
    enter(root),                    // 開啟後呼叫：取消殘留退場 + 同步捲動鎖
    abort(root),                    // 取消未執行的退場
    isClosing(el),                  // 是否正在退場（toggle 類介面判斷用）
    syncScrollLock(),               // 依「目前可見的 overlay」重算 body.overflow
};
```

`app.js` 內對應兩個薄包裝（`openOverlay()` / `closeOverlay()`），所有開關都走它們，
模態框以外的模組（logs / context-menu / tags / loading / next-episode）直接呼叫 `Motion.*`。

### 時長（單一來源，兩處必須同值）

| 家族 | `motion.js` 常數 | `style.css` 變數 | 進場 → 退場 | 手感 |
|------|------------------|------------------|-------------|------|
| 模態框／燈箱／預覽頁 | `EXIT_MODAL_MS` = 160 | `--motion-exit-modal` | 200ms / 250ms → 160ms | 約 0.65 倍，離場比進場乾脆 |
| 閱讀器 | `EXIT_READER_MS` = 150 | `--motion-exit-reader` | 150ms → 150ms | 全螢幕，純淡出不縮放 |
| 浮層（右鍵選單／標籤 popup／下拉） | `EXIT_POPUP_MS` = 100 | `--motion-exit-popup` | 100ms → 100ms | 小面積，快進快出 |
| 載入覆蓋層 | `EXIT_OVERLAY_MS` = 120 | `--motion-exit-overlay` | 120ms → 120ms | 淡出消除載入完成時的硬切 |
| 下一話橫幅 | `EXIT_BANNER_MS` = 120 | `--motion-exit-banner` | 200ms → 120ms | 單獨隱藏時使用 |

> ⚠️ 調整時長必須同時改 `motion.js` 與 `style.css`，否則動畫會被硬切或收合後才播完。

### 各介面的退場規格

| 介面 | 退場動效 | 清理（延後到退場結束） |
|------|----------|------------------------|
| 燈箱 `#lightbox` | 遮罩 `fadeOut` + 內容 `scaleOut(1→0.96)` | `lightboxImage.src=""`、`state.lightboxManga=null` |
| 漫畫預覽頁 `#manga-preview` | 同上 | 清封面、頁面列表、標籤清單、`_previewMangaId` |
| 設定 / 封面 / 改名 / 刪除 / 清快取 / 日誌 | 同上（共用 `.cover-upload-modal`） | 各自 state；日誌另延後清 `content` |
| 閱讀器 `#reader` | 全螢幕 `fadeOut` | 斷 `stripObserver`、清 strip、清 `src`、重設 state |
| 右鍵選單 `.context-menu` | `popOut`（進場補 `popIn`） | 設 `display: none`、清當前漫畫 ID |
| 標籤 popup／預覽頁下拉 | `popOut`（進場補 `popIn`） | 移除 `.show` |
| 5 個載入覆蓋層 | `fadeOut`（進場補 `fadeIn`） | 設 `display: none` |
| 下一話橫幅 | `fadeOut` | 設 `display: none` |
| Toast | `slideOutRight`（與 `slideInRight` 對稱） | `TOAST_LIFETIME_MS` = 2500 + 300 後移除 |

### 背景捲動鎖

`body.overflow` **不再用裸賦值**，改由 `Motion.syncScrollLock()` 依
`OVERLAY_SELECTOR`（`.lightbox, .manga-preview, .cover-upload-modal, .settings-modal, .reader`）
重算。原因：退場把解鎖延後 160ms，若期間使用者已開啟下一個視窗
（例如燈箱 → 預覽頁），舊的延遲解鎖會把新視窗的鎖解除，造成背景可捲動、版面滑動。

鎖定時**版面必須完全不動**：`body` 的 `overflow-y` 會傳播到 viewport，關掉捲軸會讓整頁
寬 8px、背後的封面牆跟著位移，因此 `style.css` 的 `html` 規則加了
`scrollbar-gutter: stable`（捲軸槽永遠保留）。驗證方式是量幾何：鎖定前後
`#manga-grid` 寬度、`.manga-card` 寬度、`#search-input` 左緣必須完全相同，`scrollY` 也不得被重置。

### 與既有延遲鏈的關係

`app.js` 的 `MODAL_SWITCH_DELAY_MS = 150`（燈箱 → 預覽／改名／更換封面）、
`next-episode.js` 的 `OPEN_DELAY_MS = 150` 都是「等前一個退場」的延遲。
它們刻意比 `EXIT_MODAL_MS`（160ms）短 10ms，讓兩個動效重疊一格，避免中間閃一幀封面牆。
關閉閱讀器回到預覽頁則不再需要額外延遲 —— 在 cleanup 內直接呼叫 `openMangaPreview()`，
`syncScrollLock()` 會因為預覽頁已顯示而維持鎖定。

### 無障礙

`prefers-reduced-motion: reduce` 時 `motion.js` 把時長歸零、直接執行 cleanup；
`style.css` 另有 `@media` 把退場 `animation-duration` 壓到 `0.01ms`（雙保險）。

### 新增 overlay 時的接入步驟

1. 在 `style.css` 加入**進場** `animation`（`display: none → flex` 會自動重播）
2. 在「動效」區塊加入 `.<root>.is-closing` 的退場 keyframes 與 `pointer-events: none`
3. 開：`el.style.display = "flex"; openOverlay(el);`
4. 關：`closeOverlay(el, () => { el.style.display = "none"; /* 其餘清理 */ });`
5. 若拿不準捲動鎖，不要自己寫 `body.overflow`，交給 `syncScrollLock()`

---

## 右鍵選單模組 — context-menu.js（v1.5.3）

`frontend/js/context-menu.js` 是遵循 J1 慣例的獨立模組，在漫畫卡片上提供自訂右鍵操作選單。

### 模組結構

- **IIFE 包裝**：暴露 `window.ContextMenu` API
- **延遲選單初始化**：`_ensureMenu()` 在首次呼叫 `show()` 時才查詢 DOM

### 公開方法

| 方法 | 說明 |
|------|------|
| `init(callbacks)` | 初始化選單事件，傳入 `{ onAddToShelf, onRename, onCoverChange, onDelete }` 回調（`#ctx-add-to-shelf` 僅在存在書架時顯示） |
| `show(mangaId, x, y)` | 在指定座標顯示選單，自動貼齊視窗邊界（進場 `popIn` 100ms） |
| `hide(instant)` | 隱藏選單，清除當前漫畫 ID；退場 `popOut` 100ms，`instant: true` 時略過動效 |

### 選單關閉行為

- 點擊選單外部區域（退場動效）
- ESC 鍵（退場動效）
- 頁面捲動（`scroll` 事件，capture 模式防止位置錯位；**不播退場**，直接收合，
  否則選單會「一邊捲走一邊淡出」而與畫面脫節）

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

## 書架管理前端 — bookshelf.js & bookshelf-assign.js

遵循 J1（雙檔各自 ≤ 1500 行）與 J6 動效契約，提供漫畫書架切換、無書架引導建立與右鍵收錄功能：

- **頂欄左上角入口（`#btn-bookshelf`）**：位於「共 X 部漫畫」（`#btn-change-folder`）右側；選中書架時按鈕高亮顯示當前書架名稱並於 `#view-summary` 標示所屬書架，切換至空書架時提供「返回全部漫畫」一鍵返回鈕。
- **自動預設書架與無書架建立引導**：掃描結果若含子資料夾結構（如 `資料庫/ABC/漫畫1`、`資料庫/DEF/漫畫1`），點擊「書架」開啟下拉選單 `#bookshelf-menu` 列出「全部漫畫」、帶「資料夾」標示之預設書架、自訂書架（支援重命名／刪除）與「建立新書架」；若目前無任何書架，點擊即開啟 `#bookshelf-modal` 顯示「目前尚無書架」引導提示並讓使用者直接輸入名稱建立。
- **右鍵加入書架（`bookshelf-assign.js`）**：僅在存在至少一個書架時顯示卡片右鍵選單 `#ctx-add-to-shelf` 與詳情頁「⋯」選單 `#preview-add-to-shelf`；點擊開啟 `#shelf-assign-modal` 核取清單，勾選或取消即時呼叫 `POST/DELETE /api/shelves/{sid}/manga/{mid}` 並同步刷新書架計數與目前封面牆。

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

## 背景恢復輪詢機制（v1.5.4；v0.7.24 整併與提速）

### 流程

```
initApp() → loadSettings() → checkExistingScan()
  ├── 後端已就緒 → loadManga(1)
  ├── scan_state === "restoring" → showRestore() + startRestorePolling()
  └── ScanProgress 串列輪詢偵測到 idle → onIdle() → stopRestorePolling() → loadManga(1)
```

### loadManga 中的狀態檢查

```javascript
if (data.status === "restoring") {
    Loading.showRestore();
    startRestorePolling();
    return;
}
```

### 單一輪詢生命週期管理（遵守 J3，v0.7.24 整併）

- `app.js` 定義 `RESTORE_POLL_INTERVAL_MS = 250`（由舊版 1500ms 縮短為 250ms），並不再另開獨立 `setInterval`
- `startRestorePolling()` 直接委派 `ScanProgress.start("restore-indicator", { stopOnIdle: true, pollIntervalMs: RESTORE_POLL_INTERVAL_MS, onIdle })`，同時更新進度條與偵測 `idle`，消除雙輪詢重複請求與重疊競爭
- `beforeunload`、`selectAndScanFolder()`、`rescanFolder()` 會呼叫 `stopRestorePolling()` 轉呼叫 `ScanProgress.stop()` 立即釋放計時器

### Loading.js 擴充

```javascript
showRestore: function () { _show("restore-indicator", 0); },
hideRestore: function (instant) { _hide("restore-indicator", instant); },
```

---

## 掃描進度條 — scan-progress.js（v0.7.10 / v0.7.24）

`frontend/js/scan-progress.js` 是遵循 J1 慣例的獨立模組。掃描期間以**串列 `setTimeout`**（上一輪回應完成才排程下一輪，避免請求堆疊）輪詢 `GET /api/status` 的 `scan_progress`，把「目前掃描到哪一部」與百分比畫在載入指示器內。

### DOM 結構

`#restore-indicator` 與 `#loading-indicator` 內各有一組相同的進度條與書架抽出 SVG 載入動畫插槽（`[data-book-loader]`）；
SVG 動畫由 `index.html` 的單一 `<template id="book-loader-template">` 定義，模組載入與 `init()` 時由 `mountBookLoaders()` 冪等掛載（v0.7.21，純 SVG + CSS `.book-loader.l-pull`，色票沿用 `--accent` 並於 `prefers-reduced-motion` 停用動畫）；
進度條則由 `start(indicatorId)` 指定的容器搭配 `[data-scan-progress]` 選擇器找到正確節點，
因此同一份程式碼可服務兩種掃描指示器。

```html
<div class="scan-progress" data-scan-progress hidden>
    <div class="scan-progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100">
        <div class="scan-progress-fill"></div>
    </div>
    <div class="scan-progress-detail">
        <span class="scan-progress-count"></span>   <!-- 進度 12 / 120（10%） -->
        <span class="scan-progress-name"></span>    <!-- 目前：漫畫名稱 -->
    </div>
</div>
```

### 公開 API

| 方法 | 說明 |
|------|------|
| `init({ apiCall, tt })` | 由 `app.js` 的 `bindEvents()` 注入依賴（J4：統一 API 錯誤處理） |
| `start(indicatorId, { stopOnIdle, pollIntervalMs, onIdle })` | 開始串列輪詢；支援自訂輪詢間隔（預設 600ms，最小 100ms），`stopOnIdle: true` 時於 `scan_state === "idle"` 自動停止並觸發 `onIdle` 回呼 |
| `stop()` | 清除輪詢計時器並隱藏進度條（J3：計時器生命週期） |
| `mountBookLoaders()` | 冪等掛載書架抽出 SVG 載入動畫至所有 `[data-book-loader]` 插槽（v0.7.21） |

### 顯示規則

- `total > 0`：顯示百分比與 `目前：{name}`；名稱以 `text-overflow: ellipsis` 截斷
- `total === 0`：尚未列舉完項目，顯示不確定進度動畫（`is-indeterminate`）
- 手動掃描預設輪詢間隔 600ms（`POLL_INTERVAL_MS`），啟動恢復由 `app.js` 傳入 250ms；單次請求失敗只略過該輪，不中斷
- 翻譯 key：`loading.scan_progress`、`loading.scan_current`、`loading.scan_preparing`（三語皆有）

### 與掃描流程的整合

| 觸發點 | 使用的指示器 | 停止時機 |
|--------|-------------|---------|
| `checkExistingScan()` 偵測到 `restoring` | `#restore-indicator` | `stopOnIdle` 自動停止並觸發 `onIdle` |
| `loadManga()` 收到 `status === "restoring"` | `#restore-indicator` | 同上 |
| `rescanFolder()` | `#loading-indicator` | `finally` 呼叫 `ScanProgress.stop()` |
| `selectAndScanFolder()` | `#loading-indicator` | `finally` 呼叫 `ScanProgress.stop()` |

`startRestorePolling()` / `stopRestorePolling()` 會同步啟停進度條，因此恢復完成後
不會留下殘留的計時器或進度條。

---

## 日誌檢視 — logs.js（v0.7.11）

`frontend/js/logs.js` 是遵循 J1 慣例的獨立模組，對應頂欄「⋯」更多工具選單中的「日誌」項目
（`#btn-logs`），開啟 `#logs-modal` 顯示後端 `user_config/logs/app.log` 的最近內容。

### 公開 API

| 方法 | 說明 |
|------|------|
| `init({ apiCall, tt })` | 由 `app.js` 的 `bindEvents()` 注入依賴並快取 DOM（只查詢一次） |
| `open()` | 顯示 modal、載入日誌、啟動 2 秒自動更新 |
| `close()` | 隱藏 modal、停止計時器、清空內容與 `body.overflow` |

### 行為

- `GET /api/logs?lines=300` 取得最近 300 行；等寬字體、可捲動、`white-space: pre-wrap`
- 每次開啟與按下「重新整理」都會重新讀取；開啟期間每 2 秒自動更新
- 關閉時 `clearInterval` 並把內容設為空字串，避免殘留計時器與長字串（J3）
- 請求序號（`loadSeq`）讓「關閉或清除後才回來的舊回應」被丟棄
- 「清除日誌」呼叫 `DELETE /api/logs`，成功後顯示 `logs.cleared` 並清空畫面

### 與 app.js 的整合

| 位置 | 行為 |
|------|------|
| `bindEvents()` | `Logs.init({ apiCall, tt: _tt })`；`#btn-logs` → `openLogsModal()` |
| 鍵盤 `Escape` | `#logs-modal` 顯示中 → `closeLogsModal()` |
| 右鍵關閉 | 同上，與其他 modal 一致 |
| `beforeunload` | 呼叫 `Logs.close()` 釋放計時器 |

### 翻譯 key

`header.logs`、`logs.title`、`logs.desc`、`logs.refresh`、`logs.clear`、`logs.close`、
`logs.empty`、`logs.cleared`、`logs.load_failed`、`logs.clear_failed`（三語皆有）。

---

## 本地資料重置 — app-reset.js（v0.7.16）

`frontend/js/app-reset.js` 是遵循 J1 慣例的獨立 IIFE 模組（暴露 `window.AppReset`），負責設定對話框「重置所有本地資料」按鈕（`#btn-reset-app`）與二次確認模態框（`#app-reset-modal`）的完整流程：

### 公開 API

| 方法 | 說明 |
|------|------|
| `init({ apiCall, tt, openOverlay, closeOverlay, onResetSuccess })` | 注入依賴、單次快取對話框 DOM 並綁定事件 |
| `open()` | 重設狀態文字與按鈕後開啟 `#app-reset-modal`（走 `openOverlay`） |
| `close()` | 關閉確認對話框（走 `closeOverlay`；重置請求進行中不可關閉） |
| `isOpen()` | 供 `app.js` 的 ESC／右鍵關閉優先序判斷使用 |

### 行為

- 確認後呼叫 `POST /api/app/reset`，停用按鈕並顯示進行中狀態；完成後通知 `onResetSuccess`（`handleAppResetComplete()`）重置前端狀態、篩選條件、主題／語言並回到初始歡迎畫面（保證不觸碰使用者的漫畫檔案）。若伺服器以 `SCVIEWER_LOCK_MANGA_DIR=1` 鎖定漫畫目錄，重置後會自動保留該目錄並觸發背景重新掃描。

---

## 無頭目錄選擇與登入認證 — folder-browser.js / auth.js

為支援 Linux NAS / Docker 純瀏覽器模式，新增兩個遵循 J1 慣例的獨立 IIFE 模組，並透過 `state.serverCapabilities`（由 `GET /api/status` 同步）調整介面：

- **`frontend/js/folder-browser.js`（`window.FolderBrowser`）**：無頭模式且目錄未鎖定時取代 `tkinter` 原生對話框，呼叫 `GET /api/folders` 與 `POST /api/select-folder-path` 瀏覽與選取伺服器端資料夾；若目錄已鎖定則自動停用切換按鈕；若唯讀模式（`SCVIEWER_READ_ONLY=1`）啟用則自動隱藏詳情頁與右鍵選單中的改名／刪除操作。
- **`frontend/js/auth.js`（`window.Auth`）**：僅在後端設定 `SCVIEWER_AUTH_PASS` 時啟用。啟動時呼叫 `GET /api/auth/status`，未登入或 API 收到 HTTP 401（含封面上傳與標籤匯入）時彈出不可略過之登入對話框（停用 ESC／右鍵／快捷鍵）；登出時會停止所有背景輪詢、收合全部浮層並清空 DOM 漫畫清單。

---

## 作品簡介與中繼資料刮削 — metadata.js / scraper.js / scraper-settings.js

遵循 J1 慣例拆分為三個獨立 IIFE 模組（各檔皆嚴格 ≤ 1500 行）：

- **`frontend/js/metadata.js`（`window.Metadata`）**：負責詳情頁 `#preview-summary-section` 簡介區塊的載入（請求序號＋`AbortController` 防競態、`15000ms` 逾時）、長文 4 行折疊／展開切換、來源徽章顯示（本地檔／DLsite／Bangumi／E-Hentai）與內聯手動編輯（支援 `Ctrl+Enter` 儲存、`ESC` 退出編輯不誤關詳情頁，儲存中切換漫畫不污染新頁）。
- **`frontend/js/scraper.js`（`window.Scraper`）**：專責詳情頁單本刮削對話框（`#scrape-modal`），由動作列「刮削」鈕開啟（含 `Motion.abort()` 與 `45000ms` 搜尋／套用逾時、`AbortController` 取消舊搜尋與 `finally` 狀態重置），自動帶入清洗後標題或 `RJ`/`BJ`/`VJ` 編號搜尋，支援本地檔／DLsite／Bangumi／E-Hentai 勾選切換、「以圖搜圖」（E-Hentai 封面 SHA-1）、候選卡片縮圖（含 Bangumi 玫瑰粉來源徽章 `.scrape-badge-bangumi`，六主題對比適配）與完整簡介／標籤預覽、勾選套用簡介與標籤（`追加合併`／`覆蓋既有`），套用後即時同步更新詳情頁簡介、標籤與篩選面板。
- **`frontend/js/scraper-settings.js`（`window.ScraperSettings`）**：專責設定頁「中繼資料刮削」三層精簡卡片（全六主題適配）：
  1. **頂部批次刮削主行動列（`.scraper-hero-row`）**：左側標題與簡要說明、右側「開始批次刮削／中止」主鈕（中止點擊立即停用、出錯自動恢復防卡死）、下方緊湊「強制重新刮削」勾選與僅於執行中／完成時展開之串列 `setTimeout` 輪詢進度條（關閉設定、登出或 `beforeunload` 時釋放計時器）。
  2. **資料來源與標籤工具列**：四欄對齊來源晶片（本地檔／DLsite／Bangumi／E-Hentai）勾選即時自動儲存（禁止全取消並於儲存失敗時回滾）；下方兩列對齊呈現「E-Hentai 標籤字典」（線上＋內建離線備援狀態與「更新字典」鈕，逾時 `45000ms`）與「中文化既有標籤」（「立即轉換」鈕，呼叫 `POST /api/scraper/localize-tags`，逾時 `45000ms`，重複標籤自動合併並刷新標籤管理與篩選面板）。
  3. **進階連線設定（`<details class="scraper-advanced">` 預設收合）與頁尾免責附註**：展開後以雙欄網格調整批次請求間隔（秒）與選填 HTTP 代理伺服器並右對齊儲存（狀態／設定／中止等快速請求採 `10000ms` 逾時）；卡片底部以低調精簡附註（`.scraper-disclaimer`，`scraper.disclaimer`）標示免責聲明。

---

## 國際化模組 — i18n.js（v0.5.4-alpha；v0.7.27 新增陣列隨機多句支援）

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
    load: async function(lang),        // 載入語言包（含版本快取參數與 DOM 更新）
    t: function(key, params),          // 翻譯，找不到回傳 null（非 raw key）；若值為陣列則隨機挑選一項
    getLang: function(),               // 目前語言代碼
    applyToDOM: function(),            // 掃描 [data-i18n] 替換 DOM（僅在有翻譯時）
    _resolveEntry: function(raw, rng), // 解析單字串或陣列候選條目（供測試驗證用）
};
```

### 陣列隨機翻譯（v0.7.27）

- 語言包條目的值除了一般字串外，亦支援**字串陣列**（例如初始未選目錄的 `empty.title` 在繁中／簡中／英文各有 5 句獨立趣味文案）
- `t()` 透過 `_resolveEntry()` 過濾非空字串後隨機抽出一句，每次啟動應用或切換語言時皆會依所選語言隨機顯示不同文案，並同樣支援 `{param}` 參數替換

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
- **356 個 key** 覆蓋所有 user-visible 文字（settings、header、grid、lightbox、reader、modals、toast、tags、filter、cover_picker、badges、folder_browser、auth、metadata、scraper 等）

### 語言偵測流程

後端啟動與執行 `POST /api/app/reset` 重置時，依序由 `LC_ALL` / `LC_MESSAGES` / `LANG` 環境變數 → Windows Win32 `GetUserDefaultUILanguage()`（辨識繁／簡中 LCID）→ `locale.getlocale()`（相容 `zh_*` 與 Windows 長語系名稱如 `Chinese (Traditional)_Taiwan`、`Chinese (Simplified)_China`）自動偵測語系，寫入 `user_config/settings.json`。
前端載入設定與重置完成後皆透過 `I18n.load()` 載入對應語言包，用戶亦可在設定面板手動切換。

---

## 相關文檔

- [後端 API](02-backend-api.md) — API 端點
- [漫畫閱讀器](07-reader.md) — 閱讀器與預覽頁詳細設計
- [已知陷阱](09-pitfalls.md) — 前端 null guard 策略
