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
  "lang": "zh-TW",
  "scraper_sources": ["local", "dlsite", "bangumi", "ehentai"],
  "scraper_delay_sec": 3.0,
  "scraper_proxy": "",
  "scraper_ehtag_namespaces": ["female", "male", "mixed", "parody", "character", "artist", "group"],
  "reader_double_first_single": true,
  "reader_double_direction": "rtl",
  "reader_page_turn_anim": true,
  "reader_spine_shadow": true,
  "reader_image_quality": "original"
}
```
預設值由 `backend/settings.py` 定義，`lang` 在首次啟動與重置（`SettingsManager.reset()`）時自動偵測 OS 語系（依序檢查 `LC_ALL` / `LC_MESSAGES` / `LANG` 環境變數、Windows Win32 `GetUserDefaultUILanguage()` LCID、與 `locale.getlocale()` 長名稱相容回退）。`sort` 合法值：`name` / `date_modified` / `file_count` / `random`（`random` 僅持久化排序模式，種子不持久化，每次啟動由前端重新產生）。`scraper_sources` 合法值：`local` / `dlsite` / `bangumi` / `ehentai`。

### `user_config/bookmarks.json`
```json
{
  "ids": ["abc123def456", "789012abc345"]
}
```
儲存書籤的漫畫 ID 列表，使用 Python `set` 做 O(1) 查詢。

## 環境變數（Linux NAS / Docker 覆寫）

| 變數名稱 | 預設值 | 說明 |
|----------|--------|------|
| `SCVIEWER_CONFIG_DIR` | `<BASE_DIR>/user_config` | 持久化設定、書籤、標籤、掃描快取、日誌與 `custom_covers/` 目錄 |
| `SCVIEWER_CACHE_DIR` | `<BASE_DIR>/.thumb_cache` | 封面與頁面縮圖快取目錄（可丟棄重建） |
| `SCVIEWER_MANGA_DIR` | 無 | 伺服器指定的漫畫根目錄（啟動時自動載入，並作為網頁目錄選擇器的沙盒上限） |
| `SCVIEWER_LOCK_MANGA_DIR` | `0` | 設為 `1` / `true` 且已設定 `SCVIEWER_MANGA_DIR` 時，鎖定漫畫目錄並隱藏切換按鈕 |
| `SCVIEWER_HEADLESS` | 自動偵測 | Windows/macOS 預設 `0`；Linux 無 `DISPLAY`/`WAYLAND_DISPLAY` 時預設 `1`；`server.py` 預設 `1` |
| `SCVIEWER_READ_ONLY` | `0` | 設為 `1` / `true` 時啟用唯讀模式（禁止刪除與重新命名漫畫檔案，隱藏前端對應按鈕） |
| `SCVIEWER_AUTH_USER` | `admin` | 登入帳號（僅在設定 `SCVIEWER_AUTH_PASS` 時生效；更改帳號或密碼後舊 Session Cookie 皆自動失效） |
| `SCVIEWER_AUTH_PASS` | 無 | 登入密碼（設定後即啟用 HttpOnly Cookie 認證保護所有非白名單 `/api/*`） |
| `SCVIEWER_AUTH_SECRET` | 自動生成 | HMAC Session 簽章金鑰（未設時以 `0o600` 原子寫入 `<CONFIG_DIR>/.auth_secret`，不受 `/api/app/reset` 清除） |
| `SCVIEWER_COOKIE_SECURE` | `0` | HTTPS 反向代理下建議設為 `1`，讓 Session Cookie 僅透過 HTTPS 傳送 |
| `SCVIEWER_SESSION_TTL_SEC` | `604800` | Session 有效秒數（預設 7 天） |
| `SCVIEWER_TRUSTED_PROXIES` | 空（不信任） | 逗號分隔受信任反向代理 IP／CIDR（如 `127.0.0.1,172.16.0.0/12`），供登入限流與 `server.py` 解析 `X-Forwarded-For` 真實來源 IP，避免反向代理下單一攻擊者觸發全站 429 |
| `SCVIEWER_CORS_ORIGINS` | 依模式決定 | 逗號分隔允許來源；無頭或認證模式預設空（僅同源），本機桌面預設 `*`（僅非 `*` 白名單啟用 credentials） |
| `SCVIEWER_PAGE_THUMB_MAX_MB` | `200` | 頁面縮圖與閱讀頁轉檔快取（`page_thumbs/` + `page_transcode/`）統一 LRU 淘汰高水位（MB，下限 10；低水位為 75%） |
| `SCVIEWER_CACHE_PRUNE_INTERVAL_SEC` | `1800` | 長期運行背景定期清理快取間隔秒數（設 `0` 停用） |
| `SCVIEWER_AUTO_SCAN_INTERVAL_MIN` | `0` | 背景定時增量掃描間隔分鐘數（預設 `0` 停用；設為正整數時定期以 ScanCache v2 檢查外部新增／刪除並增量更新，無變動零寫盤） |
| `PUID` / `PGID` | 空（沿用容器預設） | Docker 專用：`docker-entrypoint.sh` 依指定 UID/GID 降權執行（透過 `gosu`），僅調整 `/config` 與 `/cache` 擁有者，絕不修改 `/manga` |
| `SCVIEWER_HOST` | `server.py`: `0.0.0.0` / `main.py`: `127.0.0.1` | HTTP 監聽位址 |
| `SCVIEWER_PORT` | `8765` | HTTP 監聽埠號 |

---

### `user_config/custom_covers.json`
```json
{
  "covers": {
    "abc123def456": "abc123def456.jpg"
  }
}
```
漫畫 ID → 自訂封面相對檔名對應表（圖片實體存放於 `user_config/custom_covers/`；舊版 `.thumb_cache/custom_covers/` 的絕對路徑紀錄會在啟動載入時自動遷移）。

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

### `user_config/shelves.json`
```json
{
  "shelves": [
    {"id": "shelf_a1b2c3d4", "name": "我的收藏"}
  ],
  "manual_members": {
    "shelf_a1b2c3d4": ["abc123def456"]
  },
  "excluded_members": {
    "auto_0123456789": ["789012abc345"]
  }
}
```
儲存使用者自訂書架與漫畫手動加入／排除歸屬表（子資料夾自動書架由目前掃描清單即時推導，不重複寫入定義；刪除漫畫時自動清理、改名時遷移 ID、重置時清空）。

### `user_config/metadata.json`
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
儲存各漫畫的作品簡介與刮削來源紀錄（重新命名時隨新 ID 遷移，刪除時同步移除，重置時清空）。

### `user_config/ehtag_dict.json`
由設定頁「更新字典」線上抓取 `EhTagTranslation` 並建置的精簡平鋪對照表（`namespace:raw -> 中文譯名`），用於將 E-Hentai 英文標籤轉為中文顯示；未下載時優雅退回英文原標籤。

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
└── page_thumbs/                  # 頁面預覽縮圖（跨重啟保留，200MB LRU 淘汰，v0.7.24）
    ├── abc123def456_0.jpg        # 命名：{manga_id}_{page_index}.jpg
    ├── abc123def456_1.jpg        # 200px 寬，JPEG 60%
    └── ...
```

> 自訂封面原圖已遷至 `user_config/custom_covers/`（持久化設定目錄），不再存放於 `.thumb_cache/`。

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
3. 清空 `bookmarks.json`、`custom_covers.json`、`tag_definitions.json`、`manga_tags.json`、`shelves.json`、`metadata.json`、`scan_cache.json` 與 `ehtag_dict.json`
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
| `/icon` | `icon/` | Lucide SVG 圖標（31 款） |
| `/lang` | `frontend/lang/` | 多語言 JSON 語言包（`zh-TW`、`zh-CN`、`en`） |

### SVG 圖標配色

圖標使用 CSS `--icon-color` 變數控制顏色，各主題獨立定義。深色／午夜藍／黑曜石主題以 CSS `filter: brightness(0) invert(0.78)` 渲染為柔和淺灰（v0.7.18 起不再使用純白 `invert(1)`）；淺色／復古／稜鏡不套用反相濾鏡。詳見 [前端架構／SVG 圖標系統](06-frontend.md#svg-圖標系統v141)。
