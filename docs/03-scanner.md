# 漫畫掃描器

> `backend/scanner.py` — 掃描漫畫總資料夾、提取封面、建立漫畫清單。
> 支援實體資料夾、壓縮檔（ZIP/CBZ/RAR/CBR）與 PDF。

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
| `scan(progress_callback)` | 執行完整遞迴掃描（Map-Reduce 多執行緒 + 確定順序提交），回傳漫畫清單 |
| `collect_manga_entries(root, ...)` | 遞迴收集所有層級的漫畫項目（含圖片資料夾、壓縮檔、PDF）；純分類容器僅深入不列為漫畫、混合資料夾同時收錄與深入、完全空資料夾忽略，含 `MAX_SCAN_DEPTH=10` 深度上限與 symlink 防循環／防越界 |
| `collect_entry_relpaths(root, ...)` | 遞迴收集正規化相對路徑清單與葉目錄 `mtime_ns` 對應表，供 `ScanCacheManager` 驗證與跳過未變動葉目錄 |
| `collect_root_entries(root)` | 單層頂層項目收集輔助方法（排除系統與隱藏目錄） |
| `_run_scan_tasks(...)` | 共用掃描排程（項目 ≥ 3 時以 `ThreadPoolExecutor(max_workers=SCAN_MAX_WORKERS)` 並行執行純 I/O，主執行緒依原順序提交，並重用走訪階段的 `(cover_path, image_count)` 避免重複 `scandir`） |
| `_prepare_folder_item` / `_prepare_archive_item` / `_prepare_pdf_item` | Worker 安全純 I/O 方法（不修改共享狀態） |
| `_inspect_folder_images(folder)` | 單次 `os.scandir()` 同時完成封面偵測與圖片計數（取代 1 次 scandir + 8 次 glob，v0.7.24） |
| `_scan_single_folder(folder, valid_ids)` | 掃描單一資料夾（try/except 保護） |
| `_scan_single_archive(archive, valid_ids)` | 掃描單一壓縮檔（記憶體操作） |
| `_find_cover(folder)` | 在資料夾中尋找封面圖片（委派給 `_inspect_folder_images`） |
| `_count_images(folder)` | 計算資料夾中圖片數量（委派給 `_inspect_folder_images`） |
| `make_id(relative_path)` | 產生 MD5 漫畫 ID |
| `decode_id(manga_id)` | 相容性 stub（無法反向解碼） |
| `is_ignored_entry_name(name)` | 統一判斷 `.開頭` 與常見 NAS／OS 系統目錄（`__MACOSX`、`@eaDir`、`#recycle`、`@Recycle`、`.@__thumb`、`lost+found`、`$RECYCLE.BIN`、`System Volume Information`），掃描器與目錄瀏覽器共用 |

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

