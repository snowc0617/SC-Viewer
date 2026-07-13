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
  ├── 步驟 1：背景 daemon thread 啟動 FastAPI (uvicorn)
  │     └── start_server()
  │           ├── setup_static_files()  # 掛載前端資源
  │           └── uvicorn.run(app, host, port)
  ├── 步驟 2：等待伺服器就緒（最多 10 秒）
  │     └── wait_for_server(url)
  │           └── 輪詢 GET /api/status（每 0.3 秒）
  ├── 步驟 3：建立 pywebview 桌面視窗
  │     └── webview.create_window(
  │           title="SC-Viewer - 本機漫畫管理工具",
  │           url=server_url,
  │           width, height,
  │           min_size=(800, 500),
  │           resizable=True,
  │           text_select=True,
  │         )
  └── 步驟 4：啟動桌面應用程式（阻塞式）
        └── webview.start(debug, private_mode=True)
```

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
