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
import ctypes
import os
import sys
import threading
import time
from pathlib import Path
from typing import Optional

# 開發環境：確保專案原始碼根目錄在 sys.path 中（編譯後此步驟無害）
_DEV_ROOT = Path(__file__).resolve().parent
if str(_DEV_ROOT) not in sys.path:
    sys.path.insert(0, str(_DEV_ROOT))

import uvicorn
import webview

from backend.logging_setup import (
    configure_uvicorn_logging,
    install_exception_hooks,
    setup_logging,
)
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
    # 無主控台時 sys.stdout/stderr 為 None，須避免 Uvicorn 預設 log_config 崩潰
    configure_uvicorn_logging(console=sys.stderr is not None)

    _safe_print(f"[伺服器] 啟動於 http://{host}:{port}")
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info",
        log_config=None,
        access_log=sys.stdout is not None,
    )


def wait_for_server(
    url: str,
    timeout: float = 10.0,
    server_thread: Optional[threading.Thread] = None,
) -> bool:
    """
    等待伺服器就緒後再開啟視窗
    :param url: 伺服器 URL
    :param timeout: 最大等待秒數
    :param server_thread: 背景伺服器執行緒（若提前結束則不再等待）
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
            if server_thread is not None and not server_thread.is_alive():
                _safe_print(
                    "[啟動] ❌ 後端伺服器提前結束，請檢查 user_config/logs/app.log"
                )
                return False
            time.sleep(0.3)

    _safe_print("[啟動] ⚠️ 伺服器啟動逾時，仍將嘗試開啟視窗")
    return False


# 還原視窗時的位移（從工作區左上角往內縮，避免貼邊）
RESTORE_OFFSET_X = 80
RESTORE_OFFSET_Y = 60

# 量到的外框差距超過此值（CSS px）視為量測時機不對，不採用
_MAX_FRAME_GAP = 200

# SPI_GETWORKAREA：取得主螢幕工作區（不含工作列）
_SPI_GETWORKAREA = 0x0030
_BASE_DPI = 96.0


def _get_primary_work_area() -> Optional[tuple[int, int, int, int]]:
    """
    取得主螢幕「工作區」矩形（不含工作列），單位為邏輯像素。

    無邊框視窗不能沿用 `maximized=True`：WinForms 的無邊框表單進入最大化狀態
    會連工作列一起蓋住，而且最大化狀態下自繪標題列的拖曳會失效。因此改用
    工作區的座標與尺寸開場，最大化／還原由 WindowControls 以 move + resize 模擬。

    :return: (x, y, width, height)；非 Windows 或取得失敗時回傳 None
    """
    if sys.platform != "win32":
        return None

    try:
        from ctypes import wintypes

        rect = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(
            _SPI_GETWORKAREA, 0, ctypes.byref(rect), 0
        ):
            return None

        # SPI_GETWORKAREA 回傳物理像素；pywebview 的 x/y/width/height 是邏輯像素
        scale = ctypes.windll.user32.GetDpiForSystem() / _BASE_DPI
        if scale <= 0:
            return None

        return (
            int(rect.left / scale),
            int(rect.top / scale),
            int((rect.right - rect.left) / scale),
            int((rect.bottom - rect.top) / scale),
        )
    except (AttributeError, OSError, ValueError):
        return None


class WindowControls:
    """
    無邊框視窗的控制介面（v0.7.7）
    =================================
    frameless 視窗沒有原生標題列，最小化／最大化／關閉改由前端自繪的按鈕，
    透過 pywebview 的 js_api 呼叫本類別（`window.pywebview.api.*`）。
    以底線開頭的成員不會被暴露給前端。
    """

    def __init__(
        self,
        default_size: tuple[int, int],
        work_area: Optional[tuple[int, int, int, int]] = None,
    ) -> None:
        self._window = None
        self._maximized = work_area is not None
        self._restore_bounds: Optional[tuple[int, int, int, int]] = None
        self._default_size = default_size
        self._work_area = work_area
        self._requested_outer: Optional[tuple[int, int]] = None
        self._frame = (0, 0)  # 視窗外框造成的內容區縮減（CSS px）

    # ------------------------------------------------------------------
    # pywebview 生命週期（不暴露給前端）
    # ------------------------------------------------------------------
    def _bind(self, window, size: tuple[int, int]) -> None:
        """建立視窗後綁定，並記錄建立時要求的尺寸（用來量測外框差距）"""
        self._window = window
        self._requested_outer = (int(size[0]), int(size[1]))

    # ------------------------------------------------------------------
    # 暴露給前端的方法
    # ------------------------------------------------------------------
    def is_maximized(self) -> bool:
        """目前是否為（自繪的）最大化狀態，供前端決定按鈕圖示"""
        return self._maximized

    def minimize(self) -> bool:
        """最小化視窗"""
        if self._window is None:
            return False
        self._window.minimize()
        return True

    def close_window(self) -> bool:
        """關閉視窗（結束應用程式）"""
        if self._window is None:
            return False
        self._window.destroy()
        return True

    def toggle_maximize(self, x: int, y: int, width: int, height: int) -> bool:
        """
        切換最大化／還原，回傳切換後是否為最大化。

        :param x: 目前螢幕工作區左緣（CSS 像素＝邏輯像素）
        :param y: 目前螢幕工作區上緣
        :param width: 工作區寬度
        :param height: 工作區高度
        :return: 切換後是否為最大化
        """
        if self._window is None:
            return self._maximized

        self._work_area = (int(x), int(y), int(width), int(height))

        if self._maximized:
            self._apply_restore_bounds(x, y)
            self._maximized = False
            return False

        # 記住還原尺寸（pywebview 的 x/y/width/height 皆為邏輯像素）
        self._restore_bounds = (
            self._window.x,
            self._window.y,
            self._window.width,
            self._window.height,
        )
        self._fit_work_area()
        self._maximized = True
        return True

    def viewport_ready(self, width: int, height: int) -> bool:
        """
        前端回報 WebView 內容區尺寸（`window.innerWidth` / `window.innerHeight`）。

        Windows 建立無邊框視窗時，實際內容區會比要求的尺寸略小（本機在 200% DPI
        下約 13×36 CSS px），導致「貼齊工作區」實際上留了一圈縫。這裡以
        「要求尺寸 − 實際內容區」量出外框差距，之後的要求一併補上並立即重貼。

        :param width: 內容區寬度（CSS 像素）
        :param height: 內容區高度
        :return: 是否因此重新貼齊了工作區（需要時前端可再回報一次收斂）
        """
        if self._window is None or self._requested_outer is None:
            return False

        requested_width, requested_height = self._requested_outer
        frame_x = max(0, requested_width - int(width))
        frame_y = max(0, requested_height - int(height))
        # 差距過大代表量測時機不對（頁面尚未套用尺寸），不採用
        if frame_x > _MAX_FRAME_GAP or frame_y > _MAX_FRAME_GAP:
            return False

        self._frame = (frame_x, frame_y)
        if self._maximized and self._work_area is not None:
            self._fit_work_area()
            return True
        return False

    # ------------------------------------------------------------------
    # 私有輔助
    # ------------------------------------------------------------------
    def _apply_restore_bounds(self, work_x: int, work_y: int) -> None:
        if self._restore_bounds is None:
            # 啟動即最大化：沒有可還原的尺寸，改用預設尺寸並從工作區左上角內縮
            default_width, default_height = self._default_size
            self._move_and_resize(
                work_x + RESTORE_OFFSET_X,
                work_y + RESTORE_OFFSET_Y,
                default_width,
                default_height,
            )
            return
        self._move_and_resize(*self._restore_bounds)

    def _fit_work_area(self) -> None:
        """把視窗貼齊目前記錄的工作區（要求尺寸補上外框差距）"""
        if self._work_area is None:
            return
        x, y, width, height = self._work_area
        frame_x, frame_y = self._frame
        self._move_and_resize(x, y, width + frame_x, height + frame_y)

    def _move_and_resize(self, x: int, y: int, width: int, height: int) -> None:
        self._window.move(int(x), int(y))
        self._window.resize(int(width), int(height))
        self._requested_outer = (int(width), int(height))


def main():
    """主程式進入點"""
    args = parse_args()

    # 先初始化日誌與未捕獲例外鉤子，確保無主控台時啟動與執行錯誤都能寫入 app.log
    setup_logging()
    install_exception_hooks()

    server_url = f"http://{args.host}:{args.port}"

    # --- 步驟 1：在背景執行緒啟動 FastAPI ---
    server_thread = threading.Thread(
        target=start_server,
        args=(args.host, args.port),
        daemon=True,  # 設為守護執行緒，主程式結束時自動關閉
    )
    server_thread.start()

    # --- 步驟 2：等待伺服器就緒 ---
    wait_for_server(server_url, server_thread=server_thread)

    # --- 步驟 3：建立 pywebview 桌面視窗（無邊框 + 自繪標題列，v0.7.7）---
    window_title = "SC-Viewer - 本機漫畫管理工具"

    # 能以工作區開場就貼齊工作區（等同最大化，但不會蓋住工作列）
    work_area = _get_primary_work_area()
    if work_area:
        win_x, win_y, win_width, win_height = work_area
    else:
        win_x, win_y = None, None
        win_width, win_height = args.window_width, args.window_height

    window_controls = WindowControls(
        default_size=(args.window_width, args.window_height),
        work_area=work_area,
    )

    window = webview.create_window(
        title=window_title,
        url=server_url,
        x=win_x,
        y=win_y,
        width=win_width,
        height=win_height,
        min_size=(800, 500),
        resizable=True,
        fullscreen=False,
        frameless=True,    # 隱藏原生標題列，改用前端自繪的標題列
        easy_drag=False,   # 只有 .pywebview-drag-region 區域可拖曳視窗
        text_select=True,
        js_api=window_controls,
    )
    window_controls._bind(window, (win_width, win_height))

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