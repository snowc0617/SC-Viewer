"""
SC-Viewer 路徑定位與執行模式模組
================================
統一解析「專案基準目錄」、設定/快取/漫畫目錄與執行模式，同時相容於：
- 一般開發環境（直接執行 python run.py，以原始碼位置為基準）
- Nuitka standalone 編譯後的 .exe（資源與 .exe 同層目錄為基準）
- Linux NAS / Docker 無頭伺服器環境（透過 SCVIEWER_* 環境變數指定目錄與模式）

背景：
原本各模組各自以 `Path(__file__).resolve().parent.parent` 計算專案根目錄。
編譯成 exe 後，`__file__` 會指向編譯產物內部的位置，導致
frontend/、logo/、icon/、user_config/、.thumb_cache/ 全部定位錯誤而閃退。
因此集中於此模組解析（遵守 DRY），所有模組一律改用 get_base_dir() 與對應常數。
"""

import os
import sys
from pathlib import Path
from typing import Optional

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


def _env_path(name: str) -> Optional[Path]:
    """讀取環境變數並解析為絕對路徑；未設定或空字串回傳 None。"""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    return Path(raw).expanduser().resolve()


def _parse_bool_env(name: str) -> Optional[bool]:
    """解析布林環境變數；未設定或無法辨識時回傳 None。"""
    raw = os.environ.get(name, "").strip().lower()
    if raw in _TRUE_VALUES:
        return True
    if raw in _FALSE_VALUES:
        return False
    return None


def is_frozen() -> bool:
    """
    判斷目前是否執行於編譯後（凍結）環境。

    - Nuitka：編譯後會在每個模組命名空間注入 __compiled__，
      因本模組亦被一同編譯，故 "__compiled__" in globals() 可靠。
    - PyInstaller / cx_Freeze：會設定 sys.frozen（防禦性一併偵測）。
    """
    return bool(getattr(sys, "frozen", False)) or ("__compiled__" in globals())


def get_base_dir() -> Path:
    """
    回傳專案基準目錄（所有資源與預設資料檔案的根）。

    編譯環境：可執行檔（.exe）所在目錄。Nuitka standalone 會把
        --include-data-dir 指定的資源複製到與 .exe 同層，
        故以 sys.executable 的上層目錄為基準最穩定。
    開發環境：本檔案（backend/paths.py）的上兩層，即專案根目錄。
    """
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_config_dir() -> Path:
    """回傳持久化設定目錄（可由 SCVIEWER_CONFIG_DIR 覆寫）。"""
    override = _env_path("SCVIEWER_CONFIG_DIR")
    return override if override is not None else get_base_dir() / "user_config"


def get_cache_dir() -> Path:
    """回傳縮圖快取目錄（可由 SCVIEWER_CACHE_DIR 覆寫）。"""
    override = _env_path("SCVIEWER_CACHE_DIR")
    return override if override is not None else get_base_dir() / ".thumb_cache"


def get_custom_covers_dir() -> Path:
    """回傳自訂封面持久化目錄（位於設定目錄內，避免清快取誤刪）。"""
    return get_config_dir() / "custom_covers"


def get_legacy_custom_covers_dir() -> Path:
    """回傳舊版自訂封面目錄（位於快取目錄內，供遷移相容使用）。"""
    return get_cache_dir() / "custom_covers"


def get_manga_dir() -> Optional[Path]:
    """回傳伺服器指定的漫畫根目錄（SCVIEWER_MANGA_DIR），未設定回傳 None。"""
    return _env_path("SCVIEWER_MANGA_DIR")


def is_headless() -> bool:
    """
    判斷目前是否為無頭（Headless / 純 Web 伺服器）模式：
    - 若明確設定 SCVIEWER_HEADLESS，優先採用其布林值。
    - Windows / macOS 預設為 False（桌面模式）。
    - Linux 若同時缺少 DISPLAY 與 WAYLAND_DISPLAY，視為無頭環境（True）。
    """
    override = _parse_bool_env("SCVIEWER_HEADLESS")
    if override is not None:
        return override
    if sys.platform in ("win32", "darwin"):
        return False
    has_display = bool(
        os.environ.get("DISPLAY", "").strip()
        or os.environ.get("WAYLAND_DISPLAY", "").strip()
    )
    return not has_display


