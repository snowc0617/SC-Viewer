# 開發規範與程式碼審查清單

> 本文件承接 [`AGENTS.md`](../AGENTS.md)「開發規範」一節的詳細程式碼範例與提交前檢查清單。
> 所有條目編號（`P1–P7`、`J1–J8`、`G1–G5`）與 `AGENTS.md` 及 [`09-pitfalls.md`](09-pitfalls.md) 保持一致。

---

## Python 後端開發規範

### P1. 消除重複邏輯 — DRY 原則

❌ **禁止**：在多個 API 端點重複漫畫查詢邏輯：
```python
manga = next((m for m in _manga_list if m["id"] == manga_id), None)
if not manga:
    raise HTTPException(status_code=404, detail="找不到指定的漫畫")
```

✅ **必須**：抽取為模組層級共用輔助函式：
```python
def _get_manga_or_404(manga_id: str) -> dict:
    manga = next((m for m in _manga_list if m["id"] == manga_id), None)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")
    return manga
```

同樣規則適用於：
- `scanner.py`：資料夾／壓縮檔／PDF 掃描共用 `_build_manga_info()` 建立 `manga_info`
- `thumbnail.py`：封面／頁面 × 檔案／位元組／PIL 五條路徑共用 `_process_and_save()`

### P2. 圖片處理邏輯必須一致

新增任何縮圖變體（file／bytes／PIL、cover／page）時一律呼叫 `ThumbnailManager._process_and_save()`，不得自行複製縮放邏輯。縮放規則僅在超出 `max_width` 時等比例縮小（小圖不放大、不裁成方框）：
```python
if orig_width > max_width:
    ratio = max_width / orig_width
    new_height = int(orig_height * ratio)
    img = img.resize((max_width, new_height), Image.LANCZOS)
```

### P3. `save()` 方法不可靜默吞掉錯誤

所有資料管理器（`settings.py`、`bookmarks.py`、`covers.py`、`tags.py`、`scan_cache.py`）的持久化方法必須回傳 `bool`，寫入失敗時回滾記憶體狀態：
```python
def save(self) -> bool:
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(self._settings, f, ensure_ascii=False, indent=2)
        return True
    except OSError as e:
        _safe_print(f"[settings] write failed: {e}")
        return False
```

呼叫方處理契約：
- **API 端點**：收到 `False` 回傳 `HTTPException(500, "…寫入失敗，請確認 user_config/ 的寫入權限與磁碟空間")`
- **批次流程**（刪除／重新命名後的關聯資料遷移）：`_safe_print()` 記錄後繼續，不中斷主操作
- **狀態切換方法**（如 `toggle()`）：寫入失敗時回傳 `None` 表示未變更

### P4. 檔案操作前必須檢查存在性

依賴外部目錄或檔案的操作前先檢查存在性，提供清楚的錯誤訊息：
```python
if not frontend_dir.is_dir():
    raise RuntimeError(f"前端目錄不存在：{frontend_dir}")
```

### P5. API 端點結構規範

```python
@app.get("/api/endpoint")
async def endpoint_name(
    param: type = Query(default, ge=min, le=max, description="說明")
):
    """中文 docstring：說明端點用途、參數、回傳格式"""
    # 1. 參數驗證與邊界檢查
    # 2. 核心邏輯（同步重 I/O 應交由執行緒池避免阻塞事件迴圈）
    # 3. 回傳標準格式 JSON
```

- 使用 FastAPI `Query`／`Path`／`File` 驗證參數，不手動檢查型別
- 錯誤一律擲出 `HTTPException`，不回傳自訂 error JSON
- 所有端點 docstring 使用繁體中文

### P6. 匯入順序規範

```python
# 1. 標準庫
import hashlib
from pathlib import Path

# 2. 第三方庫
from PIL import Image
from fastapi import FastAPI

# 3. 本地模組
from .utils import safe_print as _safe_print
```

- 不使用 `import *`，所有匯入集中於檔案頂部
- 可選依賴（`rarfile`、`natsort`、`pypdfium2`）以 `try/except` 包裹並設定 `_AVAILABLE` 旗標

### P7. 錯誤隔離模式

批次處理時，單一項目失敗不得中斷整體流程：
```python
for item in items:
    try:
        process_single(item)
    except Exception as e:
        _safe_print(f"[module] skipped bad item {item}: {e}")
```

---

## JavaScript 前端開發規範

### J1. 單一檔案不得超過 1500 行

`frontend/js/app.js` 為既有歷史巨石檔案，過渡期規則如下：
- **小幅修改現有功能**：可留在 `app.js`
- **新增功能**：必須建立獨立 JS 檔案（IIFE 封裝），在 `frontend/index.html` 以 `<script>` 引入
- **重構現有功能**：若修改超過 50 行，應拆出至獨立模組，透過依賴注入或既有關聯介面呼叫共用邏輯

### J2. DOM 操作必須使用快取參考

