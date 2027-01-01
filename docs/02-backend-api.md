# 後端 API 伺服器

> FastAPI 應用程式 (`backend/main.py`)，提供漫畫掃描、縮圖提供、書籤管理、設定同步等 REST API。
> 所有 API 均以 `/api/` 為前綴，僅供本機前端網頁調用。

## 全域管理器實例

```python
settings_mgr = SettingsManager()
bookmark_mgr = BookmarkManager()
cover_mgr = CoverManager()
tag_mgr = TagManager()
metadata_mgr = MetadataManager()  # 作品簡介與刮削中繼資料
shelf_mgr = ShelfManager()        # 書架管理（資料夾預設 + 自訂書架）
thumbnail_mgr = ThumbnailManager()
scan_cache_mgr = ScanCacheManager()
page_cache_mgr = PageListCache()  # 頁面清單 LRU 快取（v0.7.23）
auth_mgr = AuthManager()
scrape_mgr = ScrapeManager(...)   # 同人誌單本與整庫批次刮削總調度器

_manga_list: list[dict] = []      # 當前掃描結果
_current_root: Optional[str] = None  # 當前根目錄
```

## 應用生命週期

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    asyncio.create_task(_background_startup_scan())  # v1.5.4：背景非同步恢復
    yield
```

**v1.5.4 變更**：啟動掃描改為背景非同步執行（`asyncio.create_task()` + `run_in_executor()`），
不再阻塞伺服器啟動。掃描狀態透過 `_ScanState` 類別封裝（IDLE / RESTORING / SCANNING）。

### 掃描狀態標記（v1.5.4）

| 狀態 | 說明 |
|------|------|
| `idle` | 無掃描進行中 |
| `restoring` | 背景啟動恢復掃描進行中 |
| `scanning` | 使用者觸發的掃描進行中（select-folder / rescan） |

### CORS 與安全標頭設定
依執行環境動態決定（`backend.paths.get_cors_origins()`）：
- 僅在明確設定 `SCVIEWER_CORS_ORIGINS`（逗號分隔）時開放指定跨來源
- 無論本機桌面模式、無頭模式或認證模式，未指定白名單時預設皆回傳 `[]`（僅允許同源請求）
- 內建跨站狀態變更請求防護（對未獲授權之跨來源 `POST`/`PUT`/`DELETE`/`PATCH` 回傳 HTTP 403）與預設安全標頭（`Content-Security-Policy`、`X-Content-Type-Options`、`X-Frame-Options`、`Referrer-Policy`）

---

## API 端點完整列表

| 方法 | 端點 | 說明 |
|------|------|------|
| GET | /api/status | 回傳伺服器狀態與環境能力旗標（`headless`、`can_open_folder`、`can_change_folder`、`use_web_folder_picker`、`manga_base_dir`、`read_only`、`can_modify_files`、`auth_enabled`） |
| GET | /api/auth/status | 回傳認證啟用狀態與登入身分（公開白名單） |
| POST | /api/auth/login | 驗證帳密並簽發 HttpOnly Session Cookie（含 IP 限流 429） |
| POST | /api/auth/logout | 清除 Session Cookie 登出 |
| GET | /api/logs | 取得最近的應用程式日誌（v0.7.11） |
| DELETE | /api/logs | 清除應用程式日誌與輪替備份（v0.7.11） |
| GET | /api/folders | 列出伺服器端指定目錄的子資料夾（僅無頭模式開放，桌面模式回 403；支援 `SCVIEWER_MANGA_DIR` 沙盒與鎖定 403） |
| POST | /api/select-folder-path | 以伺服器端路徑選取漫畫根目錄並掃描（僅無頭模式開放，桌面模式回 403；支援沙盒與鎖定 403） |
| POST | /api/select-folder | 選取漫畫根目錄（原生 tkinter 對話框；無頭模式回 400、鎖定時回 403） |
| POST | /api/rescan | 非同步觸發背景重新掃描（預設增量 `mode=incremental`，可選 `mode=full`，立即回傳 HTTP `202 Accepted`） |
| GET | /api/manga | 取得漫畫清單（支援分頁、書架 `shelf_id`、標題與簡介搜尋、排序、書籤／多標籤 `tag_ids` + `tag_mode`／檔案類型／無封面／重複漫畫 `duplicates_only` 過濾） |
| GET | /api/thumbnail/{manga_id} | 取得漫畫封面縮圖 |
| POST | /api/open/{manga_id} | 以系統程式開啟漫畫 |
| GET | /api/random | 隨機選取一部漫畫（可選 `shelf_id` 限制書架範圍） |
| GET | /api/manga/{manga_id}/next-episode | 下一話推薦（依名稱解析系列/話數，找不到回傳 next: null） |
| POST | /api/set-cover/{manga_id} | 上傳自訂封面 |
| POST | /api/pick-cover/{manga_id} | 原生檔案對話框選封面（初始目錄為漫畫資料夾），選取後直接套用 |
| POST | /api/pick-cover-file/{manga_id} | 原生檔案對話框選封面（初始目錄為漫畫資料夾），僅回傳路徑 + base64 預覽，不套用 |
| POST | /api/apply-cover/{manga_id} | 套用 pick-cover-file 核發白名單內的圖片路徑為封面（單次有效防 LFI；無頭模式回 400） |
| POST | /api/manga/{manga_id}/cover-from-page | 直接將漫畫第 `page_index` 頁設為自訂封面（支援資料夾／壓縮檔／PDF，v0.7.20） |
| POST | /api/bookmark/{manga_id} | 切換書籤狀態 |
| GET | /api/bookmarks | 取得書籤 ID 列表 |
| GET | /api/settings | 取得設定 |
| PUT | /api/settings | 更新設定 |
| GET | /api/manga/{id}/pages | 取得漫畫頁面清單 |
| GET | /api/manga/{id}/page/{index} | 取得閱讀頁面圖片（支援 `quality=original\|high\|balanced\|saver` 與 `fmt=auto\|webp\|jpeg` 即時壓縮轉檔；PDF 預設輸出 WebP/JPEG） |
| GET | /api/manga/{id}/page/{index}/thumb | 取得頁面縮圖 |
| POST | /api/cache/clear | 清除縮圖快取（保留自訂封面） |
| GET | /api/cache/stats | 快取統計 |
| POST | /api/app/reset | 重置所有本地暫存與個人化資料（回到初始狀態，不刪除使用者漫畫） |
| GET | /api/manga/{id}/tags | 取得漫畫標記標籤與自動標籤 |
| POST | /api/manga/{id}/tags | 設定漫畫標記標籤（覆蓋式） |
| GET | /api/tags/definitions | 取得所有標籤定義（附帶各標籤目前漫畫數 `count`） |
| POST | /api/tags/definition | 新增標籤定義 |
| PUT | /api/tags/definition/{id} | 修改標籤定義 |
| DELETE | /api/tags/definition/{id} | 刪除標籤定義 |
| GET | /api/tags/export | 匯出標籤定義 JSON |
| POST | /api/tags/import | 匯入標籤定義（multipart） |
| GET | /api/tags/manga-ids | 取得有標記的漫畫 ID 集合 |
| DELETE | /api/manga/{id} | 刪除漫畫（資料夾/壓縮檔）及所有關聯資料（唯讀模式回 403） |
| PUT | /api/manga/{id}/rename | 重新命名漫畫，阻擋非法路徑字元與越界（唯讀模式回 403），附帶自動標籤重偵測與資料遷移 |
| GET | /api/manga/{id}/metadata | 取得指定漫畫的簡介與刮削來源紀錄 |
| PUT | /api/manga/{id}/metadata | 手動編輯或清空指定漫畫簡介（上限 10,000 字元） |
| POST | /api/scraper/search | 單本中繼資料刮削搜尋（支援本地檔／DLsite／Bangumi／E-Hentai 與封面 SHA-1 以圖搜圖；中文語系自動補拉 EhTag 字典並依語系正規化簡介與標籤繁簡體） |
| POST | /api/scraper/apply/{id} | 套用單本刮削候選的簡介與標籤（支援 `append` 追加合併／`replace` 覆蓋自訂標籤） |
| POST | /api/scraper/batch/start | 啟動整庫批次自動刮削背景任務（保守高信心度匹配＋請求節流；與掃描互斥回 409） |
| GET | /api/scraper/batch/status | 查詢整庫批次自動刮削即時進度、成功／略過／失敗計數與最近處理項目 |
| POST | /api/scraper/batch/cancel | 中止進行中的批次刮削任務並保留已完成結果 |
| GET | /api/scraper/ehtag-dict/status | 查詢本機 EhTagTranslation 線上字典、內建高頻離線備援詞條數（`builtin_count`）與 OpenCC 可用狀態（`opencc_available`） |
| POST | /api/scraper/ehtag-dict/update | 線上更新 EhTagTranslation 字典並快取至 `user_config/ehtag_dict.json` |
| POST | /api/scraper/localize-tags | 依目前介面語系批次中文化並正規化既有自訂標籤（自動合併撞名重複標籤並遷移漫畫對應表，保留 `is_auto: true` 自動標籤；同步回傳統計與 `dict_status`） |
| GET | /api/scraper/image-proxy | 受白名單網域保護的候選封面縮圖代理（僅允 HTTPS 之 DLsite／Bangumi `lain.bgm.tv`／E-Hentai 圖片主機，防 SSRF） |
| GET | /api/shelves | 取得所有書架清單（含頂層子資料夾自動推導之預設書架與自訂書架、各書架漫畫數與 `has_shelves`） |
| POST | /api/shelves | 建立新的自訂書架（空名回 400、重複回 409、寫入失敗回 500） |
| PUT | /api/shelves/{shelf_id} | 重新命名自訂書架（預設資料夾書架回 400、不存在回 404、撞名回 409） |
| DELETE | /api/shelves/{shelf_id} | 刪除自訂書架（預設資料夾書架回 400、不存在回 404，不刪除漫畫檔案） |
| GET | /api/manga/{manga_id}/shelves | 取得指定漫畫所屬的所有書架 ID 與完整書架清單 |
| PUT | /api/manga/{manga_id}/shelves | 覆蓋設定指定漫畫所屬的書架清單 |
| POST | /api/shelves/{shelf_id}/manga/{manga_id} | 將指定漫畫加入單一書架（支援自訂與預設資料夾書架） |
| DELETE | /api/shelves/{shelf_id}/manga/{manga_id} | 將指定漫畫從單一書架移出（不移動或刪除實體檔案） |

### 狀態檢查

**`GET /api/status`**
回傳伺服器狀態、掃描進度／完成代號與環境能力旗標：

```json
{
    "ready": true, "root_folder": "/path", "manga_count": 30,
    "scan_state": "idle",
    "scan_progress": { "current": 0, "total": 0, "percent": 0, "name": "", "phase": "" },
    "scan_generation": 1,
    "last_scan_error": null,
    "last_scan_mode": "incremental",
    "last_scan_at": "2027-01-01T07:00:00+00:00",
    "auto_scan_interval_min": 0,
    "thumb_cache": "..."
}
```

`scan_state`：`idle` | `restoring` | `scanning`；`scan_generation` 每次掃描成功完成單調遞增，`last_scan_error` 記錄最近一次背景掃描失敗訊息，`auto_scan_interval_min` 回報背景定時增量掃描間隔（分鐘，`0` 表示停用）。

`scan_progress`（v0.7.10）：

| 欄位 | 說明 |
|------|------|
| `current` | 已完成掃描的項目數 |
| `total` | 本次掃描的項目總數（0 = 尚未列舉完成，前端顯示不確定動畫） |
| `percent` | `current / total` 的百分比（0-100，`total=0` 時為 0） |
| `name` | 目前正在掃描的漫畫名稱（`scan()` 在每個項目開始前回報） |
| `phase` | 掃描來源：`startup` / `select` / `rescan` |

掃描期間 `scan_state` 為 `scanning`（手動重新掃描／選擇目錄）或 `restoring`
（啟動背景恢復）。`select-folder` 與 `rescan` 的實際掃描在執行緒中執行，
因此掃描期間仍可正常查詢 `scan_progress`。回到 `idle` 時所有進度欄位重設為 0／空字串。

---

### 應用程式日誌（v0.7.11）

**`GET /api/logs`**

| 參數 | 類型 | 預設 | 說明 |
|------|------|------|------|
| `lines` | int | 200 | 最多回傳行數（1-1000） |

```json
{
  "lines": ["2026-12-05 22:00:00 [INFO] [scan] found ..."],
  "count": 1,
  "truncated": false,
  "log_file": "C:/.../user_config/logs/app.log"
}
```

- 只讀取檔案尾端最多 512KB（`TAIL_READ_BYTES`），避免日誌變大拖慢 API
- `truncated`: 是否因行數上限或 512KB 讀取上限而截斷
- 日誌檔為 UTF-8；內容由 `_safe_print()` 寫入，格式 `時間 [等級] 訊息`

**`DELETE /api/logs`**

清除目前日誌檔內容並刪除 `app.log.1` ~ `app.log.3` 輪替備份。

- 成功 → `{ "cleared": true }`
- 無法截斷（權限／磁碟滿）→ 500
- 清除後下一次 `GET /api/logs` 回傳空陣列

---

### 漫畫目錄管理

**`POST /api/select-folder`**
開啟 tkinter 資料夾選擇對話框，選取後自動掃描子目錄並生成縮圖。

- 使用者取消 → `{ "cancelled": true, "message": "..." }`
- 成功 → `{ "cancelled": false, "root_folder": "...", "settings_saved": true, "manga_list": [...], "total": N }`
- `settings_saved`（v0.7.6）：根目錄寫入 `user_config/settings.json` 是否成功。為 `false` 時本次瀏覽仍正常，但下次啟動不會自動載入（磁碟滿／無寫入權限）
- 恢復策略（v0.7.0）：與啟動共用三階段路徑（快取有效 → 直接恢復；頂層有增刪 → 增量掃描；否則完整掃描）。
  因此切回曾經掃描過的舊庫時會秒開，不會完整重掃（選擇**新**資料夾仍會完整掃描）

**`POST /api/rescan`**
非同步觸發背景重新掃描目前已選擇的根目錄，立即回傳 **HTTP `202 Accepted`**（防 Nginx / Cloudflare Tunnel 反向代理 60 秒 504 逾時）。

| Query 參數 | 類型 | 預設 | 說明 |
|-----------|------|------|------|
| `mode` | str | `"incremental"` | `"incremental"`（依 ScanCache v2 執行快速遞迴增量掃描）或 `"full"`（強制完整重新掃描）；非法值回 400 |

- 需要先選過目錄，否則回 400
- 回傳（202）：`{ "accepted": true, "already_running": false, "mode": "incremental", "scan_state": "scanning" }`
- 若當下已有掃描進行中，同樣安全回傳 202 且 `already_running: true`，不中斷現有任務
- 前端透過輪詢 `GET /api/status` 追蹤 `scan_state`、`scan_progress` 與 `last_scan_error`，回到 `idle` 後重新載入清單

---

### 漫畫清單

**`GET /api/manga`**

| 參數 | 類型 | 預設 | 說明 |
|------|------|------|------|
| `page` | int | 1 | 頁碼（從 1 開始） |
| `per_page` | int | 28 | 每頁數量（1-100，⚠ 預設 28 非 20） |
| `search` | str | "" | 搜尋關鍵字（比對漫畫名稱） |
| `sort` | str | "name" | 排序欄位：name / date_modified / file_count / random |
| `order` | str | "asc" | 排序方向：asc / desc（sort=random 時忽略） |
| `random_seed` | int | null | 隨機排序種子（sort=random 時使用）。相同種子產生相同順序，翻頁穩定；前端在切換到隨機排序時產生新種子。省略時每次請求順序皆不同（不建議，翻頁會重複/遺漏） |
| `bookmarked_only` | bool | false | 僅顯示已書籤漫畫 |
| `tag_ids` | str | "" | 依標籤過濾（逗號分隔多個 tag_id） |
| `tag_mode` | str | "or" | 多標籤比對模式：`or`（符合任一，預設）或 `and`（符合全部） |
| `file_type` | str | "" | 檔案類型過濾：`folder`（資料夾）、`archive`（壓縮檔）、`pdf`（PDF）；空字串為全部 |
| `no_cover_only` | bool | false | 僅顯示無封面漫畫 |
| `duplicates_only` | bool | false | 僅顯示可能重複的漫畫（依重複群組相鄰排列，並於每筆項目附加 `duplicate_group`、`duplicate_group_size`、`duplicate_reason`，頂層附加 `duplicate_groups`） |
| `shelf_id` | str | "" | 僅顯示指定書架內的漫畫（支援預設資料夾書架 `auto_*` 與自訂書架 `shelf_*` ID） |

回傳：
```json
{
  "items": [{ "...", "bookmarked": true }],
  "total": 30,
  "page": 1,
  "per_page": 28,
  "total_pages": 2
}
```

處理順序：搜尋過濾 → 書籤過濾 → 標籤過濾 → 檔案類型過濾 → 無封面過濾 → 重複漫畫分組（啟用時以同組相鄰排序）或一般排序 → 分頁 → 附加書籤狀態

**v1.5.4**：當掃描狀態為 `restoring` 時回傳：
```json
{ "status": "restoring", "items": [], "total": 0, "page": 1, "per_page": 28, "total_pages": 0 }
```

---

### 縮圖

**`GET /api/thumbnail/{manga_id}`**
回傳漫畫封面的 JPEG 縮圖（400px 寬）。

- 同步 `def` 端點，交由 FastAPI 執行緒池多核並行（不阻塞事件迴圈），並以單鍵鎖 + 原子寫入防併發競爭（v0.7.23）
- 快取不存在時會嘗試重新生成（支援實體資料夾、壓縮檔與 PDF）
- 快取存在但封面來源 mtime 比掃描時記錄的 `source_mtime` 新 → 惰性重新生成（v0.7.0）
- 回應標頭：`Cache-Control: public, max-age=86400`
- 前端嚴禁直接請求原始圖片

---

### 打開漫畫

**`POST /api/open/{manga_id}`**
以系統檔案總管開啟漫畫資料夾，或是以預設程式開啟壓縮檔/PDF。

- 實體資料夾 → `os.startfile()` (Windows) / `open` (macOS) / `xdg-open` (Linux)
- 壓縮檔 / PDF → 同樣使用 `os.startfile()`，讓系統以預設漫畫閱讀器開啟

---

### 隨機漫畫

**`GET /api/random`**
從清單中隨機選取一部漫畫回傳。

---

### 下一話推薦

**`GET /api/manga/{manga_id}/next-episode`**（v0.6.1）

以指定漫畫的檔名解析系列與話數，從漫畫庫中找出「最可能為下一話」的項目；沒有明確下一話時 `next` 為 `null`。

比對管線（`backend/next_episode.py`，純邏輯模組）：

1. **階段一 解析**：剝離 `[...]` 標籤、`(...)` 標籤（保留作品名等實質內容）、副檔名；辨識序號（阿拉伯/中文/全形/羅馬數字、`上/中/下`、`前編/後編`、合輯範圍 `1+2`/`1-3` 取最大值）；排除日期、年份、章節碼（`t27`、`第11回`）等混淆數字
2. **階段二 精確匹配**：核心系列名完全一致（大小寫不敏感、雙語任一分段命中）
3. **階段三 模糊降級**：子字串包含或 LCS 相似度 ≥ 0.85，且差異部分帶續作語意詞（続/續/2nd/second/part 2/第二季…）
4. **階段四 評分**：Level 1 = 100（序號 = N+1）、Level 2 = 85（序號大於 N 的最小值、或無序號首卷 → 續集）、Level 3 = 70（模糊續作）；低於 60 不推薦

回傳：
```json
{ "found": true, "next": { "id": "...", "name": "...", "score": 85, "level": 2 } }
{ "found": false, "next": null }
```

- `manga_id` 不存在 → `404`
- 解析/計算失敗以錯誤隔離處理（僅 `_safe_print()`，回傳 `found: false`，不中斷端點）

---

### 自訂封面

**`POST /api/set-cover/{manga_id}`**
為漫畫上傳自訂封面圖片（multipart/form-data）。

- 驗證檔案類型（jpg/jpeg/png/webp/bmp/gif）
- 暫存上傳檔案 → CoverManager 儲存 → 生成新縮圖 → 更新記憶體中繼資料
- 支援格式限制：僅 `_IMG_EXTS` 內的副檔名

**`POST /api/pick-cover/{manga_id}`**
開啟原生檔案對話框（tkinter）供使用者選擇封面圖片，選取後直接套用（跳過前端預覽）。

- 初始目錄為該漫畫的資料夾（`full_path`；壓縮檔/PDF 取其父目錄），資料夾不存在時 fallback 至使用者家目錄
- 可選 Query `title`：檔案對話框標題（供前端以 i18n 本地化）
- 取消選擇 → `{ "cancelled": true }`；選取成功 → `{ "cancelled": false, ... }`（其餘欄位同 set-cover payload）
- 與 `set_cover` 共用 `_apply_custom_cover()` 套用邏輯（main.py）

**`POST /api/pick-cover-file/{manga_id}`**
開啟原生檔案對話框（tkinter，初始目錄同上）供使用者選擇封面圖片，僅回傳選取結果與預覽資料，不立即套用。

- 成功 → `{ "cancelled": false, "path": "...", "name": "...", "size": N, "data_url": "data:image/...;base64,..." }`
- 取消選擇 → `{ "cancelled": true }`
- 大小上限 20MB（`_MAX_COVER_BYTES`），格式僅 `_IMG_EXTS`

**`POST /api/apply-cover/{manga_id}`**
將 `pick-cover-file` 選取的圖片路徑套用為自訂封面（前端完成預覽確認後呼叫）。JSON body：`{ "path": "..." }`，回應同 set-cover payload。

**`POST /api/manga/{manga_id}/cover-from-page`**（v0.7.20）
直接將指定漫畫的第 `page_index` 頁（0-based，由前端內頁封面挑選器選出）設為自訂封面。
- JSON body：`{ "page_index": 0 }`（`ge=0`）
- 支援實體資料夾、ZIP/CBZ/RAR/CBR 壓縮檔（記憶體讀取不解壓至硬碟）與 PDF（記憶體渲染 PNG）
- 回應同 `set-cover` payload；頁碼超界或漫畫不存在回 404，寫入失敗回 500 並回滾

---

### 書籤

**`POST /api/bookmark/{manga_id}`**
切換書籤狀態，回傳 `{ "manga_id": "...", "bookmarked": true/false }`

v0.7.6 起：寫入 `user_config/bookmarks.json` 失敗時回 500（記憶體狀態已回滾，不會出現「畫面顯示成功但下次啟動消失」）。

**`GET /api/bookmarks`**
回傳所有已書籤 ID：`{ "ids": [...], "count": N }`

---

### 設定

**`GET /api/settings`**
回傳完整設定字典。

**`PUT /api/settings`**
部分更新設定。允許的鍵：`theme`（`dark` / `light` / `sepia` / `midnight` / `obsidian` / `prism`）, `sort`（`name` / `date_modified` / `file_count` / `random`）, `order`（`asc` / `desc`）, `per_page`（int，`10`～`100`）, `last_page`（int，`>= 1`）, `lang`（`zh-TW` / `zh-CN` / `en`）, `scraper_sources`（合法值 `local` / `dlsite` / `bangumi` / `ehentai`）, `scraper_delay_sec`, `scraper_proxy`, `scraper_ehtag_namespaces`, `reader_double_first_single`（bool，雙頁模式第一頁是否半邊起手）, `reader_double_direction`（`"rtl"` / `"ltr"`，雙頁閱讀方向）, `reader_page_turn_anim`（bool，雙頁模式 3D 翻頁動畫開關）, `reader_single_page_anim`（bool，單頁模式微景深呼吸切換動畫開關）, `reader_spine_shadow`（bool，雙頁模式中央書脊黑線陰影顯示開關）, `reader_image_quality`（`"original"` / `"high"` / `"balanced"` / `"saver"`，閱讀器圖片傳輸畫質）。非法型別或值域回傳 HTTP 400。

v0.7.6 起：寫入失敗回 500，不再「回應 200 但設定沒存到」。

---

### 漫畫頁面

**`GET /api/manga/{id}/pages`**
回傳漫畫內所有圖片頁面清單（同步 `def`，透過 `PageListCache` 預熱並快取頁面清單，以 `(st_mtime_ns, st_size)` 自動失效，絕不常駐檔案句柄）。

支援實體資料夾、壓縮檔與 PDF：
- 資料夾 → 單次 `os.scandir()` 收集檔名與大小並依檔名排序（快取命中時僅 1 次 `stat`）
- 壓縮檔 → `PageListCache.get_archive_images()` 記憶體讀取 + natsort 排序（讀取後立即關閉壓縮檔）
- PDF → `PageListCache.get_pdf_page_count()` 讀取頁數（`filename` 為 `page_0001.png` 形式，無實際檔案）

回傳：
```json
{
  "manga_id": "...",
  "manga_name": "...",
  "total_pages": 120,
  "pages": [{ "index": 0, "filename": "001.jpg", "size_bytes": 123456 }, ...]
}
```

⚠ 壓縮檔與 PDF 的 `size_bytes` 固定為 0（無法精確取得解壓後/渲染後大小）

**`GET /api/manga/{id}/page/{index}`**
回傳指定頁面圖片（同步 `def` + `PageListCache`），支援選配即時壓縮轉檔與磁碟快取（`.thumb_cache/page_transcode/`）：

| Query 參數 | 類型 | 預設 | 說明 |
|-----------|------|------|------|
| `quality` | str | `"original"` | 畫質檔位：`original`（原圖；PDF 為 1600px 高畫質 WebP/JPEG）、`high`（1600px）、`balanced`（1280px）、`saver`（960px） |
| `fmt` | str | `"auto"` | 壓縮輸出格式：`auto`（依 `Accept` 標頭與 Pillow 能力優先 WebP，否則 JPEG）、`webp`、`jpeg` |

- 資料夾／壓縮檔：`quality=original` 時零重壓原檔直出（壓縮檔仍全於記憶體讀取不解壓）；其餘檔位走 `ThumbnailManager` 共用轉檔管線並落盤至 `page_transcode/`，動態 GIF 與 ≤ 150KB 且未超寬的 JPEG/WebP 會智慧旁路透傳原檔
- PDF：全檔位透過 `render_pdf_page_pil()` 直接編碼為高效率 WebP／JPEG 並快取於 `page_transcode/`（大幅節省遠端流量與重複渲染開銷）
- 回應標頭：`Cache-Control: public, max-age=3600`、`X-Page-Quality`，`fmt=auto` 轉檔回應另附 `Vary: Accept`

---

### 頁面縮圖

**`GET /api/manga/{id}/page/{index}/thumb`**
回傳頁面預覽縮圖（200px 寬 JPEG，60% 品質）。

- 快取於 `.thumb_cache/page_thumbs/`
- 若快取不存在則即時生成；快取命中時免取鎖直接回傳 `FileResponse`
- 同步 `def` 多核並行 + `PageListCache` 避免重複列舉／開檔 + `acquire_cache_lock()` 單鍵防重複計算 + `worker_slot()` 併發節流（v0.7.23）
- 回應標頭：`Cache-Control: public, max-age=86400`
- 支援實體資料夾、壓縮檔與 PDF（PDF 經 `render_pdf_page_thumb_pil()` 直接傳 PIL Image 轉存 JPEG，略過 PNG 編解碼）

---

### 快取管理

**`POST /api/cache/clear`**
清除所有縮圖快取（保留 `custom_covers` 目錄）。

回傳：`{ "success": true, "removed_count": N, "freed_size": "X MB" }`

**`GET /api/cache/stats`**
回傳快取統計：`{ "file_count": N, "total_size": "X MB" }`
統計範圍包含 `page_thumbs` 子目錄。

**`POST /api/app/reset`**（v0.7.16）
清除所有本地暫存與個人化資料，讓應用程式回到初始狀態（**絕對不會刪除或修改使用者的漫畫檔案與資料夾**）：
- 重設 `settings.json`（含主題、語言、排序、每頁數量、`root_folder: null`）
- 清空 `bookmarks.json`、`custom_covers.json`、`tag_definitions.json`、`manga_tags.json`、`scan_cache.json`
- 清除 `.thumb_cache/` 內的封面縮圖、頁面縮圖與 `custom_covers/` 自訂封面圖片
- 清除應用程式日誌（`user_config/logs/`）與後端記憶體漫畫清單

回傳：`{ "success": true, "removed_cache_files": N, "freed_size": "X MB", "settings": { ...DEFAULT_SETTINGS } }`

- 掃描進行中呼叫 → `409 Conflict`
- 任一設定檔寫入失敗 → `500`（對應管理器記憶體狀態已回滾）

---

## 壓縮檔輔助函式

```python
def _get_archive_image_list(archive_path: Path) -> list[str]:
    # 讀取壓縮檔內所有圖片檔名，natsort 排序後回傳

