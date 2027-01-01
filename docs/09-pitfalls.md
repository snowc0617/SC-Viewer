# 已知陷阱與開發標準

> 開發時必須注意的關鍵陷阱與編碼規範，避免重複踩坑。

## 陷阱 1：不要在後端使用裸 `print()` 輸出中文

❗ **非常重要**：**所有**後端 `print()` 呼叫**必須使用** `_safe_print()`。

```python
from .utils import safe_print as _safe_print
_safe_print(f"[module] message with possibly non-cp950 chars")
```

**原因**：Windows 繁體中文環境的預設終端編碼是 cp950。當 print() 輸出包含日文漢字（漫畫名稱中很常見）時，會拋出 `UnicodeEncodeError`。若這發生在例外處理常式內，錯誤會向上傳播並銷毀整批掃描結果。

v0.0.0-alpha 已將所有六個後端模組的 print() 替換為 _safe_print()。

---

## 陷阱 2：不要改回 base64 ID

長路徑會導致 Windows 260 字元限制錯誤。

**目前的 MD5 雜湊方案**（前 12 字元）是經過驗證的唯一可行方案：
- base64 編碼完整路徑會超過 260 字元
- Pillow 儲存失敗時沒有合適的 fallback
- `decode_id()` 是相容性 stub，無法反向解碼

---

## 陷阱 3：per_page 預設是 28（不是 20）

- `settings.py` 和 `main.py` Query 參數都要一致設為 28
- 若修改預設值，需同時更新兩處

---

## 陷阱 4：前端更換封面按鈕 — null 參考

必須在 `closeLightbox()` 之前儲存 manga 參考，否則 null 錯誤：

```javascript
DOM.lightboxChangeCover.addEventListener("click", () => {
    const manga = state.lightboxManga;  // ⚠️ 先儲存！
    closeLightbox();
    setTimeout(() => openCoverUploadModal(manga), 150);
});
```

---

## 陷阱 5：掃描器的錯誤隔離

`_scan_single_folder()` 和 `_scan_single_archive()` 內部的例外會被 `scan()` 捕獲，確保一個壞資料夾/壓縮檔不會導致整批掃描失敗。

新功能應遵循此模式：每個獨立單元用 try/except 包裹。

---

## 陷阱 6：封面模態框同時處理新增和更換

`openCoverUploadModal()` 檢查 `manga.has_cover` 來決定 UI 文字：
- `has_cover: false` → 「新增封面」
- `has_cover: true` → 「更換封面」

兩種情況共用同一對話框，修改時需確保兩路徑都正確。

---

## 陷阱 7：縮圖管線必須共用（已於 v0.7.6 修復，v0.7.23 擴充）

✅ **現況**：五條縮圖路徑（封面／頁面 × 檔案／位元組／PIL）共用 `ThumbnailManager._process_and_save()`，並具備原子落盤、JPEG `draft()` 降採樣與 `reducing_gap=2.0`。

⚠️ **歷史問題**：`generate_from_bytes()` 曾對寬度 ≤ 400px 的圖片使用 `img.thumbnail()`（縮放到 400×400 框內），而 `generate()` 對相同情況完全不處理 —— 同一張 300×900 的細長封面，資料夾版是 300×900、壓縮檔版卻變成 133×400。

```python
# ✅ 現在四條路徑都走同一條管線
_process_and_save(img, cache_path, max_width, quality)
  ├── _to_rgb(img)                       # RGBA / P / LA → RGB
  ├── _resize_to_width(img, max_width)   # 僅在 orig_width > max_width 時等比例縮小
  └── img.save(cache_path, "JPEG", quality=..., optimize=True)
```

**教訓**：新增縮圖變體時不要複製縮放程式碼，直接呼叫 `_process_and_save()`。

---

## 陷阱 8：save() 不可靜默吞掉失敗（已於 v0.7.6 修復）

