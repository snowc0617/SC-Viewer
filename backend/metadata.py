"""
SC-Viewer 漫畫中繼資料管理模組
==============================
負責管理漫畫簡介（summary）與刮削來源紀錄（source / source_id / source_url / scraped_at）。
持久化於 user_config/metadata.json，採執行緒安全 RLock 與原子寫入，
絕不修改使用者原始漫畫檔案或壓縮檔。
"""

import json
import threading
from datetime import datetime, timezone
from typing import Any, Optional

from .paths import CONFIG_DIR
from .utils import atomic_write_json, safe_print as _safe_print

USER_CONFIG_DIR = CONFIG_DIR
METADATA_FILE = USER_CONFIG_DIR / "metadata.json"

_EMPTY_RECORD: dict[str, str] = {
    "summary": "",
    "source": "",
    "source_id": "",
    "source_url": "",
    "scraped_at": "",
}

_ALLOWED_FIELDS = ("summary", "source", "source_id", "source_url", "scraped_at")


def _normalize_record(raw: Any) -> dict[str, str]:
    """將輸入字典正規化為標準中繼資料記錄結構（缺失欄位補空字串）。"""
    if not isinstance(raw, dict):
        return dict(_EMPTY_RECORD)
    return {
        key: str(raw.get(key) or "").strip() if key != "summary" else str(raw.get(key) or "").strip()
        for key in _ALLOWED_FIELDS
    }


def _is_empty_record(rec: dict[str, str]) -> bool:
    """檢查記錄是否所有欄位皆為空（用於清理空條目）。"""
    return not any(rec.get(k) for k in _ALLOWED_FIELDS)


