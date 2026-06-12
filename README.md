# SC-Viewer v1.0 — 本機漫畫管理桌面應用程式

## 簡介

SC-Viewer 是一款前後端分離架構的本地漫畫管理工具。透過 Python FastAPI 後端處理檔案掃描與圖片壓縮，前端使用原生 HTML/CSS/JS 建立流暢的封面網格瀏覽體驗，並以 pywebview 包裝成桌面應用程式。

## 技術棧

| 層級 | 技術 |
|------|------|
| 後端 | Python + FastAPI |
| 圖片處理 | Pillow |
| 前端 | HTML5 + CSS3 (Grid) + Vanilla JavaScript |
| 桌面外殼 | pywebview |

## 快速開始

### 1. 安裝依賴

```bash
pip install -r requirements.txt
```

### 2. 啟動應用程式

```bash
python run.py
```

### 其他啟動選項

```bash
python run.py --port 9999           # 自訂埠號
python run.py --debug               # 開發模式（含除錯工具）
python run.py --window-width 1600   # 自訂視窗大小
```

## 功能特色

- 📂 **資料夾掃描**：選擇漫畫總資料夾，自動掃描所有子資料夾並提取中繼資料
- 🖼 **智能封面提取**：依序尋找 cover.* → folder.* → 001.* → 01.* → vol.01.* → 第一張圖片
- 🎨 **自訂封面**：無封面漫畫可由使用者手動上傳封面圖片，立即生效且跨會話持久化
- ⚡ **縮圖快取**：Pillow 自動生成 400px 寬 JPEG 縮圖，75% 品質，流暢瀏覽上百部漫畫
- 🔍 **即時搜尋**：防抖搜尋，快速過濾漫畫名稱
- 📄 **分頁瀏覽**：每頁 28 部漫畫，流暢切換
- 🔤 **多種排序**：依名稱、修改日期、檔案數量排序（升冪/降冪）
- ⭐ **書籤管理**：一鍵收藏喜愛漫畫，支援書籤過濾顯示
- 🎲 **隨機選擇**：不知道看什麼？幫你隨機挑一部
- 🎨 **五種主題**：深色（預設）、淺色、復古、午夜藍、森林
- ⌨ **鍵盤快捷鍵**：← → 翻頁、Ctrl+F 搜尋、ESC 關閉預覽
- 🖼 **燈箱預覽**：點擊封面查看大圖、詳細資訊、閱讀漫畫、更換封面
- 📖 **內建閱讀器**：支援翻頁式與長條式兩種閱讀模式，滾輪縮放/捲動、鍵盤操作
- 📂 **一鍵開啟**：直接在系統檔案總管開啟漫畫資料夾

## 專案結構

```
mangabu/
├── run.py                    # 桌面應用進入點
├── requirements.txt          # Python 依賴
├── project.txt               # 原始需求規格
├── README.md                 # 本文件
├── CLAUDE.md                 # AI 助手開發指南
├── MEMORY.md                 # 記憶索引
├── backend/
│   ├── __init__.py
│   ├── main.py               # FastAPI 伺服器 + API 路由
│   ├── scanner.py            # 漫畫資料夾掃描邏輯
│   ├── thumbnail.py          # Pillow 縮圖生成與快取
│   ├── covers.py             # 自訂封面管理（JSON 持久化）
│   ├── bookmarks.py          # 書籤管理（JSON）
│   ├── settings.py           # 使用者設定管理（JSON）
│   └── utils.py              # 共用工具（safe_print 等）
├── frontend/
│   ├── index.html            # 前端主頁面
│   ├── css/
│   │   └── style.css         # 樣式表（含五種主題 + 燈箱 + 封面模態框）
│   └── js/
│       └── app.js            # 前端主程式（封面網格、搜尋、分頁、書籤等）
├── .thumb_cache/             # 縮圖快取目錄（自動生成）
│   └── custom_covers/        # 自訂封面圖片儲存目錄
├── bookmarks.json            # 書籤資料（自動生成）
├── settings.json             # 使用者設定（自動生成）
└── custom_covers.json        # 自訂封面對應表（自動生成）
```

## API 端點

| 方法 | 端點 | 說明 |
|------|------|------|
| GET | `/api/status` | 伺服器狀態（目錄就緒、漫畫數量、快取路徑） |
| POST | `/api/select-folder` | 選擇漫畫目錄並掃描（開啟系統對話框） |
| POST | `/api/rescan` | 重新掃描目前目錄 |
| GET | `/api/manga` | 漫畫清單（支援分頁、搜尋、排序、書籤過濾） |
| GET | `/api/thumbnail/{id}` | 取得縮圖（JPEG，24 小時瀏覽器快取） |
| POST | `/api/open/{id}` | 在系統檔案總管開啟漫畫資料夾 |
| POST | `/api/bookmark/{id}` | 切換書籤狀態 |
| GET | `/api/bookmarks` | 書籤清單 |
| GET | `/api/random` | 隨機推薦一部漫畫 |
| GET | `/api/settings` | 取得使用者設定 |
| PUT | `/api/settings` | 更新使用者設定（部分更新） |
| POST | `/api/set-cover/{id}` | 上傳自訂封面圖片（multipart/form-data） |
| GET | `/api/manga/{id}/pages` | 取得漫畫所有頁面列表（用於閱讀器） |
| GET | `/api/manga/{id}/page/{index}` | 取得漫畫指定頁面的原始圖片 |
| POST | `/api/cache/clear` | 清除所有縮圖快取（保留自訂封面） |
| GET | `/api/cache/stats` | 取得快取統計資訊 |

