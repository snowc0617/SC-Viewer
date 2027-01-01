# AGENTS.md — SC-Viewer 開發指南

> AI 助手的唯一精簡入口。完整模組結構見 [`docs/01-overview.md`](docs/01-overview.md)，詳細範例與審查清單見 [`docs/11-coding-standards.md`](docs/11-coding-standards.md)。
> 版本歷史主檔 [`docs/changelog.md`](docs/changelog.md) 僅留最近 5~10 版；[`docs/changelog-archive.md`](docs/changelog-archive.md) **僅排查歷史回歸 Bug 時才閱讀**。

## 專案速覽

- **定位**：前後端分離但同行程的本機漫畫管理桌面應用（FastAPI `localhost:8765` + pywebview）。
- **當前版本**：`v0.9.2-alpha`｜**平台**：Windows 10 / 11（含 Linux NAS / Docker 無頭伺服器模式）｜**語言**：程式註解、docstring、文件與 commit 訊息一律使用**繁體中文**。
- **持久化與快取**：`user_config/`（設定、書籤、自訂封面、掃描快取、`logs/app.log`）與 `.thumb_cache/`（縮圖快取）皆為本機使用者資料，**不可納入版控**。

## 快速指令與驗證

```bash
python run.py                                                      # 啟動桌面應用（後端 + pywebview）
python run.py --debug                                              # 開發模式（右鍵 → Inspect 開啟 DevTools）
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765    # 僅啟動後端（瀏覽器測試用）
python -m pytest tests/ -v                                         # 執行單元測試
pip install -r requirements.txt                                    # 安裝依賴
```

- **無 lint、無 CI**：改動後以 `python -m py_compile <file.py>`、`node --check <file.js>` 與 `pytest` 驗證。

## 架構關鍵備忘

- **同行程通訊**：FastAPI 跑在 daemon thread，pywebview 阻塞主執行緒；啟動時 `lifespan` 背景恢復掃描（期間 `/api/status` 回傳 `scan_state: "restoring"`），並依容量上限 LRU 淘汰頁面縮圖（>200MB 縮至 150MB）。
- **無框架原生前端**：`frontend/js/` 以 IIFE 模組組織（詳見 `docs/01-overview.md`），進退場動效統一由 `js/motion.js`（`window.Motion`）管理；`frontend/lang/` 含 `zh-TW`、`zh-CN`、`en` 三語包（`data-i18n`）。
- **無主控台日誌**：`backend/logging_setup.py` 將 `_safe_print`、`uvicorn.error` 與未捕獲例外寫入 `user_config/logs/app.log`（2MB × 3 輪替）；無主控台環境靠 `log_config=None` 避免 Uvicorn `isatty()` 崩潰，測試未呼叫 `setup_logging()` 時不寫入使用者日誌。

## 極易踩中的陷阱

1. **禁止裸 `print()`**：後端一律使用 `from backend.utils import safe_print as _safe_print`，避免 Windows cp950 列印日文崩潰並同步寫入 `app.log`。
2. **漫畫 ID 用 MD5 前 12 字元**：絕不改回 base64（會超過 Windows 260 字元路徑上限）。
3. **`per_page` 預設為 28**（非 20）：`settings.py` 與 `main.py` 的 Query 預設值必須一致。
4. **壓縮檔絕不解壓到硬碟**：ZIP/CBZ/RAR/CBR 一律透過 `zipfile.read()`／`rarfile.read()` + `io.BytesIO` 在記憶體處理。
5. **可選依賴不可假設存在**：`rarfile`（需 `unrar`）與 PDF（`pypdfium2`）皆為可選，需檢查 `_AVAILABLE` 旗標並優雅降級。
6. **`save()` 回傳 `bool` 且失敗必回滾**：資料管理器不可靜默吞錯；API 收到 `False` 回傳 HTTP 500，批次流程記錄後繼續，狀態切換法回傳 `None`。
7. **縮圖共用 `_process_and_save()`**：封面／頁面 × 檔案／位元組／PIL 統一走 `ThumbnailManager._process_and_save()`，不可另寫縮放邏輯。
8. **Windows 無邊框視窗**：走 `frameless=False` + `backend/win32_window.py`（`SetCurrentProcessExplicitAppUserModelID` + `WM_SETICON` + `WM_NCCALCSIZE` + `WM_NCLBUTTONDOWN(HTCAPTION)`），**不可改回 `FormBorderStyle.None` + JS 拖曳**；pywebview 事件回呼參數名稱必須為 `window`。

> 完整 28 條陷阱與歷史案例見 [`docs/09-pitfalls.md`](docs/09-pitfalls.md)。

## 開發規範（強制）

> 詳細程式碼範例與提交前檢查清單請見 [`docs/11-coding-standards.md`](docs/11-coding-standards.md)。