class MetadataManager:
    """管理漫畫簡介與刮削中繼資料的 JSON 持久化（執行緒安全 + 原子寫入 + 失敗回滾）"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[str, dict[str, str]] = {}
        USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.load()

    # ------------------------------------------------------------------
    # 載入 / 儲存
    # ------------------------------------------------------------------
    def load(self) -> None:
        """從 user_config/metadata.json 載入中繼資料"""
        with self._lock:
            if METADATA_FILE.exists():
                try:
                    with open(METADATA_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    raw_items = data.get("items", {}) if isinstance(data, dict) else {}
                    cleaned: dict[str, dict[str, str]] = {}
                    if isinstance(raw_items, dict):
                        for mid, rec in raw_items.items():
                            if not isinstance(mid, str) or not mid:
                                continue
                            norm = _normalize_record(rec)
                            if not _is_empty_record(norm):
                                cleaned[mid] = norm
                    self._items = cleaned
                except (json.JSONDecodeError, OSError, TypeError):
                    self._items = {}
            else:
                self._items = {}

    def save(self) -> bool:
        """將目前中繼資料原子寫回 metadata.json；失敗回傳 False（呼叫方須檢查）"""
        with self._lock:
            try:
                USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
                atomic_write_json(METADATA_FILE, {"items": self._items})
                return True
            except OSError as e:
                _safe_print(f"[metadata] write failed: {e}")
                return False

    # ------------------------------------------------------------------
    # 查詢
    # ------------------------------------------------------------------
    def get(self, manga_id: str) -> dict[str, str]:
        """取得指定漫畫的中繼資料複本（若無則回傳空結構）"""
        with self._lock:
            rec = self._items.get(manga_id)
            return dict(rec) if rec is not None else dict(_EMPTY_RECORD)

    def get_summary(self, manga_id: str) -> str:
        """快速取得指定漫畫的簡介文字（供主搜尋框過濾使用）"""
        with self._lock:
            rec = self._items.get(manga_id)
            return rec["summary"] if rec is not None else ""

    def is_scraped(self, manga_id: str) -> bool:
        """檢查指定漫畫是否已有刮削紀錄（scraped_at 非空）"""
        with self._lock:
            rec = self._items.get(manga_id)
            return bool(rec and rec.get("scraped_at"))

    def has_summary(self, manga_id: str) -> bool:
        """檢查指定漫畫是否已有簡介內容"""
        with self._lock:
            rec = self._items.get(manga_id)
            return bool(rec and rec.get("summary"))

    # ------------------------------------------------------------------
    # 寫入 / 更新 / 刪除 / 遷移 / 重置
    # ------------------------------------------------------------------
    def _apply_updates_locked(self, manga_id: str, updates: dict[str, Any]) -> None:
        """在鎖內更新記憶體條目（僅套用合法欄位；若全空則移除條目）"""
        current = dict(self._items.get(manga_id, _EMPTY_RECORD))
        for key in _ALLOWED_FIELDS:
            if key in updates and updates[key] is not None:
                current[key] = str(updates[key]).strip()
        if _is_empty_record(current):
            self._items.pop(manga_id, None)
        else:
            self._items[manga_id] = current

    def set_summary(self, manga_id: str, summary: str) -> bool:
        """
        手動設定或清空指定漫畫的簡介並立即寫盤；
        寫入失敗時回滾記憶體狀態並回傳 False。
        """
        with self._lock:
            had_entry = manga_id in self._items
            previous = dict(self._items[manga_id]) if had_entry else None
            cleaned = summary.strip()
            updates: dict[str, Any] = {"summary": cleaned}
            if cleaned and not (previous and previous.get("source")):
                updates["source"] = "manual"
            self._apply_updates_locked(manga_id, updates)
            if self.save():
                return True
            if had_entry and previous is not None:
                self._items[manga_id] = previous
            else:
                self._items.pop(manga_id, None)
            return False

    def set_metadata(
        self,
        manga_id: str,
        updates: dict[str, Any],
        *,
        mark_scraped: bool = False,
    ) -> bool:
        """
        更新指定漫畫的中繼資料並立即寫盤；失敗時回滾並回傳 False。
        :param mark_scraped: True 且未提供 scraped_at 時自動填入 UTC ISO 時間戳
        """
        payload = dict(updates)
        if mark_scraped and not payload.get("scraped_at"):
            payload["scraped_at"] = datetime.now(timezone.utc).isoformat()

        with self._lock:
            had_entry = manga_id in self._items
            previous = dict(self._items[manga_id]) if had_entry else None
            self._apply_updates_locked(manga_id, payload)
            if self.save():
                return True
            if had_entry and previous is not None:
                self._items[manga_id] = previous
            else:
                self._items.pop(manga_id, None)
            return False

    def batch_set_metadata(
        self,
        manga_id: str,
        updates: dict[str, Any],
        *,
        mark_scraped: bool = False,
    ) -> None:
        """
        僅更新記憶體中的中繼資料（不立即寫盤），供批次刮削累積後呼叫 save() 一次落盤。
        """
        payload = dict(updates)
        if mark_scraped and not payload.get("scraped_at"):
            payload["scraped_at"] = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._apply_updates_locked(manga_id, payload)

    def remove(self, manga_id: str) -> bool:
        """刪除指定漫畫的中繼資料；不存在視為無操作並回傳 True，寫盤失敗回滾"""
        with self._lock:
            if manga_id not in self._items:
                return True
            previous = dict(self._items[manga_id])
            del self._items[manga_id]
            if self.save():
                return True
            self._items[manga_id] = previous
            return False

    def migrate(self, old_id: str, new_id: str) -> bool:
        """漫畫重新命名後將中繼資料由舊 ID 遷移至新 ID；寫盤失敗時回滾"""
        if old_id == new_id:
            return True
        with self._lock:
            if old_id not in self._items:
                return True
            prev_old = dict(self._items[old_id])
            had_new = new_id in self._items
            prev_new = dict(self._items[new_id]) if had_new else None

            self._items[new_id] = prev_old
            del self._items[old_id]
            if self.save():
                return True

            self._items[old_id] = prev_old
            if had_new and prev_new is not None:
                self._items[new_id] = prev_new
            else:
                self._items.pop(new_id, None)
            return False

    def reset(self) -> bool:
        """清空所有漫畫中繼資料並寫回磁碟；寫入失敗回滾並回傳 False"""
        with self._lock:
            previous = {k: dict(v) for k, v in self._items.items()}
            self._items = {}
            if self.save():
                _safe_print("[metadata] reset all entries")
                return True
            self._items = previous
            return False