## 使用說明

### 基本操作

1. 啟動應用程式後，點擊「📂 選擇漫畫資料夾」選擇漫畫總目錄
2. 應用程式會自動掃描所有子資料夾，為每部漫畫提取封面並生成縮圖
3. 瀏覽封面網格，使用搜尋框快速過濾漫畫
4. 點擊封面卡片可開啟燈箱預覽，查看詳細資訊
5. 點擊「📖 閱讀」按鈕進入全螢幕閱讀器，使用方向鍵或點擊畫面翻頁
6. 點擊「📂 開啟資料夾」直接在檔案總管中查看漫畫檔案

### 自訂封面

對於資料夾內沒有封面圖片的漫畫：

1. 在網格中點擊無封面的漫畫卡片（顯示 📷 圖示）
2. 在彈出對話框中點擊「🖼 選擇封面圖片」
3. 選擇本機圖片檔案（支援 JPG、PNG、WebP、BMP、GIF）
4. 確認設定後封面立即生效，並在後續掃描中自動保留

也可在燈箱預覽中點擊「🖼 更換封面」為已有封面的漫畫更換封面。

### 鍵盤快捷鍵

| 快速鍵 | 功能 |
|--------|------|
| `←` / `→` | 上一頁 / 下一頁（閱讀器中也適用） |
| `Home` / `End` | 第一頁 / 最後一頁（閱讀器中為第一頁/最後一頁） |
| `Ctrl+F` / `Cmd+F` | 聚焦搜尋框 |
| `Ctrl+Shift+O` | 更換漫畫目錄 |
| `Ctrl+R` | 重新掃描目前目錄 |
| `ESC` | 關閉閱讀器 / 燈箱 / 封面模態框 / 清除搜尋 |

## 設定檔說明

`settings.json` 支援以下欄位：

| 欄位 | 預設值 | 說明 |
|------|--------|------|
| `theme` | `"dark"` | 主題：dark / light / sepia / midnight / forest |
| `root_folder` | `null` | 漫畫總目錄路徑 |
| `sort` | `"name"` | 排序欄位：name / date_modified / file_count |
| `order` | `"asc"` | 排序方向：asc / desc |
| `per_page` | `28` | 每頁漫畫數量 |
| `last_page` | `1` | 上次瀏覽頁碼 |

## 版本歷史

### v1.0 (2026-06-07)
- 初始發布
- 漫畫資料夾掃描與封面提取
- Pillow 縮圖快取系統
- CSS Grid 封面網格（28 部/頁）
- 五種視覺主題
- 搜尋、排序、分頁、書籤
- 自訂封面上傳與持久化
- 燈箱預覽與「更換封面」功能
- 鍵盤快捷鍵
- 跨平台相容（Windows/macOS/Linux）
- MD5 雜湊 ID 系統（避免 Windows 260 字元路徑限制）
- cp950 安全輸出（防止 UnicodeEncodeError 導致掃描崩潰）

### v1.1.3 (2026-06-09)
- 內建漫畫閱讀器：全螢幕逐頁瀏覽、鍵盤/點擊翻頁
- 燈箱新增「📖 閱讀」按鈕
- 新增 API：`/api/manga/{id}/pages`、`/api/manga/{id}/page/{index}`

### v1.1.4 (2026-06-10)
- 長條式閱讀模式：所有頁面垂直排列、滾輪捲動瀏覽
- 翻頁式/長條式一鍵切換
- 長條模式支援延遲載入、Ctrl+滾輪縮放、鍵盤捲動

### v1.2 (2026-06-11)
- 壓縮檔漫畫支援：ZIP/CBZ、RAR/CBR 直接讀取，無需解壓
- 兩段式封面偵測（Regex + natsort 自然排序）
- 記憶體抽取封面與縮圖快取（絕不落地到硬碟）
- 內建閱讀器完整支援壓縮檔頁面讀取
- 前端卡片顯示壓縮檔格式徽章（ZIP/CBZ/RAR/CBR）

### v1.2.1 (2026-06-11)
- Header 左側 Logo 旁新增「📂 更換目錄」按鈕
- 鍵盤快捷鍵 `Ctrl+Shift+O` 快速更換漫畫目錄
- 更換目錄後自動掃描，取消則恢復原清單
- 修復 `apiCall()` 無 body POST 請求誤加 Content-Type 標頭的問題