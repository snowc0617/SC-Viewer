# 漫畫閱讀器系統

> 內建漫畫閱讀器，支援兩種閱讀模式 + 預覽頁入口。
> 佔據 `app.js` 約 40% 程式碼量，是全專案最複雜的前端組件。

## PDF 支援

PDF 漫畫（`type: "pdf"`）由後端在記憶體中將每頁渲染為 PNG 圖片
（見 `docs/03-scanner.md` PDF 支援），閱讀器本身**完全不需要特殊處理**：
翻頁式、長條式、頁面縮圖、預覽頁皆沿用既有圖片流程
（`/api/manga/{id}/pages` → `/page/{index}` → `/page/{index}/thumb`）。

- 每頁請求時即時渲染（約 50-200ms），瀏覽器 HTTP 快取（max-age=3600）使翻回頁秒開
- 長條式延遲載入下，每頁僅渲染一次

## 架構總覽

```
燈箱（Lightbox）
  └── 點擊「📖 閱讀」
        └── 預覽頁（Manga Preview）
              ├── 上半部：封面 + 資訊 + 標籤預留區
              ├── 閱讀模式按鈕（📄 翻頁式 / 📜 長條式）
              └── 下半部：頁面縮圖網格（21 張/頁，點擊跳轉）
                    └── 點擊縮圖 / 模式按鈕
                          └── 閱讀器（Reader）
                                ├── 翻頁式（Page Mode）
                                └── 長條式（Scroll Mode）
```

## 使用者流程

```
點擊封面 → 燈箱 → 點擊「閱讀」→ 預覽頁
                                   ├── 點擊縮圖 → 翻頁式（跳到指定頁）
                                   ├── 📄 翻頁式閱讀 → 翻頁式（從頭）
                                   └── 📜 長條式閱讀 → 長條式（從頭）

退出閱讀器（ESC / 右鍵 / ✕ 按鈕）→ 返回預覽頁
退出預覽頁（ESC / 右鍵 / ✕ 按鈕）→ 返回主頁

> **標籤互動（v0.5.0-alpha）**：在預覽頁中可點擊標籤徽章過濾漫畫，或透過 [+ 新增標籤…] 下拉選單為當前漫畫新增標籤。詳見 [前端架構／標籤系統](06-frontend.md#標籤系統v15)。
```

## ESC / 右鍵 關閉順序

```
ESC / 右鍵 關閉順序：閱讀器 → 預覽頁 → 燈箱 → 封面模態框 → 設定

注意：閱讀器關閉後會返回預覽頁（若從預覽頁進入），而非直接回到主頁。
右鍵行為與 ESC 鍵完全一致，會阻止瀏覽器原生的右鍵選單。
```

### 閱讀器返回預覽頁機制（v0.4.1-alpha）

`openReader()` 在進入閱讀器時記錄來源漫畫到 `state.readerSourceManga`，
`closeReader()` 檢查此值，若存在則自動呼叫 `openMangaPreview()` 返回預覽頁。

```javascript
// openReader() — 記錄來源
state.readerSourceManga = manga;

// closeReader() — 退出時檢查來源
const sourceManga = state.readerSourceManga;
// ... 清理 ...
if (sourceManga) {
    setTimeout(() => openMangaPreview(sourceManga), 50);
}
```

---

## 預覽頁（Manga Preview，v0.4.0-alpha 新增）

### 介面結構
```
┌─────────────────────────────────────┐
│ ✕ 關閉                              │
├─────────────────────────────────────┤
│ 封面 (240px) │ 標題、資訊              │
│              │ [tag badges] [+ 新增標籤…] │
├─────────────────────────────────────┤
│ 📄 翻頁式閱讀    📜 長條式閱讀      │
├─────────────────────────────────────┤
│ 📖 頁面預覽                         │
│ ┌───┬───┬───┬───┬───┬───┬───┐     │
│ │ 1 │ 2 │ 3 │ 4 │ 5 │ 6 │ 7 │     │
│ ├───┼───┼───┼───┼───┼───┼───┤     │
│ │ 8 │ 9 │...│...│...│...│...│     │
│ └───┴───┴───┴───┴───┴───┴───┘     │
│          ⏮ ◀ 1/6 ▶ ⏭              │
└─────────────────────────────────────┘
```

