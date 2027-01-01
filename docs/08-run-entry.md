# 桌面進入點與生命週期

> `run.py` — SC-Viewer 桌面應用程式的啟動進入點。
> 負責啟動 FastAPI 伺服器、等待就緒、開啟 pywebview 桌面視窗。

## 命令列參數

| 參數 | 類型 | 預設 | 說明 |
|------|------|------|------|
| `--port` | int | 8765 | 後端伺服器埠號 |
| `--host` | str | 127.0.0.1 | 後端伺服器主機位址 |
| `--debug` | flag | false | 開發模式（顯示 pywebview 除錯工具） |
| `--window-width` | int | 1280 | 視窗寬度 |
| `--window-height` | int | 800 | 視窗高度 |

## 啟動流程

```
main()
  ├── setup_logging()               # 初始化檔案日誌（v0.7.11，冪等）
  ├── install_exception_hooks()     # 攔截未捕獲例外並寫入 app.log（v0.7.14）
  ├── set_app_user_model_id()       # Windows：設定獨立 AppUserModelID（v0.7.29，避開 Python 預設工作列圖示）
  ├── 步驟 1：背景 daemon thread 啟動 FastAPI (uvicorn)
  │     └── start_server()
  │           ├── setup_static_files()       # 掛載前端資源
  │           ├── configure_uvicorn_logging()# uvicorn.error 導向 app.log、避開無主控台 isatty 崩潰
  │           └── uvicorn.run(app, host, port, log_config=None, access_log=...)
  ├── 步驟 2：等待伺服器就緒（最多 10 秒；若伺服器執行緒提前結束則立即回傳）
  │     └── wait_for_server(url, server_thread=...)
  │           └── 輪詢 GET /api/status（每 0.3 秒）
  ├── 步驟 3：建立 pywebview 桌面視窗（v0.7.29 Windows 原生無邊框 + 貼齊列）
  │     ├── Windows：建立 Win32WindowController(icon_path=logo/sclogo.ico)
  │     │     ├── 停用 pywebview 內建 JS 拖曳（DRAG_REGION_SELECTOR）
  │     │     ├── create_window(frameless=False, maximized=True, js_api=WindowControls)
  │     │     └── window.events.before_show += win32_ctrl.attach(window, start_maximized=True)
  │     │           ├── SetWindowSubclass 攔截 WM_NCCALCSIZE（隱藏原生標題列、保留 DWM 縮放邊框與貼齊列）
  │     │           ├── LoadImageW + WM_SETICON 顯式套用多解析度 ICON_BIG / ICON_SMALL
  │     │           └── SetWindowPos(SWP_FRAMECHANGED) + FormWindowState.Maximized
  │     └── 非 Windows：沿用 _get_primary_work_area() + frameless=True + .pywebview-drag-region
  └── 步驟 4：啟動桌面應用程式（阻塞式）
        └── webview.start(debug, private_mode=True, icon=logo/sclogo.ico)
```

## 日誌初始化與無終端機運行（v0.7.11 / v0.7.14）

`main()` 在啟動伺服器執行緒之前呼叫 `setup_logging()` 與 `install_exception_hooks()`，
讓啟動過程與未捕獲例外都能寫入檔案；FastAPI 的 `lifespan` 會再呼叫一次 `setup_logging()`
（冪等），涵蓋直接以 `python -m uvicorn backend.main:app` 啟動的情況。

- 日誌路徑：`user_config/logs/app.log`（UTF-8、2MB × 3 份輪替）
- **隱藏終端機**：`run.bat` 改以 `pythonw run.py` 背景啟動、`build_nuitka.py` 使用
  `--windows-console-mode=disable`。此模式下 `sys.stdout` 與 `sys.stderr` 為 `None`，
  `start_server()` 透過 `configure_uvicorn_logging()` + `log_config=None` 避開 Uvicorn
  預設 formatter 的 `sys.stdout.isatty()` 崩潰，並將 `uvicorn.error` 一併寫入 `app.log`
- 以 `python run.py` 從命令列執行時仍保留終端機輸出（`_SafeStreamHandler` 會處理 cp950 無法編碼的字元）
- 前端頂欄「⋯」更多選單中的「日誌」項目可檢視／清除，詳見 [前端架構](06-frontend.md)

## 無邊框視窗、工作列圖示與 Win11 貼齊列（v0.7.7 / v0.7.29）

