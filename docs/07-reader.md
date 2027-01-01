# 漫畫閱讀器系統

> 內建漫畫閱讀器，支援三種閱讀模式（單頁閱讀／雙頁顯示／長條式）＋預覽頁入口。
> 閱讀器核心已完整自 `app.js` 模組化，分為「主協調與核心子模組」（`reader.js`、`reader-prefs.js`、`reader-pages.js`、`reader-scroll.js`、`reader-interaction.js`、`reader-controls.js`）與「底層引擎子模組」（`reader-preloader.js`、`reader-single.js`、`reader-double.js`、`reader-wheel.js`、`reader-toolbar.js`、`reader-zoom.js`），全數遵守 J1 單檔 ≤ 1500 行規範，`app.js` 僅對接 `window.Reader`。

## PDF 支援與圖片傳輸畫質（遠端省流）

PDF 漫畫（`type: "pdf"`）由後端透過 `render_pdf_page_pil()` 渲染並直接編碼為高效率 WebP（不支援時回退 JPEG）快取於 `.thumb_cache/page_transcode/`，大幅減少遠端頻寬與重複渲染開銷；閱讀器本身仍完全共用既有圖片流程（`/api/manga/{id}/pages` → `/page/{index}` → `/page/{index}/thumb`）。

- **可切換圖片傳輸畫質（`reader_image_quality`）**：支援 `原圖 (original)`、`高畫質 (high, 1600px)`、`平衡 (balanced, 1280px)`、`省流 (saver, 960px)` 四檔，透過摺疊工具面板 `#reader-panel-quality` 或設定頁「閱讀器偏好」即時切換並持久化；切換時會清空 `ReaderPreloader` 快取並即時重載當前頁面／跨頁／長條（動態 GIF 與小於 150KB 且未超寬之 JPEG/WebP 會自動旁路保留原檔）
- **瀏覽器與磁碟雙層快取**：HTTP 快取（`max-age=3600`）搭配後端 `page_transcode/` 磁碟快取與 LRU 上限淘汰，重複翻頁秒開且不拖垮低階 NAS CPU

## 架構總覽（v0.7.19 統一雙欄詳情預覽頁）

```
封面卡片 / 隨機選擇
  └── 統一雙欄詳情預覽頁（#manga-preview，z-index: 1500）
        ├── 左欄：封面（點擊開啟純大圖燈箱 #lightbox，z-index: 1650）
        ├── 右欄上：標題、資訊、書籤、開啟資料夾、⋯ 更多選單（換封面/改名/刪除）、標籤區、下一話推薦卡片
        ├── 閱讀模式按鈕（📖 雙頁閱讀 / 📄 單頁閱讀 / 📜 長條式）
        └── 右欄下：頁面縮圖網格（21 張/頁，點擊跳轉）
              └── 點擊縮圖 / 模式按鈕
                    └── 閱讀器（#reader，z-index: 2000）
                          ├── 單頁閱讀（Single Page / `mode: "page"`）
                          ├── 雙頁顯示（Double Mode，含首頁半邊／雙邊、RTL/LTR、3D 翻頁動畫）
                          └── 長條式（Scroll Mode）
```

## 使用者流程

```
點擊封面 → 詳情預覽頁（點擊封面可開純大圖燈箱）
            ├── 點擊縮圖 → 單頁閱讀（跳到指定頁）
            ├── 📖 雙頁閱讀 → 雙頁顯示（從頭）
            ├── 📄 單頁閱讀 → 單頁閱讀（從頭）
            └── 📜 長條式閱讀 → 長條式（從頭）

退出閱讀器（ESC / 右鍵 / ✕ 按鈕）→ 返回詳情預覽頁
退出詳情預覽頁（ESC / 右鍵 / ✕ 按鈕）→ 返回主頁

> **標籤互動（v0.5.0-alpha）**：在詳情預覽頁中可點擊標籤徽章過濾漫畫，或透過 [+ 新增標籤…] 下拉選單（支援 `Enter` 快速套用與失焦收合）為當前漫畫新增標籤。詳見 [前端架構／標籤系統](06-frontend.md#標籤系統v15)。
```