def _read_archive_file_bytes(archive_path: Path, filename: str) -> Optional[bytes]:
    # 從壓縮檔記憶體讀取指定檔案的位元組
```

兩者自動判斷 ZIP/CBZ vs RAR/CBR，RAR 需要 `rarfile` 套件與 `unrar` 命令列工具。

## 相關文檔

- [專案概覽](01-overview.md) — 整體架構
- [漫畫掃描器](03-scanner.md) — 掃描邏輯與 ID 系統
- [縮圖與快取](04-thumbnail.md) — ThumbnailManager API
- [資料管理器](05-data-managers.md) — CoverManager、BookmarkManager、SettingsManager
- [桌面進入點](08-run-entry.md) — run.py 如何啟動此伺服器

---

## 標籤 API（v1.5）

標籤系統採用**雙檔案架構**，將可匯出的定義與不可匯出的對應關係分離儲存：

| 檔案 | 用途 | 可匯出 |
|------|------|--------|
| `tag_definitions.json` | 使用者定義的標籤定義（id、name、color、description） | ✅ 是 |
| `manga_tags.json` | 漫畫與標籤的對應關係 `{manga_id: [tag_id, ...]}` | ❌ 否 |

此架構確保匯出/匯入時僅交換標籤定義，不會洩漏使用者的漫畫收藏資訊。

---

### GET /api/manga/{id}/tags — 取得漫畫標記標籤與自動標籤

回傳指定漫畫的所有標記標籤（使用者手動標記）與自動標籤。

- **路徑參數**：`id` (str) — 漫畫 ID
- **回傳**：
```json
{
  "manga_id": "abc123",
  "tags": [
    {"id": "tag_1", "name": "連載中", "color": "#ff0000", "is_auto": false}
  ],
  "auto_tags": ["無修正", "中国翻訳"]
}
```
- `tags` 來自 `manga_tags.json` 中該漫畫的手動標記，查表 `tag_definitions.json` 取得完整定義
- `auto_tags` 為掃描器從檔名 `[...]` 解析的文字陣列（非 tag_id），僅供前端顯示
- 若漫畫無任何標記，兩陣列均為空

---

### POST /api/manga/{id}/tags — 設定漫畫標記標籤（覆蓋式）

以請求中的 tag_id 陣列**完全覆蓋**該漫畫在 `manga_tags.json` 中的標記。

- **路徑參數**：`id` (str) — 漫畫 ID
- **請求體**：JSON 陣列（非物件包裹），例如：
```json
["tag_1", "tag_2"]
```
- **回傳**：
```json
{
  "manga_id": "abc123",
  "tags": [{"id": "tag_1", "name": "...", "color": "..."}, ...]
}
```
- ⚠ 每次調用會完全取代舊有的標記，不支援增量新增/刪除。前端需先 GET 取得現有標記，修改後再 POST 整組
- 傳入空陣列 `[]` 可清除該漫畫所有標記
- 寫入 `manga_tags.json` 失敗會回傳 500 錯誤

---

### GET /api/tags/definitions — 取得所有標籤定義

回傳 `tag_definitions.json` 中所有標籤定義（含使用者自訂與自動標籤），並附帶目前漫畫庫中各標籤對應的漫畫數 `count`。

- **回傳**：
```json
{
  "tags": [
    {"id": "tag_1", "name": "連載中", "color": "#ff0000", "is_auto": false, "count": 12},
    {"id": "tag_2", "name": "已完結", "color": "#00ff00", "is_auto": false, "count": 8}
  ]
}
```

---

### POST /api/tags/definition — 新增標籤定義

在 `tag_definitions.json` 中建立新的標籤定義。

- **請求體**：
```json
{
  "name": "新標籤",
  "color": "#0000ff",
  "description": "可選的描述文字"
}
```
- **欄位說明**：
  | 欄位 | 類型 | 必要 | 說明 |
  |------|------|------|------|
  | `name` | str | ✅ | 標籤名稱（不可為空） |
  | `color` | str | ✅ | hex 色碼，格式 `#rrggbb` |
  | `description` | str | ❌ | 選填描述文字 |