✅ **現況**：`settings`／`bookmarks`／`covers` 的 `save()` 回傳 boolean，寫入失敗時回滾記憶體狀態；API 端點在失敗時回 500，`/api/select-folder` 以 `settings_saved` 旗標回報。

⚠️ **歷史問題**：
```python
def save(self) -> None:
    try:
        # ... write file
    except OSError as e:
        _safe_print(f"[module] write failed: {e}")  # ← 呼叫方無從得知
```

**教訓**：儲存失敗必須讓呼叫方能感知（見 AGENTS.md P3）。API 端點 → 500；批次流程 → 記錄後繼續；狀態類方法 → 回傳 `None` 表示未變更。

---

## 陷阱 9：buildScrollStrip() 的 Observer 生命週期（已於 v0.7.6 修復）

✅ **現況**：`app.js` 以模組層級 `stripObserver` 保存；`buildScrollStrip()` 重建前與 `closeReader()` 關閉時都會 `disconnect()`。

⚠️ **歷史問題**：每次呼叫 `buildScrollStrip()` 都建立新的 `IntersectionObserver` 而從不斷開舊的，切換閱讀模式或重開閱讀器時會累積多個實例。

**教訓**：任何建立 Observer／EventSource／計時器的函式都要有對應的釋放點（見 AGENTS.md J3）。

---

## 陷阱 10：前端 app.js 巨石檔案

❌ **現有問題**：`app.js` 約 3750 行，包含大量前端核心邏輯。任何修改都需在單一檔案中操作，增加合併衝突風險與認知負擔。

✅ **新功能必須拆分到獨立 JS 檔案**（參見 AGENTS.md 開發規範 J1；目前已拆出 16 個獨立模組）。

---

## 陷阱 11：API 端點中重複漫畫查詢邏輯（部分已改善）

⚠️ **現況**（`main.py`）：已抽出共用 `_get_manga_or_404()`，但仍有 4 處端點保留行內 `next((m for m in _manga_list ...))` 查詢。修改查詢邏輯時仍需留意同步。

✅ **新增或修改端點時一律呼叫 `_get_manga_or_404()`**（參見 AGENTS.md 開發規範 P1）。

---

## 開發標準

（以下為 v1.0 至今累積的開發標準，完整規範見 AGENTS.md「開發規範」節）

### safe_print 強制規範
- 所有後端 `print()` → `_safe_print()`
- 從 `backend/utils.py` 導入
- 即使看似安全的純 ASCII 字串也應使用（保持一致性）

### 前端 null guard 策略（v0.1.2-alpha 防禦性重構）
- 設定相關 DOM 操作改用 `document.getElementById()`（不依賴快取的 DOM 參考）
- 所有 DOM 操作加入 null guard：`if (!el) return;`
- `beforeunload` 補上 `per_page` 設定儲存

### 錯誤處理模式
- 後端：每個 API 端點獨立 try/except，回傳適當的 HTTP 錯誤碼
- 前端：`apiCall()` 統一錯誤處理，Toast 通知使用者
- 掃描器：單一單元錯誤不影響整體

### 檔案編碼
- Python 檔案：UTF-8
- JSON 設定檔：UTF-8（`ensure_ascii=False`）
- 前端：`<meta charset="UTF-8">`

### DRY 原則（參見 AGENTS.md 開發規範 P1）
- 3 行以上的重複邏輯即視為需重構的技術債
- 不允許「先複製再重構」— 重構必須在複製之前

### Observer 記憶體管理（參見 AGENTS.md 開發規範 J3）
- 所有 Observer/EventSource/計時器必須在清理時釋放

## 陷阱 12：loadCacheStats() 未使用 apiCall（已於 v0.7.28 修復）

✅ **現況**：`loadCacheStats()` 已改用 `DOM.cacheStatsText` 快取參考與 `apiCall("/cache/stats")`，具備統一錯誤處理。