## ESC / 右鍵 關閉順序（v0.7.28 依 z-index 對齊）

```
ESC / 右鍵 關閉順序：閱讀器 → 對話框（封面／改名／刪除／重置／清快取／日誌／設定）→ 純大圖燈箱 → 詳情預覽頁 → 彈出選單 → 篩選面板

注意：
- 閱讀器關閉後會返回詳情預覽頁（若從詳情預覽頁進入），而非直接回到主頁。
- 從詳情頁開啟子對話框（換封面／改名／刪除）時會保留詳情頁於底層，按 ESC 或右鍵取消即可回到詳情頁。
- 右鍵行為與 ESC 鍵完全一致，會阻止瀏覽器原生的右鍵選單。
```

### 閱讀器返回預覽頁機制（v0.4.1-alpha；v0.7.13 改走退場 cleanup）

`Reader.open()` 在進入閱讀器時記錄來源漫畫於模組內部的 `sourceManga`，
`Reader.close()` 在 `closeOverlay()` 退場動效完成後的 cleanup 中檢查此值，若存在則透過注入的 `openMangaPreview(returnManga)` 返回詳情預覽頁（由 `Motion.syncScrollLock()` 維持背景捲動鎖，不再需要額外 `setTimeout`）。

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
│ 📖 雙頁閱讀  📄 單頁閱讀  📜 長條式閱讀 │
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

### Reader.open() 參數化設計
```javascript
async function open(manga, options = {})
// options.mode: "page"（預設）| "double" | "scroll"
// options.pageIndex: 0（預設，0-based）
```

預覽頁的四種進入路徑（詳情預覽頁預設高亮主按鈕為「📖 雙頁閱讀」）：
- 點擊縮圖 → `Reader.open(manga, { mode: "page", pageIndex: i })`
- 「📖 雙頁閱讀」（預設高亮 `btn-primary`）→ `Reader.open(manga, { mode: "double", pageIndex: 0 })`
- 「📄 單頁閱讀」→ `Reader.open(manga, { mode: "page", pageIndex: 0 })`
- 「📜 長條式閱讀」→ `Reader.open(manga, { mode: "scroll", pageIndex: 0 })`

---

## 單頁閱讀（Single Page / `mode: "page"`）

### 特點
- 一次顯示一頁，圖片 `object-fit: contain` 適應視窗
- 黑色背景沉浸體驗
- **無閃爍翻頁與相鄰預載（v0.7.25）**：透過 `frontend/js/reader-preloader.js`（`window.ReaderPreloader`）進行離屏 `Image` + `decode()` 解碼與請求序號防競態，就緒後才原子替換 `#reader-image`；同時於背景預載 `+1 / +2 / -1 / +3` 頁（LRU 上限 16 張）。搭配 `Loading.showReader()` 的 **180ms 延遲顯示門檻**，本機／預載命中完全不會閃出「載入圖片…」覆蓋層，僅在真正耗時（如 NAS 或重型 PDF）時才平滑顯示。
- **微景深呼吸切換動畫（Depth Crossfade，`reader-single.js`）**：翻頁時於 `#reader-single-transition` 疊層播放 280ms 具方向感的微景深呼吸切換（下一頁：舊頁微縮退後並 `4px` 失焦淡出、新頁自微前景對焦淡入；上一頁：鏡像對稱）；同樣採解碼就緒＋雙 `rAF` 同步開播、快速連翻／縮放即時收尾，並可於設定頁「閱讀器偏好」（`reader_single_page_anim`）或摺疊工具面板獨立開關，同時自動尊重 `prefers-reduced-motion`。

### 導覽方式

