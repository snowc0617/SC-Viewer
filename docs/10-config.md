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

### `custom_covers.json`
```json
{
  "covers": {
    "abc123def456": ".thumb_cache/custom_covers/abc123def456.jpg"
  }
}
```
漫畫 ID → 自訂封面圖片路徑的對應表。

### `tag_definitions.json`（v0.5.0-alpha 新增）
```json
{
  "tags": [
    {"id": "t_abc123", "name": "連載中", "color": "#4ade80"},
    {"id": "t_def456", "name": "已完結", "color": "#60a5fa"}
  ]
}
```
使用者自訂的標籤定義，包含 ID、名稱、顏色。**此檔案可匯出/匯入**，方便跨裝置共用標籤庫。

### `manga_tags.json`（v0.5.0-alpha 新增）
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

### `scan_cache.json`（v0.7.0-alpha 新增）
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

- 驗證規則：頂層項目名稱集合完全一致才有效；任一新增/刪除即觸發完整重掃
- 最多保留 5 個根目錄的快取（`MAX_ROOTS`）
- 重新命名/刪除漫畫時會同步更新快取；外部（檔案總管）直接變更資料夾內內容時，需手動「重新掃描」才會反映
- 封面縮圖採**惰性過期驗證**：啟動不逐部 stat，僅在 `/api/thumbnail/{id}` 被前端請求時比對封面 mtime，過期才重新生成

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
└── page_thumbs/                  # 頁面預覽縮圖（每次啟動自動清除）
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
- 清理：`_clean_page_thumbs_cache()` 在每次應用啟動時**全部清除**
- 原因：避免累積大量檔案（每部漫畫可能有數十至數百頁）

### 快取清除行為（`/api/cache/clear`）
1. 刪除 `.thumb_cache/*.jpg`（封面縮圖）
2. 刪除 `page_thumbs/` 目錄內所有檔案
3. **保留** `custom_covers/` 目錄及其內容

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
| `/logo` | `logo/` | 應用程式 Logo（`sclogo.png`） |
| `/icon` | `icon/` | SVG 圖標（12 款，含 `funnel.svg` 標籤過濾圖標，v1.5） |

### SVG 圖標配色

圖標使用 CSS `--icon-color` 變數控制顏色，各主題獨立定義。深色／午夜藍模式以 CSS `filter: brightness(0) invert(1)` 強制白色渲染。詳見 [前端架構／SVG 圖標系統](06-frontend.md#svg-圖標系統v141)。