原生標題列由程式隱藏，改由前端單層融合頂欄 `#app-header` 與 `#custom-titlebar` 提供
（HTML/CSS 樣式與互動見 [前端架構](06-frontend.md)）。Windows 端由 `backend/win32_window.py`
搭配 `run.py` 實作真正的原生無邊框整合。

### 為什麼啟動時工作列曾顯示 Python 圖示（v0.7.29 修復）

1. **AppUserModelID**：以 `python.exe` / `pythonw.exe` 啟動時，Windows 11 工作列預設將視窗歸入 Python 行程並顯示 Python 預設圖示。現在 `main()` 在建立視窗前呼叫 `set_app_user_model_id("SCViewer.Desktop.App")`，讓工作列獨立識別本專案。
2. **多解析度 `.ico` 與 `WM_SETICON`**：原 `logo/sclogo.ico` 僅含單一 32×32 圖層，現已由 `logo/sclogo.png` 重製為包含 `16/24/32/48/64/128/256` 七種解析度的標準 `.ico`；並在 `window.events.before_show` 中以 DPI 對應尺寸呼叫 `LoadImageW` + `SendMessageW(WM_SETICON, ICON_BIG / ICON_SMALL)` 顯式綁定至視窗 HWND（視窗跨 DPI 螢幕移動時於 `WM_DPICHANGED` 自動刷新，銷毀時於 `WM_NCDESTROY` 釋放 `HICON`）。

### Windows 原生無邊框與貼齊列機制（`WM_NCCALCSIZE` + `HTCAPTION`）

過去以 `frameless=True`（`FormBorderStyle.None`）移除標題列時，視窗同時失去 `WS_CAPTION` /
`WS_THICKFRAME` / `WS_MAXIMIZEBOX`，導致最大化會蓋住工作列、無法拖邊緣縮放，且 pywebview
內建的 `.pywebview-drag-region` 僅以 JS `mousemove` 重複呼叫 `SetWindowPos` 模擬移動，完全無法觸發
Windows 11 頂端貼齊列（Snap Layouts）與 Aero Snap。

v0.7.29 起 Windows 改採標準原生框架整合（與 Edge / VS Code / Chrome 相同機制）：

1. **保留標準視窗樣式**：建立視窗時設 `frameless=False, maximized=True`，保留 `WS_CAPTION | WS_THICKFRAME | WS_MAXIMIZEBOX | WS_MINIMIZEBOX | WS_SYSMENU`、Win11 圓角與陰影。
2. **`before_show` 攔截 `WM_NCCALCSIZE`**：透過 `comctl32.SetWindowSubclass` 先交由 `DefSubclassProc` 計算標準左／右／下不可見 DWM 縮放邊框，再依最大化狀態覆寫 `rgrc[0].top`：
   - 正常／貼齊狀態：`top = original_top`（消除原生標題列、左右下邊緣與貼齊對齊皆精準無縫）
   - 最大化狀態（`IsZoomed`）：`top = original_top + bottom_frame`（客戶區與 `MONITORINFO.rcWork` 逐像素完全一致，0px 裁切、不蓋工作列、無需 `viewport_ready` 外框補償）
3. **原生拖曳與頂緣縮放**：停用 pywebview 內建 JS 拖曳（`DRAG_REGION_SELECTOR`），改由前端在頂欄空白／品牌區拖曳達 3px 門檻時呼叫 `start_drag()`，透過非阻塞 `PostMessageW` 派發至 GUI 執行緒執行 `ReleaseCapture() + SendMessageW(hwnd, WM_NCLBUTTONDOWN, HTCAPTION, lparam)`。拉至螢幕頂端即可觸發 **Win11 貼齊列**，並同步支援 Aero Snap、拖曳取消最大化、Win+方向鍵與頂緣／四邊縮放。

### `WindowControls`（js_api）

以底線開頭的成員不會被暴露給前端；前端透過 `window.pywebview.api.*` 呼叫：

| 方法 | 說明 |
|------|------|
| `has_native_drag()` | 是否啟用 Windows 原生拖曳／貼齊列模式 |
| `start_drag()` | 發起 Windows 原生 `HTCAPTION` 拖曳（觸發 Win11 貼齊列與 Aero Snap） |
| `start_resize(edge)` | 發起非最大化狀態下的頂緣／上角縮放（`"top"` / `"top-left"` / `"top-right"`） |
| `minimize()` | 最小化 |
| `toggle_maximize(x, y, width, height)` | 切換最大化／還原；Windows 端走原生 `ShowWindow`，其他平台沿用工作區 `move + resize` |
| `close_window()` | 關閉視窗 |
| `is_maximized()` | 查詢目前是否為最大化（Windows 端讀原生 `IsZoomed(hwnd)`） |
| `viewport_ready(width, height)` | 非 Windows 無邊框平台回報內容區尺寸以校正外框差距（Windows 原生模式為 no-op） |

