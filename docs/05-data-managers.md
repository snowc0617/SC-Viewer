# 資料管理器

> CoverManager、BookmarkManager、SettingsManager — 獨立的 JSON 持久化資料管理模組。
> 全數資料管理器（含 `TagManager` 與 `ScanCacheManager`）皆採 `threading.RLock()` 與 `backend.utils.atomic_write_json()`（同目錄暫存檔 → `fsync` → `os.replace()`），防止多裝置併發寫入導致 JSON 截斷損毀。

---

## CoverManager (`backend/covers.py`)

管理使用者為「無封面漫畫」手動新增的自訂封面圖片。

### 檔案位置
- 對應關係：`user_config/custom_covers.json`（可透過 `SCVIEWER_CONFIG_DIR` 覆寫）
- 封面圖片：`user_config/custom_covers/`（與快取目錄分離，避免清除縮圖快取或 Docker 拋棄快取卷時遺失；啟動載入時自動將舊版 `.thumb_cache/custom_covers/` 的絕對路徑紀錄單向遷移並改存相對檔名）

### JSON 結構
```json
{
  "covers": {
    "abc123def456": "abc123def456.jpg"
  }
}
```

### 方法列表

| 方法 | 說明 |
|------|------|
| `load()` | 從 JSON 載入對應表 |
| `save() -> bool` | 寫回 JSON；失敗回傳 `False`（v0.7.6 起不再靜默吞錯） |
| `has_custom_cover(manga_id)` | 檢查是否有自訂封面 |
| `get_cover_path(manga_id)` | 取得自訂封面路徑 |
| `set_cover(manga_id, source_path) -> Path \| None` | 設定自訂封面（複製本機圖片 + 記錄）；對應表寫入失敗時回滾並回傳 `None` |
| `set_cover_bytes(manga_id, image_bytes, ext=".jpg") -> Path \| None` | 從記憶體位元組設定自訂封面（用於壓縮檔／PDF 內頁設封面，v0.7.20）；與 `set_cover()` 共用 `_commit_cover_tmp()` 原子落盤、自動清理不同副檔名舊封面，失敗回滾 |
| `remove_cover(manga_id) -> bool` | 移除自訂封面（移除記錄 + 刪除圖片）；寫入失敗時保留記錄與圖片 |
| `reset() -> bool` | 清空所有自訂封面對應表並刪除 `custom_covers/` 內圖片；寫入失敗回滾並保留原圖 |

### set_cover 流程（v0.7.6）
```
set_cover(manga_id, source_path)
  ├── shutil.copy2(source_path → custom_covers/{manga_id}.ext.tmp)
  ├── 記錄到 self._covers
  ├── save() ── 失敗 → 還原記錄、刪除 .tmp、回傳 None
  └── os.replace(.tmp → 正式檔名)   # 寫入成功才取代舊封面，失敗不破壞原圖
```

### remove_cover 流程（v0.7.6）
```
remove_cover(manga_id)
  ├── 先從 self._covers 移除並 save()
  │     └── 失敗 → 還原記錄、回傳 False（圖片未動，可重試）
  └── save() 成功後才刪除圖片檔（刪檔失敗僅記錄，狀態仍一致）
```

---

## BookmarkManager (`backend/bookmarks.py`)

管理使用者標記的書籤（最愛漫畫）。

### 檔案位置
- `user_config/bookmarks.json`

### JSON 結構
```json
{
  "ids": ["abc123def456", "789012abc345"]
}
```

### 資料結構
使用 Python `set` 確保 O(1) 查詢效能。

### 方法列表

| 方法 | 說明 |
|------|------|
| `load()` | 從 JSON 載入書籤 |
| `save() -> bool` | 寫回 JSON；失敗回傳 `False`（v0.7.6） |
| `is_bookmarked(manga_id)` | 檢查是否已書籤（O(1)） |
| `add(manga_id) -> bool` | 加入書籤；寫入失敗回滾並回傳 `False` |
| `remove(manga_id) -> bool` | 移除書籤；寫入失敗回滾並回傳 `False` |
| `toggle(manga_id) -> bool \| None` | 切換書籤狀態（回傳切換後狀態；寫入失敗回傳 `None` 且狀態已回滾） |
| `get_all()` | 取得所有書籤 ID 集合（回傳副本） |
| `reset() -> bool` | 清空所有書籤並寫回磁碟；寫入失敗回滾並回傳 `False` |