| 操作 | 行為 |
|------|------|
| ← 鍵 / 底部 ◀ / 左側點擊 / 滑鼠滾輪向上 | 上一頁 |
| → 鍵 / 底部 ▶ / 右側點擊 / 滑鼠滾輪向下 | 下一頁 |
| Home / 底部 ⏮ | 第一頁 |
| End / 底部 ⏭ | 最後一頁 |
| 底部頁碼框輸入數字 + Enter（或失焦） | 跳到指定頁（超出範圍自動夾取） |
| ESC / 右鍵 / ✕ | 關閉閱讀器（若有來源，返回預覽頁） |

### 縮放（`Ctrl / Cmd / Alt + 滾輪`，滑鼠指向式）
- 與雙頁、長條模式統一：`Ctrl / Cmd / Alt + 滾輪`（含觸控板捏合）滑鼠指向式縮放（100%～500%）；無修飾鍵滾輪直接翻頁（由 `reader-wheel.js` 提供觸控板累積門檻與 220ms 冷卻防連跳）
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

## 雙頁顯示模式（Double Mode，`reader-double.js`）

### 特點
- **無縫書脊跨頁與可關閉中央黑線（`reader_spine_shadow`）**：左右頁緊貼中央書脊（間距 0px），透過 CSS `container-type: size` 與 `--page-ar` 依原圖比例精準適應半槽並維持左右等高；預設帶有柔和中央書脊陰影，可於設定頁「閱讀器偏好」或摺疊工具面板關閉「中央書脊黑線」讓跨頁圖完全無縫銜接。
- **首頁半邊／雙邊即時調整（`reader_double_first_single`）**：
  - **半邊（單頁起手，預設）**：第 1 頁獨立顯示於封面半邊（RTL 置於書脊左側、LTR 置於右側），後續以 `[2,3]`、`[4,5]`… 成對並排，適用於帶封面或單邊起手的漫畫。
  - **雙邊（雙頁起手）**：自第 1 頁起成對並排 `[1,2]`、`[3,4]`…，適用於無封面或開篇即跨頁的作品。
  - 可於閱讀器摺疊工具面板或設定頁「閱讀器偏好」即時切換，立即保留當前頁位並持久化至 `user_config/settings.json`。
- **閱讀方向切換（`reader_double_direction`）**：
  - 預設 **右至左（RTL，日漫順序）**：較先頁在右、較後頁在左；點擊左側區域／按 `←` 翻下一組、點擊右側／按 `→` 翻上一組。
  - 可切換為 **左至右（LTR）**：較先頁在左、較後頁在右；點擊右側／按 `→` 翻下一組。
- **3D 翻頁動畫（`reader_page_turn_anim`）**：
  - 翻頁時於 `#reader-flip-layer` 播放 420ms 3D 翻書動畫（依翻頁方向繞書脊中線執行 `rotateY(0 → ±180deg)`，並搭配翻面明暗與落影過渡，全程僅動畫化 `transform` 與 `opacity` 走合成器）。
  - **解碼就緒同步開播**：先於透明預備態（`.is-preparing`）等待 4 張翻頁 `<img>`（`decoding="sync"`）皆完成 `decode()`，再切換至 `.is-active` 並經雙 `requestAnimationFrame` 提交 0° 首幀紋理後才加上 `.is-playing` 啟動動畫，並以 `animationend` 搭配 600ms 保底計時器收尾，避免首次進入雙頁閱讀時圖片尚未解碼就播放動畫而出現透明暗框。
  - 快速連翻或觸發縮放／視窗縮放時會立即收尾前段動畫（`ReaderDouble.cancelFlip()`，同步釋放 `rAF`／監聽器並補齊待顯示跨頁），不卡住畫面。
  - 可於設定頁「閱讀器偏好」或摺疊工具面板關閉（關閉後立即無動畫切換），亦自動尊重系統 `prefers-reduced-motion`。
