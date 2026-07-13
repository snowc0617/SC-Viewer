# SC-Viewer 專案概覽

> 給開發人員的專案上下文入口。本文件提供整體架構理解，詳細技術內容請參閱對應模組文檔。

## 專案簡介

**SC-Viewer** 是一個前後端分離架構的本機漫畫管理桌面應用程式。

- **用途**：管理本機漫畫資料夾，透過封面牆瀏覽漫畫
- **運行方式**：`python run.py` → 啟動 FastAPI 後端 (port 8765) + pywebview 桌面視窗
- **當前版本**：v0.5.4-alpha（含右鍵選單、漫畫檔案刪除/重新命名）
- **平台**：Windows 11（也支援 macOS/Linux）
- **語言**：程式註解與文件使用繁體中文
- **專案 Logo**：`logo/sclogo.png`（掛載到 `/logo/sclogo.png`）

## 技術架構

```
┌─────────────────────────────────────────┐
│  pywebview 桌面視窗                       │
│  ┌───────────────────────────────────┐  │
│  │  frontend/ (HTML/CSS/JS)          │  │
│  │  - index.html                     │  │
│  │  - css/style.css (5 主題)         │  │
│  │  - js/app.js (主要邏輯)           │  │
│  │  - js/tags.js (標籤系統)           │  │
│  │  - js/loading.js (載入指示)        │  │
│  │  - js/context-menu.js (右鍵選單)    │  │
│  └──────────┬────────────────────────┘  │
│             │ HTTP (localhost:8765)      │
│  ┌──────────▼────────────────────────┐  │
│  │  backend/ (Python FastAPI)        │  │
│  │  - main.py (API 路由)             │  │
│  │  - scanner.py (掃描)              │  │
│  │  - thumbnail.py (Pillow 縮圖)     │  │
│  │  - covers.py (自訂封面)           │  │
│  │  - bookmarks.py (書籤)            │  │
│  │  - settings.py (設定)             │  │
│  │  - utils.py (safe_print)          │  │
│  └───────────────────────────────────┘  │
└─────────────────────────────────────────┘
```

## 檔案清單與角色

| 檔案 | 角色 | 重要細節 |
|------|------|----------|
| `run.py` | 桌面進入點 | daemon thread 啟動 uvicorn，等待就緒後開啟 pywebview 視窗；掛載 `/logo`、`/icon` 靜態資源 |
| `backend/main.py` | API 路由 | 17 個 API 端點（含 manga/pages、manga/page、cache/clear、cache/stats），lifespan 啟動掃描，CORS 開放所有來源 |
| `backend/scanner.py` | 漫畫掃描 | MD5 ID、_safe_print、CoverManager 整合；v1.2 壓縮檔掃描；v1.5 自動標籤提取與定義建立 |
| `backend/thumbnail.py` | 縮圖生成 | 400px 封面縮圖、200px 頁面縮圖、LANCZOS；v1.2 generate_from_bytes()；v1.4 generate_page_thumb() |
| `backend/tags.py` | 標籤管理 | TagManager 雙檔案架構、is_auto 自動標籤支援、CRUD + 匯出匯入（v1.5） |
| `backend/covers.py` | 自訂封面 | JSON 持久化、shutil.copy2 複製圖片 |
| `backend/bookmarks.py` | 書籤管理 | JSON 持久化、set 資料結構 O(1) 查詢 |
| `backend/settings.py` | 設定管理 | 預設 per_page=28、合併式載入 |
| `backend/tags.py` | 標籤管理 | JSON 持久化、CRUD 操作、匯出/匯入 tag_definitions.json |
| `backend/utils.py` | 共用工具 | safe_print() 函式 |
| `frontend/index.html` | 主頁面 | SC-Viewer logo、搜尋框、網格容器、燈箱、封面模態框、設定模態框、預覽頁、閱讀器、分頁器 |
| `frontend/css/style.css` | 樣式 | 5 主題（CSS 變數 + `--icon-color`）、SVG 圖標系統、標籤徽章樣式、無封面卡片樣式、設定模態框樣式、閱讀器樣式、RWD |
| `frontend/js/app.js` | 前端邏輯 | 全功能：掃描、搜尋、排序、分頁、書籤、燈箱、封面新增、設定管理、預覽頁、閱讀器、語言切換 |
| `frontend/js/i18n.js` | 國際化 | 語言載入、DOM 翻譯、參數替換（v0.5.4-alpha） |
| `frontend/js/tags.js` | 標籤前端 | 標籤徽章渲染、標籤選擇器下拉選單、標籤過濾（v1.5） |
| `frontend/js/loading.js` | 載入模組 | 區域性載入覆蓋層、背景恢復輪詢（v1.5.2） |
| `frontend/js/context-menu.js` | 右鍵選單 | 漫畫卡片右鍵操作選單（修改標題/更換封面/刪除） |
| `frontend/lang/zh-TW.json` | 繁體中文語言包 | 179 個 key（v0.5.4-alpha） |
| `frontend/lang/zh-CN.json` | 簡體中文語言包 | 179 個 key（v0.5.4-alpha） |
| `frontend/lang/en.json` | 英文語言包 | 179 個 key（v0.5.4-alpha） |
| `user_config/settings.json` | 應用設定 | 主題、語言、排序等偏好（v0.5.4-alpha 整合至 user_config/） |
| `user_config/tag_definitions.json` | 標籤定義 | 可匯出/匯入 |
| `user_config/manga_tags.json` | 漫畫標籤對應 | 漫畫 ID → 標籤 ID 對應表 |
| `logo/sclogo.png` | 應用程式 Logo | Header 標題與瀏覽器 favicon |
| `icon/*.svg` | SVG 圖標 | 16 款，含 `languages.svg` 語言圖標 |

## 快速指令

```bash
# 啟動應用
python run.py

# 開發模式（含瀏覽器 DevTools）
python run.py --debug

# 直接啟動後端（不含桌面外殼，方便用瀏覽器測試）
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765

# 安裝依賴
pip install -r requirements.txt
```

## 相關文檔

- [後端 API](02-backend-api.md) — 完整的 17+ REST API 端點說明
- [漫畫掃描器](03-scanner.md) — ID 系統、封面偵測、壓縮檔支援
- [縮圖與快取](04-thumbnail.md) — 縮圖生成、快取策略
- [資料管理器](05-data-managers.md) — CoverManager、BookmarkManager、SettingsManager
- [前端架構](06-frontend.md) — HTML/CSS/JS 架構、狀態管理
- [漫畫閱讀器](07-reader.md) — 翻頁式、長條式閱讀、預覽頁
- [桌面進入點](08-run-entry.md) — run.py、pywebview、生命週期
- [已知陷阱](09-pitfalls.md) — 開發注意事項與規範
- [設定檔與快取](10-config.md) — 設定檔位置與快取結構
- [版本歷史](changelog.md) — v0.0.0-alpha ~ v0.5.4-alpha 完整更新記錄