- **回傳**：新建立的標籤定義物件（含自動生成的 `id`）
- `id` 由後端自動生成（格式：`tag_` + UUID 前 8 位）

---

### PUT /api/tags/definition/{id} — 修改標籤定義

修改 `tag_definitions.json` 中現有標籤定義的屬性。

- **路徑參數**：`id` (str) — 標籤定義 ID
- **請求體**（部分更新）：
```json
{
  "name": "新名稱",
  "color": "#ff0000",
  "description": "新的描述"
}
```
- **回傳**：更新後的標籤定義物件
- 僅傳入需要修改的欄位，未傳入的欄位保持不變（PATCH 語意）
- 傳入不存在的 id 會回傳 404 錯誤

---

### DELETE /api/tags/definition/{id} — 刪除標籤定義

從 `tag_definitions.json` 刪除指定標籤定義，並**自動清理** `manga_tags.json` 中所有引用此標籤的漫畫標記。

- **路徑參數**：`id` (str) — 標籤定義 ID
- **回傳**：
```json
{
  "success": true,
  "deleted_id": "tag_1",
  "affected_manga_count": 5
}
```
- `affected_manga_count` 表示有多少部漫畫的標記因此次刪除而被修改
- 傳入不存在的 id 會回傳 404 錯誤

---

