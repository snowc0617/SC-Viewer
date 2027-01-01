"""
SC-Viewer 標籤管理模組
=====================
負責管理使用者自訂標籤定義與漫畫標記對應。
採用雙檔案架構：

1. tag_definitions.json — 使用者定義的標籤及其設定（使用者可導出、遷移）
   格式：{"tags": [{"id": "...", "name": "標籤名稱", "color": "#hex"}]}

2. manga_tags.json — 漫畫 ID 與標籤的標記對應（與漫畫檔案綁定，不可導出）
   格式：{"mappings": {"manga_id": ["tag_id_1", "tag_id_2"]}}
"""

import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from .paths import CONFIG_DIR
from .utils import atomic_write_json, safe_print as _safe_print

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
DEFAULT_TAG_COLOR = "#6366f1"


def is_valid_hex_color(color: object) -> bool:
    """驗證標籤色碼是否為合法 6 位 #RRGGBB 格式。"""
    return isinstance(color, str) and bool(HEX_COLOR_RE.match(color))

USER_CONFIG_DIR = CONFIG_DIR
TAG_DEFINITIONS_FILE = USER_CONFIG_DIR / "tag_definitions.json"
MANGA_TAGS_FILE = USER_CONFIG_DIR / "manga_tags.json"


class TagManager:
    """管理使用者自訂標籤定義與漫畫標記對應（執行緒安全 + 原子寫入）"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._definitions: list[dict] = []   # 標籤定義列表 [{id, name, color}]
        self._mappings: dict[str, list[str]] = {}  # manga_id → [tag_id, ...]
        self._unsaved_auto_def_ids: list[str] = []  # 掃描批次新增但尚未寫盤的自動標籤 ID
        USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.load()

    # ------------------------------------------------------------------
    # 讀取 / 寫入標籤定義檔
    # ------------------------------------------------------------------
    def load(self) -> None:
        """從 tag_definitions.json 與 manga_tags.json 載入資料"""
        with self._lock:
            if TAG_DEFINITIONS_FILE.exists():
                try:
                    with open(TAG_DEFINITIONS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    self._definitions = data.get("tags", [])
                except (json.JSONDecodeError, OSError, TypeError):
                    self._definitions = []
            else:
                self._definitions = []

            if MANGA_TAGS_FILE.exists():
                try:
                    with open(MANGA_TAGS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    self._mappings = data.get("mappings", {})
                except (json.JSONDecodeError, OSError, TypeError):
                    self._mappings = {}
            else:
                self._mappings = {}

    def _save_definitions(self) -> bool:
        """將標籤定義原子寫回 tag_definitions.json"""
        with self._lock:
            try:
                atomic_write_json(TAG_DEFINITIONS_FILE, {"tags": self._definitions})
                return True
            except OSError as e:
                _safe_print(f"[tags] definitions write failed: {e}")
                return False

    def _save_mappings(self) -> bool:
        """將漫畫標記對應原子寫回 manga_tags.json"""
        with self._lock:
            try:
                atomic_write_json(MANGA_TAGS_FILE, {"mappings": self._mappings})
                return True
            except OSError as e:
                _safe_print(f"[tags] mappings write failed: {e}")
                return False

    # ------------------------------------------------------------------
    # 標籤定義 CRUD
    # ------------------------------------------------------------------
    def get_all_definitions(self) -> list[dict]:
        """取得所有標籤定義（含自動標籤）"""
        with self._lock:
            return list(self._definitions)

    def get_all_user_definitions(self) -> list[dict]:
        """取得使用者自訂標籤定義（不含自動標籤）"""
        with self._lock:
            return [t for t in self._definitions if not t.get("is_auto")]

    def ensure_auto_definition(self, name: str) -> Optional[str]:
        """
        確保自動標籤定義存在（若已存在則跳過，不存在則建立並立即存檔）。
        供單筆操作（如重新命名漫畫）呼叫；批次掃描請改用 batch_ensure_auto_definition()。
        :return: tag_id，失敗回傳 None
        """
        tag = self.add_definition(name, is_auto=True)
        return tag["id"] if tag else None

    def batch_ensure_definition(
        self,
        name: str,
        color: str = "#6366f1",
        is_auto: bool = False,
    ) -> Optional[str]:
        """
        確保標籤定義存在（僅更新記憶體，不立即寫盤）。
        供掃描器或批次刮削累積全部新標籤後由 save_definitions() 一次寫入 tag_definitions.json，
        避免大量建立標籤時重複覆寫 JSON。
        :return: tag_id
        """
        cleaned = name.strip()
        if not cleaned:
            return None
        lower = cleaned.lower()
        with self._lock:
            for t in self._definitions:
                if t["name"].lower() == lower:
                    return t["id"]

            tag = {
                "id": uuid.uuid4().hex[:8],
                "name": cleaned,
                "color": color,
                "is_auto": is_auto,
            }
            self._definitions.append(tag)
            self._unsaved_auto_def_ids.append(tag["id"])
            return tag["id"]

    def batch_ensure_auto_definition(self, name: str, color: str = "#6366f1") -> Optional[str]:
        """
        確保自動標籤定義存在（僅更新記憶體，不立即寫盤）。
        委派給 batch_ensure_definition(..., is_auto=True)。
        :return: tag_id
        """
        return self.batch_ensure_definition(name, color=color, is_auto=True)

    def save_definitions(self) -> bool:
        """
        將批次新增的自動標籤定義一次寫回 tag_definitions.json（P3 失敗時自動回滾）。
        若本次無新增定義則直接回傳 True，不觸發磁碟寫入。
        """
        with self._lock:
            if not self._unsaved_auto_def_ids:
                return True
            if self._save_definitions():
                self._unsaved_auto_def_ids.clear()
                return True
            # 寫盤失敗：回滾本次尚未落盤的自動標籤定義，避免畫面與磁碟狀態分歧
            rollback_ids = set(self._unsaved_auto_def_ids)
            self._definitions = [t for t in self._definitions if t["id"] not in rollback_ids]
            self._unsaved_auto_def_ids.clear()
            return False

    def get_definition(self, tag_id: str) -> Optional[dict]:
        """依 ID 取得單一標籤定義（不存在回傳 None）。"""
        with self._lock:
            for tag in self._definitions:
                if tag["id"] == tag_id:
                    return dict(tag)
            return None

    def is_auto_tag(self, tag_id: str) -> bool:
        """判斷指定標籤 ID 是否為系統自動解析之標籤。"""
        with self._lock:
            return any(t.get("id") == tag_id and bool(t.get("is_auto")) for t in self._definitions)

    def has_definition_name(self, name: str, exclude_id: Optional[str] = None) -> bool:
        """檢查是否已存在同名標籤定義（不分大小寫；可排除指定 tag_id 供改名檢查）。"""
        norm = name.strip().lower()
        if not norm:
            return False
        with self._lock:
            return any(
                t["id"] != exclude_id and t.get("name", "").strip().lower() == norm
                for t in self._definitions
            )

    def add_definition(self, name: str, color: str = DEFAULT_TAG_COLOR, is_auto: bool = False) -> Optional[dict]:
        """
        新增標籤定義
        :param name: 標籤名稱
        :param color: 標籤顏色（6 位 hex）
        :param is_auto: 是否為自動生成的標籤（不顯示在管理介面）
        :return: 新增的標籤定義 dict，若名稱重複則回傳存在的那一則
        """
        with self._lock:
            # 檢查是否已有同名的標籤定義
            for t in self._definitions:
                if t["name"].lower() == name.strip().lower():
                    return t  # 已存在，直接回傳

            tag = {
                "id": uuid.uuid4().hex[:8],
                "name": name.strip(),
                "color": color,
                "is_auto": is_auto,
            }
            self._definitions.append(tag)
            if self._save_definitions():
                return tag
            self._definitions.pop()
            return None

    def update_definition(self, tag_id: str, name: Optional[str] = None, color: Optional[str] = None) -> bool:
        """
        修改標籤定義；儲存失敗時回滾記憶體狀態並回傳 False
        :param tag_id: 標籤 ID
        :param name: 新名稱（可選）
        :param color: 新顏色（可選）
        :return: 是否成功
        """
        with self._lock:
            for tag in self._definitions:
                if tag["id"] == tag_id:
                    prev_name = tag["name"]
                    prev_color = tag["color"]
                    if name is not None:
                        tag["name"] = name.strip()
                    if color is not None:
                        tag["color"] = color
                    if self._save_definitions():
                        return True
                    tag["name"] = prev_name
                    tag["color"] = prev_color
                    return False
            return False

    def delete_definition(self, tag_id: str) -> bool:
        """
        刪除標籤定義，並一併清除所有漫畫上對該標籤的標記；任一寫盤失敗時回滾記憶體與檔案
        :param tag_id: 標籤 ID
        :return: 是否成功
        """
        with self._lock:
            prev_definitions = [dict(t) for t in self._definitions]
            prev_mappings = {k: list(v) for k, v in self._mappings.items()}

            # 移除定義
            self._definitions = [t for t in self._definitions if t["id"] != tag_id]

            # 從所有漫畫標記中移除該標籤
            for manga_id in list(self._mappings.keys()):
                self._mappings[manga_id] = [tid for tid in self._mappings[manga_id] if tid != tag_id]
                if not self._mappings[manga_id]:
                    del self._mappings[manga_id]

            if not self._save_definitions():
                self._definitions = prev_definitions
                self._mappings = prev_mappings
                return False

            if not self._save_mappings():
                self._definitions = prev_definitions
                self._mappings = prev_mappings
                self._save_definitions()
                return False

            return True

    def localize_user_tags(self, translator: Callable[[str], str]) -> Optional[dict[str, int]]:
        """
        批次將所有使用者自訂標籤（is_auto=False）依 translator 轉換為目標語系名稱：
        - 轉換後為空或名稱未變動 → 計入 unchanged
        - 轉換後與其他存活標籤名稱衝突（不分大小寫）→ 安全合併所有漫畫標記對應
          （保留原順序並去重），移除重複定義並計入 merged
        - 否則就地更名並計入 renamed
        - 嚴守 P3：任一寫盤失敗時完整回滾記憶體與定義檔並回傳 None
        :param translator: 接收原始標籤名稱並回傳轉換後名稱的函式
        :return: {"scanned", "renamed", "merged", "unchanged"}，寫盤失敗回傳 None
        """
        with self._lock:
            prev_definitions = [dict(t) for t in self._definitions]
            prev_mappings = {k: list(v) for k, v in self._mappings.items()}

            scanned = 0
            renamed = 0
            merged = 0
            unchanged = 0
            removed_ids: set[str] = set()

            for tag in self._definitions:
                if tag.get("is_auto"):
                    continue
                scanned += 1
                old_name = tag.get("name", "")
                new_name = (translator(old_name) or "").strip()
                if not new_name or new_name == old_name:
                    unchanged += 1
                    continue

                new_lower = new_name.lower()
                tag_id = tag["id"]
                target = next(
                    (
                        other
                        for other in self._definitions
                        if other["id"] != tag_id
                        and other["id"] not in removed_ids
                        and other.get("name", "").lower() == new_lower
                    ),
                    None,
                )

                if target is not None:
                    target_id = target["id"]
                    for manga_id, tids in list(self._mappings.items()):
                        if tag_id not in tids:
                            continue
                        rebuilt: list[str] = []
                        seen_ids: set[str] = set()
                        for tid in tids:
                            mapped = target_id if tid == tag_id else tid
                            if mapped not in seen_ids:
                                seen_ids.add(mapped)
                                rebuilt.append(mapped)
                        self._mappings[manga_id] = rebuilt
                    removed_ids.add(tag_id)
                    merged += 1
                else:
                    tag["name"] = new_name
                    renamed += 1

            if removed_ids:
                self._definitions = [t for t in self._definitions if t["id"] not in removed_ids]

            if renamed > 0 or merged > 0:
                if not self._save_definitions():
                    self._definitions = prev_definitions
                    self._mappings = prev_mappings
                    return None
                if not self._save_mappings():
                    self._definitions = prev_definitions
                    self._mappings = prev_mappings
                    self._save_definitions()
                    return None

            return {
                "scanned": scanned,
                "renamed": renamed,
                "merged": merged,
                "unchanged": unchanged,
            }

    # ------------------------------------------------------------------
    # 匯出 / 匯入標籤定義
    # ------------------------------------------------------------------
    def export_definitions_data(self) -> bytes:
        """將使用者自訂標籤定義匯出為 JSON（不含自動標籤）"""
        with self._lock:
            user_tags = self.get_all_user_definitions()
            export = {"tags": user_tags, "exported_from": "SC-Viewer"}
            content = json.dumps(export, ensure_ascii=False, indent=2)
            return content.encode("utf-8")

    def import_definitions(self, data: bytes) -> tuple[int, int]:
        """
        從 JSON 位元組匯入標籤定義（合併模式：保留現有，追加新標籤）。
        若 JSON 無法解析或頂層結構非 {"tags": [...]}，擲出 ValueError 供 API 回傳 400。
        :param data: JSON 位元組
        :return: (added_count, skipped_count)
        """
        try:
            imported = json.loads(data.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError, TypeError) as e:
            raise ValueError("無法解析 JSON 檔案") from e

        if not isinstance(imported, dict):
            raise ValueError("匯入檔案頂層必須為 JSON 物件")
        imported_tags = imported.get("tags")
        if not isinstance(imported_tags, list):
            raise ValueError("匯入檔案缺少有效的 tags 陣列")

        with self._lock:
            existing_names = {t["name"].lower() for t in self._definitions}
            added = 0
            skipped = 0

            for tag in imported_tags:
                if not isinstance(tag, dict):
                    continue
                raw_name = tag.get("name")
                if not isinstance(raw_name, str):
                    continue
                name = raw_name.strip()
                if not name:
                    continue
                if name.lower() in existing_names:
                    skipped += 1
                    continue
                raw_color = tag.get("color", DEFAULT_TAG_COLOR)
                color = raw_color if is_valid_hex_color(raw_color) else DEFAULT_TAG_COLOR
                new_tag = {
                    "id": uuid.uuid4().hex[:8],
                    "name": name,
                    "color": color,
                }
                self._definitions.append(new_tag)
                existing_names.add(name.lower())
                added += 1

            if added > 0 and not self._save_definitions():
                # 寫盤失敗：回滾本次新增定義
                del self._definitions[-added:]
                raise OSError("標籤定義寫入失敗")

            return added, skipped

    # ------------------------------------------------------------------
    # 漫畫標記操作
    # ------------------------------------------------------------------
    def get_manga_tags(self, manga_id: str) -> list[str]:
        """取得指定漫畫的標記標籤 ID 清單"""
        with self._lock:
            return list(self._mappings.get(manga_id, []))

    def set_manga_tags(self, manga_id: str, tag_ids: list[str]) -> bool:
        """
        設定漫畫的標記標籤（覆蓋式）；寫盤失敗時回滾記憶體狀態並回傳 False
        :param manga_id: 漫畫 ID
        :param tag_ids: 標籤 ID 清單
        :return: 是否成功
        """
        with self._lock:
            had_entry = manga_id in self._mappings
            previous = list(self._mappings[manga_id]) if had_entry else None
            self.batch_set_manga_tags(manga_id, tag_ids)
            if self._save_mappings():
                return True
            if had_entry and previous is not None:
                self._mappings[manga_id] = previous
            else:
                self._mappings.pop(manga_id, None)
            return False

    def batch_set_manga_tags(self, manga_id: str, tag_ids: list[str]) -> None:
        """
        設定漫畫的標記標籤（覆蓋式，僅更新記憶體，不寫入磁碟）。
        供掃描器批次累積標記後統一呼叫 save_mappings() 一次寫入，
        避免每部漫畫都觸發一次 JSON 檔案寫入。
        """
        with self._lock:
            valid_ids = {t["id"] for t in self._definitions}
            filtered = [tid for tid in tag_ids if tid in valid_ids]

            if filtered:
                self._mappings[manga_id] = filtered
            else:
                if manga_id in self._mappings:
                    del self._mappings[manga_id]

    def save_mappings(self) -> bool:
        """將目前的漫畫標記對應寫回 manga_tags.json（批次寫入的收尾）"""
        return self._save_mappings()

    def add_manga_tag(self, manga_id: str, tag_id: str) -> bool:
        """
        為漫畫新增單一標籤（追加式，不覆蓋現有）；寫盤失敗時回滾記憶體狀態
        :param manga_id: 漫畫 ID
        :param tag_id: 標籤 ID
        :return: 是否成功
        """
        with self._lock:
            valid_ids = {t["id"] for t in self._definitions}
            if tag_id not in valid_ids:
                return False

            had_entry = manga_id in self._mappings
            current = list(self._mappings.get(manga_id, []))
            if tag_id in current:
                return True  # 已存在，不需變更

            self._mappings[manga_id] = current + [tag_id]
            if self._save_mappings():
                return True
            if had_entry:
                self._mappings[manga_id] = current
            else:
                self._mappings.pop(manga_id, None)
            return False

    def remove_manga_tag(self, manga_id: str, tag_id: str) -> bool:
        """
        從漫畫移除單一標籤；寫盤失敗時回滾記憶體狀態
        :param manga_id: 漫畫 ID
        :param tag_id: 標籤 ID
        :return: 是否成功
        """
        with self._lock:
            current = self._mappings.get(manga_id, [])
            if tag_id not in current:
                return True

            previous = list(current)
            updated = [tid for tid in current if tid != tag_id]
            if not updated:
                del self._mappings[manga_id]
            else:
                self._mappings[manga_id] = updated

            if self._save_mappings():
                return True
            self._mappings[manga_id] = previous
            return False

    # ------------------------------------------------------------------
    # 批次查詢（供 API 回傳給前端用）
    # ------------------------------------------------------------------
    def get_tags_for_manga_with_names(self, manga_id: str) -> list[dict]:
        """
        取得指定漫畫的所有標記標籤（含完整定義）
        用於預覽頁顯示
        :param manga_id: 漫畫 ID
        :return: [{id, name, color}, ...]
        """
        with self._lock:
            tag_ids = self._mappings.get(manga_id, [])
            id_to_def = {t["id"]: t for t in self._definitions}
            return [id_to_def[tid] for tid in tag_ids if tid in id_to_def]

    def get_all_manga_ids_with_tags(self) -> set[str]:
        """取得所有有標記標籤的漫畫 ID"""
        with self._lock:
            return set(self._mappings.keys())

    def reset(self) -> bool:
        """
        清空所有標籤定義與漫畫標記對應並寫回磁碟。
        任一檔案寫入失敗時回滾記憶體狀態並回傳 False。
        """
        with self._lock:
            prev_definitions = [dict(t) for t in self._definitions]
            prev_mappings = {k: list(v) for k, v in self._mappings.items()}

            self._definitions = []
            self._mappings = {}

            if not self._save_definitions():
                self._definitions = prev_definitions
                self._mappings = prev_mappings
                return False

            if not self._save_mappings():
                self._definitions = prev_definitions
                self._mappings = prev_mappings
                self._save_definitions()
                return False

            _safe_print("[tags] reset all definitions and mappings")
            return True