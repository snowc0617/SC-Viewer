# 設定檔與快取結構

> SC-Viewer 的所有持久化檔案位置與結構說明。

## JSON 設定檔（`user_config/` 目錄，v0.5.4-alpha 整合）

### `user_config/settings.json`
```json
{
  "theme": "dark",
  "root_folder": null,
  "sort": "name",
  "order": "asc",
  "per_page": 28,
  "last_page": 1,
  "lang": "zh-TW"
}
```
預設值由 `backend/settings.py` 定義，`lang` 在首次啟動時自動偵測 OS locale。`sort` 合法值：`name` / `date_modified` / `file_count` / `random`（`random` 僅持久化排序模式，種子不持久化，每次啟動由前端重新產生）。

### `user_config/bookmarks.json`
```json
{
  "ids": ["abc123def456", "789012abc345"]
}
```
儲存書籤的漫畫 ID 列表，使用 Python `set` 做 O(1) 查詢。

### `user_config/custom_covers.json`
```json
{
  "covers": {
    "abc123def456": ".thumb_cache/custom_covers/abc123def456.jpg"
  }
}
```
漫畫 ID → 自訂封面圖片路徑的對應表。

### `user_config/tag_definitions.json`（v0.5.0-alpha 新增）
```json
{
  "tags": [
    {"id": "t_abc123", "name": "連載中", "color": "#4ade80"},
    {"id": "t_def456", "name": "已完結", "color": "#60a5fa"}
  ]
}
```
使用者自訂的標籤定義，包含 ID、名稱、顏色。**此檔案可匯出/匯入**，方便跨裝置共用標籤庫。

### `user_config/manga_tags.json`（v0.5.0-alpha 新增）
```json
{
  "mappings": {
    "abc123def456": ["t_abc123", "t_def456"],
    "789012abc345": ["t_abc123"]
  }
}
```
漫畫 ID → 標籤 ID 列表的對應表。**此檔案不可匯出/匯入**，因為漫畫 ID 與本機資料夾綁定，跨裝置無效。
掃描時的自動標籤（`[xxx]` 檔名解析）改為**批次寫入**：整個掃描結束後僅寫入一次，且僅在標記有實際變更時才寫入。

### `user_config/scan_cache.json`（v0.7.0-alpha 新增）
```json
{
  "roots": {
    "D:/manga": {
      "saved_at": "2026-08-16T06:30:00+00:00",
      "top_level": ["作品A", "作品B", "系列C.cbz"],
      "manga_list": [ {manga_info...}, ... ]
    }
  }
}
```
掃描清單快取（manifest）：完整掃描結束後將漫畫中繼資料與頂層項目名稱持久化，
第二次啟動時僅以**一次頂層列舉**驗證清單是否仍有效，一致即直接載入，跳過整個 NAS/SMB 重新掃描。

- 驗證規則：頂層項目名稱集合完全一致即直接載入；頂層有新增或刪除時改走**增量掃描**（只掃新增項目並剔除已刪除項目）；快取結構無效或缺少快取時才執行完整掃描
- 最多保留 5 個根目錄的快取（`MAX_ROOTS`）
- 重新命名/刪除漫畫時會同步更新快取；外部（檔案總管）直接變更資料夾內內容時，需手動「重新掃描」才會反映
- 封面縮圖採**惰性過期驗證**：啟動不逐部 stat，僅在 `/api/thumbnail/{id}` 被前端請求時比對封面 mtime，過期才重新生成

---

## 日誌（`user_config/logs/`，v0.7.11）

```
user_config/logs/
├── app.log          # 目前日誌（UTF-8）
├── app.log.1        # 輪替備份（最多 3 份）
├── app.log.2
└── app.log.3
```

- 格式：`%Y-%m-%d %H:%M:%S [LEVEL] 訊息`
- 輪替：單檔 2MB、保留 3 份備份（`RotatingFileHandler`）
- 寫入來源：所有 `backend` 的 `_safe_print()`、`uvicorn.error`（伺服器啟動／綁定失敗／ASGI 錯誤）與未捕獲例外（`sys.excepthook` / `threading.excepthook`）；`run.py` 與 FastAPI lifespan 會呼叫
  `setup_logging()`（冪等）
