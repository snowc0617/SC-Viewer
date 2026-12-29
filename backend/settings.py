"""
SC-Viewer 設定管理模組
======================
負責讀取與寫入使用者設定（主題、根目錄、排序方式等）。
設定以 JSON 格式儲存在專案根目錄的 settings.json 中。
"""

import json
import locale
import os
import threading
from pathlib import Path
from typing import Any, Optional

from .paths import CONFIG_DIR
from .utils import atomic_write_json, safe_print as _safe_print


def _detect_os_lang() -> str:
    """從作業系統 locale 或標準環境變數偵測預設語言（相容 Python 3.13+ 與 Linux Docker）。"""
    candidates: list[str] = []
    for env_key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(env_key, "").strip()
        if val:
            candidates.append(val)
    try:
        loc = locale.getlocale()[0]
        if loc:
            candidates.append(loc)
    except Exception:
        pass

    for raw in candidates:
        norm = raw.split(".", 1)[0].replace("-", "_").lower()
        if norm.startswith(("zh_tw", "zh_hk", "zh_mo", "zh_hant")):
            return "zh-TW"
        if norm.startswith(("zh_cn", "zh_sg", "zh_hans")):
            return "zh-CN"
        if norm.startswith("zh"):
            return "zh-TW"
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
    "lang": _detected_lang,      # 語言：zh-TW / zh-CN / en（啟動時自動偵測 OS locale）
}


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
            if SETTINGS_FILE.exists():
                try:
                    with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                    # 合併：保留所有預設鍵，僅覆蓋已存在的鍵
                    self._settings = {**DEFAULT_SETTINGS, **loaded}
                except (json.JSONDecodeError, OSError):
                    # 設定檔損毀時退回預設值
                    self._settings = DEFAULT_SETTINGS.copy()
            else:
                self._settings = DEFAULT_SETTINGS.copy()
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
            return self._settings.copy()

    def reset(self) -> bool:
        """
        將設定重設為初始預設值並寫回磁碟。
        寫入失敗時回滾記憶體狀態並回傳 False。
        """
        with self._lock:
            previous = self._settings.copy()
            self._settings = DEFAULT_SETTINGS.copy()
            if self.save():
                return True
            self._settings = previous
            return False