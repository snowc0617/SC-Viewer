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

## 陷阱 7：generate() 與 generate_from_bytes() 行為不一致

❌ **現有 Bug**（`thumbnail.py`）：`generate_from_bytes()` 對寬度 ≤ 400px 的圖片使用 `img.thumbnail()`（縮放到 400×400 框內），但 `generate()` 對相同情況不做任何處理。

```python
# generate() — 不做處理（正確行為）
if orig_width > MAX_WIDTH:
    ratio = MAX_WIDTH / orig_width
    new_height = int(orig_height * ratio)
    img = img.resize((MAX_WIDTH, new_height), Image.LANCZOS)

# generate_from_bytes() — 錯誤使用 thumbnail
else:
    img.thumbnail((MAX_WIDTH, MAX_WIDTH), Image.LANCZOS)  # ← 會縮小窄圖片！
```

**影響**：窄圖片（如寬度 200px）從壓縮檔生成縮圖時會被不必要地縮小。

---

## 陷阱 8：save() 方法靜默吞掉失敗

❌ **現有問題**：`settings.py`、`bookmarks.py`、`covers.py` 的 `save()` 方法捕獲 `OSError` 後僅 `_safe_print()`，不回傳任何錯誤訊號。呼叫方無法得知儲存失敗。

```python
def save(self) -> None:
    try:
        # ... write file
    except OSError as e:
        _safe_print(f"[module] write failed: {e}")  # ← 靜默失敗
```

---

## 陷阱 9：buildScrollStrip() 的 Observer 記憶體洩漏

❌ **現有 Bug**（`app.js`）：每次呼叫 `buildScrollStrip()` 都建立新的 `IntersectionObserver`，但從不斷開 (disconnect) 舊的。切換模式或重新開啟閱讀器時會累積多個 Observer 實例。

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

## 相關文檔

- [漫畫掃描器](03-scanner.md) — ID 系統與 safe_print 詳細說明
- [後端 API](02-backend-api.md) — per_page 參數、端點實作
- [前端架構](06-frontend.md) — null guard 策略、Observer 管理
- [縮圖與快取](04-thumbnail.md) — generate vs generate_from_bytes 行為差異
- [資料管理器](05-data-managers.md) — save() 方法的錯誤處理
- [漫畫閱讀器](07-reader.md) — buildScrollStrip Observer 生命週期