- **統一頁碼膠囊跳轉（`#reader-spread-badge`）**：底部頁碼以單一膠囊呈現（如 `[ 2–3 ] / 20` 或半邊 `[ 1 ] / 20`），點擊後原地切換為頁碼輸入框供輸入跳頁，失焦／Enter 或按 ESC 還原膠囊。
- **縮放、滾輪翻頁與平移**：無修飾鍵滑鼠滾輪直接翻頁（向下＝下一組跨頁，向上＝上一組跨頁；水平滾輪依 RTL／LTR 方向翻頁，由 `reader-wheel.js` 防觸控板連跳）；雙頁舞台（`#reader-spread-stage`）支援 `Ctrl / Cmd / Alt + 滾輪` 100%～500% 滑鼠指向式縮放、拖曳平移與雙擊重設；放大時自動停用左右點擊翻頁區，方便全區拖曳瀏覽跨頁細節。
- **無閃爍預載與下一話橫幅**：透過 `ReaderPreloader.loadPages()` 並行離屏解碼左右雙圖並背景預載且預解碼相鄰跨頁（`+1 / +2 / -1`，快取條目追蹤 `decoded` 狀態確保命中快取時不跳過解碼）；翻到包含末頁的最後一組跨頁時自動觸發下一話推薦橫幅。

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

### Wrapper 控制佈局原則（v0.7.26 升級為 CSS 變數）

透過獨立模組 `frontend/js/reader-zoom.js`（`window.ReaderZoom`），於 `#reader-strip` 設定 CSS 變數 `--scroll-zoom-width` 與 `.is-zoomed` / `.is-zoomed-in` 類別，一次以 **O(1)** 控制所有 `.reader-strip-wrapper` 寬度：

```css
.reader-strip-wrapper {
    width: var(--scroll-zoom-width, 100%);
    flex-shrink: 0;
}
.reader-strip.is-zoomed-in {
    align-items: flex-start;
    width: max-content;
    min-width: 100%;
}
```

- 延遲載入的新圖片自動繼承當前 `--scroll-zoom-width`，無須遍歷 DOM 或於 `onload` 重複寫入 inline style
- `.reader-viewport.scroll-mode` 啟用 `scrollbar-gutter: stable`，避免縮小時因垂直捲軸消失導致寬度跳動
- 視窗大小改變（`resize`）時以 rAF 節流自動重算 `--scroll-zoom-width` 並維持當前閱讀位置

### 對齊模式動態切換
- **> 100%**：`.is-zoomed-in` → `align-items: flex-start; width: max-content;` — scrollLeft=0 即圖片左緣，可向右完整捲動
- **≤ 100%**：`align-items: center; width: 100%;` — 圖片水平置中，視覺平衡

### 縮放錨點策略（v0.7.26 修正）
- 垂直方向於**所有倍率變更（包含重設回 100%）**皆按比例維持錨點處的閱讀位置，不再跳回第 1 頁頂端
- 水平方向正確換算 `≤ 100%`（置中偏移 `(vpWidth - contentWidth) / 2`）與 `> 100%`（靠左對齊）之間的座標轉換，跨過 100% 縮放不再偏離焦點
- `Ctrl + 滾輪` 自動區分滑鼠離散步進（±15%）與筆電觸控板雙指捏合（連續平滑縮放），並於整個 `#reader` 層攔截 `Ctrl/Cmd + 滾輪` 防止 WebView2 誤縮放整頁

### 操作方式

| 操作 | 行為 |
|------|------|
| 滾輪 | 自然上下捲動頁面 |
| 頂部工具列 `−` / `100%` / `+` | 縮小 / 點擊重設為 100% / 放大（30%～500%） |
| `Ctrl + 滾輪` / `Alt + 滾輪` / 觸控板雙指捏合 | 滑鼠指向式縮放圖片（30%～500%） |
| `+` / `-` / `0`（含 `Ctrl` 組合與小鍵盤） | 放大 / 縮小 / 重設為 100% |
| ← / → | 上下捲動 300px |
| Home / End | 捲到頂 / 捲到底 |
| 拖曳 | 任意倍率皆可拖曳平移（放大時可上下左右自由瀏覽） |
| 雙擊圖片 | 重設縮放回 100%（保留目前閱讀位置） |
| ESC | 關閉閱讀器 |

