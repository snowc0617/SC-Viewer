# 漫畫掃描器

> `backend/scanner.py` — 掃描漫畫總資料夾、提取封面、建立漫畫清單。
> 支援實體資料夾與壓縮檔（ZIP/CBZ/RAR/CBR）。

## ⚠️ 核心：漫畫 ID 系統（MD5 雜湊）

❗ **非常重要**：漫畫 ID 使用 MD5 雜湊的前 12 字元，**不是** base64 編碼。

```python
# scanner.py:make_id()
raw = str(relative_path).replace("\\", "/")
return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]
```

**原因**：base64 編碼完整相對路徑（如 `E:\download\manga\長い名前のフォルダ\...`）會產生超過 260 字元的快取檔名，Windows 路徑限制導致 Pillow 儲存失敗（`FileNotFoundError`），整個掃描結果被丟棄。

⚠️ `decode_id()` 是相容性 stub，無法反向解碼（這點也寫在文件字串中）。

---

## 封面提取優先順序

1. `cover.*` / `Cover.*` / `COVER.*`
2. `folder.*` / `Folder.*`
3. `001.*` / `0001.*`
4. `01.*`
5. `vol.01.*` / `vol_01.*`
6. 資料夾內第一個圖片檔（依檔名字母排序）
7. 使用者自訂封面（`custom_covers.json`）

無封面的漫畫仍會顯示（`has_cover: false`），讓使用者可以手動新增。

---

## 封面優先比對正則

```python
COVER_PRIORITY_PATTERNS = [
    re.compile(r"^cover\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^folder\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^00+1\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^01\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^vol\.?00*1\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^vol_00*1\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
]
```

---

## 通用封面尋找函數（兩段式偵測）

`get_cover_filename()` 是獨立於類別的純函數，同時服務實體資料夾和壓縮檔：

```python
def get_cover_filename(file_list: list[str]) -> Optional[str]:
    # 階段一：Regex 比對（只看 basename，忽略路徑前綴）
    for pattern in COVER_PRIORITY_PATTERNS:
        for fname in file_list:
            if pattern.match(os.path.basename(fname)):
                return fname
    # 階段二：natsort 自然排序
    imgs = [f for f in file_list if ext(f) in IMG_EXTS]
    return natsort.natsorted(imgs)[0] if imgs else None
```

---

## MangaScanner 類別

### 初始化
```python
scanner = MangaScanner(root_folder, thumbnail_manager, cover_manager)
```

### 主要方法

| 方法 | 說明 |
|------|------|
| `scan(progress_callback)` | 執行完整掃描，回傳漫畫清單 |
| `_scan_single_folder(folder, valid_ids)` | 掃描單一資料夾（try/except 保護） |
| `_scan_single_archive(archive, valid_ids)` | 掃描單一壓縮檔（記憶體操作） |
| `_find_cover(folder)` | 在資料夾中尋找封面圖片（v1.5.4: scandir + early exit） |
| `_count_images(folder)` | 計算資料夾中圖片數量 |
| `make_id(relative_path)` | 產生 MD5 漫畫 ID |
| `decode_id(manga_id)` | 相容性 stub（無法反向解碼） |

---

## 壓縮檔支援（v0.2.0-alpha 新增）

### 支援格式
```python
ARCHIVE_EXTENSIONS = {".zip", ".cbz", ".rar", ".cbr"}
```

RAR/CBR 需要 `rarfile` 套件與 `unrar` 命令列工具，未安裝時自動跳過並顯示警告。

### 記憶體操作原則（嚴禁解壓到硬碟）

所有壓縮檔操作均透過 `zipfile.read()` / `rarfile.read()` 將位元組讀入記憶體，透過 `io.BytesIO` 傳遞給 Pillow 處理。

```python
# scanner.py: _scan_single_archive()
cover_bytes = zf.read(cover_name)                           # bytes in memory
self.thumbnail_mgr.generate_from_bytes(cover_bytes, manga_id)  # → cache
```

### 漫畫類型欄位（`type`）

中繼資料新增 `type` 欄位，值為 `"folder"` 或 `"archive"`。
前端根據此欄位調整 UI（卡片徽章、燈箱按鈕文字等）。

### 中繼資料結構

```python
manga_info = {
    "id": manga_id,
    "name": "漫畫名稱",
    "relative_path": "相對路徑",
    "full_path": "絕對路徑",
    "cover_path": "封面路徑或 None",
    "has_cover": True/False,
    "is_custom_cover": True/False,
    "file_count": 120,
    "date_modified": "ISO 8601",
    "type": "folder" | "archive",
}
```

---

## 錯誤隔離設計

- `_scan_single_folder()` 和 `_scan_single_archive()` 內部的例外會被 `scan()` 捕獲
- 一個壞資料夾/壓縮檔不會導致整批掃描失敗
- 每個資料夾/壓縮檔獨立 try/except 保護

---

## 孤立快取清理

掃描完成後調用 `thumbnail_mgr.clean_orphans(valid_ids)`，刪除不再對應任何漫畫的快取檔案。

---

## 掃描流程

```
scan()
  ├── 收集子資料夾（排除 .開頭、__MACOSX）
  ├── 收集壓縮檔（ZIP/CBZ/RAR/CBR）
  ├── for each folder → _scan_single_folder()
  ├── for each archive → _scan_single_archive()
  └── clean_orphans(valid_ids)
```

## 自動標籤提取（v1.5）

### `_parse_auto_tags(name)` 函數

掃描時自動從漫畫名稱中提取 `[xxx]` 模式的標籤，無需使用者手動標記。

```python
def _parse_auto_tags(name: str) -> list[str]:
```

**規則**：
- 使用正則 `\[([^\]]+)\]` 匹配所有方括號內的文字
- 第一個匹配項被視為「作者標籤」，其餘為「屬性標籤」
- 經過黑名單過濾，移除無意義標籤

**範例**：
```
[黒本君] JCわからせ性教育 [無修正] [DL版]
→ ["黒本君", "無修正", "DL版"]
```

### 黑名單過濾

```python
AUTO_TAG_BLACKLIST = {"DL版", "DL版特典", "...", ...}
```

在提取後遍歷比對，命中黑名單的標籤會被捨棄，避免無意義標籤汙染資料。

### 整合至掃描流程

`manga_info` dict 中新增 `auto_tags` 欄位，同時在 `_scan_single_folder()` 和 `_scan_single_archive()` 中設定：

```python
manga_info = {
    ...
    "auto_tags": ["黒本君", "無修正"],
}
```

掃描結果的每個漫畫都會攜帶自動提取的標籤，供前端 `TagManager` 使用。

## _find_cover 快速偵測（v1.5.4）

```python
def _find_cover(self, folder: Path) -> Optional[Path]:
    # 使用 os.scandir() 單次遍歷，非多次 glob
    # Early exit: 最多掃描 60 個目錄項目、收集 15 張圖片
    # 收集的圖片以 natsort 排序後傳入 get_cover_filename()
```

**優化動機**：原 `Path.glob()` 逐副檔名遍歷在 SMB/NAS 上每個 glob 產生一次 RTT。
`os.scandir()` 單次遍歷將 RTT 降至 O(1)，大幅減少無封面漫畫的掃描延遲。

## 相關文檔

- [後端 API](02-backend-api.md) — 使用掃描結果的 API 端點
- [縮圖與快取](04-thumbnail.md) — ThumbnailManager API
- [資料管理器](05-data-managers.md) — CoverManager（自訂封面）
- [已知陷阱](09-pitfalls.md) — safe_print 規範
