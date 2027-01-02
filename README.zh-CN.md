<div align="center">

<img src="logo/sclogo.png" alt="SC-Viewer Logo" width="96" />

# SC-Viewer

**流畅的本地漫画管理与阅读应用程序（Windows 桌面版 / Linux NAS & Docker 无头服务器）**

[繁體中文](README.md) | **简体中文** | [English](README.en.md)

[![Release](https://img.shields.io/github/v/release/snowc0617/SC-viewer?include_prereleases&label=Release)](https://github.com/snowc0617/SC-viewer/releases)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20%7C%20Linux%20%2F%20Docker-blue)
![License](https://img.shields.io/badge/License-MITNC--1.0-green)

</div>

---

SC-Viewer 是一款专为本地与 NAS 漫画库打造的漫画管理与阅读工具。通过封面墙快速浏览、搜索、筛选、书架分类与重复漫画检测，支持多层子文件夹、压缩包与 PDF 直接阅读（无需解压），并提供流畅的**三模式阅读器（双页 / 单页 / 长条式）**、多来源元数据刮削与多主题界面。

> [!NOTE]
> **平台支持**：原生桌面版支持 **Windows 10 / 11**；同时提供 **Linux NAS / Docker 无头 Web 服务器模式**（支持 `linux/amd64` 与 `linux/arm64` 多架构预构建镜像，可通过任意设备浏览器访问）。macOS 原生桌面版规划于后续更新中推出。

---

## 快速开始

### 方式一：下载 Windows 安装版或免安装 ZIP（桌面版推荐）

无需安装 Python 或任何环境依赖，前往 [**Releases 页面**](https://github.com/snowc0617/SC-viewer/releases) 择一下载：

- **安装版（`SC-Viewer-<version>-Setup.exe`）**：免管理员权限、不弹 UAC，默认安装至 `%LOCALAPPDATA%\Programs\SC-Viewer`，支持繁中 / 简中 / 英文向导、开始菜单与可选桌面快捷方式、覆盖升级，卸载时默认保留 `user_config/`。
- **免安装 ZIP（`.zip`）**：将压缩包完整解压至任意文件夹后，双击运行 **`SC-Viewer.exe`** 即可启动。

> [!TIP]
> - 打包版本采用独立文件夹（Standalone）模式，启动快速且不易触发杀毒软件误报。**请保留文件夹内完整文件结构（含 `SC-Viewer.exe.config`），切勿将 `SC-Viewer.exe` 单独移出运行**（可创建桌面快捷方式）。
> - 首次启动时会在程序同级目录自动创建 `user_config/`（设置、书签、标签、书架、简介、自定义封面、日志）与 `.thumb_cache/`（缩略图与转码缓存）。更新版本时只需保留 `user_config/` 即可延续个人设置。

### 方式二：通过 Docker 部署至 Linux NAS / 服务器（无头 Web 模式）

项目支持 `linux/amd64` 与 `linux/arm64` 多架构镜像（内置 `unar` 支持 RAR/CBR 与 `gosu` 非 root 降权），提供 **GHCR 在线拉取**与 **Releases 离线 `.tar` 镜像包导入**两种方式，搭配 [`docker-compose.yml`](docker-compose.yml) 即可启动：

#### A. 从 GHCR 在线拉取（推荐）

```bash
# 1. 设置漫画目录（或在同目录创建 .env 文件配置环境变量）
export SCVIEWER_HOST_MANGA_DIR=/path/to/your/manga

# 2. 拉取镜像并在后台启动
docker compose pull && docker compose up -d
```

#### B. 从 Releases 下载离线镜像包（`.tar` / `.tar.gz`）

适合无法访问 GHCR、离线内网环境，或习惯在 NAS 图形界面导入镜像的用户。前往 [**Releases 页面**](https://github.com/snowc0617/SC-viewer/releases) 下载对应主机 CPU 架构（`amd64` / `arm64`）的 `.tar`（或 `.tar.gz`）离线镜像包：

```bash
# 1. 导入离线镜像（.tar 与 .tar.gz 均可直接导入；记下输出的 Loaded image 名称，如 sc-viewer:<tag>）
docker load -i sc-viewer-<version>-linux-amd64.tar

# 2. 指定刚导入的镜像名称与漫画目录，直接启动（无需执行 docker compose pull）
export SCVIEWER_IMAGE=sc-viewer:<tag>
export SCVIEWER_HOST_MANGA_DIR=/path/to/your/manga
docker compose up -d
```

> [!TIP]
> 使用群晖 Container Manager、威联通 Container Station 或 Portainer 等 NAS 界面时，也可直接通过“从文件导入镜像”上传该 `.tar` 文件创建容器（挂载 `/manga`、`/config`、`/cache` 并映射端口 `8765`）。

启动后在浏览器访问 `http://<主机IP>:8765` 即可使用。默认以只读方式挂载漫画目录（`:ro` + `SCVIEWER_READ_ONLY=1`）并锁定根目录，同时支持：

- **可选登录认证**：设置 `SCVIEWER_AUTH_PASS` 后自动启用 HttpOnly Session Cookie 登录保护（默认账号为 `admin`，可通过 `SCVIEWER_AUTH_USER` 自定义；修改账号或密码并重启容器后，旧 Session 会自动失效）。在 `docker-compose.yml` 同目录创建 `.env`（或在 NAS 容器界面填入环境变量）即可启用：
  ```env
  SCVIEWER_AUTH_USER=admin
  SCVIEWER_AUTH_PASS=your-strong-password
  # 若通过 HTTPS 反向代理对外提供服务，建议同时设置：
  SCVIEWER_COOKIE_SECURE=1
  SCVIEWER_TRUSTED_PROXIES=127.0.0.1/32,172.16.0.0/12
  ```
- **非 root 权限降权**：设置 `PUID` / `PGID`（如群晖 `1026:100`、一般 Linux `1000:1000`），仅调整 `/config` 与 `/cache` 归属，绝不触碰 `/manga`
- **后台定时增量扫描**：设置 `SCVIEWER_AUTO_SCAN_INTERVAL_MIN`（如 `30`），无变动时零写盘跳过，检测到外部新增 / 删除才自动后台同步

如需在 Linux 直接以 Python 运行纯 Web 服务器（无需桌面依赖）：

```bash
pip install -r requirements-server.txt
python server.py --host 0.0.0.0 --port 8765 --manga-dir /path/to/manga --read-only
```

### 方式三：从源码运行（开发者）

需先安装 Python 3.10+：

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 启动桌面应用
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

### 📂 多格式递归扫描与极速启动
- **支持格式**：多层子文件夹（默认递归扫描至多 10 层，自动忽略空分类文件夹与 `@eaDir` / `#recycle` 等 NAS 系统目录，并兼容混合文件夹）、压缩包（`ZIP` / `CBZ` / `RAR` / `CBR`，内存直读不解压）与 `PDF`（可选依赖 `pypdfium2`）
- **智能封面提取**：自动按顺序检测 `cover.*` → `folder.*` → `001.*` → `01.*` → `vol.01.*` → 第一张图片
- **ScanCache v2 与异步增量重扫**：扫描清单持久化于 `user_config/scan_cache.json`，二次启动自动秒开恢复；重新扫描改为异步后台执行（防止反向代理超时），默认走快速增量扫描，顶栏“⋯”菜单另提供“完整重新扫描”；搭配多核缩略图生成与页面缩略图 / 转码缓存统一 LRU 淘汰（默认 200MB → 150MB）

### 🖼 封面墙浏览、书架分类、搜索与筛选
- **灵活布局**：默认每页 28 部漫画，设置页支持下拉菜单与**自定义每页显示数量（10～100）**；提供页码跳转、三档封面密度切换（紧凑 / 标准 / 大图）、多种排序（名称 / 修改日期 / 页数 / 随机）与一键随机选书
- **书架分类（文件夹自动书架 + 自定义书架）**：当漫画总目录下包含子文件夹时自动按第一层子文件夹生成默认书架；也可自由创建、重命名与删除自定义书架，通过顶栏左上角“书架”快速切换，并在卡片右键菜单或详情页通过“加入书架”归类（绝不移动或删除原始文件）
- **多维筛选面板与重复漫画检测**：实时防抖搜索，搭配顶部可折叠筛选面板，支持组合筛选自定义 / 自动标签（OR / AND）、书签、文件格式（文件夹 / 压缩包 / PDF）、无封面项与**重复漫画检测**（三阶段比对：相同 DLsite 编号 / 核心标题与双语前置译名 / 高相似度 2-gram，精准区分话数与卷数并以同组相邻色框与命中原因展示）
- **标签与标题徽章**：自动解析文件名中的 `[...]` 标签并支持自定义标签管理及导入导出；卡片自动标识全彩、无修、合集、去码、试阅、DL版、特典、单行本等徽章
- **内页选封面与自定义封面**：可直接从漫画内页缩略图网格挑选任意一页设为封面，或选用本地外部图片，原图持久化存放于 `user_config/custom_covers/` 且跨扫描保留

### 📖 统一详情页与三模式阅读器（双页 / 单页 / 长条式）
- **双栏详情预览页**：点击封面进入详情页，集中查看封面、信息、简介、标签、下一话推荐与页面缩略图总览；默认主操作为**双页阅读**，并提供**单页阅读**、**长条式阅读**、缩略图直跳与封面大图灯箱
- **双页阅读与 3D 翻页动画**：左右双页 0px 无缝紧贴对齐，支持实时切换**首页半边 / 双边**、**右至左（RTL，日漫）/ 左至右（LTR）**阅读方向、**中央书脊黑线阴影**开关、可开关的 **3D 翻书动画**与跨页统一页码胶囊点击跳页
- **单页微景深切换与长条前瞻预读**：单页模式内置可开关的**微景深呼吸切换动画（Depth Crossfade）**并自动尊重 `prefers-reduced-motion`；搭配离屏解码与 16 张 LRU 相邻预载、长条前瞻预读，消除翻页闪烁
- **可折叠阅读工具面板与远程画质压缩**：阅读器顶栏简化为“工具 ▾”浮动面板（不挤压画面），集中调整模式、缩放、单 / 双页偏好与 **4 档图片传输画质**（原图 / 高画质 / 均衡 / 省流，自动转码 WebP / JPEG 并缓存，远程 NAS 阅读大幅节省流量；PDF 亦直出高效率 WebP / JPEG）
- **全模式滚轮翻页与精准缩放**：单页 / 双页支持无修饰键鼠标滚轮直接翻页（内置触控板累积阈值与防连跳冷却），长条模式保持自然平滑滚动；三模式统一通过 `Ctrl` / `Cmd` / `Alt` + 滚轮（含触控板双指捏合）与面板控制组进行 30%～500% 缩放
- **下一话自动推荐**：依据文件名自动解析系列与话数，在详情页及读完最后一页时提供下一话快速跳转

### 🏷 作品简介与元数据刮削
- **多来源元数据刮削**：支持 **本地随附文件**（`ComicInfo.xml` / `info.json` / `galleryinfo.txt`，内存直读不解压）、**DLsite**（`RJ`/`BJ`/`VJ` 编号与关键词，自动跟随界面语言调整语系）、**Bangumi**（官方公开 REST API v0，适用单行本与一般漫画）以及 **E-Hentai**（标题搜索、封面 SHA-1 以图搜图）
- **离线优先中文化与繁简规范化**：内置 376 条高频同人志离线备用词典，中文语系自动引导下载完整 **EhTagTranslation** 词典；搭配可选 `opencc` 自动统一繁简体，并提供一键**中文化已有自定义标签**（自动合并重复标签）
- **单本预览应用与整库批量自动刮削**：详情页内置交互搜索、候选预览与标签追加 / 覆盖应用；设置页提供高置信度保守批量自动刮削（支持即时快速中止）、请求间隔与可选 HTTP 代理服务器
- **作品简介管理与检索**：详情页支持长文折叠 / 展开与内联手动编辑（`Ctrl+Enter` 快速保存），主搜索框同步检索标题与作品简介

### 🎨 主题外观、无头服务器与系统安全
- **六种主题、三语界面与折叠式设置页**：深色（默认）、浅色、复古、午夜蓝、黑曜石、棱镜；内置简体中文、繁体中文、英文三语切换；设置对话框采用 6 大可折叠分类卡片（支持“全部展开 / 全部收起”）
- **Windows 11 原生窗口体验**：无边框自绘融合顶栏并保留原生窗口样式，支持 Win11 顶端贴靠布局（Snap Layouts）、Aero Snap、四边缩放与专属任务栏图标
- **无头服务器与安全加固**：无头模式内置网页版目录选择器、可选 Cookie 登录认证、只读模式与目录锁定；全局强化同源 CORS 与跨站状态变更防护、缩略图路径边界防穿越、图片代理白名单与 CSP 安全响应头
- **文件管理与安全重置**：一键在系统文件资源管理器中打开、右键菜单快速加入书架 / 改名 / 换封面 / 删除；设置页提供一键重置本地缓存与设置（绝不删除漫画本体）

---

## 使用指南

### 基本流程
1. 启动后点击 **“📂 选择漫画文件夹”**，选择你的漫画总目录（Docker / NAS 锁定模式启动即自动加载）。
2. 等待自动扫描与缩略图生成完成，即可在封面墙浏览、切换**书架**、搜索与使用多维**筛选面板**（含重复漫画检测）。
3. 点击封面卡片打开 **漫画详情预览页**，点击页面缩略图直接跳页，或选择 **“双页阅读” / “单页阅读” / “长条式阅读”** 开始阅读；阅读时点击顶栏 **“工具 ▾”** 即可快速切换模式、首页排版、阅读方向、翻页动画、缩放与图片画质。
4. 想更换封面或整理分类时，可对卡片右键选择 **“加入书架”** 或 **“更换封面”**（也可在详情页右上角 `⋯` 菜单中打开）。

### 键盘与鼠标快捷键

| 操作 | 功能 |
|------|------|
| `←` / `→` | 阅读器翻页或滚动；主页切换上一页 / 下一页 |
| 鼠标滚轮 | 单页 / 双页模式直接翻页；长条模式上下滚动 |
| `Home` / `End` | 跳至第一页 / 最后一页（长条模式为滚至顶部 / 底部） |
| `+` / `-` / `0` | 阅读器放大 / 缩小 / 重置为 100%（支持 `Ctrl` 与小键盘） |
| `Ctrl` / `Cmd` / `Alt` + 滚轮 / 双指捏合 | 阅读器全模式光标指向缩放（长条 30%～500%，单页 / 双页 100%～500%） |
| `Ctrl+F` / `Cmd+F` | 聚焦搜索框 |
| `Ctrl+Shift+O` | 更换漫画根目录 |
| `Ctrl+R` | 增量重新扫描当前目录 |
| `ESC` / `鼠标右键` | 按层级逐层关闭阅读器工具面板、阅读器、对话框、大图灯箱、详情页与菜单 |

---

## 故障排除与日志查看

打包版 `SC-Viewer.exe` 与 `run.bat` 默认**会隐藏终端窗口**，运行状态与错误信息均写入日志文件：

1. **在应用内查看**：点击右上角工具栏 **“⋯”** → **“日志”**，即可实时查看最近运行记录（支持自动刷新与清除）。
2. **无法启动或闪退时**：打开程序目录下的 `user_config/logs/app.log`（UTF-8 纯文本，单文件上限 2MB，最多保留 3 份轮替备份 `app.log.1` ~ `app.log.3`），可排查端口占用（默认 `8765`）或异常堆栈；反馈问题时建议附上相关片段。
3. **终端调试模式（源码运行）**：
   ```bash
   python run.py --debug
   ```

---

## 配置与数据目录

程序运行期数据统一存放在同级目录（Docker 模式挂载至 `/config` 与 `/cache`，不进入版本控制）：

- **`user_config/settings.json`**：用户设置（缺失字段会自动补齐默认值）

| 字段 | 默认值 | 说明 |
|------|--------|------|
| `theme` | `"dark"` | 主题：`dark` / `light` / `sepia` / `midnight` / `obsidian` / `prism` |
| `root_folder` | `null` | 漫画总目录路径 |
| `sort` | `"name"` | 排序方式：`name` / `date_modified` / `file_count` / `random` |
| `order` | `"asc"` | 排序方向：`asc` / `desc` |
| `per_page` | `28` | 每页显示数量（可自定义 `10`～`100`） |
| `last_page` | `1` | 上次浏览页码 |
| `lang` | 跟随系统语言 | 界面语言：`zh-CN` / `zh-TW` / `en` |
| `reader_double_first_single` | `true` | 双页模式首页半边显示（`true` 单页起手 / `false` 双页起手） |
| `reader_double_direction` | `"rtl"` | 双页阅读方向：`rtl`（右至左，日漫）/ `ltr`（左至右） |
| `reader_page_turn_anim` | `true` | 双页模式 3D 翻页动画开关 |
| `reader_single_page_anim` | `true` | 单页模式微景深呼吸切换动画开关 |
| `reader_spine_shadow` | `true` | 双页模式中央书脊黑线阴影显示开关 |
| `reader_image_quality` | `"original"` | 阅读器图片传输画质：`original` / `high` / `balanced` / `saver` |
| `scraper_sources` | `["local","dlsite","bangumi","ehentai"]` | 元数据刮削启用来源与优先级 |
| `scraper_delay_sec` | `3.0` | 批量刮削请求间隔秒数（`1.0`～`10.0`） |
| `scraper_proxy` | `""` | 可选 HTTP/HTTPS 代理服务器 URL |

- **其他运行期文件**：`user_config/` 内还包含 `bookmarks.json`（书签）、`custom_covers.json` 与 `custom_covers/`（自定义封面）、`tag_definitions.json`（标签定义）、`manga_tags.json`（标签映射）、`shelves.json`（书架定义与归属）、`metadata.json`（作品简介与刮削记录）、`ehtag_dict.json`（EhTag 翻译词典缓存）、`scan_cache.json`（扫描缓存 v2）与 `logs/app.log`（日志）；缩略图与阅读页转码缓存存放于 `.thumb_cache/`（含 `page_thumbs/` 与 `page_transcode/`）。
- **Linux NAS / Docker 环境变量**：完整环境变量说明（路径覆写、认证、反向代理、只读、定时扫描与 `PUID`/`PGID`）请参阅 [`docker-compose.yml`](docker-compose.yml) 与 [`docs/10-config.md`](docs/10-config.md)。

---

## 开发者信息

### 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | Python + FastAPI + Uvicorn |
| 图片 / 文档 / 语系处理 | Pillow、zipfile / rarfile（可选）、pypdfium2（可选）、opencc-python-reimplemented（可选） |
| 前端 | 原生 HTML5 + CSS3 + Vanilla JavaScript（无框架，34 个模块） |
| 桌面外壳、打包与容器 | pywebview + Win32 原生窗口整合 + Nuitka + Inno Setup 6 / Docker（`python:3.11-slim` + `unar` + `gosu`） |

### 测试与技术文档

```bash
# 运行全部单元测试（pytest，322 项）
python -m pytest tests/ -v
```

完整模块与架构说明请参阅 [`docs/`](docs/) 目录（包含 API 规范、扫描器、缩略图缓存、数据管理器、前端架构、阅读器、无头与桌面入口、已知陷阱、配置与开发规范）。

<details>
<summary><strong>展开查看项目结构</strong></summary>

```text
mangabu/
├── run.py                    # Windows 桌面应用入口（uvicorn + pywebview）
├── server.py                 # 纯 Web 服务器入口（Linux NAS / Docker 无头模式）
├── run.bat                   # Windows 双击启动（通过 pythonw 隐藏终端）
├── Dockerfile                # Docker 镜像定义（python:3.11-slim + unar + gosu）
├── docker-compose.yml        # Docker Compose 部署示例
├── docker-entrypoint.sh      # 非 root PUID/PGID 降权入口脚本
├── .github/workflows/        # GitHub Actions 多架构 Docker 镜像构建（amd64 / arm64）
├── build_nuitka.py           # Nuitka standalone 打包脚本（输出 SC-Viewer.exe）
├── build_installer.py        # Inno Setup 安装包构建脚本
├── installer/                # Inno Setup 脚本（SC-Viewer.iss）与繁 / 简中语言文件
├── requirements.txt          # 完整 Python 依赖（含桌面外壳）
├── requirements-server.txt   # 纯服务器精简依赖（无 pywebview）
├── README.md                 # 繁体中文说明
├── README.zh-CN.md           # 简体中文说明（本文件）
├── README.en.md              # 英文说明
├── LICENSE                   # 开源协议（MIT + NO CLAUDE License, MITNC-1.0）
├── backend/
│   ├── main.py               # FastAPI 服务器与 60 个 API 路由
│   ├── scanner.py            # 文件夹（递归）/ 压缩包 / PDF 多核扫描
│   ├── scan_cache.py         # ScanCache v2 扫描清单缓存（快速恢复 / 递归增量）
│   ├── page_cache.py         # 页面清单 LRU 缓存
│   ├── thumbnail.py          # Pillow 缩略图与阅读页压缩转码、并发保护与统一 LRU 淘汰
│   ├── covers.py             # 自定义封面管理（持久化至 user_config/custom_covers/）
│   ├── bookmarks.py          # 书签管理
│   ├── settings.py           # 用户设置管理与系统语系检测
│   ├── tags.py               # 标签系统、自动标签与已有标签中文化
│   ├── shelves.py            # 书架分类管理（文件夹默认书架 + 自定义书架）
│   ├── metadata.py           # 作品简介与刮削记录管理
│   ├── scrapers/             # 多来源刮削引擎（本地文件 / DLsite / Bangumi / E-Hentai / EhTag / OpenCC）
│   ├── duplicates.py         # 三阶段重复漫画检测与分组引擎
│   ├── next_episode.py       # 下一话推荐引擎
│   ├── pdf.py                # PDF 页面渲染（可选 pypdfium2，直出 WebP/JPEG）
│   ├── auth.py               # 轻量 HttpOnly Cookie 认证与 IP 限流
│   ├── logging_setup.py      # 轮替文件日志
│   ├── win32_window.py       # Windows 原生无边框窗口、任务栏图标与贴靠布局
│   ├── paths.py              # 开发 / 打包 / Docker 环境变量路径与模式解析
│   └── utils.py              # 公共工具（safe_print、atomic_write_json）
├── frontend/
│   ├── index.html            # 前端主页面
│   ├── css/style.css         # 样式表（6 主题 + 详情页 + 三模式阅读器）
│   ├── js/                   # 34 个原生 JS 模块（app、reader*、bookshelf*、scraper*、auth 等）
│   └── lang/                 # zh-TW / zh-CN / en 语言包（各 458 个键）
├── icon/                     # SVG 图标（31 款）
├── logo/                     # 应用 Logo（png / ico / svg）
├── tests/                    # pytest 单元测试（28 个文件，322 项）
└── docs/                     # 技术文档（01~11 + changelog）
```

</details>

<details>
<summary><strong>展开查看后端 REST API 端点一览（60 个）</strong></summary>

完整参数与响应格式请见 [`docs/02-backend-api.md`](docs/02-backend-api.md)。

| 方法 | 端点 | 说明 |
|------|------|------|
| GET | `/api/auth/status` | 认证启用状态与登录身份（公开白名单） |
| POST | `/api/auth/login` | 验证账密并签发 HttpOnly Session Cookie（含 IP 限流） |
| POST | `/api/auth/logout` | 清除 Session Cookie 登出 |
| GET | `/api/status` | 服务器状态、扫描进度、漫画数量、根目录与环境能力标志 |
| GET | `/api/logs` | 获取最近应用日志 |
| DELETE | `/api/logs` | 清除日志与轮替备份 |
| GET | `/api/folders` | 列出服务器端目录子文件夹（仅无头模式） |
| POST | `/api/select-folder-path` | 以服务器端路径选取漫画根目录并扫描（仅无头模式） |
| POST | `/api/select-folder` | 系统对话框选择漫画根目录并扫描 |
| POST | `/api/rescan` | 异步后台重新扫描（默认增量 `mode=incremental` / 完整 `mode=full`，返回 202） |
| GET | `/api/manga` | 漫画列表（分页、书架、标题与简介搜索、排序、书签 / 标签 / 格式 / 无封面 / 重复漫画过滤） |
| GET | `/api/thumbnail/{manga_id}` | 封面缩略图（JPEG） |
| POST | `/api/open/{manga_id}` | 在系统文件管理器中打开漫画 |
| GET | `/api/random` | 随机选取一部漫画（支持 `shelf_id` 范围） |
| GET | `/api/manga/{manga_id}/next-episode` | 下一话推荐 |
| POST | `/api/set-cover/{manga_id}` | 上传自定义封面（multipart/form-data） |
| POST | `/api/pick-cover/{manga_id}` | 原生对话框选封面并直接应用 |
| POST | `/api/pick-cover-file/{manga_id}` | 原生对话框选封面（仅返回路径与预览） |
| POST | `/api/apply-cover/{manga_id}` | 应用前一步签发白名单的封面 |
| POST | `/api/manga/{manga_id}/cover-from-page` | 将指定内页设为自定义封面 |
| POST | `/api/bookmark/{manga_id}` | 切换书签状态 |
| GET | `/api/bookmarks` | 书签 ID 列表 |
| GET | `/api/settings` | 获取用户设置 |
| PUT | `/api/settings` | 更新用户设置（部分更新与严格校验） |
| GET | `/api/manga/{manga_id}/pages` | 漫画页面列表 |
| GET | `/api/manga/{manga_id}/page/{page_index}` | 页面图片（支持 `quality` 与 `fmt` 可选实时压缩转码） |
| GET | `/api/manga/{manga_id}/page/{page_index}/thumb` | 页面预览缩略图（200px JPEG） |
| POST | `/api/cache/clear` | 清除缩略图与转码缓存（保留自定义封面） |
| GET | `/api/cache/stats` | 缓存统计信息 |
| POST | `/api/app/reset` | 重置本地缓存与个性化数据（不删漫画文件） |
| GET | `/api/manga/{manga_id}/tags` | 漫画标签与自动标签 |
| POST | `/api/manga/{manga_id}/tags` | 设置漫画标签 |
| GET | `/api/tags/definitions` | 所有标签定义（含漫画数） |
| POST | `/api/tags/definition` | 新增标签定义 |
| PUT | `/api/tags/definition/{tag_id}` | 修改标签定义 |
| DELETE | `/api/tags/definition/{tag_id}` | 删除标签定义 |
| GET | `/api/tags/export` | 导出标签定义 JSON |
| POST | `/api/tags/import` | 导入标签定义 |
| GET | `/api/tags/manga-ids` | 已标记漫画 ID 集合 |
| DELETE | `/api/manga/{manga_id}` | 删除漫画及关联数据 |
| PUT | `/api/manga/{manga_id}/rename` | 重命名漫画并迁移关联数据 |
| GET | `/api/manga/{manga_id}/metadata` | 获取作品简介与刮削来源记录 |
| PUT | `/api/manga/{manga_id}/metadata` | 手动编辑或清空作品简介 |
| POST | `/api/scraper/search` | 单本元数据刮削搜索（含封面以图搜图） |
| POST | `/api/scraper/apply/{manga_id}` | 应用单本刮削结果（追加 / 覆盖标签） |
| POST | `/api/scraper/batch/start` | 启动整库批量自动刮削后台任务 |
| GET | `/api/scraper/batch/status` | 查询批量刮削进度与结果统计 |
| POST | `/api/scraper/batch/cancel` | 中止进行中的批量刮削任务 |
| GET | `/api/scraper/ehtag-dict/status` | 查询 EhTag 词典与 OpenCC 状态 |
| POST | `/api/scraper/ehtag-dict/update` | 在线更新 EhTagTranslation 词典 |
| POST | `/api/scraper/localize-tags` | 按当前界面语系批量中文化与规范化已有自定义标签 |
| GET | `/api/scraper/image-proxy` | 受白名单与位图校验保护的候选封面缩略图代理 |
| GET | `/api/shelves` | 获取所有书架列表（默认文件夹书架 + 自定义书架） |
| POST | `/api/shelves` | 创建新的自定义书架 |
| PUT | `/api/shelves/{shelf_id}` | 重命名自定义书架 |
| DELETE | `/api/shelves/{shelf_id}` | 删除自定义书架（不删除漫画文件） |
| GET | `/api/manga/{manga_id}/shelves` | 获取指定漫画所属书架列表 |
| PUT | `/api/manga/{manga_id}/shelves` | 覆盖设置指定漫画所属书架 |
| POST | `/api/shelves/{shelf_id}/manga/{manga_id}` | 将指定漫画加入单一书架 |
| DELETE | `/api/shelves/{shelf_id}/manga/{manga_id}` | 将指定漫画移出单一书架 |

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