### 關鍵函式
| 函式 | 說明 |
|------|------|
| `openMangaPreview(manga)` | 載入封面、資訊、頁面列表 |
| `closeMangaPreview()` | 清理狀態 |
| `renderPreviewThumbnails()` | 渲染當前頁的縮圖網格（21 張/頁） |
| `navigatePreviewThumbs(direction)` | 縮圖分頁導覽 |

### openReader() 參數化設計
```javascript
async function openReader(manga, options = {})
// options.mode: "page"（預設）| "scroll"
// options.pageIndex: 0（預設，0-based）
```

預覽頁的三種進入路徑：
- 點擊縮圖 → `openReader(manga, { mode: "page", pageIndex: i })`
- 「📄 翻頁式閱讀」→ `openReader(manga, { mode: "page", pageIndex: 0 })`
- 「📜 長條式閱讀」→ `openReader(manga, { mode: "scroll", pageIndex: 0 })`

---

## 翻頁式閱讀（Page Mode）

### 特點
- 一次顯示一頁，圖片 `object-fit: contain` 適應視窗
- 黑色背景沉浸體驗

### 導覽方式

| 操作 | 行為 |
|------|------|
| ← 鍵 / 底部 ◀ / 左側點擊 | 上一頁 |
| → 鍵 / 底部 ▶ / 右側點擊 | 下一頁 |
| Home / 底部 ⏮ | 第一頁 |
| End / 底部 ⏭ | 最後一頁 |
| 底部頁碼框輸入數字 + Enter（或失焦） | 跳到指定頁（超出範圍自動夾取） |
| ESC / 右鍵 / ✕ | 關閉閱讀器（若有來源，返回預覽頁） |

### 縮放（滾輪，滑鼠指向式）
- 上滑放大（最高 5×）、下滑縮小（最低 1×，即適應螢幕）
- 滑鼠指向式：以 viewport 中心與滑鼠位置的偏差計算縮放錨點
- 回到 1× 時自動清除平移

### 拖曳平移（僅放大時）
- 放大時游標切換為 `grab` / `grabbing`
- 拖曳距離直接對應平移量
- `scale()` + `translate()` 組合實現

### 雙擊重設
- 雙擊圖片恢復 `zoom=1.0`，清除平移

### 讀完最後一頁 — 下一話推薦橫幅（v0.6.1）
- 翻到最後一頁時，`updateReaderUI()` 呼叫 `NextEpisode.onReaderPageChange()`，
  若後端推薦出「下一話」，底部會浮現橫幅（`#reader-next-banner`，顯示候選名稱）
- 點擊橫幅「開啟」→ 關閉閱讀器 → 開啟候選的預覽頁
- 翻回非最後一頁或關閉閱讀器時橫幅隱藏（`hideReaderBanner()` 重置查詢狀態）
- ⚠ 橫幅為初步呈現方式，後期可能改為其他提示形式；改動範圍：`frontend/js/next-episode.js` 與 `index.html` 橫幅區塊

---

## 長條式閱讀（Scroll Mode）

### 核心設計（v0.3.0-alpha 重構）

**重構方案**：從 `transform: scale()` 切換為 **設定 wrapper 實際寬度**，讓瀏覽器原生 overflow 捲動處理一切。

| 舊方案（v0.1.4-alpha ~ v1.2） | 新方案（v0.3.0-alpha+） |
|------|------|
| `transform: scale()` 在 strip 上 | `.reader-strip-wrapper` 設定 `width: viewportWidth × zoom` |
| `paddingBottom`/`paddingRight` 延伸 scroll 區域 | 原生 `overflow-x: auto` + `overflow-y: auto` |
| `transformOrigin` 控制縮放錨點 | 調整 `scrollLeft`/`scrollTop` 補償 |
| 拖曳需除以縮放倍率換算 | 直接對應 viewport scroll 位置，無需換算 |

### Wrapper 控制佈局原則

```javascript
const scaledW = Math.round(vp.clientWidth * newZoom);
wrappers.forEach(w => { w.style.width = `${scaledW}px`; });
images.forEach(img => {
    img.style.width = "100%";
    img.style.maxWidth = "none";
});
```

