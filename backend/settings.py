"""
SC-Viewer 設定管理模組
======================
負責讀取與寫入使用者設定（主題、根目錄、排序方式等）。
設定以 JSON 格式儲存在專案根目錄的 settings.json 中。
"""

import copy
import ctypes
import json
import locale
import os
import sys
import threading
from pathlib import Path
from typing import Any, Optional

from .paths import CONFIG_DIR
from .utils import atomic_write_json, safe_print as _safe_print

# Windows 使用者介面語言 LCID 對應表（GetUserDefaultUILanguage 回傳值）
_WIN32_ZH_TW_LCIDS = frozenset({
    0x0404,  # zh-TW（台灣）
    0x0C04,  # zh-HK（香港）
    0x1404,  # zh-MO（澳門）
    0x7C04,  # zh-Hant（繁體中文中性語系）
})
_WIN32_ZH_CN_LCIDS = frozenset({
    0x0804,  # zh-CN（中國大陸）
    0x1004,  # zh-SG（新加坡）
    0x7804,  # zh-Hans（簡體中文中性語系）
})
_WIN32_PRIMARY_LANG_MASK = 0x03FF
_WIN32_LANG_CHINESE = 0x0004


def _parse_locale_string(raw: str) -> str:
    """
    將 POSIX locale 字串或 Windows 長名稱 locale 字串解析為支援的語言代碼
    （zh-TW / zh-CN / en）。
    """
    if not raw or not isinstance(raw, str):
        return "en"

    base = raw.split(".", 1)[0].split("@", 1)[0].strip().lower()
    if not base:
        return "en"

    norm = base.replace("-", "_")

    # 標準 POSIX / BCP-47 語系代碼
    if norm.startswith(("zh_tw", "zh_hk", "zh_mo", "zh_hant")):
        return "zh-TW"
    if norm.startswith(("zh_cn", "zh_sg", "zh_hans")):
        return "zh-CN"
    if norm == "zh" or norm.startswith("zh_"):
        return "zh-TW"

    # Windows 長名稱 locale（Python 3.13+ locale.getlocale() 回傳格式，例如
    # "Chinese (Traditional)_Taiwan"、"Chinese (Simplified)_China"、
    # "Chinese_People's Republic of China" 等）
    if norm.startswith("chinese"):
        if "simplified" in norm:
            return "zh-CN"
        if "traditional" in norm:
            return "zh-TW"
        if norm.startswith((
            "chinese_taiwan",
            "chinese_hong kong",
            "chinese_hong_kong",
            "chinese_macao",
            "chinese_macau",
        )):
            return "zh-TW"
        if norm.startswith((
            "chinese_china",
            "chinese_people",
            "chinese_singapore",
        )):
            return "zh-CN"
        return "zh-TW"

    return "en"


def _detect_win32_ui_lang() -> Optional[str]:
    """
    在 Windows 平台透過 Win32 API GetUserDefaultUILanguage() 取得使用者介面語言。
    若非 Windows 平台、呼叫失敗或回傳無效值，回傳 None 以交由後續回退機制處理。
    """
    if sys.platform != "win32":
        return None
    try:
        lcid = int(ctypes.windll.kernel32.GetUserDefaultUILanguage())
    except Exception:
        return None

    if lcid <= 0:
        return None
    if lcid in _WIN32_ZH_TW_LCIDS:
        return "zh-TW"
    if lcid in _WIN32_ZH_CN_LCIDS:
        return "zh-CN"
    if (lcid & _WIN32_PRIMARY_LANG_MASK) == _WIN32_LANG_CHINESE:
        return "zh-TW"
    return "en"


def _detect_os_lang() -> str:
    """
    從環境變數、Windows UI 語言 API 或作業系統 locale 偵測預設語言
    （相容 Windows Python 3.13+ 與 Linux / Docker 環境）。
    """
    # 1. 優先採用 POSIX 標準語言環境變數（LC_ALL > LC_MESSAGES > LANG）
    for env_key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return _parse_locale_string(val)

    # 2. Windows 平台在無環境變數時，優先以 Win32 GetUserDefaultUILanguage() 判斷
    win32_lang = _detect_win32_ui_lang()
    if win32_lang is not None:
        return win32_lang

    # 3. 回退至 Python locale.getlocale()（同時相容短代碼與 Windows 長名稱）
    try:
        loc = locale.getlocale()[0]
        if loc:
            return _parse_locale_string(loc)
    except Exception:
        pass

    return "en"


_detected_lang = _detect_os_lang()

# 專案基準目錄（開發環境為專案根，編譯後為 exe 同層）
USER_CONFIG_DIR = CONFIG_DIR
SETTINGS_FILE = USER_CONFIG_DIR / "settings.json"