- 等級：預設 INFO，可用環境變數 `SCVIEWER_LOG_LEVEL=DEBUG` 調整
- 檢視：前端頂欄「⋯」更多選單 →「日誌」（每 2 秒自動更新，可重新整理／清除）
- 清除：`DELETE /api/logs` 同時刪除 `app.log.1` ~ `.3`
- 日誌系統未初始化（例如單元測試直接呼叫模組）時，`_safe_print()` 仍走安全終端機輸出

---

## 快取目錄（`.thumb_cache/`）

```
.thumb_cache/
├── abc123def456.jpg              # 封面縮圖（400px 寬，JPEG 75%）
├── def789ghi012.jpg              # 命名：{manga_id}.jpg
├── ...
├── custom_covers/                # 使用者上傳的自訂封面原圖
│   ├── abc123def456.jpg          # 命名：{manga_id}.{ext}
│   └── ...
└── page_thumbs/                  # 頁面預覽縮圖（跨重啟保留，200MB LRU 淘汰，v0.7.24）
    ├── abc123def456_0.jpg        # 命名：{manga_id}_{page_index}.jpg
    ├── abc123def456_1.jpg        # 200px 寬，JPEG 60%
    └── ...
```

### 封面縮圖
- 生成時機：掃描漫畫時自動生成
- 比對：以原始圖片的 mtime 判斷是否需要重新生成
- 清理：`clean_orphans()` 在掃描後刪除孤立快取
- 保留：`custom_covers/` 目錄不受快取清除影響

### 頁面縮圖
- 生成時機：使用者瀏覽預覽頁時即時生成
- 清理：`_clean_page_thumbs_cache()` 在啟動時以 `prune_page_thumbs()` 檢查容量，超過 200MB 時依 LRU 淘汰最舊檔案至 150MB（未超標則保留供二次秒開，並以來源 `mtime` 驗證避免過期）
- 手動清除：設定頁「清除快取」或「重置」可隨時清空全部頁面縮圖

### 快取清除行為（`/api/cache/clear`）
1. 刪除 `.thumb_cache/*.jpg`（封面縮圖）
2. 刪除 `page_thumbs/` 目錄內所有檔案
3. **保留** `custom_covers/` 目錄及其內容

### 完整重置行為（`/api/app/reset`，v0.7.16）
在設定對話框「資源管理 → 重置所有本地資料」觸發，將應用程式回復至初始狀態：
1. 刪除 `.thumb_cache/` 內所有封面縮圖、`page_thumbs/` 與 `custom_covers/` 圖片
2. 將 `user_config/settings.json` 重設為預設值（`root_folder` 歸為 `null`）
3. 清空 `bookmarks.json`、`custom_covers.json`、`tag_definitions.json`、`manga_tags.json`、`scan_cache.json`
4. 清除 `user_config/logs/` 日誌與輪替備份
5. **絕不觸碰**使用者的漫畫原始資料夾、壓縮檔或 PDF 檔案

---

## 相關文檔

- [縮圖與快取](04-thumbnail.md) — ThumbnailManager 詳細 API
- [資料管理器](05-data-managers.md) — JSON 設定檔讀寫
- [後端 API](02-backend-api.md) — 快取管理 API 端點

---

## 靜態資源路由（`run.py` 掛載）

SC-Viewer 在 `setup_static_files()` 中掛載以下靜態目錄：

| 路由 | 本地目錄 | 用途 |
|------|----------|------|
| `/css` | `frontend/css/` | 前端樣式表 |
| `/js` | `frontend/js/` | 前端 JavaScript |
| `/logo` | `logo/` | 應用程式 Logo（`sclogo.png`、`sclogo.ico`、`sclogo.svg`） |
| `/icon` | `icon/` | Lucide SVG 圖標（30 款） |
| `/lang` | `frontend/lang/` | 多語言 JSON 語言包（`zh-TW`、`zh-CN`、`en`） |

### SVG 圖標配色

圖標使用 CSS `--icon-color` 變數控制顏色，各主題獨立定義。深色／午夜藍／黑曜石主題以 CSS `filter: brightness(0) invert(0.78)` 渲染為柔和淺灰（v0.7.18 起不再使用純白 `invert(1)`）；淺色／復古／稜鏡不套用反相濾鏡。詳見 [前端架構／SVG 圖標系統](06-frontend.md#svg-圖標系統v141)。