### GET /api/tags/export — 匯出標籤定義 JSON

匯出 `tag_definitions.json` 的完整內容，供備份或跨裝置分享。

- **回傳**：`tag_definitions.json` 的完整 JSON 內容
- **回應標頭**：`Content-Disposition: attachment; filename="tag_definitions.json"`
- ⚠ 僅匯出標籤定義，**不包含** `manga_tags.json` 中的漫畫-標籤對應

---

### POST /api/tags/import — 匯入標籤定義（multipart）

從上傳的 JSON 檔案匯入標籤定義至 `tag_definitions.json`。

- **請求格式**：multipart/form-data
  | 欄位 | 類型 | 說明 |
  |------|------|------|
  | `file` | file | 上傳的 `.json` 檔案 |
- **合併策略**：
  - 以 `id` 為鍵：相同 id 則覆蓋既有定義，新 id 則新增
  - 不會刪除 `tag_definitions.json` 中既有的定義（僅合併/更新）
- **回傳**：
```json
{
  "success": true,
  "imported_count": 5,
  "updated_count": 2
}
```
- `imported_count`：新增的標籤定義數量
- `updated_count`：被覆蓋更新的標籤定義數量
- 上傳非 JSON 檔案或格式不符會回傳 400 錯誤

---

### GET /api/tags/manga-ids — 取得有標記的漫畫 ID 集合