---

## SettingsManager (`backend/settings.py`)

管理應用程式使用者設定。

### 檔案位置
- `user_config/settings.json`

### 預設值
```python
DEFAULT_SETTINGS = {
    "theme": "dark",          # dark / light / sepia / midnight / obsidian / prism
    "root_folder": None,
    "sort": "name",           # name / date_modified / file_count / random
    "order": "asc",
    "per_page": 28,           # ⚠ 預設 28，非 20
    "last_page": 1,
    "lang": _detected_lang,               # zh-TW / zh-CN / en（首次啟動依 OS locale 偵測）
    "reader_double_first_single": True,   # 雙頁模式首頁半邊顯示（True=單頁起手，False=雙頁起手）
    "reader_double_direction": "rtl",     # 雙頁模式閱讀方向：rtl（右至左，日漫）/ ltr（左至右）
    "reader_page_turn_anim": True,        # 雙頁模式 3D 翻頁動畫開關
    "reader_single_page_anim": True,      # 單頁模式微景深呼吸切換動畫開關
    "reader_spine_shadow": True,          # 雙頁模式中央書脊黑線陰影開關
    "reader_image_quality": "original",   # 閱讀器圖片畫質：original / high / balanced / saver
}
```

### 載入策略：合併式載入

```python
self._settings = {**DEFAULT_SETTINGS, **loaded}
```

保留所有預設鍵，僅覆蓋 JSON 中已存在的鍵。若 JSON 損毀則退回預設值。

### 方法列表

| 方法 | 說明 |
|------|------|
| `load()` | 從 JSON 載入（合併預設值） |
| `save() -> bool` | 寫回 JSON；失敗回傳 `False`（v0.7.6） |
| `get(key, default)` | 取得單一設定值 |
| `set(key, value) -> bool` | 設定並存檔；回傳儲存是否成功 |
| `set_bulk(updates) -> bool` | 批次更新並存檔；回傳儲存是否成功 |
| `get_all()` | 取得完整設定字典（回傳副本） |
| `reset() -> bool` | 重設為 `DEFAULT_SETTINGS` 並寫回磁碟；寫入失敗回滾並回傳 `False` |

---

## 共通設計模式

- 所有管理器在 `__init__()` 時自動 `load()`
- 所有寫入操作立即 `save()` 持久化
- **`save()` 一律回傳 boolean**（v0.7.6）：`settings`／`bookmarks`／`covers`／`tags`／`scan_cache` 皆是。
  呼叫方必須檢查；API 端點在失敗時回 500（`user_config/` 寫入權限或磁碟空間問題），
  批次流程（如刪除漫畫後的關聯資料清理）則記錄警告並繼續
- 失敗時**記憶體狀態必須回滾**，不可留下「畫面顯示成功、重啟後消失」的落差
- 使用 `_safe_print()` 輸出錯誤訊息（非 ASCII 安全）
- UTF-8 編碼讀寫 JSON（`ensure_ascii=False`）
- 對於損毀的 JSON 檔案有容錯處理

## 標籤管理器 — TagManager（v1.5）

管理使用者自訂的標籤定義（tag definitions）與漫畫標籤映射（manga-tag mappings）。

### 雙檔案架構

| 檔案 | 用途 |
|------|------|
| `tag_definitions.json` | 標籤定義列表（名稱、顏色、說明） |
| `manga_tags.json` | 漫畫 ID 到標籤 ID 的映射（`{manga_id: [tag_id, ...]}`） |

### 方法列表

