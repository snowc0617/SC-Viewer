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
from backend.win32_window import Win32WindowController, set_app_user_model_id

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
    設定前端靜態檔案路由（委派給 backend.main.mount_static_files，冪等不重複掛載）
    """
    from backend.main import app, mount_static_files

    mount_static_files(app)


def _create_server(host: str, port: int) -> uvicorn.Server:
    """
    建立 FastAPI / Uvicorn 伺服器實例（供背景執行緒執行，並允許主執行緒於視窗關閉時優雅停止）
    """
    from backend.main import app

    # 設定前端靜態檔案路由
    setup_static_files()
    # 無主控台時 sys.stdout/stderr 為 None，須避免 Uvicorn 預設 log_config 崩潰
    configure_uvicorn_logging(console=sys.stderr is not None)

    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="info",
        log_config=None,
        access_log=sys.stdout is not None,
    )
    return uvicorn.Server(config)


def start_server(
    host: str,
    port: int,
    server: Optional[uvicorn.Server] = None,
):
    """
    在背景執行緒中啟動 FastAPI 伺服器
    :param host: 監聽主機位址
    :param port: 監聽埠號
    :param server: 可選的預建 uvicorn.Server 實例
    """
    srv = server if server is not None else _create_server(host, port)
    _safe_print(f"[伺服器] 啟動於 http://{host}:{port}")
    srv.run()


def _shutdown_backend(
    server: Optional[uvicorn.Server],
    server_thread: Optional[threading.Thread],
) -> None:
    """
    視窗關閉後優雅中止背景批次任務與 Uvicorn 伺服器，確保快速釋放監聽埠、不留孤兒行程。
    """
    try:
        from backend.main import scrape_mgr

        if scrape_mgr.is_batch_running():
            _safe_print("[關閉] 正在中止進行中的批次刮削任務...")
            scrape_mgr.cancel_batch()
            scrape_mgr.wait_for_batch(timeout=2.0)
    except Exception as e:
        _safe_print(f"[關閉] 中止批次刮削時發生例外：{e}")

    if server is not None:
        server.should_exit = True

    if server_thread is not None and server_thread.is_alive():
        server_thread.join(timeout=3.0)
        if server_thread.is_alive() and server is not None:
            _safe_print("[關閉] 後端伺服器尚未結束，改採強制結束")
            server.force_exit = True
            server_thread.join(timeout=1.5)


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
    無邊框視窗的控制介面（v0.7.7 / v0.7.29 Windows 原生增強）
    ======================================================
    桌面模式隱藏原生標題列，最小化／最大化／關閉改由前端自繪按鈕，
    透過 pywebview 的 js_api 呼叫本類別（`window.pywebview.api.*`）。
    Windows 平台透過 Win32WindowController 保留原生貼齊列（Snap Layouts）、
    Aero Snap、原生最大化與邊緣縮放；非 Windows 平台維持工作區模擬最大化。
    以底線開頭的成員不會被暴露給前端。
    """

    def __init__(
        self,
        default_size: tuple[int, int],
        work_area: Optional[tuple[int, int, int, int]] = None,
        win32_ctrl: Optional[Win32WindowController] = None,
    ) -> None:
        self._window = None
        self._win32 = win32_ctrl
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

    def _has_win32_native(self) -> bool:
        return self._win32 is not None and self._win32.is_attached

    # ------------------------------------------------------------------
    # 暴露給前端的方法
    # ------------------------------------------------------------------
    def has_native_drag(self) -> bool:
        """目前是否啟用 Windows 原生標題列拖曳與貼齊列支援"""
        return self._has_win32_native()

    def start_drag(self) -> bool:
        """發起 Windows 原生視窗拖曳（觸發 Win11 貼齊列與 Aero Snap）"""
        if not self._has_win32_native():
            return False
        return self._win32.start_drag()

    def start_resize(self, edge: str) -> bool:
        """發起 Windows 原生頂緣／上角縮放（最大化狀態自動略過）"""
        if not self._has_win32_native() or not isinstance(edge, str):
            return False
        return self._win32.start_resize(edge)

    def is_maximized(self) -> bool:
        """目前是否為最大化狀態，供前端決定按鈕圖示"""
        if self._has_win32_native():
            return self._win32.is_maximized()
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

    def toggle_maximize(
        self, x: int = 0, y: int = 0, width: int = 0, height: int = 0
    ) -> bool:
        """
        切換最大化／還原，回傳切換後是否為最大化。

        Windows 平台直接呼叫原生 ShowWindow（支援 Win11 貼齊列與工作列避讓）；
        其他平台沿用目前螢幕工作區矩形做 move + resize。
        """
        if self._has_win32_native():
            return self._win32.toggle_maximize()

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

        Windows 原生 WM_NCCALCSIZE 模式由系統精準對齊工作區，無需額外補償；
        其他無邊框平台以此量出外框差距並重貼工作區。
        """
        if self._has_win32_native():
            return False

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

    # Windows：在建立任何視窗前設定獨立 AppUserModelID，避免工作列顯示 Python 預設圖示
    set_app_user_model_id()

    server_url = f"http://{args.host}:{args.port}"

    # --- 步驟 1：在背景執行緒啟動 FastAPI ---
    server = _create_server(args.host, args.port)
    server_thread = threading.Thread(
        target=start_server,
        args=(args.host, args.port, server),
        daemon=True,  # 設為守護執行緒，主程式結束時自動關閉
    )
    server_thread.start()

    # --- 步驟 2：等待伺服器就緒 ---
    wait_for_server(server_url, server_thread=server_thread)

    # --- 步驟 3：建立 pywebview 桌面視窗 ---
    window_title = "SC-Viewer - 本機漫畫管理工具"
    icon_path = PROJECT_ROOT / "logo" / "sclogo.ico"
    use_win32_native = sys.platform == "win32"

    win32_ctrl: Optional[Win32WindowController] = None
    work_area = None
    if use_win32_native:
        # Windows：保留標準視窗樣式，於 before_show 透過 WM_NCCALCSIZE 移除原生標題列，
        # 藉此支援 Win11 貼齊列、Aero Snap、邊緣縮放與不蓋工作列的原生最大化；
        # 並停用 pywebview 內建的 JS SetWindowPos 拖曳，改由前端呼叫原生 start_drag()。
        win32_ctrl = Win32WindowController(icon_path=icon_path)
        webview.settings["DRAG_REGION_SELECTOR"] = ".pywebview-native-drag-disabled"
        win_x, win_y = None, None
        win_width, win_height = args.window_width, args.window_height
    else:
        work_area = _get_primary_work_area()
        if work_area:
            win_x, win_y, win_width, win_height = work_area
        else:
            win_x, win_y = None, None
            win_width, win_height = args.window_width, args.window_height

    window_controls = WindowControls(
        default_size=(args.window_width, args.window_height),
        work_area=work_area,
        win32_ctrl=win32_ctrl,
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
        maximized=use_win32_native,
        frameless=not use_win32_native,  # Windows 改由 WM_NCCALCSIZE 移除標題列
        easy_drag=False,
        text_select=True,
        js_api=window_controls,
    )
    window_controls._bind(window, (win_width, win_height))

    if win32_ctrl is not None:
        # 注意：pywebview Event 依參數名稱 'window' 傳入視窗物件
        def _on_before_show(window):
            win32_ctrl.attach(window, start_maximized=True)

        window.events.before_show += _on_before_show

    # --- 步驟 4：啟動桌面應用程式（阻塞式） ---
    _safe_print(f"[桌面] 開啟 SC-Viewer 視窗 → {server_url}")

    # 視窗標題欄與工作欄圖示：優先使用專案 logo（開發與編譯後皆由 logo/ 目錄提供）
    try:
        webview.start(
            debug=args.debug,
            private_mode=True,
            icon=str(icon_path) if icon_path.is_file() else None,
        )
    finally:
        _shutdown_backend(server, server_thread)
        _safe_print("[桌面] SC-Viewer 已關閉")


if __name__ == "__main__":
    main()