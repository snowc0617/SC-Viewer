"""Windows 原生無邊框視窗與工作列圖示控制單元測試。"""

from pathlib import Path
from unittest.mock import MagicMock

from PIL import Image

from backend.win32_window import (
    APP_USER_MODEL_ID,
    Win32WindowController,
    _pack_screen_lparam,
    compute_nccalcsize_top,
    set_app_user_model_id,
)
from run import WindowControls


def test_sclogo_ico_is_multiresolution():
    """logo/sclogo.ico 應包含多解析度（16~256px）以適配 Windows 高 DPI 工作列。"""
    ico_path = Path(__file__).resolve().parent.parent / "logo" / "sclogo.ico"
    assert ico_path.is_file()
    with Image.open(ico_path) as img:
        sizes = img.info.get("sizes", set())
    for required in ((16, 16), (32, 32), (48, 48), (256, 256)):
        assert required in sizes


def test_compute_nccalcsize_top_normal_removes_caption():
    """非最大化（正常／貼齊）狀態應將客戶區上緣回復為 original_top。"""
    assert compute_nccalcsize_top(
        original_top=100,
        original_bottom=900,
        calc_bottom=887,
        is_maximized=False,
    ) == 100


def test_compute_nccalcsize_top_maximized_insets_by_frame():
    """最大化狀態應依底部邊框厚度內縮頂緣，避免頂欄被裁切或覆蓋工作列。"""
    # 200% DPI 實測：視窗外框外推 13px（top=-13, bottom=1749, calc_bottom=1736）
    assert compute_nccalcsize_top(
        original_top=-13,
        original_bottom=1749,
        calc_bottom=1736,
        is_maximized=True,
    ) == 0


def test_compute_nccalcsize_top_maximized_uses_fallback_when_zero():
    """若 DefSubclassProc 未內縮底部，應改用 fallback_frame_y 保護頂緣。"""
    assert compute_nccalcsize_top(
        original_top=-8,
        original_bottom=1040,
        calc_bottom=1040,
        is_maximized=True,
        fallback_frame_y=8,
    ) == 0


def test_pack_screen_lparam_supports_negative_multimonitor_coords():
    """多螢幕負座標打包為 MAKELPARAM 後，低／高 16 位元皆應保留二補數。"""
    packed = _pack_screen_lparam(-200, -50)
    low = packed & 0xFFFF
    high = (packed >> 16) & 0xFFFF
    # 轉回有號 16 位元驗證
    signed_x = low - 0x10000 if low >= 0x8000 else low
    signed_y = high - 0x10000 if high >= 0x8000 else high
    assert (signed_x, signed_y) == (-200, -50)


def test_set_app_user_model_id_succeeds_on_windows():
    """Windows 上設定 AppUserModelID 應成功回傳 True；空白 ID 應回傳 False。"""
    assert set_app_user_model_id("") is False
    assert set_app_user_model_id(APP_USER_MODEL_ID) is True


def test_window_controls_delegates_to_attached_win32_controller():
    """掛載 Win32WindowController 時，WindowControls 應委派原生拖曳／縮放／最大化。"""
    fake_win32 = MagicMock(spec=Win32WindowController)
    fake_win32.is_attached = True
    fake_win32.is_maximized.return_value = True
    fake_win32.toggle_maximize.return_value = False
    fake_win32.start_drag.return_value = True
    fake_win32.start_resize.return_value = True

    controls = WindowControls(default_size=(1280, 800), win32_ctrl=fake_win32)
    assert controls.has_native_drag() is True
    assert controls.is_maximized() is True
    assert controls.toggle_maximize(0, 0, 1920, 1040) is False
    assert controls.start_drag() is True
    assert controls.start_resize("top") is True
    assert controls.start_resize(123) is False  # 非字串參數防禦
    assert controls.viewport_ready(1920, 1040) is False  # 原生模式無需外框補償

    fake_win32.toggle_maximize.assert_called_once_with()
    fake_win32.start_drag.assert_called_once_with()
    fake_win32.start_resize.assert_called_once_with("top")


def test_window_controls_fallback_without_win32():
    """未掛載 Win32 控制器時（非 Windows），應安全退回工作區模擬最大化。"""
    controls = WindowControls(default_size=(1280, 800), work_area=(0, 0, 1920, 1040))
    assert controls.has_native_drag() is False
    assert controls.start_drag() is False
    assert controls.start_resize("top") is False
    assert controls.is_maximized() is True