# 預設設定值
DEFAULT_SETTINGS: dict[str, Any] = {
    "theme": "dark",              # 主題：dark, light, sepia, midnight, obsidian, prism
    "root_folder": None,          # 漫畫總資料夾路徑（None 表示尚未選取）
    "sort": "name",               # 排序欄位：name, date_modified, file_count, random
    "order": "asc",               # 排序方向：asc, desc
    "per_page": 28,               # 每頁顯示漫畫數量
    "last_page": 1,               # 上次瀏覽的頁碼
    "lang": _detected_lang,       # 語言：zh-TW / zh-CN / en（啟動時自動偵測 OS locale）
    # 同人誌中繼資料刮削設定
    "scraper_sources": ["local", "dlsite", "bangumi", "ehentai"],  # 啟用來源與優先順序
    "scraper_delay_sec": 3.0,                           # 批次請求間隔秒數（1.0 ~ 10.0）
    "scraper_proxy": "",                                # 選填 HTTP/HTTPS 代理 URL，留空直連
    "scraper_ehtag_namespaces": [                       # E-Hentai 匯入命名空間白名單
        "female", "male", "mixed", "parody", "character", "artist", "group",
    ],
    # 漫畫閱讀器偏好設定
    "reader_double_first_single": True,                 # 雙頁模式首頁半邊顯示（True=單頁起手，False=雙頁起手）
    "reader_double_direction": "rtl",                   # 雙頁模式閱讀方向：rtl（右至左，日漫）/ ltr（左至右）
    "reader_page_turn_anim": True,                      # 雙頁模式 3D 翻頁動畫開關
    "reader_single_page_anim": True,                    # 單頁模式微景深呼吸切換動畫開關
    "reader_spine_shadow": True,                        # 雙頁模式中央書脊陰影（中央黑線）顯示開關
    "reader_image_quality": "original",                 # 閱讀器圖片畫質：original / high / balanced / saver
}


def _build_default_settings() -> dict[str, Any]:
    """建立全新預設設定副本，並重新偵測作業系統預設語言。"""
    defaults = copy.deepcopy(DEFAULT_SETTINGS)
    defaults["lang"] = _detect_os_lang()
    return defaults


class SettingsManager:
    """管理 SC-Viewer 使用者設定的讀寫（執行緒安全 + 原子寫入）"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._settings: dict[str, Any] = {}
        self.load()

    # ------------------------------------------------------------------
    # 讀取設定檔
    # ------------------------------------------------------------------
    def load(self) -> dict[str, Any]:
        """從 user_config/settings.json 載入設定，若檔案不存在則使用預設值"""
        with self._lock:
            USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            defaults = _build_default_settings()
            if SETTINGS_FILE.exists():
                try:
                    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                    # 合併：保留所有預設鍵，僅覆蓋已存在的鍵
                    self._settings = {**defaults, **loaded}
                except (json.JSONDecodeError, OSError):
                    # 設定檔損毀時退回預設值
                    self._settings = defaults
            else:
                self._settings = defaults
                self.save()  # 建立初始設定檔
            return self._settings

    # ------------------------------------------------------------------
    # 寫入設定檔
    # ------------------------------------------------------------------
    def save(self) -> bool:
        """將目前設定原子寫回 settings.json；寫入失敗回傳 False（呼叫方必須檢查）"""
        with self._lock:
            try:
                atomic_write_json(SETTINGS_FILE, self._settings, dump_fn=json.dump)
                return True
            except OSError as e:
                _safe_print(f"[settings] write failed: {e}")
                return False

    # ------------------------------------------------------------------
    # 取得 / 設定單一項目
    # ------------------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        """取得指定設定值"""
        with self._lock:
            return self._settings.get(key, default)

    def set(self, key: str, value: Any) -> bool:
        """更新指定設定值並立即存檔；儲存失敗時回滾記憶體狀態並回傳 False"""
        with self._lock:
            had_key = key in self._settings
            previous = self._settings.get(key)
            self._settings[key] = value
            if self.save():
                return True
            if had_key:
                self._settings[key] = previous
            else:
                self._settings.pop(key, None)
            return False

    def set_bulk(self, updates: dict[str, Any]) -> bool:
        """批次更新設定值並存檔；儲存失敗時回滾記憶體狀態並回傳 False"""
        with self._lock:
            previous = self._settings.copy()
            self._settings.update(updates)
            if self.save():
                return True
            self._settings = previous
            return False

    def get_all(self) -> dict[str, Any]:
        """取得完整設定字典（用於 API 回應）"""
        with self._lock:
            return copy.deepcopy(self._settings)

    def reset(self) -> bool:
        """
        將設定重設為初始預設值（並重新偵測 OS 語言）並寫回磁碟。
        寫入失敗時回滾記憶體狀態並回傳 False。
        """
        with self._lock:
            previous = self._settings.copy()
            self._settings = _build_default_settings()
            if self.save():
                return True
            self._settings = previous
            return False