⚠️ **歷史教訓**：非 `FormData` 上傳的 API 請求切勿使用裸 `fetch()`，避免遺漏統一錯誤處理與 Toast 提示（參見 AGENTS.md J2、J4）。

---

## 陷阱 13：標籤模組中對 _definitions 私有成員的直接存取

❌ **現有問題**：`main.py` 的 `_migrate_manga_data()` 和重新命名邏輯，以及 `scanner.py` 的 `_apply_auto_tags()` 直接存取 `tag_mgr._definitions` 私有成員，破壞封裝。

```python
# main.py:1230-1231 — 直接存取私有 _definitions
if not any(t.get("id") == tid and t.get("is_auto")
           for t in tag_mgr._definitions)
```

✅ **應在 TagManager 中提供公開輔助方法**（如 `is_auto_tag(tag_id)`），避免跨模組存取私有屬性。

---

## 陷阱 14：main.py 重複匯入 shutil（已修復）

✅ **現況**：函式內重複的 `import shutil` 已移除，`backend/main.py` 僅於檔案頂部匯入一次。

⚠️ **教訓**：所有模組匯入應集中在檔案頂部（參見 AGENTS.md P6），不要在函式內重複匯入標準庫。

---

## 陷阱 15：無效懸空檔案引用（已修復）

✅ **現況**：舊版無效的 `MEMORY.md` 已從倉庫移除。

⚠️ **教訓**：文檔中新增跨檔案引用時須確認目標檔案存在，移除檔案時一併清理對應連結。

---

## 陷阱 16：多個模態框使用共用 CSS 類別但行為不一致

❌ **現有問題**（`index.html`）：重新命名對話框和刪除確認對話框複用 `cover-upload-modal` CSS 類別，但各自有不同的 HTML 結構和關閉邏輯。

- `closeRenameModal()` 僅清除 `renameInput.value`，不檢查是否有未保存變更
- `closeDeleteModal()` 沒有在關閉時重置確認按鈕狀態

✅ **所有模態框應遵循 AGENTS.md J6 規範的統一開/關模式**，確保資源清理一致。

---

## 陷阱 17：data-i18n 不適用於 `<option>` 內嵌 span

❌ **問題**：`<span>` 在 `<option>` 內會被瀏覽器忽略。

```html
<!-- ❌ 無效 — span 不會渲染 -->
<option value="12"><span data-i18n="key">12 部</span></option>

<!-- ✅ 正確 — data-i18n 直接加在 option 上 -->
<option value="12" data-i18n="settings.per_page_12">12 部</option>
```

---

## 陷阱 18：batch replace 可能破壞字串拼接

❌ **問題**：使用 `_tt()` 包裝靜態字串時，若該字串同時出現在純字串賦值與字串拼接語境中，bulk replace 可能把 `_tt("key", ...)` 插入 `+ "text"` 內，破壞語法。

✅ **必須**：檢查替換目標的上下文，避免在 `+ "..."` 拼接中套用 `_tt()`。

---

## 陷阱 19：PDF 支援是可選依賴（同 rarfile）

❌ **問題**：PDF 渲染依賴 `pypdfium2`，系統未安裝時匯入會失敗。若把 PDF 當作必備依賴直接匯入，會導致整個後端啟動失敗。

✅ **必須**（`backend/pdf.py` 已遵循）：
```python
try:
    import pypdfium2 as _pdfium
    _PDF_AVAILABLE = True
except ImportError:
    _pdfium = None
    _PDF_AVAILABLE = False
```
- `_PDF_AVAILABLE = False` 時：掃描器跳過 PDF 並 `_safe_print()` 警告，API 回傳 500/404
- 渲染是 CPU/記憶體密集操作：`PDF_PAGE_MAX_WIDTH`（1600px）與 `PDF_PAGE_MAX_SCALE`（2.0）為常數上限，不可刪除
- 每頁渲染於記憶體中（PNG bytes），不寫入硬碟；瀏覽器 HTTP 快取分擔重複渲染
- ⚠ 授權注意：PDF 庫選擇 pypdfium2（Apache-2.0/BSD-3）而非 PyMuPDF（AGPL），因本專案可能閉源公開散布；新增 PDF 依賴前先確認授權相容