### 延遲載入與無閃爍預讀（v0.7.25 強化）
- 前 6 頁立即載入（`STRIP_EAGER_COUNT = 6`）
- `IntersectionObserver` 採動態垂直預載邊界（`Math.max(2800, 3 × viewportHeight) px 0px`），並於每次捲動時由 `ReaderPreloader.preloadStripAround()` 主動預讀目前頁前後（前 6 頁／後 1 頁），確保高解析度或超長頁捲動不卡頓
- 單頁佔位圖示（`.reader-strip-placeholder`）預設透明，僅在該頁載入超過 `220ms`（`STRIP_PLACEHOLDER_DELAY_MS`）或載入失敗時才淡入顯示，消除快速捲動時的佔位閃爍；圖片就緒後加上 `.loaded` 切換為 `aspect-ratio: auto`，橫向跨頁不留多餘空白
- 圖片載入後自動套用當前縮放狀態；重建與關閉閱讀器時同步釋放 `stripObserver` 與所有延遲佔位計時器

### Alt 鍵處理
- 閱讀器開啟時阻止 Alt 預設行為（防止 Windows 選單列搶焦點）
- Alt 鍵釋放時重新聚焦 viewport

### 進度指示器
- 底部顯示目前捲動到的頁碼位置
- `scroll` 事件觸發更新
- 依 `.reader-strip-wrapper` 的 `offsetTop` 比對捲動位置**精準**計算目前展示頁（+1px 容差處理壓線），非比例估算（`getScrollCurrentPageIndex()`）；當捲動達底部容差（`SCROLL_END_TOLERANCE_PX`）內時直接回傳最後一頁索引，避免末頁高度小於視窗時頁碼停在倒數第二頁（v0.7.28）

### 讀完最後一頁 — 下一話推薦橫幅（v0.6.1）
- 長條模式捲到底部（30px 容差，`SCROLL_END_TOLERANCE_PX`）時，
  `updateScrollIndicator()` 呼叫 `notifyScrollReachedEnd()` → `NextEpisode.onReaderPageChange()`，
  與單頁閱讀共用同一套橫幅與去重查詢邏輯
- 捲離底部（往上捲）或關閉閱讀器時橫幅隱藏

---

## 模式切換與可摺疊工具面板（`reader-toolbar.js`）

閱讀器頂欄採極簡配置（關閉鈕、標題、精簡狀態與「工具 ▾」按鈕），點擊展開浮動摺疊面板（`#reader-tools-panel`），內含三段式模式切換（`單頁` / `雙頁` / `長條`）、縮放控制、雙頁設定區與目前頁檔名：

```javascript
// frontend/js/reader.js
function setMode(nextMode) {
    // 離開長條模式前先保留目前捲動頁碼（委派至 ReaderScroll）
    if (mode === "scroll" && window.ReaderScroll && d) {
        pageIndex = window.ReaderScroll.getCurrentPageIndex(d.readerViewport);
    }
    mode = nextMode; // "page" | "double" | "scroll"
    applyMode();
}
```

`applyMode()` 負責：
- 同步設定對話框與摺疊工具面板（`ReaderPrefs.syncUI`）並重置滾輪狀態
- 切離長條模式時呼叫 `ReaderScroll.cleanup()` 釋放 `stripObserver` 與佔位計時器
- 單頁模式 → `ReaderPages.loadPage()`
- 雙頁模式 → 依當前頁碼定位所屬跨頁並呼叫 `ReaderPages.loadSpread()`
- 長條模式 → `ReaderScroll.buildStrip()` 建構長條內容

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