中繼資料新增 `type` 欄位，值為 `"folder"`、`"archive"` 或 `"pdf"`。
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
    "type": "folder" | "archive" | "pdf",
}
```

---

## PDF 支援

### 支援格式與依賴

```python
PDF_EXTENSIONS = {".pdf"}
```

- PDF 需要 `pypdfium2` 套件（Apache-2.0 / BSD-3-Clause 授權，閉源/開源散布皆合規）
- 與 rarfile 相同為**可選依賴**：未安裝時 `_PDF_AVAILABLE = False`，掃描時直接跳過 PDF 並顯示警告
- 不使用 PyMuPDF：AGPL 授權對公開散布有限制

### 掃描邏輯（`_scan_single_pdf()`）

- `type: "pdf"`、`file_count` = PDF 頁數（`get_pdf_page_count()`）
- 封面 = 第一頁於記憶體渲染為 PNG → `thumbnail_mgr.generate_from_bytes()`（不寫入硬碟）
- 讀取失敗仍納入清單（`has_cover: false`），與壓縮檔行為一致；自訂封面 fallback 同 archive

### 渲染參數（`backend/pdf.py`）

| 常數 | 值 | 用途 |
|------|----|------|
| `PDF_PAGE_MAX_WIDTH` | 1600 | 閱讀用頁面最大寬度（px） |
| `PDF_PAGE_MAX_SCALE` | 2.0 | 渲染倍率上限（72 DPI 基準，防超大頁面吃爆記憶體） |
| `PDF_COVER_MAX_WIDTH` | 400 | 封面最大寬度（px） |

頁面渲染在記憶體中完成（`PdfBitmap.to_pil()` → PNG bytes），每次請求即時渲染，搭配瀏覽器 HTTP 快取。

---

## 錯誤隔離設計

- `_scan_single_folder()` 和 `_scan_single_archive()` 內部的例外會被 `scan()` 捕獲
- 一個壞資料夾/壓縮檔不會導致整批掃描失敗
- 每個資料夾/壓縮檔獨立 try/except 保護

---

## 孤立快取清理

掃描完成後調用 `thumbnail_mgr.clean_orphans(valid_ids)`，刪除不再對應任何漫畫的快取檔案。

---

## 掃描流程（支援多層遞迴分類）

```
scan() / scan_incremental()
  ├── _collect_entries_recursive()：遞迴收集所有層級的漫畫項目（max_depth=10、symlink 防循環／防越界）
  │     ├── 含圖片資料夾 → 列為漫畫並快取 (cover_path, image_count) 免重複 scandir
  │     ├── 混合資料夾（有圖片且有子項目）→ 本身列為漫畫並繼續向下遞迴
  │     ├── 純分類容器（無圖片、有子項目）→ 僅深入遞迴，不列為 0 頁漫畫
  │     ├── 完全空資料夾（無圖片亦無子漫畫）→ 忽略
  │     └── 葉目錄 mtime 捷徑 → 未變動且超過 2 秒緩衝視窗的葉目錄跳過 scandir
  ├── _run_scan_tasks()：Map-Reduce 並行（max_workers=min(4, cpu_count)）
  │     ├── Worker 執行緒：_prepare_{folder,archive,pdf}_item()（重用 scandir 結果 + 縮圖生成）
  │     └── 主執行緒：依 relative_path 原順序 _commit_prepared_item()（valid_ids + 自動標籤 + _manga_list）
  ├── _flush_auto_tags()：各一次批次寫入 tag_definitions.json 與 manga_tags.json
  └── clean_orphans(valid_ids)