def is_manga_dir_locked() -> bool:
    """
    判斷是否鎖定漫畫根目錄（禁止前端切換目錄）。
    僅在同時設定 SCVIEWER_MANGA_DIR 與 SCVIEWER_LOCK_MANGA_DIR=1/true 時為 True。
    """
    return (
        get_manga_dir() is not None
        and _parse_bool_env("SCVIEWER_LOCK_MANGA_DIR") is True
    )


def is_read_only() -> bool:
    """
    判斷是否啟用唯讀模式（SCVIEWER_READ_ONLY=1/true）。
    啟用後禁止修改／重新命名／刪除漫畫檔案（書籤、標籤等個人資料仍可正常操作）。
    """
    return _parse_bool_env("SCVIEWER_READ_ONLY") is True


def get_cors_origins() -> list[str]:
    """
    取得允許的 CORS 來源清單：
    - 僅在使用者明確設定 SCVIEWER_CORS_ORIGINS（逗號分隔）時開放指定來源
    - 無論桌面模式或無頭／認證模式，預設皆回傳空清單（僅允許同源請求），
      避免本機瀏覽外部惡意網頁時被跨站存取 localhost API
    """
    raw = os.environ.get("SCVIEWER_CORS_ORIGINS", "").strip()
    if raw:
        return [origin.strip() for origin in raw.split(",") if origin.strip()]
    return []


def get_trusted_proxies() -> list[str]:
    """
    取得受信任的反向代理來源清單（SCVIEWER_TRUSTED_PROXIES，逗號分隔 IP / CIDR / *）。
    未設定時回傳空清單（不信任 X-Forwarded-For，防範偽造來源 IP 繞過登入限流）。
    """
    raw = os.environ.get("SCVIEWER_TRUSTED_PROXIES", "").strip()
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def get_port(default: int = 8765) -> int:
    """安全解析伺服器埠號（SCVIEWER_PORT）；空字串或無效值回退至預設值。"""
    raw = os.environ.get("SCVIEWER_PORT", "").strip()
    if not raw:
        return default
    try:
        port = int(raw)
        return port if 1 <= port <= 65535 else default
    except ValueError:
        return default


def get_page_thumb_max_mb() -> int:
    """
    取得頁面縮圖磁碟 LRU 高水位上限（MB），預設 200MB，下限 10MB。
    可由 SCVIEWER_PAGE_THUMB_MAX_MB 覆寫。
    """
    raw = os.environ.get("SCVIEWER_PAGE_THUMB_MAX_MB", "").strip()
    if not raw:
        return 200
    try:
        return max(10, int(raw))
    except ValueError:
        return 200


def get_cache_prune_interval_sec() -> int:
    """
    取得背景定期清理頁面縮圖的間隔秒數，預設 1800 秒（30 分鐘）。
    設為 0 可停用背景定期清理。可由 SCVIEWER_CACHE_PRUNE_INTERVAL_SEC 覆寫。
    """
    raw = os.environ.get("SCVIEWER_CACHE_PRUNE_INTERVAL_SEC", "").strip()
    if not raw:
        return 1800
    try:
        return max(0, int(raw))
    except ValueError:
        return 1800


def get_auto_scan_interval_min() -> int:
    """
    取得背景定時增量掃描的間隔分鐘數，預設 0（停用）。
    設為正整數時啟用（最小 1 分鐘），適用於 NAS 外部工具新增漫畫時自動同步。
    可由 SCVIEWER_AUTO_SCAN_INTERVAL_MIN 覆寫。
    """
    raw = os.environ.get("SCVIEWER_AUTO_SCAN_INTERVAL_MIN", "").strip()
    if not raw:
        return 0
    try:
        val = int(raw)
        return val if val > 0 else 0
    except ValueError:
        return 0


# 匯入時計算一次預設常數（供各管理器維持原變數名稱並相容測試 monkeypatch）
BASE_DIR = get_base_dir()
CONFIG_DIR = get_config_dir()
CACHE_DIR = get_cache_dir()
