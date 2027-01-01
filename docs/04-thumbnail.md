# 縮圖生成與快取管理

> `backend/thumbnail.py` — 使用 Pillow 將漫畫封面等比例縮小，以 JPEG 格式存入快取。

## 縮圖參數

| 參數 | 封面縮圖 | 頁面縮圖 |
|------|----------|----------|
| 最大寬度 | 400px (`MAX_WIDTH`) | 200px (`PAGE_THUMB_WIDTH`) |
| JPEG 品質 | 75% (`JPEG_QUALITY`) | 60% (`PAGE_THUMB_QUALITY`) |
| JPEG `optimize` | `True`（永久快取，最佳壓縮） | `False`（臨時預覽，跳過雙輪 Huffman 換取速度，v0.7.23） |
| 重採樣 | `Image.LANCZOS` + `reducing_gap=2.0` | `Image.LANCZOS` + `reducing_gap=2.0` |
| JPEG `draft()` | `orig_width >= 1600` 時以 `≥ 2×` 寬度降採樣解碼 | `orig_width >= 800` 時以 `≥ 2×` 寬度降採樣解碼 |
| 併發上限 | `THUMB_CONCURRENCY_LIMIT`（`min(6, max(2, cpu_count))`） | 同左 |
| 允許格式 | jpg/jpeg/png/webp/bmp/gif/tiff | 同左 |
| 瀏覽器快取 | 24h (`max-age=86400`) | 24h (`max-age=86400`) |

## 快取策略

- 以漫畫 ID 作為快取檔名（例如 `abc123def456.jpg`）
- 若快取已存在且原始圖未更新（`cache_mtime >= source_mtime`），則跳過重新生成
- 壓縮檔以 mtime 比對，避免重複開啟壓縮檔

## ThumbnailManager 類別

### 目錄結構

```
.thumb_cache/
├── abc123def456.jpg          # 封面縮圖
├── ...
├── page_thumbs/              # 頁面預覽縮圖（跨重啟保留，與 page_transcode 共用 LRU 上限）
│   ├── abc123def456_0.jpg
│   └── abc123def456_1.jpg
└── page_transcode/           # 閱讀器頁面壓縮轉檔與 PDF 渲染快取（WebP / JPEG，共用 LRU 上限）
    └── abc123def456_0_balanced.webp
```

> 自訂封面原圖已遷至 `user_config/custom_covers/`（可由 `SCVIEWER_CONFIG_DIR` 覆寫），不再存放於 `.thumb_cache/`。

### 方法列表

| 方法 | 說明 |
|------|------|
| `get_cache_path(manga_id)` | 取得封面縮圖快取路徑 |
| `is_cached(manga_id, source_mtime)` | 檢查快取是否有效 |
| `generate(source_path, manga_id)` | 從檔案生成封面縮圖 |
| `generate_from_bytes(data, manga_id)` | 從記憶體生成封面縮圖（壓縮檔） |
| `_process_and_save(img, cache_path, max_width, quality, *, optimize=True)` | **共用管線** — JPEG draft → 模式轉換 → 兩段式條件縮放 → 原子 JPEG 落盤（五條路徑共用，v0.7.23 補齊原子寫入與效能調校） |
| `acquire_cache_lock(cache_path)` | 單鍵鎖（singleflight）context manager，防止同縮圖重複生成且引用歸零自動回收（v0.7.23） |
| `worker_slot()` | 工作槽 Semaphore context manager，限制同時解碼／縮放的執行緒數（v0.7.23） |
| `get_page_thumb_cache_path(manga_id, page_index)` | 取得頁面縮圖快取路徑 |
| `is_page_thumb_fresh(manga_id, page_index, source_mtime)` | 驗證頁面縮圖是否不早於來源 mtime（v0.7.24） |
| `touch_page_thumb(cache_path)` | 節流更新頁面縮圖 mtime 作為 Windows 相容 LRU 時間戳（每 24h 最多一次，v0.7.24） |
| `prune_page_thumbs(max_bytes, target_bytes)` | 依高／低水位（200MB → 150MB）單次 `scandir` 執行 LRU 淘汰並清理殘留 `.tmp`（v0.7.24） |
| `generate_page_thumb(source_path, manga_id, page_index)` | 從檔案生成頁面縮圖 |
| `generate_page_thumb_from_bytes(data, manga_id, page_index)` | 從記憶體生成頁面縮圖（壓縮檔） |
| `generate_page_thumb_from_pil(img, manga_id, page_index)` | 直接從 PIL Image 生成頁面縮圖（PDF 略過 PNG 編解碼，v0.7.23） |
| `get_page_transcode_cache_path(manga_id, page_index, quality_profile, fmt)` | 取得閱讀器頁面壓縮轉檔快取路徑（`page_transcode/{id}_{idx}_{profile}.{ext}`） |
| `transcode_page()` / `transcode_page_from_bytes()` / `transcode_page_from_pil()` | 共用 `_process_and_save()` 管線輸出 WebP／JPEG 閱讀頁快取（含動態 GIF 與 ≤ 150KB 小檔智慧旁路） |
| `clean_orphans(valid_ids)` | 清理孤立快取（封面 + `page_thumbs/` + `page_transcode/`） |
| `page_thumb_dir` (property) | 頁面縮圖快取目錄 |

