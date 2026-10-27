# AGENTS.md — SC-Viewer

> 高訊號速查表。詳細規範請見 [`agent.md`](agent.md) 與 [`docs/`](docs/)。

## 命令

```bash
python run.py                              # 啟動桌面應用（後端 + pywebview）
python run.py --debug                      # 開發模式（右鍵 → Inspect 開啟 DevTools）
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765  # 僅後端（瀏覽器測試用）
python -m pytest tests/ -v                 # 執行單元測試（tests/ 目錄）
pip install -r requirements.txt            # 安裝依賴
```

- **沒有 lint、沒有 CI** — 此專案目前無自動化驗證基礎設施
- 測試框架為 pytest（`tests/` 共 **81 個**：`test_next_episode.py` 43、`test_managers_save.py` 12、`test_scan_cache.py` 10、`test_thumbnail_consistency.py` 8、`test_scanner_incremental.py` 5、`test_restore_paths.py` 3）
- 僅有的語法檢查是 ad-hoc 的 `python -m py_compile backend/module.py` 和 `node --check frontend/js/app.js`（新模組亦需 `node --check`）

## 極易踩中的陷阱

1. **所有後端 `print()` 必須用 `_safe_print()`**（`from backend.utils import safe_print as _safe_print`）。Windows cp950 終端機列印日文漫畫名稱會拋 `UnicodeEncodeError`。
2. **漫畫 ID 用 MD5 雜湊前 12 字元**，不是 base64。base64 會超過 Windows 260 字元路徑上限。
3. **`per_page` 預設是 28**（不是常見的 20）。`settings.py` 和 `main.py` 的 Query 預設值必須一致。
4. **壓縮檔（ZIP/CBZ/RAR/CBR）絕不解壓到硬碟** — 所有圖片讀取皆透過 `zipfile.read()` / `rarfile.read()` 在記憶體中完成，用 `io.BytesIO` 傳遞。
5. **RAR 支援是可選的** — 系統若無 `unrar` 命令列工具，`rarfile` 匯入會失敗，`_RARFILE_AVAILABLE` 設為 `False`，CBR/RAR 檔案直接跳過。不要假設 RAR 一定可用。
6. **`save()` 一律回傳 boolean，且失敗要回滾** — `settings.py`、`bookmarks.py`、`covers.py` 自 v0.7.6 起不再靜默吞錯；API 端點收到 `False` 要回 500，批次流程記錄後繼續。新增 manager 時比照辦理，不要只 `_safe_print()`。
7. **縮圖一律走 `ThumbnailManager._process_and_save()`** — 封面／頁面 × 檔案／位元組四條路徑共用同一管線（v0.7.6 修復了 `generate_from_bytes()` 對小圖塞進 400×400 方框的不一致）。新增變體時不要自己寫 resize。
8. **無邊框視窗不能用 `maximized=True`** — WinForms 的 frameless 表單進入最大化會蓋住工作列（實測視窗 2880×1800，工作區只有 2880×1736），且最大化狀態下拖曳失效。改用「工作區矩形 move + resize」；另外內容區會比要求尺寸小約 13×36 CSS px，要靠 `viewport_ready()` 補償，否則四周留縫。

## 架構備忘

- **前端後端分離但同行程**：FastAPI 在 daemon thread 中運行，pywebview 在主執行緒阻塞。所有通訊走 `localhost:8765` HTTP。
- **啟動復原掃描**：伺服器啟動時 `lifespan` handler 在背景執行非阻塞掃描恢復（讀 `settings.json` 的 `root_folder`），期間 `/api/status` 回傳 `scan_state: "restoring"`。
- **頁面縮圖快取每次啟動自動清除**：`_clean_page_thumbs_cache()` 在啟動時清空 `.thumb_cache/page_thumbs/`，防止無限增長。
- **前端 JS 為原生模組**（無框架）：7 個 JS 檔案以 IIFE 封裝，`apiCall()` 是統一的 fetch wrapper（FormData 上傳除外），DOM 元素引用快取在 `DOM.*` 物件中。`app.js` 約 3090 行 — 是已知的技術債巨石。
- **多語言**：`frontend/lang/` 下有 zh-TW、zh-CN、en 三個 JSON 語言包，`data-i18n` 屬性驅動前端翻譯。
- **視窗是無邊框的**（v0.7.7）：`run.py` 以 `frameless=True` 建立視窗，原生標題列隱藏，改由 `frontend/js/titlebar.js` 與 `#custom-titlebar` 自繪。`run.py` 的 `WindowControls` 經 `js_api` 暴露 `minimize` / `toggle_maximize` / `close_window` / `is_maximized` / `viewport_ready`；只有 `.pywebview-drag-region` 區域可拖曳視窗。
- **設定與快取皆為本機檔案**：`user_config/`（JSON 持久化，含 `settings.json`、`bookmarks.json`、`scan_cache.json` 等）、`.thumb_cache/`（JPEG 縮圖快取）。`user_config/` 與 `.thumb_cache/` **整個目錄**皆在 `.gitignore` 中（內含使用者漫畫庫的絕對路徑，不可進版控）。

## 開發前必讀文件

| 改什麼 | 先讀 |
|--------|------|
| API | [`docs/02-backend-api.md`](docs/02-backend-api.md) |
| 掃描器 | [`docs/03-scanner.md`](docs/03-scanner.md) + [`docs/09-pitfalls.md`](docs/09-pitfalls.md) |
| 閱讀器 | [`docs/07-reader.md`](docs/07-reader.md) |
| 前端 | [`docs/06-frontend.md`](docs/06-frontend.md) |
| 任何變更 | [`docs/changelog.md`](docs/changelog.md)（變更後需在頂部新增條目） |

## 核心規範速查

完整清單見 [`agent.md`](agent.md)，此處僅列最容易違反的：

- **Python**：匯入順序 標準庫 → 第三方 → 本地；用 FastAPI Query/Path 驗證參數（不手動）；錯誤擲 `HTTPException`（不傳自訂 error JSON）；批量處理必須隔離錯誤（單一失敗不中斷整體）
- **JS**：新功能必須拆到獨立 JS 檔（不可再堆進 app.js）；用 `DOM.*` 快取參考（不直接 `getElementById`）；Observer/計時器需有 disconnect 生命週期管理；魔術數字需命名為常數
- **通用**：不新增全域變數；commit 訊息用繁體中文格式 `<動詞>了<內容>`；禁止複製貼上程式碼（先重構為共用函式）