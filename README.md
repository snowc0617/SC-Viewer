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

- 📂 **多格式漫畫掃描**：選擇漫畫總資料夾，自動掃描實體資料夾、壓縮檔（ZIP / CBZ / RAR / CBR，記憶體直讀不解壓）與 PDF（`.pdf`，可選依賴 `pypdfium2`）
- 🖼 **智能封面提取**：依序尋找 `cover.*` → `folder.*` → `001.*` → `01.*` → `vol.01.*` → 第一張圖片
- 🎨 **自訂封面與內頁挑圖**：支援直接在介面內從漫畫內頁縮圖挑選封面（資料夾／壓縮檔／PDF 皆適用），亦可從本機選擇外部圖片，立即生效並跨會話持久化
- ⚡ **多核縮圖與 LRU 快取**：Pillow 自動生成 400px 封面縮圖與 200px 頁面縮圖，支援多核並行、頁面清單快取與 200MB→150MB 頁面縮圖 LRU 持久化
- 🔍 **即時搜尋與多維篩選面板**：防抖搜尋搭配頂部可折疊篩選面板，支援自訂／自動標籤多選（OR / AND）、書籤、檔案格式（資料夾／壓縮檔／PDF）與無封面過濾
- 🏷 **標籤與標題特殊標示徽章**：自動解析檔名 `[...]` 標籤並支援自訂標籤管理／匯入匯出；卡片自動標示全彩、無修、合集、去碼、試閱、DL版、特典、單行本等徽章
- 📄 **分頁瀏覽與密度切換**：預設每頁 28 部漫畫，支援頁碼快速跳轉與三檔封面密度（緊湊／標準／大圖）
- 🔤 **多種排序與隨機選擇**：依名稱、修改日期、檔案數量或隨機順序排序，並可一鍵隨機挑書
- ⭐ **書籤管理**：一鍵收藏喜愛漫畫，支援書籤過濾顯示
- 🎨 **六種主題與三語介面**：深色（預設）、淺色、復古、午夜藍、黑曜石效果、稜鏡；內建繁體中文、簡體中文、英文語言包
- 📖 **統一雙欄詳情預覽頁與大圖燈箱**：點擊封面直接進入雙欄詳情頁，檢視封面、資訊、標籤、下一話推薦與頁面縮圖總覽；點擊詳情頁封面可開啟純大圖賞析燈箱
- 📖 **內建雙模式閱讀器**：支援翻頁式與長條式閱讀、雙模式預載無閃爍翻頁、工具列縮放按鈕（30%～500%）、`Ctrl`/`Alt` + 滾輪與觸控板雙指捏合縮放
- 🔗 **頁面跳轉與下一話推薦**：預覽頁點擊縮圖直接跳至該頁；依檔名自動解析系列與話數，在詳情頁與讀完最後一頁時推薦下一話
- 🖥 **Windows 11 原生視窗整合**：無邊框自繪融合頂欄並保留原生視窗樣式，支援 Win11 頂端貼齊列（Snap Layouts）、Aero Snap、四邊縮放與專屬工作列圖示
- 📂 **檔案操作與一鍵重置**：一鍵以系統檔案總管開啟、右鍵選單快速改名／換封面／刪除，設定頁提供安全重置本地暫存與設定（絕不刪除漫畫檔）
- 🚀 **啟動加速**：掃描清單持久化於 `user_config/scan_cache.json`，第二次啟動以單次頂層比對快速恢復或執行增量掃描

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
│   ├── main.py               # FastAPI 伺服器 + 36 個 API 路由
│   ├── scanner.py            # 漫畫資料夾/壓縮檔/PDF 多核掃描
│   ├── scan_cache.py         # 掃描清單快取（啟動快速恢復、增量掃描）
│   ├── page_cache.py         # 頁面清單 LRU 快取（資料夾/壓縮檔/PDF）
│   ├── thumbnail.py          # Pillow 縮圖生成、併發保護與頁面縮圖 LRU 淘汰
│   ├── covers.py             # 自訂封面管理（JSON 持久化、檔案/記憶體寫入）
│   ├── bookmarks.py          # 書籤管理（JSON）
│   ├── settings.py           # 使用者設定管理（JSON）
│   ├── tags.py               # 標籤定義與漫畫標籤對應
│   ├── next_episode.py       # 下一話推薦（純邏輯，無 I/O）
│   ├── pdf.py                # PDF 頁面渲染（可選依賴 pypdfium2）
│   ├── logging_setup.py      # 檔案日誌（輪替、API 讀取/清除）
│   ├── win32_window.py       # Windows 原生無邊框視窗、工作列圖示與貼齊列整合
│   ├── paths.py              # 專案基準目錄解析（開發／編譯後）
│   └── utils.py              # 共用工具（safe_print）
├── frontend/
│   ├── index.html            # 前端主頁面
│   ├── css/
│   │   └── style.css         # 樣式表（6 主題 + 詳情頁 + 閱讀器）
│   ├── js/
│   │   ├── app.js            # 主程式（網格、搜尋、分頁、書籤、詳情頁、閱讀器）
│   │   ├── next-episode.js   # 「下一話」推薦卡片與讀完橫幅
│   │   ├── tags.js           # 標籤管理與詳情頁標籤介面
│   │   ├── filter-panel.js   # 頂部可折疊多維篩選面板與已啟用篩選列
│   │   ├── card-badges.js    # 漫畫標題特殊標示徽章（全彩/無修/合集等）
│   │   ├── ui-shell.js       # 頂欄/排序/詳情彈出選單、封面密度與主題色塊同步
│   │   ├── cover-picker.js   # 介面內從漫畫內頁挑選封面
│   │   ├── reader-preloader.js # 閱讀器翻頁預載與長條前瞻預讀
│   │   ├── reader-zoom.js    # 閱讀器縮放控制組與長條佈局錨點
│   │   ├── titlebar.js       # 自繪融合頂欄、原生拖曳與視窗控制三鍵
│   │   ├── context-menu.js   # 漫畫卡片右鍵選單
│   │   ├── scan-progress.js  # 掃描進度條與書架抽出動畫掛載
│   │   ├── logs.js           # 日誌檢視面板
│   │   ├── app-reset.js      # 本地資料一鍵重置確認流程
│   │   ├── i18n.js           # 國際化（含陣列隨機多句）
│   │   ├── loading.js        # 區域性載入覆蓋層（180ms 延遲防閃爍）
│   │   └── motion.js         # 進場/退場動效與背景捲動鎖
│   └── lang/                 # zh-TW / zh-CN / en 語言包（各 269 個鍵）
├── icon/                     # SVG 圖標（30 款）
├── logo/                     # 應用程式 logo（png / ico / svg）
├── tests/                    # pytest 單元測試（127 個）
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
| POST | `/api/manga/{manga_id}/cover-from-page` | 直接將漫畫第 `page_index` 頁設為自訂封面 |
| POST | `/api/bookmark/{manga_id}` | 切換書籤狀態 |
| GET | `/api/bookmarks` | 書籤 ID 列表 |
| GET | `/api/settings` | 取得使用者設定 |
| PUT | `/api/settings` | 更新使用者設定（部分更新） |
| GET | `/api/manga/{manga_id}/pages` | 漫畫頁面清單（PDF 亦適用） |
| GET | `/api/manga/{manga_id}/page/{page_index}` | 頁面原始圖片 |
| GET | `/api/manga/{manga_id}/page/{page_index}/thumb` | 頁面預覽縮圖（200px JPEG） |
| POST | `/api/cache/clear` | 清除縮圖快取（保留自訂封面） |
| GET | `/api/cache/stats` | 快取統計資訊 |
| POST | `/api/app/reset` | 重置所有本地暫存與個人化資料（不刪漫畫檔） |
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
2. 應用程式會自動掃描資料夾、壓縮檔與 PDF，為每部漫畫提取封面並生成縮圖
3. 瀏覽封面網格，使用搜尋框或頂部篩選面板依標籤、書籤、檔案格式與無封面狀態過濾漫畫
4. 點擊封面卡片直接開啟雙欄**漫畫詳情預覽頁**，查看封面、詳細資訊、標籤、下一話推薦與頁面縮圖總覽（點擊詳情頁內封面可檢視純大圖燈箱）
5. 點擊頁面縮圖直接跳轉該頁閱讀，或選擇「📄 翻頁式」／「📜 長條式」從頭閱讀
6. 點擊「📂 開啟資料夾」直接在系統檔案總管中查看漫畫檔案，或透過詳情頁 `⋯` 選單與卡片右鍵選單進行更換封面、修改標題與刪除