---

## 陷阱 20：檔名數字解析的誤判情境（下一話推薦）

❌ **問題**：`backend/next_episode.py` 解析檔名序號時，若無排除規則，以下數字會誤判為話數：
- 日期/年份：`260717.pdf`、`2021.11-2025.10`、`2025年`
- 雜誌回數：`第11回`、`t27.`（章節碼）
- 日文漢字：`一宮夕羽` 的「一」（詞首非標記，不轉換）
- 主標題內數字：`Re_Dive`、`2077`

✅ **必須**：
- 序號僅在「詞尾」或「帶 第/話/巻/卷/Vol/part 標記」時提取（`_TAIL_DIGIT_RE` / `_MARKED_RE`）
- 中文數字轉換僅限詞尾或標記形式（`_TAIL_CN_RE`），避免誤判日文漢字
- `第N回/年/月/日` 以 `(?!回|年|月|日)` 排除；純數字串長度 > 3 位排除
- 合輯範圍（`1+2`、`1-3`、`Ⅰ-Ⅲ`）取最大值為該卷序號；範圍正則前後需 `(?![\d.])` 防「2021.11-2025.10」誤配
- 成對副標題區塊（`~...~`，如「〜寝取られ、堕ちて〜」）每話不同，已在核心系列名比對中移除（`_SUBTITLE_RE`），避免同系列不同副標題無法匹配
- 尾段格式詞（`全彩`、`フルカラー版`、`特典`）與「+附加內容」（`＋聖女アフター特別収録`，`_BONUS_SUFFIX_RE`）會阻斷詞尾序號提取與系列比對，需先剝離
- 方括號慣例上為標籤，但內容若為順序關鍵字（`[前編]`、`【后編】`）需保留（`_SEQUENCE_BRACKET_RE`），否則前後篇系列會失去序號
- 模糊降級路徑（Level 3）需防「序號倒退」：候選序號 ≤ 當前序號、或候選標題是當前標題子串（後日談本涵蓋舊本）時拒絕，避免誤推

⚠ **已知限制**：日文標題與中文翻譯標題（`図書室ノ彼女` vs `圖書館的她`）視為不同系列，不做跨語匹配（保守不誤推）。

---

## 陷阱 21：Windows 無邊框視窗、工作列圖示與 Win11 貼齊列（v0.7.7 → v0.7.29 升級）

❌ **錯誤做法**：
1. 直接用 `webview.create_window(..., frameless=True, maximized=True)`：WinForms 會把 `FormBorderStyle` 設為 `None`、移除 `WS_CAPTION | WS_THICKFRAME | WS_MAXIMIZEBOX`，導致最大化蓋住工作列、無法拖邊緣縮放，且 pywebview 內建 `.pywebview-drag-region` 僅以 JS `mousemove` 呼叫 `SetWindowPos`，**永遠無法觸發 Windows 11 頂端貼齊列（Snap Layouts）或 Aero Snap**。
2. 未呼叫 `SetCurrentProcessExplicitAppUserModelID` 或 `.ico` 僅含單一 32×32 尺寸：以 `python.exe` / `pythonw.exe` 啟動時 Windows 11 工作列會歸類到 Python 並顯示 Python 預設圖示。