### Python 後端（P1–P7）
- **P1 DRY**：重複查詢（如漫畫查詢用 `_get_manga_or_404()`）或重複建構邏輯抽為共用輔助函式。
- **P2 圖片處理一致**：所有縮圖變體皆走 `ThumbnailManager._process_and_save()`，僅超寬時等比縮小。
- **P3 `save()` 契約**：回傳 `bool`、寫入失敗回滾記憶體狀態，由呼叫方決定回 500 或記錄後繼續。
- **P4 存在性檢查**：操作外部目錄／檔案前先檢查存在性。
- **P5 API 規範**：用 FastAPI `Query`／`Path`／`File` 驗證參數、錯誤擲出 `HTTPException`、寫繁中 docstring；重同步 I/O 避免阻塞 `async def` 事件迴圈。
- **P6 匯入順序**：檔案頂部依「標準庫 → 第三方 → 本地」排序，禁止 `import *`，可選依賴用 `try/except` 設 `_AVAILABLE`。
- **P7 錯誤隔離**：批次處理時單筆失敗記錄後跳過，不得中斷整批流程。

### JavaScript 前端（J1–J8）
- **J1 單檔 ≤ 1500 行**：`app.js` 為既有巨石；新功能必建獨立 IIFE 檔並於 `index.html` 引入，重構現有功能超過 50 行時一併拆出。
- **J2 DOM 快取**：已快取節點一律用 `DOM.*`；僅動態元素可直接查詢且必加 null guard。
- **J3 資源生命週期**：Observer、EventSource、計時器重建前與關閉視圖時皆須釋放（如 `stripObserver.disconnect()`）。
- **J4 統一請求**：API 請求一律用 `apiCall()`（僅 `FormData` 上傳例外）。
- **J5 命名常數**：閾值、步進、逾時等魔術數字集中宣告於檔頭常數。
- **J6 模態框統一模式**：開關走 `openOverlay()`／`closeOverlay()`，資源清理延後至退場回呼；不可裸改 `body.style.overflow` 或移除 `html { scrollbar-gutter: stable }`。
- **J7 集中狀態更新**：避免跨函式散落賦值 `state.*`，統一由載入或狀態更新函式同步維護。
- **J8 防禦性檢查**：對外部參數做基本型別與空值驗證。

### 通用規範（G1–G5）
- **G1 不新增全域變數**：後端狀態封裝於既有 manager／類別（不新增 `main.py` 模組全域變數）；前端以 IIFE 封裝。
- **G2 先讀文檔**：修改任何子系統前，先查下表對應文件。
- **G3 同步更新文檔**：功能／API／設定變更須更新對應 `docs/*.md` 與 `docs/changelog.md`（主檔超過 10 版時將最舊條目移至 `docs/changelog-archive.md`）。
- **G4 Commit 格式**：繁體中文，`<動詞>了<內容>` 或 `<名詞>：<說明>`（例：`新增了長條式閱讀功能`）。
- **G5 禁止複製貼上**：3 行以上重複邏輯必須先重構為共用函式再引用。

## 技術文檔索引（改前必讀・改後必更）

| 文檔 | 涵蓋範圍與觸發時機 |
|------|--------------------|
| [`docs/01-overview.md`](docs/01-overview.md) | 整體架構、完整檔案清單與角色 |
| [`docs/02-backend-api.md`](docs/02-backend-api.md) | 全部後端 API 端點規格 |
| [`docs/03-scanner.md`](docs/03-scanner.md) | 掃描器、MD5 ID、封面偵測、壓縮檔與 PDF 支援 |
| [`docs/04-thumbnail.md`](docs/04-thumbnail.md) | 縮圖管線、快取與 LRU 淘汰機制 |
| [`docs/05-data-managers.md`](docs/05-data-managers.md) | Settings／Bookmark／Cover／Tag／ScanCache 持久化 |
| [`docs/06-frontend.md`](docs/06-frontend.md) | 前端模組、狀態、6 主題、右鍵選單、標籤與 i18n |
| [`docs/07-reader.md`](docs/07-reader.md) | 單頁／雙頁／長條式閱讀器、縮放、預載與預覽頁 |
| [`docs/08-run-entry.md`](docs/08-run-entry.md) | `run.py`、pywebview、Win32 無邊框與打包啟動流程 |
| [`docs/09-pitfalls.md`](docs/09-pitfalls.md) | 完整已知陷阱與歷史案例（新增陷阱時更新） |
| [`docs/10-config.md`](docs/10-config.md) | `user_config/`、`.thumb_cache/` 與日誌檔結構 |
| [`docs/11-coding-standards.md`](docs/11-coding-standards.md) | 開發規範詳細範例（P1–G5）與提交前審查清單 |
| [`docs/changelog.md`](docs/changelog.md) | 近期版本歷史（封存見 `docs/changelog-archive.md`，日常免讀） |