Wrapper 的寬度直接決定佈局尺寸，圖片設為 `width: 100%` 填滿 wrapper。瀏覽器自動計算正確的 `scrollWidth`/`scrollHeight`，overflow 捲動完全原生。

### 對齊模式動態切換
- **> 100%**：`align-items: flex-start` — scrollLeft=0 即圖片左緣，可向右捲動
- **≤ 100%**：`align-items: center` — 圖片置中，視覺平衡

### 縮放錨點策略
- **≥ 100%**：錨點 = 滑鼠位置 `(mx, my)` — 滑鼠指向式精準縮放
- **< 100%**：錨點 = viewport 中心 — 以畫面中央為基準縮小，保持平衡

### 操作方式

| 操作 | 行為 |
|------|------|
| 滾輪 | 自然捲動頁面 |
| Alt+滾輪 | 縮放圖片（30%~500%） |
| ← / → | 上下捲動 300px |
| Home / End | 捲到頂 / 捲到底 |
| 拖曳 | 任意倍率皆可拖曳（grab 游標） |
| 雙擊圖片 | 重設縮放 |
| ESC | 關閉閱讀器 |

### 延遲載入
- 使用 Intersection Observer（rootMargin: 800px）
- 前 5 頁立即載入（eager-load）
- 圖片載入後自動套用當前縮放狀態

### Alt 鍵處理
- 閱讀器開啟時阻止 Alt 預設行為（防止 Windows 選單列搶焦點）
- Alt 鍵釋放時重新聚焦 viewport

### 進度指示器
- 底部顯示目前捲動到的頁碼位置
- `scroll` 事件觸發更新
- 依 `.reader-strip-wrapper` 的 `offsetTop` 比對捲動位置**精準**計算目前展示頁（+1px 容差處理壓線），非比例估算（`getScrollCurrentPageIndex()`）

### 讀完最後一頁 — 下一話推薦橫幅（v0.6.1）
- 長條模式捲到底部（30px 容差，`SCROLL_END_TOLERANCE_PX`）時，
  `updateScrollIndicator()` 呼叫 `notifyScrollReachedEnd()` → `NextEpisode.onReaderPageChange()`，
  與翻頁式共用同一套橫幅與去重查詢邏輯
- 捲離底部（往上捲）或關閉閱讀器時橫幅隱藏

---

## 模式切換

```javascript
function toggleReaderMode() {
    state.readerMode = state.readerMode === "page" ? "scroll" : "page";
    applyReaderMode();  // 初始化對應模式的 DOM 狀態
}
```

`applyReaderMode()` 負責：
- 顯示/隱藏對應 DOM 元素
- 重設縮放/平移狀態
- 翻頁模式 → `loadReaderPage()` 載入當前頁
- 長條模式 → `buildScrollStrip()` 建構長條內容

---

## 已棄用的程式碼（v0.3.0-alpha）

| 棄用項目 | 原因 |
|------|------|
| `state.readerStripNaturalHeight` / `readerStripNaturalWidth` | 新方案不再需要測量自然尺寸 |
| `DOM.readerStrip.style.transform` | 不再使用 CSS transform 縮放 |
| `DOM.readerStrip.style.transformOrigin` | 不再需要 transform-origin |
| `DOM.readerStrip.style.paddingBottom` / `paddingRight` | 原生 overflow 取代 padding hack |
| `applyScrollZoom(originXPct)` 舊簽名 | 改為 `applyScrollZoom(newZoom, anchorX, anchorY)` |
| `readerDragStart` 中 `zoom <= 1.01 return` | 長條拖曳不再限於縮放狀態 |

## 相關文檔

- [後端 API](02-backend-api.md) — `/api/manga/{id}/pages`、`/api/manga/{id}/page/{index}`、頁面縮圖 API
- [前端架構](06-frontend.md) — State 管理、DOM 參考、事件綁定
- [縮圖與快取](04-thumbnail.md) — 頁面縮圖生成與清理
- [版本歷史](changelog.md) — v0.1.3-alpha ~ v1.4 閱讀器相關更新
