# SC-Viewer — 本機漫畫管理桌面應用程式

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

- **Windows 雙擊啟動**（推薦，無終端機黑窗）：直接雙擊 `run.bat`
- **命令列無終端視窗啟動**：

```bash
pythonw run.py
```

- **命令列除錯啟動**（保留終端機即時輸出）：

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
- 🎨 **六種主題**：深色（預設）、淺色、復古、午夜藍、黑曜石效果、稜鏡
- ⌨ **鍵盤快捷鍵**：← → 翻頁、Ctrl+F 搜尋、ESC 關閉預覽
- 🖼 **燈箱預覽**：點擊封面查看大圖、詳細資訊、閱讀漫畫、更換封面
- 📖 **漫畫預覽頁**：點擊封面後先進入內容預覽，查看封面、資訊與頁面縮圖總覽
- 📖 **內建閱讀器**：支援翻頁式與長條式兩種閱讀模式，滾輪縮放/捲動、鍵盤操作
- 🔗 **頁面跳轉**：預覽頁點擊縮圖直接跳轉到該頁開始閱讀
- 📂 **一鍵開啟**：直接在系統檔案總管開啟漫畫資料夾
- 📕 **PDF 漫畫支援**：`.pdf` 檔案直接視為一部漫畫，內建閱讀器即可翻閱（可選依賴 `pypdfium2`）
- ⏭ **下一話推薦**：依檔名解析系列與話數，燈箱與讀完最後一頁時提供下一話候選
- 🚀 **啟動加速**：掃描清單持久化於 `user_config/scan_cache.json`，第二次啟動僅需一次頂層比對即可恢復

## 專案結構

```
mangabu/
├── run.py                    # 桌面應用進入點（uvicorn + pywebview）
├── run.bat                   # Windows 雙擊啟動（透過 pythonw 隱藏終端機）
├── build_nuitka.py           # Nuitka standalone 打包腳本
├── requirements.txt          # Python 依賴
├── README.md                 # 本文件
├── LICENSE                   # 授權條款（MIT + NO CLAUDE License, MITNC-1.0）
├── AGENTS.md                 # AI 助手唯一入口（速查 + 完整開發規範）
├── backend/
│   ├── main.py               # FastAPI 伺服器 + 34 個 API 路由
│   ├── scanner.py            # 漫畫資料夾/壓縮檔/PDF 掃描
│   ├── scan_cache.py         # 掃描清單快取（啟動快速恢復、增量掃描）
│   ├── thumbnail.py          # Pillow 縮圖生成與快取
│   ├── covers.py             # 自訂封面管理（JSON 持久化）
│   ├── bookmarks.py          # 書籤管理（JSON）
│   ├── settings.py           # 使用者設定管理（JSON）
│   ├── tags.py               # 標籤定義與漫畫標籤對應
│   ├── next_episode.py       # 下一話推薦（純邏輯，無 I/O）
│   ├── pdf.py                # PDF 頁面渲染（可選依賴 pypdfium2）
│   ├── logging_setup.py      # 檔案日誌（輪替、API 讀取/清除）
│   ├── paths.py              # 專案基準目錄解析（開發／編譯後）
│   └── utils.py              # 共用工具（safe_print）
├── frontend/
│   ├── index.html            # 前端主頁面
│   ├── css/
│   │   └── style.css         # 樣式表（6 主題 + 燈箱 + 閱讀器）
│   ├── js/
│   │   ├── app.js            # 主程式（網格、搜尋、分頁、書籤、閱讀器）
│   │   ├── next-episode.js   # 「下一話」按鈕與讀完橫幅
│   │   ├── tags.js           # 標籤介面
│   │   ├── context-menu.js   # 右鍵選單
│   │   ├── scan-progress.js  # 掃描進度條
│   │   ├── logs.js           # 日誌檢視面板
│   │   ├── i18n.js           # 國際化
│   │   ├── loading.js        # 載入指示
│   │   └── motion.js         # 進場/退場動效與捲動鎖（v0.7.13）
│   └── lang/                 # zh-TW / zh-CN / en 語言包
├── icon/                     # SVG 圖標（31 款）
├── logo/                     # 應用程式 logo（png / ico / svg）
├── tests/                    # pytest 單元測試（92 個）
├── docs/                     # 技術文件（01~10 + changelog + changelog-archive）
├── user_config/              # 執行期設定（自動生成，不進版控）
└── .thumb_cache/             # 縮圖快取（自動生成，不進版控）
```

## API 端點

