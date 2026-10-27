"""
SC-Viewer 桌面應用程式進入點
=============================
啟動 FastAPI 後端伺服器 → 以 pywebview 載入前端網頁 → 桌面應用程式。

使用方式：
    python run.py              # 使用預設埠號 8765
    python run.py --port 9999  # 指定埠號
    python run.py --debug      # 開發模式（開啟瀏覽器除錯工具）
"""

import argparse
import os
import sys
import threading
import time
from pathlib import Path

# 開發環境：確保專案原始碼根目錄在 sys.path 中（編譯後此步驟無害）
_DEV_ROOT = Path(__file__).resolve().parent
if str(_DEV_ROOT) not in sys.path:
    sys.path.insert(0, str(_DEV_ROOT))

import uvicorn
import webview

from backend.paths import get_base_dir
from backend.utils import safe_print as _safe_print

# 專案基準目錄：開發環境為原始碼根目錄，編譯後（Nuitka standalone）為 .exe 同層目錄。
# 集中由 backend.paths 解析，避免相對 __file__ 在編譯後定位錯誤。
PROJECT_ROOT = get_base_dir()


def parse_args():
    """解析命令列參數"""
    parser = argparse.ArgumentParser(
        description="SC-Viewer - 本機漫畫管理桌面應用程式"
    )
    parser.add_argument(
        "--port", type=int, default=8765,
        help="後端伺服器埠號（預設：8765）"
    )
    parser.add_argument(
        "--host", type=str, default="127.0.0.1",
        help="後端伺服器主機位址（預設：127.0.0.1）"
    )
    parser.add_argument(
        "--debug", action="store_true",
        help="開發模式：顯示 pywebview 除錯工具"
    )
    parser.add_argument(
        "--window-width", type=int, default=1280,
        help="視窗寬度（預設：1280）"
    )
    parser.add_argument(
        "--window-height", type=int, default=800,
        help="視窗高度（預設：800）"
    )
    return parser.parse_args()


def setup_static_files():
    """
    設定前端靜態檔案路由
    將 frontend 目錄掛載到 FastAPI app 上，
    並設定根路徑指向 index.html
    """
    from fastapi.staticfiles import StaticFiles
    from fastapi.responses import FileResponse
    from backend.main import app

    frontend_dir = PROJECT_ROOT / "frontend"

    # 根路由：提供 index.html
    @app.get("/")
    async def serve_index():
        """提供 SC-Viewer 前端主頁面"""
        index_path = frontend_dir / "index.html"
        if not index_path.is_file():
            return FileResponse(index_path, status_code=404)
        return FileResponse(
            index_path,
            media_type="text/html; charset=utf-8",
        )

    # 掛載靜態資源（CSS、JS、Logo、Icon、Lang）
    # 防呆：目錄不存在時 StaticFiles 會於掛載階段拋 RuntimeError，
    # 故先檢查存在性，缺漏時僅警告而不讓整個應用啟動失敗。
    mounts = {
        "/css": frontend_dir / "css",
        "/js": frontend_dir / "js",
        "/logo": PROJECT_ROOT / "logo",
        "/icon": PROJECT_ROOT / "icon",
        "/lang": frontend_dir / "lang",
    }
    for route, directory in mounts.items():
        if directory.is_dir():
            app.mount(route, StaticFiles(directory=directory), name=route.strip("/"))
        else:
            _safe_print(f"[前端] ⚠️ 靜態資源目錄不存在，略過掛載：{route} -> {directory}")

    _safe_print(f"[前端] 靜態檔案目錄：{frontend_dir}")


def start_server(host: str, port: int):
    """
    在背景執行緒中啟動 FastAPI 伺服器
    :param host: 監聽主機位址
    :param port: 監聽埠號
    """
    from backend.main import app

    # 設定前端靜態檔案路由
    setup_static_files()

    _safe_print(f"[伺服器] 啟動於 http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")


def wait_for_server(url: str, timeout: float = 10.0) -> bool:
    """
    等待伺服器就緒後再開啟視窗
    :param url: 伺服器 URL
    :param timeout: 最大等待秒數
    :return: True 表示伺服器已就緒
    """
    import urllib.request
    import urllib.error

    start = time.time()
    while time.time() - start < timeout:
        try:
            req = urllib.request.Request(f"{url}/api/status")
            urllib.request.urlopen(req, timeout=1)
            _safe_print(f"[啟動] 伺服器就緒（{time.time() - start:.1f}s）")
            return True
        except (urllib.error.URLError, ConnectionRefusedError, OSError):
            time.sleep(0.3)

    _safe_print("[啟動] ⚠️ 伺服器啟動逾時，仍將嘗試開啟視窗")
    return False


def main():
    """主程式進入點"""
    args = parse_args()
    server_url = f"http://{args.host}:{args.port}"

    # --- 步驟 1：在背景執行緒啟動 FastAPI ---
    server_thread = threading.Thread(
        target=start_server,
        args=(args.host, args.port),
        daemon=True,  # 設為守護執行緒，主程式結束時自動關閉
    )
    server_thread.start()

    # --- 步驟 2：等待伺服器就緒 ---
    wait_for_server(server_url)

    # --- 步驟 3：建立 pywebview 桌面視窗 ---
    window_title = "SC-Viewer - 本機漫畫管理工具"

    window = webview.create_window(
        title=window_title,
        url=server_url,
        width=args.window_width,
        height=args.window_height,
        min_size=(800, 500),
        resizable=True,
        fullscreen=False,
        maximized=True,
        easy_drag=False,
        text_select=True,
    )

    # --- 步驟 4：啟動桌面應用程式（阻塞式） ---
    _safe_print(f"[桌面] 開啟 SC-Viewer 視窗 → {server_url}")

    # 視窗標題欄與工作欄圖示：優先使用專案 logo（開發與編譯後皆由 logo/ 目錄提供）
    icon_path = PROJECT_ROOT / "logo" / "sclogo.ico"
    webview.start(
        debug=args.debug,
        private_mode=True,
        icon=str(icon_path) if icon_path.is_file() else None,
    )

    # 視窗關閉後，程式自然結束（daemon 執行緒會自動清理）
    _safe_print("[桌面] SC-Viewer 已關閉")


if __name__ == "__main__":
    main()