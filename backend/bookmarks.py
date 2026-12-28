"""
SC-Viewer 書籤管理模組
======================
負責管理使用者標記的書籤（最愛漫畫）。
書籤以 JSON 格式儲存在專案根目錄的 bookmarks.json 中。

書籤儲存的是漫畫 ID（base64 編碼的相對路徑），而非完整路徑，
這樣即使漫畫資料夾被移動到不同磁碟，只要相對結構不變，書籤仍然有效。
"""

import json
import os
import threading
from pathlib import Path
from typing import Optional

from .paths import CONFIG_DIR
from .utils import atomic_write_json, safe_print as _safe_print

USER_CONFIG_DIR = CONFIG_DIR
BOOKMARKS_FILE = USER_CONFIG_DIR / "bookmarks.json"


class BookmarkManager:
    """管理漫畫書籤的新增、移除、查詢與切換（執行緒安全 + 原子寫入）"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._bookmarks: set[str] = set()  # 使用 set 確保 O(1) 查詢
        USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.load()

    # ------------------------------------------------------------------
    # 讀取書籤檔
    # ------------------------------------------------------------------
    def load(self) -> set[str]:
        """從 bookmarks.json 載入書籤清單"""
        with self._lock:
            if BOOKMARKS_FILE.exists():
                try:
                    with open(BOOKMARKS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    self._bookmarks = set(data.get("ids", []))
                except (json.JSONDecodeError, OSError, TypeError):
                    self._bookmarks = set()
            else:
                self._bookmarks = set()
                self.save()  # 建立空的書籤檔
            return self._bookmarks

    # ------------------------------------------------------------------
    # 寫入書籤檔
    # ------------------------------------------------------------------
    def save(self) -> bool:
        """將書籤清單原子寫回 bookmarks.json；寫入失敗回傳 False（呼叫方必須檢查）"""
        with self._lock:
            try:
                atomic_write_json(BOOKMARKS_FILE, {"ids": sorted(self._bookmarks)})
                return True
            except OSError as e:
                _safe_print(f"[bookmark] write failed: {e}")
                return False

    # ------------------------------------------------------------------
    # 書籤操作
    # ------------------------------------------------------------------
    def is_bookmarked(self, manga_id: str) -> bool:
        """檢查指定漫畫是否已加入書籤"""
        with self._lock:
            return manga_id in self._bookmarks

    def add(self, manga_id: str) -> bool:
        """將漫畫加入書籤；儲存失敗時回滾記憶體狀態並回傳 False"""
        with self._lock:
            self._bookmarks.add(manga_id)
            if self.save():
                return True
            self._bookmarks.discard(manga_id)
            return False

    def remove(self, manga_id: str) -> bool:
        """將漫畫從書籤移除；儲存失敗時回滾記憶體狀態並回傳 False"""
        with self._lock:
            existed = manga_id in self._bookmarks
            self._bookmarks.discard(manga_id)
            if self.save():
                return True
            if existed:
                self._bookmarks.add(manga_id)
            return False

    def toggle(self, manga_id: str) -> Optional[bool]:
        """
        切換書籤狀態：已書籤→移除，未書籤→加入
        :return: 切換後是否為已書籤狀態；儲存失敗回傳 None（狀態已回滾）
        """
        with self._lock:
            if self.is_bookmarked(manga_id):
                return False if self.remove(manga_id) else None
            return True if self.add(manga_id) else None

    def get_all(self) -> set[str]:
        """取得所有已書籤的漫畫 ID"""
        with self._lock:
            return self._bookmarks.copy()

    def reset(self) -> bool:
        """
        清空所有書籤並寫回磁碟。
        寫入失敗時回滾記憶體狀態並回傳 False。
        """
        with self._lock:
            previous = self._bookmarks.copy()
            self._bookmarks = set()
            if self.save():
                return True
            self._bookmarks = previous
            return False