| 方法 | 說明 |
|------|------|
| `get_all_definitions()` | 取得所有標籤定義（含使用者自訂與自動標籤） |
| `get_all_user_definitions()` | 僅取得使用者自訂標籤定義（`is_auto: false`） |
| `ensure_auto_definition(name)` | 確保單一自動標籤定義存在並立即寫盤 |
| `batch_ensure_definition(name, color, is_auto)` | 批次於記憶體建立自訂或自動標籤定義，結束後統一呼叫 `save_definitions()` 一次寫盤 |
| `batch_ensure_auto_definition(name)` | 委派至 `batch_ensure_definition(..., is_auto=True)`（v0.7.24） |
| `save_definitions() -> bool` | 持久化 `tag_definitions.json`，寫入失敗時回滾記憶體狀態並回傳 `False`（v0.7.24） |
| `add_definition(name, color, description)` | 新增標籤定義，回傳新定義 |
| `update_definition(tag_id, updates)` | 更新標籤定義（名稱/顏色/說明） |
| `delete_definition(tag_id)` | 刪除標籤定義，同時從所有漫畫映射中移除此標籤 |
| `export_definitions_data()` | 匯出標籤定義列表（不含漫畫映射） |
| `import_definitions(data)` | 匯入標籤定義（以名稱比對去重） |
| `get_manga_tags(manga_id)` | 取得指定漫畫的標籤 ID 列表 |
| `get_tags_for_manga_with_names(manga_id)` | 取得指定漫畫的完整標籤物件列表（含名稱、顏色與 `is_auto`） |
| `set_manga_tags(manga_id, tag_ids)` | 設定指定漫畫的標籤 ID 列表並立即寫盤 |
| `batch_set_manga_tags(manga_id, tag_ids)` | 掃描期間僅更新記憶體對應，結束後搭配 `save_mappings()` 批次落盤（v0.7.0） |
| `save_mappings() -> bool` | 持久化 `manga_tags.json`（v0.7.0） |
| `add_manga_tag(manga_id, tag_id)` | 為漫畫新增單一標籤 |
| `remove_manga_tag(manga_id, tag_id)` | 從漫畫移除單一標籤 |
| `get_all_manga_ids_with_tags()` | 取得所有已標記標籤的漫畫 ID 集合 |
| `localize_user_tags(translator) -> dict \| None` | 批次對所有 `is_auto: false` 使用者自訂標籤套用名稱轉換（如英文轉中文或簡繁正規化）；若目標名稱（不分大小寫）已存在則將漫畫對應安全合併至既有標籤並移除重複定義，保留自動標籤不動；寫盤失敗完整回滾定義與對應表並回傳 `None`（P3） |
| `reset() -> bool` | 清空所有標籤定義與漫畫標記對應並寫回磁碟；任一寫入失敗回滾並回傳 `False` |

### 設計要點

- **級聯刪除**：`delete_definition()` 在移除標籤定義時，會自動遍歷 `manga_tags.json` 清除所有對應的映射條目，不留下孤兒引用
- **匯出範圍**：`export_definitions_data()` 僅匯出 `tag_definitions.json` 的內容，不包含漫畫標籤映射資料，確保匯入不影響現有映射
- 所有方法均遵循「init 自動 load / write 立即 save」的模式，與其他管理器一致

## 漫畫中繼資料管理器 — MetadataManager (`backend/metadata.py`)

管理漫畫作品簡介（`summary`）與刮削來源紀錄（`source`、`source_id`、`source_url`、`scraped_at`），不修改任何使用者原始漫畫檔案或壓縮檔。

### 檔案位置
- `user_config/metadata.json`

### JSON 結構
```json
{
  "items": {
    "abc123def456": {
      "summary": "作品簡介文字…",
      "source": "dlsite",
      "source_id": "RJ01234567",
      "source_url": "https://www.dlsite.com/maniax/work/=/product_id/RJ01234567.html",
      "scraped_at": "2026-12-29T15:00:00+00:00"
    }
  }
}
```

### 方法列表