已快取於 `DOM.*` 的節點禁止再以 `document.getElementById()` 重複查詢；僅動態生成的節點可直接查詢，且必須加上 null guard：
```javascript
const el = document.getElementById("dynamic-element");
if (!el) return;
```

### J3. 動態建立的 Observer／計時器必須有生命週期管理

任何建立 `IntersectionObserver`、`EventSource`、`setInterval` 或 `setTimeout` 的函式，重建前與關閉視圖時皆須釋放舊實例：
```javascript
let stripObserver = null;

function buildScrollStrip() {
    if (stripObserver) stripObserver.disconnect();
    stripObserver = new IntersectionObserver(/* ... */);
}

function closeReader() {
    if (stripObserver) {
        stripObserver.disconnect();
        stripObserver = null;
    }
}
```

### J4. API 請求必須透過 `apiCall()` 統一處理

禁止直接呼叫裸 `fetch()`（避免遺漏錯誤處理與 Toast 提示）。唯一例外為 `FormData` 上傳（因不可指定 JSON `Content-Type`）。

### J5. 魔術數字必須定義為命名常數

在檔案頂部集中宣告常數，避免邏輯中散落未命名數字：
```javascript
const ZOOM_STEP = 0.15;
const ZOOM_MIN = 0.3;
const ZOOM_MAX = 5.0;
const TOAST_DURATION_MS = 3000;
const COVER_FILE_MAX_SIZE = 20 * 1024 * 1024;
```

### J6. 模態框操作必須遵循統一模式

開／關一律走 `openOverlay()`／`closeOverlay()`（底層由 `js/motion.js` 管理兩段式退場與背景捲動鎖）：
```javascript
function openXxxModal() {
    // 1. 初始化／重設狀態與 DOM 內容
    // 2. DOM.xxx.style.display = "flex";
    // 3. openOverlay(DOM.xxx);
}

function closeXxxModal() {
    closeOverlay(DOM.xxx, () => {
        // 清理一律延後到退場動效結束後才執行：
        // 1. DOM.xxx.style.display = "none";
        // 2. 清除圖片 src 與暫存狀態
        // 3. 斷開 Observer／計時器
    });
}
```

- 不可在退場前先清空 `src`／`innerHTML`（會出現空殼淡出）
- 不可裸賦值 `document.body.style.overflow`（詳見 [`09-pitfalls.md`](09-pitfalls.md) 陷阱 24、26）
- 退場時長沿用 `window.Motion.EXIT_*_MS` 常數

### J7. 狀態變更必須透過集中式函式

避免跨函式散落修改 `state.*` 屬性；應透過資料載入或集中式狀態更新函式同步維護相關欄位。

### J8. 參數驗證防禦性程式設計

接受外部參數的函式入口先檢查必要欄位與型別：
```javascript
function openLightbox(manga) {
    if (!manga || !manga.id) {
        console.error("[Lightbox] invalid manga object");
        return;
    }
    // ...
}
```

---

## 程式碼審查檢查清單

每次提交前自我檢查：

### 後端檢查
- [ ] 所有 `print()` 使用 `_safe_print()`
- [ ] API 端點使用 FastAPI 參數驗證（`Query`／`Path`／`File`）
- [ ] 錯誤情況擲出 `HTTPException`（非自訂 error JSON）
- [ ] 無 3 行以上重複邏輯（已抽為共用輔助函式）
- [ ] `save()` 方法回傳 `bool`，失敗時回滾記憶體狀態
- [ ] 檔案／目錄操作前有存在性檢查
- [ ] 縮圖生成一律走 `ThumbnailManager._process_and_save()`
- [ ] 匯入集中於檔頭且順序正確（標準庫 → 第三方 → 本地）

### 前端檢查
- [ ] 新功能拆至獨立 IIFE 檔案（非繼續堆在 `app.js`），透過依賴注入或既有介面銜接
- [ ] 已快取節點使用 `DOM.*`（動態節點加 null guard）
- [ ] Observer／計時器有建立與銷毀管理
- [ ] 非 `FormData` 請求統一使用 `apiCall()`
- [ ] 魔術數字定義為檔案頂部命名常數
- [ ] 模態框走 `openOverlay()`／`closeOverlay()`，清理延後至退場結束
- [ ] 外部參數有基本驗證，且未新增全域變數

### 文檔與驗證
- [ ] 相關 `docs/*.md` 已同步更新
- [ ] `docs/changelog.md` 已新增版本條目（主檔超過 10 個版本時封存最舊至 `docs/changelog-archive.md`）
- [ ] 已執行 `python -m pytest tests/ -v`，改動檔案已通過 `py_compile`／`node --check`

---

## 相關文檔

- [AGENTS.md](../AGENTS.md) — AI 助手精簡入口與速查規則
- [已知陷阱](09-pitfalls.md) — 歷史回歸案例與除錯教訓
- [前端架構](06-frontend.md) — 模組清單、`motion.js` 與 UI 設計細節
- [資料管理器](05-data-managers.md) — `save()` 與 `reset()` 回滾契約
