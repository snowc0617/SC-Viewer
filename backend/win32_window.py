"""
Windows 原生無邊框視窗與工作列圖示控制模組
==========================================
負責處理 Windows 10/11 桌面視窗的兩項原生整合：
1. 設定獨立 AppUserModelID 並對視窗 HWND 顯式套用多解析度 .ico
   （ICON_BIG / ICON_SMALL），避免啟動時工作列顯示 Python 預設圖示。
2. 保留標準視窗樣式（WS_CAPTION | WS_THICKFRAME | WS_MAXIMIZEBOX |
   WS_MINIMIZEBOX | WS_SYSMENU），透過 SetWindowSubclass 攔截 WM_NCCALCSIZE
   移除原生標題列高度但保留左右下 DWM 縮放邊框與陰影／圓角；並提供原生
   WM_NCLBUTTONDOWN(HTCAPTION) 拖曳與頂緣縮放，讓視窗拉到螢幕頂端可正常觸發
   Windows 11 貼齊列（Snap Layouts）、Aero Snap、Win+方向鍵與原生最大化
   （不覆蓋工作列）。

非 Windows 平台匯入本模組不會出錯，所有操作自動安全降級為 no-op。
"""

# 1. 標準庫
import ctypes
from ctypes import wintypes
import sys
from pathlib import Path
from typing import Optional

# 3. 本地模組
from .utils import safe_print as _safe_print

APP_USER_MODEL_ID = "SCViewer.Desktop.App"

# Win32 視窗訊息與樣式常數
_WM_SETICON = 0x0080
_WM_NCDESTROY = 0x0082
_WM_NCCALCSIZE = 0x0083
_WM_NCLBUTTONDOWN = 0x00A1
_WM_DPICHANGED = 0x02E0
_WM_APP_NC_ACTION = 0x8000 + 101  # 自訂跨執行緒派發原生拖曳／縮放訊息

_ICON_SMALL = 0
_ICON_BIG = 1
_IMAGE_ICON = 1
_LR_LOADFROMFILE = 0x0010

_SM_CXICON = 11
_SM_CYICON = 12
_SM_CYSIZEFRAME = 33
_SM_CXSMICON = 49
_SM_CYSMICON = 50
_SM_CXPADDEDBORDER = 92

_GWL_STYLE = -16
_WS_CAPTION = 0x00C00000
_WS_SYSMENU = 0x00080000
_WS_THICKFRAME = 0x00040000
_WS_MINIMIZEBOX = 0x00020000
_WS_MAXIMIZEBOX = 0x00010000
_NATIVE_SNAP_STYLES = (
    _WS_CAPTION | _WS_SYSMENU | _WS_THICKFRAME | _WS_MINIMIZEBOX | _WS_MAXIMIZEBOX
)

_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020

_SW_MAXIMIZE = 3
_SW_RESTORE = 9

_VK_LBUTTON = 0x01
_HTCAPTION = 2
_HTTOP = 12
_HTTOPLEFT = 13
_HTTOPRIGHT = 14

_RESIZE_EDGE_MAP = {
    "top": _HTTOP,
    "top-left": _HTTOPLEFT,
    "top-right": _HTTOPRIGHT,
}
_ALLOWED_NC_ACTIONS = frozenset({_HTCAPTION, _HTTOP, _HTTOPLEFT, _HTTOPRIGHT})

_SUBCLASS_ID = 0x5343  # "SC"
_BASE_DPI = 96

# 64 位元安全 ctypes 型別
_LRESULT = ctypes.c_ssize_t
_UINT_PTR = ctypes.c_size_t
_DWORD_PTR = ctypes.c_size_t


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _WINDOWPOS(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("hwndInsertAfter", wintypes.HWND),
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("cx", ctypes.c_int),
        ("cy", ctypes.c_int),
        ("flags", wintypes.UINT),
    ]


class _NCCALCSIZE_PARAMS(ctypes.Structure):
    _fields_ = [
        ("rgrc", _RECT * 3),
        ("lppos", ctypes.POINTER(_WINDOWPOS)),
    ]