| 方法 | 端點 | 說明 |
|------|------|------|
| GET | `/api/status` | 伺服器狀態（`scan_state`、`scan_progress`、漫畫數量、根目錄） |
| GET | `/api/logs` | 最近的應用程式日誌 |
| DELETE | `/api/logs` | 清除應用程式日誌與輪替備份 |
| POST | `/api/select-folder` | 選擇漫畫根目錄並掃描（系統對話框） |
| POST | `/api/rescan` | 完整重新掃描目前目錄 |
| GET | `/api/manga` | 漫畫清單（分頁、搜尋、排序、書籤/標籤過濾、`random_seed`） |
| GET | `/api/thumbnail/{manga_id}` | 封面縮圖（JPEG，瀏覽器快取） |
| POST | `/api/open/{manga_id}` | 以系統檔案總管開啟漫畫 |
| GET | `/api/random` | 隨機選取一部漫畫 |
| GET | `/api/manga/{manga_id}/next-episode` | 下一話推薦（無明確候選時回傳 `null`） |
| POST | `/api/set-cover/{manga_id}` | 上傳自訂封面（multipart/form-data） |
| POST | `/api/pick-cover/{manga_id}` | 原生對話框選封面並直接套用 |
| POST | `/api/pick-cover-file/{manga_id}` | 原生對話框選封面，僅回傳路徑與預覽 |
| POST | `/api/apply-cover/{manga_id}` | 套用前一步選定的封面路徑 |
| POST | `/api/bookmark/{manga_id}` | 切換書籤狀態 |
| GET | `/api/bookmarks` | 書籤 ID 列表 |
| GET | `/api/settings` | 取得使用者設定 |
| PUT | `/api/settings` | 更新使用者設定（部分更新） |
| GET | `/api/manga/{manga_id}/pages` | 漫畫頁面清單（PDF 亦適用） |
| GET | `/api/manga/{manga_id}/page/{page_index}` | 頁面原始圖片 |
| GET | `/api/manga/{manga_id}/page/{page_index}/thumb` | 頁面預覽縮圖（200px JPEG） |
| POST | `/api/cache/clear` | 清除縮圖快取（保留自訂封面） |
| GET | `/api/cache/stats` | 快取統計資訊 |
| GET | `/api/manga/{manga_id}/tags` | 漫畫標記標籤與自動標籤 |
| POST | `/api/manga/{manga_id}/tags` | 設定漫畫標籤（覆蓋式） |
| GET | `/api/tags/definitions` | 所有標籤定義 |
| POST | `/api/tags/definition` | 新增標籤定義 |
| PUT | `/api/tags/definition/{tag_id}` | 修改標籤定義 |
| DELETE | `/api/tags/definition/{tag_id}` | 刪除標籤定義 |
| GET | `/api/tags/export` | 匯出標籤定義 JSON |
| POST | `/api/tags/import` | 匯入標籤定義（multipart） |
| GET | `/api/tags/manga-ids` | 有標記的漫畫 ID 集合 |
| DELETE | `/api/manga/{manga_id}` | 刪除漫畫及關聯資料 |
| PUT | `/api/manga/{manga_id}/rename` | 重新命名漫畫（含資料遷移） |

完整參數與回應格式見 [`docs/02-backend-api.md`](docs/02-backend-api.md)。

## 使用說明

### 基本操作

1. 啟動應用程式後，點擊「📂 選擇漫畫資料夾」選擇漫畫總目錄
2. 應用程式會自動掃描所有子資料夾，為每部漫畫提取封面並生成縮圖
3. 瀏覽封面網格，使用搜尋框快速過濾漫畫
4. 點擊封面卡片可開啟燈箱預覽，查看詳細資訊
5. 點擊「📖 閱讀」進入漫畫預覽頁，瀏覽封面資訊與頁面縮圖
6. 點擊縮圖直接跳轉該頁，或選擇「📄 翻頁式」/「📜 長條式」從頭閱讀
7. 點擊「📂 開啟資料夾」直接在檔案總管中查看漫畫檔案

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

## 故障排除與日誌檢視

SC-Viewer 在一般啟動（雙擊 `run.bat` 或執行打包版 `run.exe`）時**會隱藏終端機視窗**，執行狀態與錯誤訊息已全面改為寫入日誌檔。遇到異常或錯誤時，可透過以下方式查看日誌：

1. **在應用程式內查看（可正常開啟視窗時）**：
   - 點擊右上角工具列的 **「日誌」** 按鈕，即可查看最近 300 行的執行紀錄（每 2 秒自動更新，支援手動重新整理與清除）。
2. **直接開啟日誌檔案（無法啟動、閃退或視窗空白時）**：
   - 前往程式所在目錄下的 `user_config/logs/app.log`（UTF-8 純文字，可直接用記事本或編輯器開啟）。
   - 內容包含啟動過程、FastAPI／Uvicorn 伺服器錯誤（例如埠號 `8765` 被佔用）、掃描紀錄與未捕獲的例外堆疊（單檔上限 2MB，同資料夾內另保留最多 3 份輪替備份 `app.log.1` ~ `app.log.3`）。
   - 回報問題時，建議附上 `user_config/logs/app.log` 的相關錯誤片段。
3. **終端機／開發者除錯模式**：
   - 若需要即時終端機輸出或網頁 DevTools，請在終端機執行：
     ```bash
     python run.py --debug
     ```
     （視窗內右鍵 → Inspect 可開啟 DevTools）

## 設定檔說明

`user_config/settings.json` 支援以下欄位（缺少的鍵啟動時以預設值補齊）：

| 欄位 | 預設值 | 說明 |
|------|--------|------|
| `theme` | `"dark"` | 主題：dark / light / sepia / midnight / obsidian / prism |
| `root_folder` | `null` | 漫畫總目錄路徑 |
| `sort` | `"name"` | 排序欄位：name / date_modified / file_count / random |
| `order` | `"asc"` | 排序方向：asc / desc |
| `per_page` | `28` | 每頁漫畫數量 |
| `last_page` | `1` | 上次瀏覽頁碼 |
| `lang` | OS locale | 語言：zh-TW / zh-CN / en |

其他執行期檔案同位於 `user_config/`：`bookmarks.json`（書籤）、`tag_definitions.json`（標籤定義）、`manga_tags.json`（漫畫↔標籤對應）、`scan_cache.json`（掃描清單快取）、`logs/app.log`（應用程式日誌，2MB × 3 份輪替）。整個目錄為執行期資料，不進版控。

## 授權條款

本專案採用 **MIT + NO CLAUDE License (MITNC-1.0)**（`SPDX-License-Identifier: LicenseRef-MITNC-1.0`），詳見 [`LICENSE`](LICENSE)。
