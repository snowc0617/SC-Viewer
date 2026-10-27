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

## 陷阱 7：縮圖管線必須共用（已於 v0.7.6 修復）

✅ **現況**：四條縮圖路徑（封面／頁面 × 檔案／位元組）共用 `ThumbnailManager._process_and_save()`。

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

**教訓**：儲存失敗必須讓呼叫方能感知（見 agent.md P3）。API 端點 → 500；批次流程 → 記錄後繼續；狀態類方法 → 回傳 `None` 表示未變更。

---

## 陷阱 9：buildScrollStrip() 的 Observer 生命週期（已於 v0.7.6 修復）

✅ **現況**：`app.js` 以模組層級 `stripObserver` 保存；`buildScrollStrip()` 重建前與 `closeReader()` 關閉時都會 `disconnect()`。

⚠️ **歷史問題**：每次呼叫 `buildScrollStrip()` 都建立新的 `IntersectionObserver` 而從不斷開舊的，切換閱讀模式或重開閱讀器時會累積多個實例。

**教訓**：任何建立 Observer／EventSource／計時器的函式都要有對應的釋放點（見 agent.md J3）。

---

## 陷阱 10：前端 app.js 巨石檔案

❌ **現有問題**：`app.js` 超過 2380 行，包含所有前端邏輯。任何修改都需在單一檔案中操作，增加合併衝突風險與認知負擔。

✅ **新功能必須拆分到獨立 JS 檔案**（參見 agent.md 開發規範 J1）。

---

## 陷阱 11：API 端點中重複漫畫查詢邏輯

❌ **現有問題**（`main.py`）：7 個 API 端點各自重複相同的漫畫查詢與 404 檢查。修改查詢邏輯時需改 7 處。

```python
# 在 7 個端點中皆出現
manga = next((m for m in _manga_list if m["id"] == manga_id), None)
if not manga:
    raise HTTPException(status_code=404, detail="找不到指定的漫畫")
```

✅ **應抽取為共用輔助函式**（參見 agent.md 開發規範 P1）。

---

## 開發標準

（以下為 v1.0 至今累積的開發標準，完整規範見 agent.md「開發規範」節）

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

### DRY 原則（參見 agent.md 開發規範 P1）
- 3 行以上的重複邏輯即視為需重構的技術債
- 不允許「先複製再重構」— 重構必須在複製之前

### Observer 記憶體管理（參見 agent.md 開發規範 J3）
- 所有 Observer/EventSource/計時器必須在清理時釋放

## 陷阱 12：loadCacheStats() 未使用 apiCall

❌ **現有問題**（`app.js`）：`loadCacheStats()` 直接使用 `fetch()` 而非 `apiCall()`，沒有統一錯誤處理和 Toast 通知。

```javascript
// app.js:1037 — 應使用 apiCall
const response = await fetch(`${API_BASE}/cache/stats`);
```

✅ **應統一使用 `apiCall()` 或使用 `DOM.cacheStatsText` 緩存參考**（參見 agent.md 開發規範 J2, J4）。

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

## 陷阱 14：main.py 重複匯入 shutil

❌ **現有問題**（`main.py`）：`import shutil` 在檔案頂部（第 11 行）和 `_clean_page_thumbs_cache()` 內部（第 130 行）重複匯入。

```python
# main.py:11
import shutil
# main.py:130 — 重複匯入
import shutil
```

✅ **應刪除函式內的 `import shutil`**。Python 匯入是冪等的，但多餘的重複匯入違反 P6 規範（import 應集中在檔案頂部）。

---

## 陷阱 15：MEMORY.md 指向不存在的檔案

❌ **現有問題**（`MEMORY.md`）：僅包含一行 `cp950-encoding-fix.md`，但該檔案在倉庫中不存在。

✅ **應刪除或更新 `MEMORY.md`**，確保其內容有效。

---

## 陷阱 16：多個模態框使用共用 CSS 類別但行為不一致

❌ **現有問題**（`index.html`）：重新命名對話框和刪除確認對話框複用 `cover-upload-modal` CSS 類別，但各自有不同的 HTML 結構和關閉邏輯。

- `closeRenameModal()` 僅清除 `renameInput.value`，不檢查是否有未保存變更
- `closeDeleteModal()` 沒有在關閉時重置確認按鈕狀態

✅ **所有模態框應遵循 agent.md J6 規範的統一開/關模式**，確保資源清理一致。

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

## 陷阱 21：無邊框視窗的最大化與內容區落差（v0.7.7）

❌ **錯誤做法**：`webview.create_window(..., frameless=True, maximized=True)`。

實測（2880×1800、200% DPI）：

| 狀態 | 視窗矩形 | 結果 |
|------|----------|------|
| `maximized=True` | `(0, 0, 2880, 1800)` | 連工作列一起蓋住 |
| 工作區 `SPI_GETWORKAREA` | `(0, 0, 2880, 1736)` | 正確的可視範圍 |

另外，最大化狀態下 `pywebviewMoveWindow`（`easy_drag` / drag region 的拖曳）會失效。

✅ **必須**：
- 以工作區矩形 `move + resize` 模擬最大化，狀態由 `WindowControls._maximized` 自己記
  （不要呼叫 `window.maximize()`）
- **內容區會比要求尺寸小**（本機 200% DPI 下約 13×36 CSS px）：建立視窗後由前端回報
  `window.innerWidth / innerHeight`，`viewport_ready()` 量出差值補在後續 `resize()`
  上並重貼一次，否則四周會留縫
- 工作區座標必須用**邏輯像素**：`SPI_GETWORKAREA` 回傳物理像素，需除以
  `GetDpiForSystem() / 96`；前端端則直接用 `screen.avail*`（CSS 像素）最準確，
  也能正確處理多螢幕
- 拖曳只能靠 `.pywebview-drag-region`（`easy_drag=False`），否則整個視窗都會被誤拖

⚠ **已知限制**：`frameless` 會把 `FormBorderStyle` 設為 `None`，原生縮放邊框消失，
`resizable=True` 不再生效；螢幕邊緣的 Aero Snap 也不適用。

---

## 相關文檔

- [漫畫掃描器](03-scanner.md) — ID 系統與 safe_print 詳細說明
- [後端 API](02-backend-api.md) — per_page 參數、端點實作
- [前端架構](06-frontend.md) — null guard 策略、Observer 管理
- [縮圖與快取](04-thumbnail.md) — 共用縮圖管線 `_process_and_save()`
- [資料管理器](05-data-managers.md) — save() 回傳值契約與回滾
- [漫畫閱讀器](07-reader.md) — stripObserver 生命週期
- [桌面進入點](08-run-entry.md) — 無邊框視窗與 `WindowControls`