✅ **正確做法（v0.7.29 `backend/win32_window.py`）**：
- **啟動最前面先設 AppUserModelID**：在建立任何視窗前呼叫 `set_app_user_model_id("SCViewer.Desktop.App")`，並將 `logo/sclogo.ico` 維持多解析度（16～256px），於 `before_show` 中以 DPI 對應尺寸送 `WM_SETICON`（`ICON_BIG` & `ICON_SMALL`）；`HICON` 須保留參考直到 `WM_NCDESTROY` 才 `DestroyIcon`。
- **以 `WM_NCCALCSIZE` 取代 `FormBorderStyle.None`**：Windows 設 `frameless=False`，在 `before_show` 以 `comctl32.SetWindowSubclass` 攔截 `WM_NCCALCSIZE`（保留 `DefSubclassProc` 的左右下 DWM 縮放邊框，僅把正常狀態 `top` 改回 `original_top`、最大化狀態內縮 `bottom_frame`），實測 2880×1800 200% DPI 下最大化客戶區為 `(0, 0, 2880, 1736)`，與 `MONITORINFO.rcWork` 逐像素完全一致。
- **原生拖曳不得與 pywebview JS 拖曳搶事件**：Windows 啟動前覆寫 `webview.settings["DRAG_REGION_SELECTOR"]` 停用 `customize.js` 的 `SetWindowPos` 迴圈；前端改在達 3px 門檻後呼叫 `start_drag()`，後端以非阻塞 `PostMessageW` 派發至 GUI 執行緒執行 `ReleaseCapture() + SendMessageW(hwnd, WM_NCLBUTTONDOWN, HTCAPTION, lparam)`（不可在 JS Bridge 執行緒用阻塞 `Invoke` 呼叫 `SendMessageW`，會卡死 modal move loop）。
- **pywebview `Event` 回呼參數名陷阱**：`webview/event.py` 僅在函式參數名稱**精確為 `window`** 時才會傳入視窗物件；若寫成 `def on_before_show(win):` 會拋 `TypeError`。
- **SetWindowPos 後才設初始最大化**：在 `before_show` 呼叫 `SetWindowPos(..., SWP_FRAMECHANGED)` 後須重新設定 `window.native.WindowState = Maximized`，否則首幀會以未最大化狀態開啟。
- **64 位元 ctypes 簽章不可省略**：所有 `HWND` / `HICON` / `LRESULT` / `WPARAM` / `LPARAM` 皆須顯式設定 `argtypes` / `restype`（`c_ssize_t` / `c_size_t` / `wintypes.HANDLE`），並使用 `Handle.ToInt64()`，避免 64 位元指標截斷。

---

## 陷阱 22：async 端點中的長時間掃描會阻塞事件迴圈（v0.7.10）

❌ **錯誤做法**：在 `async def` 端點中直接呼叫同步掃描：

```python
@app.post("/api/rescan")
async def rescan():
    _scan_state.value = _ScanState.SCANNING
    _manga_list = scanner.scan()   # 阻塞事件迴圈數十秒
```

掃描期間 FastAPI 無法處理任何其他請求，前端輪詢 `/api/status` 也拿不到進度，
進度條會永遠停在 0%。

✅ **必須**：把同步掃描丟到執行緒，讓事件迴圈可繼續服務狀態查詢：

```python
loop = asyncio.get_running_loop()
_manga_list = await loop.run_in_executor(None, _scan_root_full, _current_root)
```

- `_scan_root_full()` / `_restore_manga_list_for_root()` 是同步函式，供執行緒呼叫
- `_ScanState` 以 `threading.Lock` 保護進度欄位，避免背景執行緒與 API 讀取競爭
- 啟動恢復本來就在 `run_in_executor` 中執行，手動掃描比照辦理

---

## 陷阱 23：日誌系統、`_safe_print` 與無主控台環境（v0.7.11 / v0.7.14）

`frontend` 端日誌檢視只是讀檔；真正的重點在 `backend/logging_setup.py` 與 `run.py`：

- `setup_logging()` 必須在 `run.py` 的 `main()` 與 FastAPI `lifespan` 各呼叫一次（函式本身冪等，
  只會掛一次 handler）。前者讓伺服器執行緒啟動前的訊息入檔，後者涵蓋
  `uvicorn backend.main:app` 的瀏覽器測試模式
