<div align="center">

<img src="logo/sclogo.png" alt="SC-Viewer Logo" width="96" />

# SC-Viewer

**流畅的本地漫画管理与阅读桌面应用程序**

[繁體中文](README.md) | **简体中文** | [English](README.en.md)

[![Release](https://img.shields.io/github/v/release/snowc0617/SC-viewer?include_prereleases&label=Release)](https://github.com/snowc0617/SC-viewer/releases)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-blue)
![License](https://img.shields.io/badge/License-MITNC--1.0-green)

</div>

---

SC-Viewer 是一款专为本地漫画库打造的桌面管理工具。通过封面墙快速浏览、搜索、筛选与分类本地漫画，支持文件夹、压缩包与 PDF 直接阅读（无需解压），并提供流畅的双模式阅读器与多主题界面。

> [!NOTE]
> **平台支持**：目前仅支持 **Windows 10 / 11**，macOS 与 Linux 支持将在后续更新中推出。

---

## 快速开始

### 方式一：下载 Windows 安装版或免安装 ZIP（推荐）

无需安装 Python 或任何环境依赖，前往 [**Releases 页面**](https://github.com/snowc0617/SC-viewer/releases) 择一下载：

- **安装版（`SC-Viewer-<version>-Setup.exe`）**：免管理员权限、不弹 UAC，默认安装至 `%LOCALAPPDATA%\Programs\SC-Viewer`，支持繁中 / 简中 / 英文向导、开始菜单与可选桌面快捷方式、覆盖升级，卸载时默认保留 `user_config/`。
- **免安装 ZIP（`.zip`）**：将压缩包完整解压至任意文件夹后，双击运行 **`SC-Viewer.exe`** 即可启动。

> [!TIP]
> - 打包版本采用独立文件夹（Standalone）模式，启动快速且不易触发杀毒软件误报。**请保留文件夹内完整文件结构（含 `SC-Viewer.exe.config`），切勿将 `SC-Viewer.exe` 单独移出运行**（可创建桌面快捷方式）。
> - 首次启动时会在程序同级目录自动创建 `user_config/`（设置、书签、标签、日志）与 `.thumb_cache/`（缩略图缓存）。更新版本时只需保留 `user_config/` 即可延续个人设置。

### 方式二：从源码运行（开发者）

需先安装 Python 3.10+：

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 启动应用
python run.py
```

- **Windows 无终端黑窗启动**：直接双击 `run.bat`，或运行 `pythonw run.py`
- **常用启动参数**：
  ```bash
  python run.py --port 9999           # 自定义后端端口（默认 8765）
  python run.py --debug               # 开发模式（保留终端，右键 → Inspect 打开 DevTools）
  python run.py --window-width 1600   # 自定义初始窗口宽度
  ```
- **自行打包 Windows 版**：安装 `pip install nuitka zstandard` 后运行 `python build_nuitka.py`，产物位于 `dist/run.dist/`（可执行文件为 `SC-Viewer.exe`）；若已安装 Inno Setup 6，接着运行 `python build_installer.py` 即可输出安装程序 `dist/installer/SC-Viewer-<version>-Setup.exe`。

---

## 核心功能

### 📂 多格式扫描与极速启动
- **支持格式**：实体文件夹、压缩包（`ZIP` / `CBZ` / `RAR` / `CBR`，内存直读不解压）与 `PDF`（可选依赖 `pypdfium2`）
- **智能封面提取**：自动按顺序检测 `cover.*` → `folder.*` → `001.*` → `01.*` → `vol.01.*` → 第一张图片
- **多核扫描与缓存**：扫描清单持久化于 `user_config/scan_cache.json`，第二次启动自动快速恢复或增量更新；搭配多核缩略图生成与页面缩略图 LRU 缓存（200MB → 150MB）

### 🖼 封面墙浏览、搜索与筛选
- **灵活布局**：默认每页 28 部漫画，支持页码跳转、三档封面密度切换（紧凑 / 标准 / 大图）、多种排序（名称 / 修改日期 / 页数 / 随机）与一键随机选书
- **多维筛选面板**：实时防抖搜索，搭配顶部可折叠筛选面板，支持组合筛选自定义 / 自动标签（OR / AND）、书签、文件格式（文件夹 / 压缩包 / PDF）与无封面项
- **标签与标题徽章**：自动解析文件名中的 `[...]` 标签并支持自定义标签管理及导入导出；卡片自动标识全彩、无修、合集、去码、试阅、DL版、特典、单行本等徽章
- **内页选封面与自定义封面**：可直接从漫画内页缩略图网格挑选任意一页设为封面，或选用本地外部图片，立即生效且跨扫描保留

### 📖 统一详情页与双模式阅读器
- **双栏详情预览页**：点击封面进入详情页，集中查看封面、信息、标签、下一话推荐与页面缩略图总览；点击详情页封面可打开纯大图灯箱
- **翻页式 / 长条式双模式**：内置翻页离屏预载与长条前瞻预读，消除翻页闪烁；预览页点击缩略图即可直接跳页阅读
- **精准缩放控制**：支持 30%～500% 自由缩放，提供顶部工具栏 `[ − ] [ 100% ] [ + ]` 控制组、`Ctrl` / `Alt` + 滚轮与笔记本触控板双指捏合缩放
- **下一话自动推荐**：依据文件名自动解析系列与话数，在详情页及读完最后一页时提供下一话快速跳转

### 🏷 作品简介与元数据刮削
- **多来源元数据刮削**：支持 **本地随附文件**（`ComicInfo.xml` / `info.json` / `galleryinfo.txt`，内存直读不解压）、**DLsite**（`RJ`/`BJ`/`VJ` 编号与关键词，自动跟随界面语言调整语系）、**Bangumi**（官方公开 REST API v0，适用单行本与一般漫画）以及 **E-Hentai**（标题搜索、封面 SHA-1 以图搜图，搭配可选在线更新的 **EhTagTranslation** 中文标签词典）
- **单本预览应用与整库批量自动刮削**：详情页内置交互搜索、候选预览与标签追加 / 覆盖应用；设置页提供高置信度保守批量自动刮削、请求间隔与可选 HTTP 代理服务器
- **作品简介管理与检索**：详情页支持长文折叠 / 展开与内联手动编辑（`Ctrl+Enter` 快速保存），主搜索框同步检索标题与作品简介

### 🎨 主题外观与系统整合
- **六种主题与三语界面**：深色（默认）、浅色、复古、午夜蓝、黑曜石、棱镜；内置简体中文、繁体中文、英文界面切换
- **Windows 11 原生窗口体验**：无边框自绘融合顶栏并保留原生窗口样式，支持 Win11 顶端贴靠布局（Snap Layouts）、Aero Snap、四边缩放与专属任务栏图标
- **文件管理与安全重置**：一键在系统文件资源管理器中打开、右键菜单快速改名 / 换封面 / 删除；设置页提供一键重置本地缓存与设置（绝不删除漫画本体）

---

## 使用指南

### 基本流程
1. 启动后点击 **“📂 选择漫画文件夹”**，选择你的漫画总目录。
2. 等待自动扫描与缩略图生成完成，即可在封面墙浏览、搜索与筛选漫画。
3. 点击封面卡片打开 **漫画详情预览页**，点击页面缩略图直接跳页，或选择 **“翻页式” / “长条式”** 开始阅读。
4. 想更换封面时，可对卡片右键选择 **“更换封面”**（或在详情页右上角 `⋯` 菜单中打开），直接从漫画内页挑选或从电脑选择外部图片。

### 键盘与鼠标快捷键

| 操作 | 功能 |
|------|------|
| `←` / `→` | 阅读器翻页或滚动；主页切换上一页 / 下一页 |
| `Home` / `End` | 跳至第一页 / 最后一页（长条模式为滚至顶部 / 底部） |
| `+` / `-` / `0` | 阅读器放大 / 缩小 / 重置为 100%（支持 `Ctrl` 与小键盘） |
| `Ctrl` + 滚轮 / `Alt` + 滚轮 / 双指捏合 | 阅读器长条模式光标指向缩放（30%～500%） |
| `Ctrl+F` / `Cmd+F` | 聚焦搜索框 |
| `Ctrl+Shift+O` | 更换漫画根目录 |
| `Ctrl+R` | 重新扫描当前目录 |
| `ESC` / `鼠标右键` | 按层级逐层关闭阅读器、对话框、大图灯箱、详情页与菜单 |

---

## 故障排除与日志查看

打包版 `SC-Viewer.exe` 与 `run.bat` 默认**会隐藏终端窗口**，运行状态与错误信息均写入日志文件：

1. **在应用内查看**：点击右上角工具栏 **“⋯”** → **“日志”**，即可实时查看最近 300 条运行记录（支持自动刷新与清除）。
2. **无法启动或闪退时**：打开程序目录下的 `user_config/logs/app.log`（UTF-8 纯文本，单文件上限 2MB，最多保留 3 份轮替备份 `app.log.1` ~ `app.log.3`），可排查端口占用（默认 `8765`）或异常堆栈；反馈问题时建议附上相关片段。
3. **终端调试模式（源码运行）**：
   ```bash
   python run.py --debug
   ```

---

## 配置与数据目录

程序运行期数据统一存放在同级目录（不进入版本控制）：

- **`user_config/settings.json`**：用户设置（缺失字段会自动补齐默认值）

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `theme` | `"dark"` | 主题：`dark` / `light` / `sepia` / `midnight` / `obsidian` / `prism` |
| `root_folder` | `null` | 漫画总目录路径 |
| `sort` | `"name"` | 排序方式：`name` / `date_modified` / `file_count` / `random` |
| `order` | `"asc"` | 排序方向：`asc` / `desc` |
| `per_page` | `28` | 每页显示数量 |
| `last_page` | `1` | 上次浏览页码 |
| `lang` | 跟随系统语言 | 界面语言：`zh-CN` / `zh-TW` / `en` |

- **其他运行期文件**：`user_config/` 内还包含 `bookmarks.json`（书签）、`custom_covers.json`（自定义封面）、`tag_definitions.json`（标签定义）、`manga_tags.json`（标签映射）、`metadata.json`（作品简介与刮削记录）、`ehtag_dict.json`（EhTag 翻译词典缓存）、`scan_cache.json`（扫描缓存）与 `logs/app.log`（日志）；缩略图缓存存放于 `.thumb_cache/`。

---

## 开发者信息

### 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python + FastAPI + Uvicorn |
| 图片 / 文档处理 | Pillow、zipfile / rarfile（可选）、pypdfium2（可选） |
| 前端 | 原生 HTML5 + CSS3 + Vanilla JavaScript（无框架） |
| 桌面外壳与打包 | pywebview + Win32 原生窗口整合 + Nuitka |

### 测试与技术文档

```bash
# 运行全部单元测试（pytest，127 项）
python -m pytest tests/ -v
```

完整模块与架构说明请参阅 [`docs/`](docs/) 目录（包含 API 规范、扫描器、缩略图缓存、前端架构、阅读器、已知陷阱与更新日志）。

<details>
<summary><strong>展开查看项目结构</strong></summary>

```text
mangabu/
├── run.py                    # 桌面应用入口（uvicorn + pywebview）
├── run.bat                   # Windows 双击启动（通过 pythonw 隐藏终端）
├── build_nuitka.py           # Nuitka standalone 打包脚本（输出 SC-Viewer.exe）
├── build_installer.py        # Inno Setup 安装包构建脚本
├── installer/                # Inno Setup 脚本（SC-Viewer.iss）与繁 / 简中语言文件
├── requirements.txt          # Python 依赖
├── README.md                 # 繁体中文说明
├── README.zh-CN.md           # 简体中文说明（本文件）
├── README.en.md              # 英文说明
├── LICENSE                   # 开源协议（MIT + NO CLAUDE License, MITNC-1.0）
├── backend/
│   ├── main.py               # FastAPI 服务器与 36 个 API 路由
│   ├── scanner.py            # 文件夹 / 压缩包 / PDF 多核扫描
│   ├── scan_cache.py         # 扫描清单缓存（快速恢复 / 增量扫描）
│   ├── page_cache.py         # 页面清单 LRU 缓存
│   ├── thumbnail.py          # Pillow 缩略图生成、并发保护与页面缩略图 LRU 淘汰
│   ├── covers.py             # 自定义封面管理
│   ├── bookmarks.py          # 书签管理
│   ├── settings.py           # 用户设置管理
│   ├── tags.py               # 标签系统与自动标签
│   ├── next_episode.py       # 下一话推荐引擎
│   ├── pdf.py                # PDF 页面渲染（可选 pypdfium2）
│   ├── logging_setup.py      # 轮替文件日志
│   ├── win32_window.py       # Windows 原生无边框窗口、任务栏图标与贴靠布局
│   ├── paths.py              # 开发 / 打包路径解析
│   └── utils.py              # 公共工具（safe_print）
├── frontend/
│   ├── index.html            # 前端主页面
│   ├── css/style.css         # 样式表（6 主题 + 详情页 + 阅读器）
│   ├── js/                   # 17 个原生 JS 模块（app、tags、filter-panel、reader-zoom 等）
│   └── lang/                 # zh-TW / zh-CN / en 语言包（各 269 个键）
├── icon/                     # SVG 图标（30 款）
├── logo/                     # 应用 Logo（png / ico / svg）
├── tests/                    # pytest 单元测试（127 项）
└── docs/                     # 技术文档（01~10 + changelog）
```

</details>

<details>
<summary><strong>展开查看后端 REST API 端点一览（36 个）</strong></summary>

完整参数与响应格式请见 [`docs/02-backend-api.md`](docs/02-backend-api.md)。

| 方法 | 端点 | 说明 |
|------|------|------|
| GET | `/api/status` | 服务器状态、扫描进度、漫画数量与根目录 |
| GET | `/api/logs` | 获取最近应用日志 |
| DELETE | `/api/logs` | 清除日志与轮替备份 |
| POST | `/api/select-folder` | 系统对话框选择漫画根目录并扫描 |
| POST | `/api/rescan` | 完整重新扫描当前目录 |
| GET | `/api/manga` | 漫画列表（分页、搜索、排序、书签 / 标签 / 格式过滤） |
| GET | `/api/thumbnail/{manga_id}` | 封面缩略图（JPEG） |
| POST | `/api/open/{manga_id}` | 在系统文件管理器中打开漫画 |
| GET | `/api/random` | 随机选取一部漫画 |
| GET | `/api/manga/{manga_id}/next-episode` | 下一话推荐 |
| POST | `/api/set-cover/{manga_id}` | 上传自定义封面（multipart/form-data） |
| POST | `/api/pick-cover/{manga_id}` | 原生对话框选封面并直接应用 |
| POST | `/api/pick-cover-file/{manga_id}` | 原生对话框选封面（仅返回路径与预览） |
| POST | `/api/apply-cover/{manga_id}` | 应用前一步选定的封面 |
| POST | `/api/manga/{manga_id}/cover-from-page` | 将指定内页设为自定义封面 |
| POST | `/api/bookmark/{manga_id}` | 切换书签状态 |
| GET | `/api/bookmarks` | 书签 ID 列表 |
| GET | `/api/settings` | 获取用户设置 |
| PUT | `/api/settings` | 更新用户设置 |
| GET | `/api/manga/{manga_id}/pages` | 漫画页面列表 |
| GET | `/api/manga/{manga_id}/page/{page_index}` | 页面原始图片 |
| GET | `/api/manga/{manga_id}/page/{page_index}/thumb` | 页面预览缩略图（200px JPEG） |
| POST | `/api/cache/clear` | 清除缩略图缓存（保留自定义封面） |
| GET | `/api/cache/stats` | 缓存统计信息 |
| POST | `/api/app/reset` | 重置本地缓存与个性化数据（不删漫画文件） |
| GET | `/api/manga/{manga_id}/tags` | 漫画标签与自动标签 |
| POST | `/api/manga/{manga_id}/tags` | 设置漫画标签 |
| GET | `/api/tags/definitions` | 所有标签定义 |
| POST | `/api/tags/definition` | 新增标签定义 |
| PUT | `/api/tags/definition/{tag_id}` | 修改标签定义 |
| DELETE | `/api/tags/definition/{tag_id}` | 删除标签定义 |
| GET | `/api/tags/export` | 导出标签定义 JSON |
| POST | `/api/tags/import` | 导入标签定义 |
| GET | `/api/tags/manga-ids` | 已标记漫画 ID 集合 |
| DELETE | `/api/manga/{manga_id}` | 删除漫画及关联数据 |
| PUT | `/api/manga/{manga_id}/rename` | 重命名漫画并迁移关联数据 |

</details>

---

## 免责声明

> [!IMPORTANT]
> 本项目内置的“元数据刮削”功能仅供个人整理本地漫画库使用，仅获取公开的作品简介与标签信息，**不会下载任何漫画图片、压缩包或受版权保护的正文内容**。用户应自行遵守所在地法律法规及各元数据来源网站（DLsite、Bangumi、E-Hentai 等）的服务条款与访问频率规范，相关使用责任由用户自行承担。

---

## 开源协议

本项目采用 **MIT + NO CLAUDE License (MITNC-1.0)**（`SPDX-License-Identifier: LicenseRef-MITNC-1.0`），详见 [`LICENSE`](LICENSE)。

---

## 开发工具

本项目在开发过程中采用以下 AI 工具与模型进行辅助开发：

- **Claude Code**：Deepseek v4 Pro
- **Opencode**：Deepseek v4 Pro
- **DeepSeek Harness**：Deepseek v4.1 flash
- **Antigravity**：Google Gemini 4 Neon