### 自訂與更換封面

對於無封面或想更換封面的漫畫：

1. 在網格點擊無封面卡片、卡片右鍵選單「更換封面」，或在詳情頁右上角 `⋯` 選單中選擇「更換封面」
2. 對話框會載入該漫畫的內頁縮圖網格（5×3 分頁），單擊選中或雙擊直接設為封面（資料夾、壓縮檔與 PDF 皆支援）
3. 若想改用電腦中的外部圖片，點擊左下角「從本機選擇圖片」（支援 JPG、PNG、WebP、BMP、GIF）
4. 確認套用後封面立即刷新，並在後續掃描中自動保留

### 鍵盤快捷鍵

| 快速鍵 | 功能 |
|--------|------|
| `←` / `→` | 閱讀器翻頁或上下捲動；主頁切換上一頁 / 下一頁 |
| `Home` / `End` | 閱讀器第一頁 / 最後一頁（或捲到頂 / 捲到底）；主頁第一頁 / 最後一頁 |
| `+` / `-` / `0` | 閱讀器放大 / 縮小 / 重設為 100%（支援 `Ctrl` 組合與小鍵盤） |
| `Ctrl` + 滾輪 / `Alt` + 滾輪 / 雙指捏合 | 閱讀器長條模式滑鼠指向式縮放（30%～500%） |
| `Ctrl+F` / `Cmd+F` | 聚焦搜尋框 |
| `Ctrl+Shift+O` | 更換漫畫目錄 |
| `Ctrl+R` | 重新掃描目前目錄 |
| `ESC` / `右鍵` | 依層級逐層關閉閱讀器、對話框、大圖燈箱、詳情頁、彈出選單與篩選面板 |

## 故障排除與日誌檢視

SC-Viewer 在一般啟動（雙擊 `run.bat` 或執行打包版 `run.exe`）時**會隱藏終端機視窗**，執行狀態與錯誤訊息已全面改為寫入日誌檔。遇到異常或錯誤時，可透過以下方式查看日誌：

1. **在應用程式內查看（可正常開啟視窗時）**：
   - 點擊右上角工具列的 **「⋯」更多工具** → **「日誌」**，即可查看最近 300 行的執行紀錄（每 2 秒自動更新，支援手動重新整理與清除）。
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

其他執行期檔案同位於 `user_config/`：`bookmarks.json`（書籤）、`custom_covers.json`（自訂封面對應）、`tag_definitions.json`（標籤定義）、`manga_tags.json`（漫畫↔標籤對應）、`scan_cache.json`（掃描清單快取）、`logs/app.log`（應用程式日誌，2MB × 3 份輪替）。整個目錄為執行期資料，不進版控。

## 授權條款

本專案採用 **MIT + NO CLAUDE License (MITNC-1.0)**（`SPDX-License-Identifier: LicenseRef-MITNC-1.0`），詳見 [`LICENSE`](LICENSE)。
