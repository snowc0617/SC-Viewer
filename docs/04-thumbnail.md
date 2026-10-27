# 縮圖生成與快取管理

> `backend/thumbnail.py` — 使用 Pillow 將漫畫封面等比例縮小，以 JPEG 格式存入快取。

## 縮圖參數

| 參數 | 封面縮圖 | 頁面縮圖 |
|------|----------|----------|
| 最大寬度 | 400px (`MAX_WIDTH`) | 200px (`PAGE_THUMB_WIDTH`) |
| JPEG 品質 | 75% (`JPEG_QUALITY`) | 60% (`PAGE_THUMB_QUALITY`) |
| 重採樣 | `Image.LANCZOS` | `Image.LANCZOS` |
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
├── custom_covers/            # 使用者自訂封面原圖（不受清除影響）
│   └── abc123def456.jpg
└── page_thumbs/              # 頁面預覽縮圖（每次啟動自動清除）
    ├── abc123def456_0.jpg
    └── abc123def456_1.jpg
```

### 方法列表

| 方法 | 說明 |
|------|------|
| `get_cache_path(manga_id)` | 取得封面縮圖快取路徑 |
| `is_cached(manga_id, source_mtime)` | 檢查快取是否有效 |
| `generate(source_path, manga_id)` | 從檔案生成封面縮圖 |
| `generate_from_bytes(data, manga_id)` | 從記憶體生成封面縮圖（壓縮檔） |
| `_process_and_save(img, cache_path, max_width, quality)` | **共用管線** — 模式轉換 → 條件縮放 → JPEG 落盤（四條路徑共用，v0.7.6） |
| `get_page_thumb_cache_path(manga_id, page_index)` | 取得頁面縮圖快取路徑 |
| `generate_page_thumb(source_path, manga_id, page_index)` | 從檔案生成頁面縮圖 |
| `generate_page_thumb_from_bytes(data, manga_id, page_index)` | 從記憶體生成頁面縮圖（壓縮檔） |
| `clean_orphans(valid_ids)` | 清理孤立快取（封面 + 頁面） |
| `page_thumb_dir` (property) | 頁面縮圖快取目錄 |

---

## 封面／頁面縮圖生成流程

四條產生路徑（封面／頁面 × 檔案／位元組）共用同一條管線（v0.7.6 起）：

```
generate() / generate_from_bytes() / generate_page_thumb() / generate_page_thumb_from_bytes()
  └── _process_and_save(img, cache_path, max_width, quality)
        ├── _to_rgb(img)                      # RGBA / P / LA → RGB
        ├── _resize_to_width(img, max_width)  # 僅在寬度超出時等比例縮小
        └── img.save(cache_path, "JPEG", quality=..., optimize=True)
```

- 縮放規則：`orig_width > max_width` 才等比例縮小；否則**原樣輸出**（不放大、也不塞進方框）
- 歷史差異（v0.7.6 修正）：`generate_from_bytes()` 過去對寬度 ≤ 400px 的圖使用 `img.thumbnail((400, 400))`，
  會把 300×900 的細長封面壓成 133×400，而 `generate()` 完全不處理 → 同一張圖兩種結果
- 兩個 `*_from_bytes()` 與檔案版本的唯一差別是輸入來源：`Image.open(io.BytesIO(data))`

---

## 頁面縮圖（v0.4.0-alpha 新增）

頁面縮圖為**臨時性**快取，每次應用啟動時自動清除（`_clean_page_thumbs_cache()`）。

**原因**：使用者可能瀏覽大量漫畫的預覽頁，每部漫畫可能有數十至數百頁，累積的縮圖快取可能達數百 MB。每次啟動清空可確保不浪費硬碟空間。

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