回傳 `manga_tags.json` 中所有已標記標籤的漫畫 ID 集合，用於前端快速判斷哪些漫畫有標記，以及篩選 UI 的下拉選單。

- **回傳**：
```json
{
  "manga_ids": ["abc123", "def456"],
  "count": 2
}
```
- 僅回傳至少有一個手動標記的漫畫 ID（不含自動標籤）
- `count` 為不重複的漫畫 ID 數量

---

## 漫畫檔案操作 API（v1.5.3）

### DELETE /api/manga/{id} — 刪除漫畫

刪除指定漫畫的資料夾或壓縮檔，並自動清除所有關聯資料：
書籤、標籤標記、自訂封面、縮圖快取（包含頁面縮圖）。

- **路徑參數**：`id` (str) — 漫畫 ID
- **回傳**：
```json
{ "ok": true, "deleted": "漫畫名稱" }
```
- 需先選擇漫畫目錄（`_current_root` 非空），否則回傳 400
- 漫畫不存在回傳 404
- 檔案系統刪除失敗回傳 500

---

### PUT /api/manga/{id}/rename — 重新命名漫畫

重新命名指定漫畫的資料夾、壓縮檔或 PDF。後端會自動：
1. 在檔案系統執行 `rename()`（壓縮檔/PDF 保留原副檔名）
2. 重新計算 MD5 ID
3. 重新偵測自動標籤（從新檔名解析 `[...]`）
4. 遷移關聯資料（書籤、標籤、自訂封面）從舊 ID 到新 ID

- **路徑參數**：`id` (str) — 漫畫 ID
- **請求體**：`{ "new_name": "新名稱" }`
- **回傳**：
```json
{ "ok": true, "manga": { ... } }
```
- 新名稱不可為空（回傳 400）
- 目標名稱已存在回傳 409
- 檔案系統重新命名失敗回傳 500
- 壓縮檔會自動保留原副檔名（`.cbz`, `.zip` 等）