---

## 封面／頁面縮圖生成流程

五條產生路徑（封面／頁面 × 檔案／位元組／PIL）共用同一條管線（v0.7.6 起，v0.7.23 強化併發與加速）：

```
generate() / generate_from_bytes() / generate_page_thumb() /
generate_page_thumb_from_bytes() / generate_page_thumb_from_pil()
  └── _process_and_save(img, cache_path, max_width, quality, optimize=...)
        ├── _apply_jpeg_draft(img, max_width)  # 原寬 ≥ 4× 時以 ≥ 2× 目標寬度 DCT 降採樣
        ├── _to_rgb(img)                       # RGBA / P / LA → RGB
        ├── _resize_to_width(img, max_width)   # 寬度超出時 LANCZOS + reducing_gap=2.0 縮放
        └── img.save(tmp_path, "JPEG", ...) + os.replace(tmp_path, cache_path)  # 原子落盤
```

- 縮放規則：`orig_width > max_width` 才等比例縮小；否則**原樣輸出**（不放大、也不塞進方框）
- 歷史差異（v0.7.6 修正）：`generate_from_bytes()` 過去對寬度 ≤ 400px 的圖使用 `img.thumbnail((400, 400))`，
  會把 300×900 的細長封面壓成 133×400，而 `generate()` 完全不處理 → 同一張圖兩種結果
- 兩個 `*_from_bytes()` 與檔案版本的唯一差別是輸入來源：`Image.open(io.BytesIO(data))`

---

## 頁面縮圖（v0.4.0-alpha 新增，v0.7.24 改為 LRU 持久化）

頁面縮圖採**容量上限 LRU 持久化**，重啟後看過的漫畫可直接秒開預覽：

- **容量水位與背景定期清理**：啟動時由 `_clean_page_thumbs_cache()` 呼叫 `prune_page_thumbs()`（**同時納管 `page_thumbs/` 與 `page_transcode/`**），且 `lifespan` 會依 `SCVIEWER_CACHE_PRUNE_INTERVAL_SEC`（預設 1800 秒，設 `0` 停用）背景定期執行，避免 Linux NAS / Docker 長期不重啟造成快取無限膨脹。高水位上限可由 `SCVIEWER_PAGE_THUMB_MAX_MB` 調整（預設 **200 MB**，下限 10 MB），超過時按 `mtime` 由舊到新淘汰至 75% 低水位（預設 **150 MB**），未超過則僅清理異常殘留的 `.tmp` 檔
- **Windows LRU 策略**：NTFS 預設關閉 `atime`，快取命中時透過 `touch_page_thumb()` 節流更新 `mtime`（間隔 ≥ 24 小時才觸發 `os.utime()`）
- **新鮮度驗證**：每次請求皆比對來源（壓縮檔／PDF 檔案，或資料夾與該頁圖片兩者較新時間）的 `mtime`，外部修改原檔或增刪頁時自動重算，不顯示過期舊圖
- **手動清除**：設定頁「清除快取」與「重置」仍會完整清空 `page_thumbs/`

檔案命名格式：`{manga_id}_{page_index}.jpg`

---

## clean_orphans() 實作

```python
def clean_orphans(self, valid_ids: set[str]) -> int:
    # 1. 檢查 .thumb_cache/*.jpg（封面縮圖）
    #    → stem 不在 valid_ids 中 → 刪除
    # 2. 檢查 page_thumbs/*.jpg（頁面縮圖）
    #    → 從檔名解析 manga_id，不在 valid_ids 中 → 刪除
```

---

## LANCZOS 重採樣

所有縮圖均使用 `Image.LANCZOS` 進行高品質縮小，在檔案大小與畫質間取得平衡。

## 相關文檔

- [後端 API](02-backend-api.md) — `/api/thumbnail`、`/api/cache/*`、頁面縮圖 API
- [漫畫掃描器](03-scanner.md) — 掃描時調用 generate
- [設定檔與快取](10-config.md) — 快取目錄結構