```

## 掃描進度回報（v0.7.10）

`scan()` 與 `scan_incremental()` 都接受可選的 `progress_callback`：

```python
progress_callback(current: int, total: int, name: str) -> None
```

- `current`：**已完成**的項目數
- `total`：本次掃描的項目總數（`scan_incremental()` 只計算本次新增的項目）
- `name`：**目前正在掃描**的漫畫名稱（資料夾名、壓縮檔名或 PDF 檔名）

回報時機（以 3 部漫畫為例）：

```
(0, 3, "")        ← 列舉完成、開始掃描前（讓前端知道總數）
(0, 3, "A")       ← 開始掃描 A（current 仍是 0）
(1, 3, "B")       ← A 完成，開始掃描 B
(2, 3, "C")       ← B 完成，開始掃描 C
(3, 3, "")        ← 全部完成（100%）
```

`main.py` 的 `_ScanState.update()` 直接作為回呼，寫入 `current / total / name / phase`，
再由 `GET /api/status` 的 `scan_progress` 提供給前端。因為回報發生在每個項目**開始前**，
使用者看到的永遠是「正在處理的那一部」，而不是剛完成的那一部。

## 掃描清單快取（v0.7.0）

### 動機

過去每次啟動都會對 NAS/SMB 執行完整重新掃描，即使縮圖已快取，
每部漫畫仍要付出約 10 次網路往返（scandir + 6 次 glob + stat），
400 部漫畫在 20ms RTT 下即約 80 秒，等同於使用者感知的「啟動時間」。

### 機制（`backend/scan_cache.py`，v2 遞迴升級）

- 完整／增量掃描結束後，將 `cache_version: 2`、漫畫清單、完整遞迴相對路徑集合（`top_level`）與葉目錄 `mtime_ns` 對應表（`leaf_dirs`）寫入 `user_config/scan_cache.json`
- 啟動恢復（`main.py` `_do_startup_scan_sync`）與切換目錄共用 `_restore_manga_list_for_root()`，依序嘗試三條路徑：
  1. **快速路徑**：`ScanCacheManager.restore_manga_list()` 以 `collect_entry_relpaths()` 驗證項目集合；對 `mtime_ns` 未變且超過 2 秒 racy 緩衝視窗的葉目錄直接跳過 `os.scandir()`，單層書庫仍維持 1 次列舉秒開，多層分類書庫僅走訪容器目錄
  2. **增量路徑**：快取為 v2 但任意層級有增刪 → `MangaScanner.scan_incremental()` 依完整 `relative_path` 只掃描**新增**項目、剔除**已刪除**項目，未變更的沿用快取中繼資料
  3. **完整路徑**：無快取、快取結構無效或為舊版 v1 格式（無 `cache_version: 2`）→ 自動執行一次完整遞迴重掃並升級快取
- 應用程式內的重新命名／刪除操作會同步更新快取（`_refresh_scan_cache()`）；操作混合資料夾時並會級聯遷移或清理其下子漫畫的 ID、路徑與關聯資料

### 縮圖惰性過期驗證

快取恢復的資料不會逐部重新 stat 封面（避免啟動變慢），改為：
`/api/thumbnail/{id}` 被前端實際請求時，比對來源檔案 mtime 與掃描時記錄的
`source_mtime`，過期才重新生成並更新記錄。來源檔案消失時保留舊快取，避免瀏覽中斷。

### 已知限制

- 外部（檔案總管）直接增減某部既有漫畫資料夾內的圖片數量（仍保持至少 1 張圖）不會改變項目集合，需手動「重新掃描」更新頁數（閱讀器開啟時 `PageListCache` 仍會依目錄 mtime 即時讀出最新頁面）；任意層級新增或刪除整部漫畫（或把空資料夾放入圖片）則會自動觸發**增量掃描**
- 漫畫中繼資料新增 `source_mtime` 欄位（來源封面/檔案 mtime），供縮圖惰性驗證使用，對前端無關

## 增量掃描（v0.7.0 / 遞迴升級）

`scan_incremental(previous, previous_top_level, progress_callback=None, previous_leaf_dirs=None)` 以先前快取的清單為基礎：
- 任意層級被移除（或圖片被清空）→ 依完整 `relative_path` 從清單剔除（`clean_orphans()` 一併清除其縮圖）
- 任意層級新增（資料夾／壓縮檔／PDF）→ 只掃描新增項目並生成縮圖／自動標籤（批次寫入）
- 未變更 → 沿用快取中繼資料，跳過縮圖重建

僅在「v2 快取存在但項目集合有增刪」時觸發（啟動快速路徑的 fallback）；
使用者手動按「重新掃描」仍執行完整掃描，以反映資料夾內部圖片頁數的變化。

## 自動標籤批次寫入（v0.7.0）

`_apply_auto_tags()` 在掃描期間只把標記累積到 `_pending_tag_updates` 緩衝區，
掃描結束後由 `_flush_auto_tags()` 一次寫入 `manga_tags.json`（`tags.py` 新增
`batch_set_manga_tags()` / `save_mappings()`），且僅在標記有實際變更時才寫入。
修正了原本每部帶 `[xxx]` 標籤的漫畫都觸發一次完整 JSON 寫入的問題。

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

## `_inspect_folder_images()` 單次 scandir 偵測（v0.7.24）

```python
def _inspect_folder_images(folder: Path) -> tuple[Optional[Path], int]:
    # 使用 os.scandir() 單次遍歷同時完成「封面偵測」與「圖片總數統計」
    # 收集所有圖片檔名後交由 get_cover_filename() 依優先規則與 natsort 選出封面
```

**優化動機**：過去 `_find_cover()` 與 `_count_images()` 分開掃描（1 次 `scandir` + 8 次 `Path.glob()`），在 SMB/NAS 上每部資料夾漫畫需付出 9 次目錄列舉 RTT；v0.7.24 合併為單次 `os.scandir()` 降至 **1 次**，`_find_cover()` 與 `_count_images()` 改為委派此方法。

## 相關文檔

- [後端 API](02-backend-api.md) — 使用掃描結果的 API 端點
- [縮圖與快取](04-thumbnail.md) — ThumbnailManager API
- [資料管理器](05-data-managers.md) — CoverManager（自訂封面）
- [已知陷阱](09-pitfalls.md) — safe_print 規範