### 跨平台降級說明

- **Windows**：完整支援原生最大化（不蓋工作列）、Win11 貼齊列、Aero Snap、Win+方向鍵與四邊縮放。
- **macOS / Linux**：保留原本 `frameless=True`、`.pywebview-drag-region` 與工作區模擬最大化流程。

## 靜態檔案掛載（`backend.main.mount_static_files()`）

靜態檔案掛載已集中至 `backend/main.py` 的 `mount_static_files(app)`（冪等，並於模組載入時自動掛載）；`run.py` 的 `setup_static_files()` 直接委派呼叫，讓 `python run.py`、`python server.py` 與 `uvicorn backend.main:app` 皆可直接提供前端頁面。

```python
@app.get("/")              # → frontend/index.html
app.mount("/css", ...)     # → frontend/css/
app.mount("/js", ...)      # → frontend/js/
app.mount("/logo", ...)    # → logo/
app.mount("/icon", ...)    # → icon/
app.mount("/lang", ...)    # → frontend/lang/
```

所有前端資源透過 FastAPI StaticFiles 掛載，無需額外 web server。

## 純 Web 伺服器進入點（`server.py`）與 Docker 部署

適用於 Linux NAS / Docker 無頭環境，完全不匯入 `pywebview` 或 `win32_window`：

```bash
python server.py --host 0.0.0.0 --port 8765 --manga-dir /manga --config-dir /config --cache-dir /cache --lock-manga-dir --read-only --auto-scan-interval 30
```

預設會設定 `SCVIEWER_HEADLESS=1`，並支援透過 `SCVIEWER_*` 環境變數覆寫（詳見 [設定檔與快取](10-config.md)）。

專案根目錄已提供 `Dockerfile`、`docker-entrypoint.sh`、`docker-compose.yml`、`.dockerignore` 與 `.github/workflows/docker.yml`（以 `python:3.11-slim` 搭配 `unar` 支援 RAR/CBR、`gosu` 支援 `PUID`/`PGID` 非 root 降權執行，並內建 `/api/auth/status` 健康檢查）：

- **`docker-entrypoint.sh` 非 root 權限處理**：當設定 `PUID`／`PGID` 時，僅在 `/config` 與 `/cache` 擁有者不符時執行 `chown -R`（避免萬張快取拖慢重啟），**絕不觸碰 `/manga`**，並以 `exec gosu` 移交 PID 1 保留 `SIGTERM` 優雅停機；未設定時 100% 維持原本預設行為。

```bash
# 拉取 GHCR 映像檔直接啟動（目標主機只需 docker-compose.yml）
SCVIEWER_IMAGE=ghcr.io/snowc0617/sc-viewer:test \
SCVIEWER_HOST_MANGA_DIR=/path/to/manga \
docker compose up -d
```

## pywebview private_mode（v0.4.0-alpha 變更）

```python
webview.start(debug=args.debug, private_mode=True)
```

使用無痕模式啟動 WebView2。**原因**：解決 WebView2 持久快取導致舊版 JS/CSS 被載入的問題。

- SC-Viewer 所有設定均透過後端 API 持久化（`user_config/settings.json`、`user_config/bookmarks.json` 等）
- 前端未使用 `localStorage`
- private_mode 無任何副作用，且確保每次啟動載入最新靜態檔案

## 跨平台支援

| 平台 | 視窗技術 | 備註 |
|------|----------|------|
| Windows | WebView2 (Edge Chromium) | 主要開發平台 |
| macOS | WebKit (Safari) | pywebview 自動選擇 |
| Linux | GTK WebKit2 | pywebview 自動選擇 |

## 生命週期總結

```
python run.py
  ├── uvicorn daemon thread 啟動
  │     └── lifespan: _do_startup_scan()
  │           ├── _clean_page_thumbs_cache()
  │           └── 恢復上次掃描結果
  ├── 等待就緒
  ├── pywebview 視窗出現
  │     └── 前端 initApp()
  │           ├── bindEvents()
  │           ├── loadSettings() → checkExistingScan()
  │           └── 渲染漫畫牆
  └── 視窗關閉 → daemon thread 自動清理
```

## 相關文檔

- [專案概覽](01-overview.md) — 整體架構
- [後端 API](02-backend-api.md) — FastAPI 生命週期與啟動掃描