def compute_nccalcsize_top(
    original_top: int,
    original_bottom: int,
    calc_bottom: int,
    is_maximized: bool,
    fallback_frame_y: int = 0,
) -> int:
    """
    計算 WM_NCCALCSIZE 的客戶區上緣座標。

    - 正常／貼齊狀態：直接回復為 original_top，消除原生標題列高度並保留
      DefSubclassProc 算出的左／右／下不可見 DWM 縮放邊框。
    - 最大化狀態：Windows 會把視窗外框往螢幕工作區外推 frame_y 像素，
      須將客戶區上緣內縮等量的 frame_y，使自繪標題列與工作區頂緣完全切齊
      （0px 裁切、0px 縫隙、不覆蓋工作列）。
    """
    if not is_maximized:
        return original_top
    frame_y = max(0, original_bottom - calc_bottom)
    if frame_y == 0 and fallback_frame_y > 0:
        frame_y = fallback_frame_y
    return original_top + frame_y


def _pack_screen_lparam(x: int, y: int) -> int:
    """將螢幕座標 (x, y) 打包為 Win32 MAKELPARAM（支援多螢幕負座標）。"""
    return ((int(y) & 0xFFFF) << 16) | (int(x) & 0xFFFF)


def set_app_user_model_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """
    為目前行程設定獨立的 Windows AppUserModelID。

    必須在建立任何 GUI 視窗之前呼叫，避免 Windows 11 工作列將程式歸類為
    python.exe / pythonw.exe 而顯示 Python 預設圖示。
    """
    if sys.platform != "win32" or not app_id:
        return False
    try:
        shell32 = ctypes.windll.shell32
        fn = shell32.SetCurrentProcessExplicitAppUserModelID
        fn.argtypes = [wintypes.LPCWSTR]
        fn.restype = ctypes.c_long
        hr = fn(app_id)
        if hr != 0:
            _safe_print(f"[視窗] ⚠️ SetCurrentProcessExplicitAppUserModelID 失敗: 0x{hr & 0xFFFFFFFF:08X}")
            return False
        return True
    except (AttributeError, OSError) as e:
        _safe_print(f"[視窗] ⚠️ 無法設定 AppUserModelID: {e}")
        return False


def _create_win32_apis():
    """初始化並設定 Win32 DLL 函式簽章（確保 64 位元 HWND/HICON/LRESULT 不截斷）。"""
    user32 = ctypes.windll.user32
    comctl32 = ctypes.windll.comctl32

    subclass_proc_type = ctypes.WINFUNCTYPE(
        _LRESULT,
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        _UINT_PTR,
        _DWORD_PTR,
    )

    comctl32.SetWindowSubclass.argtypes = [wintypes.HWND, subclass_proc_type, _UINT_PTR, _DWORD_PTR]
    comctl32.SetWindowSubclass.restype = wintypes.BOOL
    comctl32.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    comctl32.DefSubclassProc.restype = _LRESULT
    comctl32.RemoveWindowSubclass.argtypes = [wintypes.HWND, subclass_proc_type, _UINT_PTR]
    comctl32.RemoveWindowSubclass.restype = wintypes.BOOL

    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE,
        wintypes.LPCWSTR,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = _LRESULT
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.IsZoomed.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.ReleaseCapture.argtypes = []
    user32.ReleaseCapture.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int

    if hasattr(user32, "GetDpiForWindow"):
        user32.GetDpiForWindow.argtypes = [wintypes.HWND]
        user32.GetDpiForWindow.restype = wintypes.UINT
    if hasattr(user32, "GetSystemMetricsForDpi"):
        user32.GetSystemMetricsForDpi.argtypes = [ctypes.c_int, wintypes.UINT]
        user32.GetSystemMetricsForDpi.restype = ctypes.c_int

    return user32, comctl32, subclass_proc_type


