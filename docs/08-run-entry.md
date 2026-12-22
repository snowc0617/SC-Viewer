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
  ├── setup_logging()          # 初始化檔案日誌（v0.7.11，冪等）
  ├── install_exception_hooks()# 攔截未捕獲例外並寫入 app.log（v0.7.14）
  ├── 步驟 1：背景 daemon thread 啟動 FastAPI (uvicorn)
  │     └── start_server()
  │           ├── setup_static_files()       # 掛載前端資源
  │           ├── configure_uvicorn_logging()# uvicorn.error 導向 app.log、避開無主控台 isatty 崩潰
  │           └── uvicorn.run(app, host, port, log_config=None, access_log=...)
  ├── 步驟 2：等待伺服器就緒（最多 10 秒；若伺服器執行緒提前結束則立即回傳）
  │     └── wait_for_server(url, server_thread=...)
  │           └── 輪詢 GET /api/status（每 0.3 秒）
  ├── 步驟 3：建立 pywebview 桌面視窗（無邊框，v0.7.7）
  │     ├── _get_primary_work_area()  # 主螢幕工作區（不含工作列，邏輯像素）
  │     └── webview.create_window(
  │           title="SC-Viewer - 本機漫畫管理工具",
  │           url=server_url,
  │           x, y, width, height,    # 以工作區矩形開場＝貼齊螢幕
  │           min_size=(800, 500),
  │           frameless=True,          # 隱藏原生標題列
  │           easy_drag=False,         # 只有 .pywebview-drag-region 可拖曳
  │           text_select=True,
  │           js_api=WindowControls(), # 前端可呼叫視窗控制
  │         )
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
- 前端工具列「日誌」按鈕可檢視／清除，詳見 [前端架構](06-frontend.md)

## 無邊框視窗與自繪標題列（v0.7.7）

Windows 的原生標題列由 `frameless=True` 移除，改由前端 `#custom-titlebar` 提供
（HTML/CSS 樣式與互動見 [前端架構](06-frontend.md)）。`run.py` 只負責視窗本身。

### 為什麼不用 `maximized=True`

實測（2880×1800、200% DPI）：無邊框表單進入 `WindowState.Maximized` 後
視窗矩形會變成 `(0, 0, 2880, 1800)`，**連工作列一起蓋住**；而且在最大化狀態下
`pywebviewMoveWindow` 的拖曳會失效。因此改為「把工作區矩形套到視窗上」：

```
工作區（SPI_GETWORKAREA）→ 物理像素 ÷ DPI 縮放 → 邏輯像素
  └── create_window(x, y, width, height)
```

### 外框差距補償（`viewport_ready`）

Windows 建立無邊框視窗時，實際內容區會比要求尺寸略小（本機 200% DPI 下約
13×36 CSS px），導致「貼齊工作區」仍留一圈縫。前端載入後回報
`window.innerWidth / innerHeight`，`WindowControls.viewport_ready()` 以
「要求尺寸 − 實際內容區」量出差距，補在之後的 `resize()` 上並立即重貼一次。
量到的差距 > 200px 視為時機不對（頁面尚未套用尺寸），直接忽略。

### `WindowControls`（js_api）

以底線開頭的成員不會被暴露給前端；前端透過 `window.pywebview.api.*` 呼叫：

| 方法 | 說明 |
|------|------|
| `minimize()` | 最小化 |
| `toggle_maximize(x, y, width, height)` | 切換最大化／還原，回傳切換後狀態；矩形由前端 `screen.avail*` 提供（可正確處理多螢幕） |
| `close_window()` | 關閉視窗 |
| `is_maximized()` | 目前是否為最大化（前端據此切換圖示） |
| `viewport_ready(width, height)` | 回報內容區尺寸以校正外框差距 |

### 已知限制

- **無法拖邊緣縮放**：`frameless` 會把 `FormBorderStyle` 設為 `None`，原生縮放邊框
  一併消失（`resizable=True` 在此情況下不生效）。目前只能透過最大化／還原切換尺寸。
- 最大化不是原生狀態，因此不支援 Aero Snap 的貼邊手勢。

## 靜態檔案掛載 (`setup_static_files()`)

```python
@app.get("/")              # → frontend/index.html
app.mount("/css", ...)     # → frontend/css/
app.mount("/js", ...)      # → frontend/js/
app.mount("/logo", ...)    # → logo/
```

所有前端資源透過 FastAPI StaticFiles 掛載，無需額外 web server。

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