- `safe_print()` 只在 `is_configured()` 為 `True` 時改走 logger；未初始化（單元測試）時維持
  終端機輸出，避免測試污染使用者的 `user_config/logs/app.log`
- **logging handler 內不可再呼叫 `safe_print()`**：會遞迴。`_SafeStreamHandler` 直接操作
  `stream.write()` 並以 ASCII 取代不可編碼字元
- **無主控台視窗（`pythonw` / `--windows-console-mode=disable`）下 `sys.stdout` 與 `sys.stderr` 為 `None`**：
  - `setup_logging()` 不掛終端 handler，`_fallback_print()` 也會吞掉 stdout/stderr 的輸出失敗
  - **Uvicorn 預設 `LOGGING_CONFIG` 會直接崩潰**：`uvicorn.logging.ColourizedFormatter.__init__`
    在 `use_colors=None` 時會執行 `sys.stdout.isatty()`，導致 `AttributeError: 'NoneType' object has no attribute 'isatty'`。
    `run.py` 必須傳入 `log_config=None`（並於 `sys.stdout is None` 時設 `access_log=False`），改由
    `configure_uvicorn_logging()` 將 `uvicorn.error` 接到 `app.log` 的共用 `RotatingFileHandler`
  - 不可另建第二個 `RotatingFileHandler` 指向同一 `app.log`，否則 Windows 輪替時會檔案鎖定衝突
  - `run.py` 呼叫 `install_exception_hooks()` 攔截 `sys.excepthook` / `threading.excepthook`，
    避免無主控台時未捕獲例外遺失；`backend/main.py` 亦不可依賴只印向 `stderr` 的 `traceback.print_exc()`
- 清除日誌直接 `seek(0)` + `truncate(0)` 操作 `RotatingFileHandler.stream`；不要 `unlink()`
  正在開啟的 `app.log`（Windows 會因檔案鎖定失敗）
- 日誌檔與輪替備份（`app.log.1` ~ `.3`）都在 `user_config/` 內，已由 `.gitignore` 忽略

---

## 陷阱 24：`display: none` 無法被過渡，退場動效必須兩段式（v0.7.13）

❌ **問題**：v0.7.12 以前全站只有進場動效（overlay 根元素上的 `animation: fadeIn`，
靠 `display: none → flex` 自動重播），關閉則一律 `el.style.display = "none"` 硬切。
之所以「寫不出退場」，不是漏了 CSS，而是 **`display` 無法被 `transition` 補間** ——
元素一旦 `display: none` 就立刻離開版面，任何 opacity/transform 都來不及演。

✅ **必須**（`frontend/js/motion.js` 已封裝）：
```javascript
// 1. 加上 .is-closing（CSS 對應退場 keyframes）
// 2. 等固定時長（setTimeout，不要依賴 animationend：背景分頁時不會觸發）
// 3. 才執行 cleanup（設 display:none、清 DOM、重設 state）並 syncScrollLock()
Motion.exit(root, cleanup, Motion.EXIT_MODAL_MS);
```

連帶的三個坑：

- **清理不能提前**：原本 9 個 `closeXxx()` 第一步就 `img.src = ""` / `innerHTML = ""`，
  直接加退場會變成「內容先消失、空殼才淡出」。清理一律搬進 `cleanup` 回呼。
- **背景捲動鎖不可用裸賦值**：解鎖被延後後，若後開的模態框先鎖、前一個的延遲解鎖後到，
  就會把新視窗解鎖。改用 `Motion.syncScrollLock()` 依「目前還有沒有可見 overlay」重算
  （`openOverlay()` / `closeOverlay()` 會自動呼叫）。
- **重開要取消退場**：`Motion.enter()`／`Motion.abort()` 必須在開啟前呼叫，否則
  `.is-closing` 的 `animation-fill-mode: forwards` 會讓元素停在 opacity 0。