class Win32WindowController:
    """
    封裝 Windows 無邊框原生視窗的生命週期、圖示、Subclass 與原生拖曳／縮放。
    """

    def __init__(self, icon_path: Optional[Path] = None) -> None:
        self._icon_path: Optional[Path] = Path(icon_path) if icon_path else None
        self._hwnd: int = 0
        self._installed: bool = False
        self._subclass_cb = None
        self._hicon_big: int = 0
        self._hicon_small: int = 0
        self._user32 = None
        self._comctl32 = None

    @property
    def is_attached(self) -> bool:
        """是否已成功掛載到 Windows 原生 HWND。"""
        return self._installed and self._hwnd != 0

    def attach(self, window, start_maximized: bool = True) -> bool:
        """
        在 pywebview `before_show` 事件（WinForms STA GUI 執行緒）呼叫：
        掛載 WM_NCCALCSIZE Subclass、套用專案圖示、套用初始最大化狀態。
        """
        if sys.platform != "win32":
            return False

        native_form = getattr(window, "native", None)
        if native_form is None:
            _safe_print("[視窗] ⚠️ 找不到原生 WinForms 表單，略過 Windows 原生視窗增強")
            return False

        try:
            handle_obj = native_form.Handle
            hwnd = int(handle_obj.ToInt64()) if hasattr(handle_obj, "ToInt64") else int(handle_obj)
            if not hwnd:
                return False

            user32, comctl32, subclass_proc_type = _create_win32_apis()
            self._user32 = user32
            self._comctl32 = comctl32
            self._hwnd = hwnd

            # 確保保有原生貼齊列與縮放所需的標準視窗樣式
            style = user32.GetWindowLongW(hwnd, _GWL_STYLE)
            if (style & _NATIVE_SNAP_STYLES) != _NATIVE_SNAP_STYLES:
                user32.SetWindowLongW(hwnd, _GWL_STYLE, style | _NATIVE_SNAP_STYLES)

            # 安裝 Subclass（必須保留 callback 參考以防 GC 回收）
            self._subclass_cb = subclass_proc_type(self._wndproc)
            if not comctl32.SetWindowSubclass(hwnd, self._subclass_cb, _SUBCLASS_ID, 0):
                _safe_print("[視窗] ⚠️ SetWindowSubclass 失敗，退回一般視窗框架")
                self._subclass_cb = None
                self._hwnd = 0
                return False

            self._installed = True

            # 顯式套用多解析度 .ico 到工作列（ICON_BIG）與標題（ICON_SMALL）
            self.apply_icon()

            # 立即觸發 WM_NCCALCSIZE，確保視窗首次顯示時即無原生標題列
            user32.SetWindowPos(
                hwnd,
                0,
                0,
                0,
                0,
                0,
                _SWP_FRAMECHANGED | _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE,
            )

            # SetWindowPos 後於 Show() 前套用原生最大化，首幀即貼齊工作區（不蓋工作列）
            if start_maximized:
                self._apply_initial_maximized(native_form)

            return True
        except Exception as e:
            _safe_print(f"[視窗] ⚠️ 初始化 Windows 原生視窗控制失敗: {e}")
            return False

    def apply_icon(self) -> bool:
        """載入專案 .ico 並以 WM_SETICON 套用至視窗大／小圖示（含 DPI 對應尺寸）。"""
        if not self._hwnd or self._user32 is None or self._icon_path is None:
            return False
        if not self._icon_path.is_file():
            return False

        user32 = self._user32
        dpi = self._get_window_dpi()
        cx_big = self._get_metric(_SM_CXICON, dpi)
        cy_big = self._get_metric(_SM_CYICON, dpi)
        cx_small = self._get_metric(_SM_CXSMICON, dpi)
        cy_small = self._get_metric(_SM_CYSMICON, dpi)

        icon_str = str(self._icon_path)
        hbig = user32.LoadImageW(None, icon_str, _IMAGE_ICON, cx_big, cy_big, _LR_LOADFROMFILE)
        hsmall = user32.LoadImageW(None, icon_str, _IMAGE_ICON, cx_small, cy_small, _LR_LOADFROMFILE)

        applied = False
        if hbig:
            old_big = self._hicon_big
            self._hicon_big = int(hbig)
            user32.SendMessageW(self._hwnd, _WM_SETICON, _ICON_BIG, self._hicon_big)
            if old_big:
                user32.DestroyIcon(old_big)
            applied = True

        if hsmall:
            old_small = self._hicon_small
            self._hicon_small = int(hsmall)
            user32.SendMessageW(self._hwnd, _WM_SETICON, _ICON_SMALL, self._hicon_small)
            if old_small:
                user32.DestroyIcon(old_small)
            applied = True

        return applied

    def is_maximized(self) -> bool:
        """查詢視窗目前是否為 Windows 原生最大化狀態。"""
        if not self.is_attached or self._user32 is None:
            return False
        return bool(self._user32.IsZoomed(self._hwnd))

    def toggle_maximize(self) -> bool:
        """切換 Windows 原生最大化／還原，回傳切換後的狀態。"""
        if not self.is_attached or self._user32 is None:
            return False
        if self._user32.IsZoomed(self._hwnd):
            self._user32.ShowWindow(self._hwnd, _SW_RESTORE)
            return False
        self._user32.ShowWindow(self._hwnd, _SW_MAXIMIZE)
        return True

    def start_drag(self) -> bool:
        """發起 Windows 原生標題列拖曳（支援 Win11 貼齊列、Aero Snap、拖曳取消最大化）。"""
        return self._post_nc_action(_HTCAPTION)

    def start_resize(self, edge: str) -> bool:
        """發起頂緣或左上／右上角的原生視窗縮放（最大化時略過）。"""
        if self.is_maximized():
            return False
        ht_code = _RESIZE_EDGE_MAP.get(edge)
        if ht_code is None:
            return False
        return self._post_nc_action(ht_code)

    def cleanup(self) -> None:
        """釋放 Subclass 與已載入的 HICON 資源。"""
        if self._installed and self._hwnd and self._comctl32 is not None and self._subclass_cb is not None:
            try:
                self._comctl32.RemoveWindowSubclass(self._hwnd, self._subclass_cb, _SUBCLASS_ID)
            except OSError:
                pass
        self._installed = False
        self._subclass_cb = None

        if self._user32 is not None:
            if self._hicon_big:
                self._user32.DestroyIcon(self._hicon_big)
                self._hicon_big = 0
            if self._hicon_small:
                self._user32.DestroyIcon(self._hicon_small)
                self._hicon_small = 0
        self._hwnd = 0

    # ------------------------------------------------------------------
    # 內部輔助
    # ------------------------------------------------------------------
    def _post_nc_action(self, ht_code: int) -> bool:
        """
        以非阻塞 PostMessageW 派發至視窗所屬 GUI 執行緒執行 WM_NCLBUTTONDOWN，
        避免阻塞 pywebview JS Bridge 執行緒。
        """
        if not self.is_attached or self._user32 is None:
            return False
        if ht_code not in _ALLOWED_NC_ACTIONS:
            return False
        # 確認滑鼠左鍵仍處於按下狀態，避免快速點擊後誤觸發拖曳
        if not (self._user32.GetAsyncKeyState(_VK_LBUTTON) & 0x8000):
            return False
        return bool(self._user32.PostMessageW(self._hwnd, _WM_APP_NC_ACTION, ht_code, 0))

    def _apply_initial_maximized(self, native_form) -> None:
        try:
            ws_enum = type(native_form.WindowState)
            native_form.WindowState = ws_enum.Maximized
        except Exception:
            if self._user32 is not None and self._hwnd:
                self._user32.ShowWindow(self._hwnd, _SW_MAXIMIZE)

    def _get_window_dpi(self) -> int:
        if self._user32 is None or not self._hwnd:
            return _BASE_DPI
        if hasattr(self._user32, "GetDpiForWindow"):
            dpi = int(self._user32.GetDpiForWindow(self._hwnd))
            if dpi > 0:
                return dpi
        return _BASE_DPI

    def _get_metric(self, index: int, dpi: int) -> int:
        if self._user32 is None:
            return 0
        if hasattr(self._user32, "GetSystemMetricsForDpi"):
            val = int(self._user32.GetSystemMetricsForDpi(index, dpi))
            if val > 0:
                return val
        return int(self._user32.GetSystemMetrics(index))

    def _get_vertical_frame_thickness(self) -> int:
        dpi = self._get_window_dpi()
        return self._get_metric(_SM_CYSIZEFRAME, dpi) + self._get_metric(_SM_CXPADDEDBORDER, dpi)

    def _wndproc(self, hwnd, msg, wparam, lparam, uid, refdata):
        user32 = self._user32
        comctl32 = self._comctl32

        if msg == _WM_NCCALCSIZE and wparam != 0:
            if not user32.IsIconic(hwnd):
                params = ctypes.cast(lparam, ctypes.POINTER(_NCCALCSIZE_PARAMS)).contents
                orig_top = params.rgrc[0].top
                orig_bottom = params.rgrc[0].bottom
                res = comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)
                is_max = bool(user32.IsZoomed(hwnd))
                fallback_y = self._get_vertical_frame_thickness() if is_max else 0
                params.rgrc[0].top = compute_nccalcsize_top(
                    orig_top,
                    orig_bottom,
                    params.rgrc[0].bottom,
                    is_max,
                    fallback_frame_y=fallback_y,
                )
                return res

        elif msg == _WM_APP_NC_ACTION:
            ht_code = int(wparam)
            if ht_code in _ALLOWED_NC_ACTIONS and (user32.GetAsyncKeyState(_VK_LBUTTON) & 0x8000):
                pt = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                user32.ReleaseCapture()
                user32.SendMessageW(
                    hwnd,
                    _WM_NCLBUTTONDOWN,
                    ht_code,
                    _pack_screen_lparam(pt.x, pt.y),
                )
            return 0

        elif msg == _WM_DPICHANGED:
            res = comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)
            self.apply_icon()
            return res

        elif msg == _WM_NCDESTROY:
            res = comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)
            self.cleanup()
            return res

        return comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)