| 方法 | 說明 |
|------|------|
| `load()` / `save() -> bool` | 載入與原子寫入 `metadata.json`（P3：寫盤失敗記錄並回傳 `False`） |
| `get(manga_id)` / `get_summary(manga_id)` | 取得完整中繼資料複本或簡介字串（供主搜尋框快速搜尋） |
| `is_scraped(manga_id)` / `has_summary(manga_id)` | 檢查是否已刮削或已有簡介 |
| `set_summary(manga_id, summary) -> bool` | 手動更新或清空簡介並立即寫盤，失敗回滾 |
| `set_metadata(manga_id, updates, mark_scraped=False) -> bool` | 更新單本中繼資料並寫盤，失敗回滾 |
| `batch_set_metadata(manga_id, updates, mark_scraped=False)` | 批次刮削僅更新記憶體，搭配定期 `save()` 落盤 |
| `remove(manga_id) -> bool` | 刪除漫畫時同步清除孤立中繼資料 |
| `migrate(old_id, new_id) -> bool` | 重新命名漫畫後遷移中繼資料至新 ID |
| `reset() -> bool` | 清空所有中繼資料並寫盤，失敗回滾 |

---

## 書架管理器 — ShelfManager (`backend/shelves.py`)

管理漫畫分類書架，同時整合「子資料夾預設書架」與「使用者自訂書架」，絕不移動或刪除任何原始漫畫檔案。

### 預設書架推導規則（`derive_auto_shelves()`）
- 若漫畫的 `relative_path` 包含 `/`（例如 `資料庫/ABC/漫畫1` → `ABC/漫畫1`、`資料庫/DEF/漫畫1` → `DEF/漫畫1`），自動以第一層子資料夾名稱建立對應預設書架（`is_auto: true`，確定性 ID `auto_<md5前10字元>`）；多層巢狀與混合資料夾本體一併歸入其頂層資料夾書架。
- 若漫畫庫為扁平結構（無子資料夾），不產生任何預設書架。

### 檔案位置與 JSON 結構
- `user_config/shelves.json`

```json
{
  "shelves": [{ "id": "shelf_a1b2c3d4", "name": "我的收藏" }],
  "manual_members": { "shelf_a1b2c3d4": ["abc123def456"] },
  "excluded_members": { "auto_0123456789": ["789012abc345"] }
}
```

### 方法列表

| 方法 | 說明 |
|------|------|
| `list_shelves(manga_list)` | 回傳預設資料夾書架＋自訂書架清單及各書架有效漫畫數 `count` |
| `get_shelf_manga_ids(shelf_id, manga_list)` | 取得指定書架在目前漫畫庫中的有效漫畫 ID 集合（不存在回傳 `None`） |
| `get_manga_shelf_ids(manga_id, manga_list)` | 取得指定漫畫目前歸屬的所有書架 ID |
| `create_shelf(name, manga_list)` | 驗證名稱（非空、≤50 字、不與自動／自訂書架撞名）並建立自訂書架；寫盤失敗回滾並回傳 `None` |
| `rename_shelf(shelf_id, new_name, manga_list)` | 重新命名自訂書架（自動書架拒絕修改）；寫盤失敗回滾 |
| `delete_shelf(shelf_id, manga_list)` | 刪除自訂書架並清理成員表（自動書架不可刪除）；寫盤失敗回滾 |
| `set_manga_shelves` / `add_manga_to_shelf` / `remove_manga_from_shelf` | 更新漫畫書架歸屬（同時支援自訂書架與對自動書架手動追加／排除）；寫盤失敗回滾 |
| `remove_manga(manga_id)` / `migrate_manga(old_id, new_id)` / `reset()` | 配合刪除漫畫清理、改名 ID 遷移與全域重置（全數遵循 P3 回滾契約） |

---

## 相關文檔

- [後端 API](02-backend-api.md) — 使用這些管理器的 API 端點
- [漫畫掃描器](03-scanner.md) — 掃描時整合 CoverManager
- [設定檔與快取](10-config.md) — JSON 檔案位置