⚠️ 時長雙來源：CSS 的 `--motion-exit-*` 與 `motion.js` 的 `EXIT_*_MS` 是同一組值，
調整時必須兩邊同步；`app.js` 的 `MODAL_SWITCH_DELAY_MS`（150ms）刻意比模態框退場
（160ms）短 10ms，讓燈箱→預覽頁的交接重疊一格，避免中間閃一幀封面牆。

---

## 陷阱 25：`innerHTML = ""` 會連子元素覆蓋層一起刪掉（v0.7.13 修復）

❌ **既有 Bug**：`#grid-loading-overlay` 是 `#manga-grid` 的**子元素**（要靠父層
`position: relative` 定位），但 `renderGrid()` 用 `grid.innerHTML = ""` 清空網格後重填卡片，
把覆蓋層一起刪掉了。結果：**第一次渲染之後 `Loading.showGrid()` 就永遠找不到元素而靜默失效**，
翻頁／篩選時的「載入中」提示再也不會出現（而且不會報錯，非常難察覺）。

✅ **修正**（`renderGrid()`）：清空重填後把快取的覆蓋層重新掛回
```javascript
grid.innerHTML = "";
grid.appendChild(fragment);
if (DOM.gridLoadingOverlay) grid.appendChild(DOM.gridLoadingOverlay);
```

✅ **原則**：只要容器會用 `innerHTML = ""` 或 `replaceChildren()` 重繪，**常駐的子元素
（覆蓋層、進度條、空狀態）都必須另外快取並重新掛回**，或改為重繪卡片容器而非整個父層。

---

## 陷阱 26：鎖定背景捲動會讓整頁位移 8px（v0.7.13 修復）

❌ **問題**：`body` 的 `overflow-y: auto` 會被**傳播到 viewport**（`html` 的 overflow 是 `visible`），
所以「開啟模態框時鎖住背景捲動」＝把 viewport 的捲軸關掉。捲軸一消失，可用寬度多出約 8px，
背後的封面牆、卡片寬度、Header 搜尋框全部跟著位移（實測 `clientWidth` 1238 → 1246、
卡片寬 181.66px → 183px、卡片左緣不動但整排往右滑），關閉時再跳回來。

⚠️ 這個坑與動效無關、v0.7.12 以前就存在，但**加上退場動效後注意力會被拉過去**，
變成明顯的「背景閃一下／跳一下」。

✅ **修法**（`style.css`）：讓捲軸槽永遠保留，鎖定與解鎖都佔同一塊空間
```css
html {
    scrollbar-gutter: stable;
}
```
- 不要改用 `body { scrollbar-gutter: stable }` —— body 的捲軸是**傳播**出去的，
  實際的捲軸容器是 viewport，量測過寫在 `body` 上無效（背景照樣位移 8px）
- 也不要改成「鎖定時補 `padding-right`」的 JS 方案：多一份狀態、又多一次強制 reflow，
  CSS 一行就能解決
- WebView2／Chromium 94+、Firefox 97+ 支援；舊 WKWebView 不支援時只是退回原本行為，不會出錯
- 修完要驗證的是**幾何**不是「看起來有沒有動」：鎖定前後 `#manga-grid` 寬度、
  `.manga-card` 寬度、`#search-input` 左緣三者必須完全相同，且 `scrollY` 不得被重置

---

## 陷阱 27：FastAPI `async def` 內執行同步縮圖／壓縮檔 I/O 會卡死事件迴圈（v0.7.23 修復）

❌ **既有瓶頸**：`get_manga_page_thumb`、`get_thumbnail`、`get_manga_pages`、`get_manga_page` 曾全部宣告為 `async def`，但內部皆為同步的 Pillow 解碼、ZIP/RAR 讀取與 `iterdir()`，沒有 `await` 也沒有丟進執行緒池。結果瀏覽器同時發出的 21 頁預覽縮圖請求被迫在單一 Event Loop 執行緒排隊串行（21 頁高解析度 ZIP 預覽實測耗時 3.7～5 秒），多核 CPU 全在閒置。

✅ **修法**（v0.7.23）：
- 阻塞型媒體／縮圖端點一律改用同步 **`def`**，讓 FastAPI 自動分派至執行緒池多核並行（Pillow C 實作會釋放 GIL）
- **併發三道防護**：
  1. **原子寫入 + 單鍵鎖**：`_process_and_save()` 寫入唯一 `.tmp` 後 `os.replace()`，避免 Windows 併發寫檔 `PermissionError` 或半殘破圖；`acquire_cache_lock()` 防同縮圖重複生成，`worker_slot()` 限制同時解碼數
  2. **`pypdfium2` 必須加鎖**：PDFium 底層 C 函式庫**非執行緒安全**，`backend/pdf.py` 所有 `PdfDocument` 呼叫皆以 `_PDF_LOCK` 保護，渲染後 `bitmap.to_pil().copy()` 脫離底層緩衝區
  3. **不可常駐 `ZipFile` 句柄**：Windows 下保持 ZIP 開啟會鎖死檔案導致無法改名／刪除，且 `ZipFile` 不可跨執行緒共用；`backend/page_cache.py` 僅快取純字串檔名清單並以 `(st_mtime_ns, st_size)` 自動失效

---

## 陷阱 28：Nuitka 產物缺少 `SC-Viewer.exe.config` 時，低完整性目錄或未解除封鎖的 ZIP 會導致 `clr_loader` 無法載入 `Python.Runtime.dll`

❌ **問題**：在帶有 Windows `Low Mandatory Level` 的目錄（例如特定開發／沙盒工作區）或從網路下載後未手動「解除封鎖（Mark of the Web / `Zone.Identifier`）」的 ZIP 解壓目錄下直接執行 `dist/run.dist/SC-Viewer.exe`（舊版為 `run.exe`）時，後端能正常啟動，但進入 `webview.start()` 載入 `winforms` 後端會立即拋出：
```text
RuntimeError: Failed to resolve Python.Runtime.Loader.Initialize from ...\pythonnet\runtime\Python.Runtime.dll
```
原因是 .NET Framework 4.x 預設禁止 CLR 從不可信／低完整性來源解析託管組件入口點。

✅ **修法**：`build_nuitka.py` 於編譯完成後呼叫 `write_dotnet_config()`，在 `SC-Viewer.exe` 同層寫入標準 .NET 應用程式組態檔 `SC-Viewer.exe.config`：
```xml
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <runtime>
    <loadFromRemoteSources enabled="true" />
  </runtime>
</configuration>
```
發布 ZIP 或透過 `installer/SC-Viewer.iss` 打包安裝檔時，必須保留 `SC-Viewer.exe.config` 與 `SC-Viewer.exe` 同層，確保終端使用者直接啟動即可正常運行。

---

## 相關文檔

- [開發規範與審查清單](11-coding-standards.md) — P1–P7、J1–J8、G1–G5 完整程式碼範例與提交檢查清單
- [漫畫掃描器](03-scanner.md) — ID 系統與 safe_print 詳細說明
- [後端 API](02-backend-api.md) — per_page 參數、端點實作
- [前端架構](06-frontend.md) — null guard 策略、Observer 管理、動效與退場（motion.js）
- [縮圖與快取](04-thumbnail.md) — 共用縮圖管線 `_process_and_save()`
- [資料管理器](05-data-managers.md) — save() 回傳值契約與回滾
- [設定檔與快取](10-config.md) — 日誌檔位置與輪替
- [漫畫閱讀器](07-reader.md) — stripObserver 生命週期
- [桌面進入點](08-run-entry.md) — 無邊框視窗與 `WindowControls`
