"""
SC-Viewer 書架管理模組
======================
負責管理使用者的漫畫書架（分類收藏），同時支援兩種書架來源：

1. 預設資料夾書架（is_auto = True）：
   當漫畫庫具備子資料夾結構（例如 資料庫/ABC/漫畫1、資料庫/DEF/漫畫1）時，
   依漫畫 relative_path 的第一層子資料夾名稱自動建立對應書架（ABC、DEF），
   不寫入磁碟亦不移動使用者原始檔案；切換漫畫庫或增刪子資料夾時即時反映。

2. 自訂書架（is_auto = False）：
   由使用者手動建立名稱、重命名或刪除，持久化儲存於 user_config/shelves.json。
   使用者可透過右鍵選單將任意漫畫加入或移出任意書架（含自訂與預設書架）。

持久化格式（user_config/shelves.json）：
{
  "shelves": [{"id": "shelf_xxxxxxxx", "name": "我的最愛"}],
  "manual_members": {"shelf_id": ["manga_id_1", ...]},
  "excluded_members": {"auto_shelf_id": ["manga_id_2", ...]}
}
"""

import hashlib
import json
import threading
import uuid
from typing import Optional

from .paths import CONFIG_DIR
from .utils import atomic_write_json, safe_print as _safe_print

try:
    import natsort
    _NATSORT_AVAILABLE = True
except ImportError:
    natsort = None  # type: ignore
    _NATSORT_AVAILABLE = False

USER_CONFIG_DIR = CONFIG_DIR
SHELVES_FILE = USER_CONFIG_DIR / "shelves.json"

AUTO_SHELF_PREFIX = "auto_"
CUSTOM_SHELF_PREFIX = "shelf_"
MAX_SHELF_NAME_LEN = 50


def make_auto_shelf_id(folder_name: str) -> str:
    """依頂層分類資料夾名稱產生穩定的自動書架 ID（URL 安全、長度固定）。"""
    digest = hashlib.md5(folder_name.encode("utf-8")).hexdigest()[:10]
    return f"{AUTO_SHELF_PREFIX}{digest}"


def _natural_sort_names(names: list[str]) -> list[str]:
    """對書架名稱執行自然排序（不分大小寫）。"""
    if _NATSORT_AVAILABLE and natsort is not None:
        return natsort.natsorted(names, key=lambda s: s.lower())
    return sorted(names, key=lambda s: s.lower())


def derive_auto_shelves(manga_list: list[dict]) -> list[dict]:
    """
    從目前漫畫清單的 relative_path 自動推導頂層分類資料夾書架。

    範例：
    - 資料庫/ABC/漫畫1、資料庫/ABC/漫畫2 → relative_path 為 "ABC/漫畫1"、"ABC/漫畫2" → 書架 "ABC"
    - 資料庫/ABC/子分類/漫畫3 → relative_path 為 "ABC/子分類/漫畫3" → 歸入頂層書架 "ABC"
    - 資料庫/單本漫畫 → relative_path 為 "單本漫畫"（無 "/"）→ 不產生自動書架
    - 若 ABC 為混合資料夾（同時含圖片且底下有子漫畫），relative_path == "ABC" 亦歸入 "ABC"

    :return: [{"id": "auto_...", "name": "ABC", "is_auto": True, "auto_member_ids": set(...)}, ...]
    """
    folder_names: set[str] = set()
    normalized_rels: list[tuple[str, str]] = []

    for manga in manga_list:
        mid = manga.get("id")
        if not mid:
            continue
        rel = str(manga.get("relative_path", "")).replace("\\", "/").strip("/")
        normalized_rels.append((mid, rel))
        if "/" in rel:
            top_folder = rel.split("/", 1)[0].strip()
            if top_folder:
                folder_names.add(top_folder)

    if not folder_names:
        return []

    members_by_folder: dict[str, set[str]] = {name: set() for name in folder_names}
    for mid, rel in normalized_rels:
        if "/" in rel:
            top_folder = rel.split("/", 1)[0].strip()
            if top_folder in members_by_folder:
                members_by_folder[top_folder].add(mid)
        elif rel in members_by_folder:
            # 混合資料夾本體（同時有圖片與子漫畫）一併歸入其對應資料夾書架
            members_by_folder[rel].add(mid)

    result: list[dict] = []
    for folder in _natural_sort_names(list(folder_names)):
        result.append({
            "id": make_auto_shelf_id(folder),
            "name": folder,
            "is_auto": True,
            "auto_member_ids": members_by_folder[folder],
        })
    return result


class ShelfManager:
    """管理自訂書架與漫畫書架對應關係（執行緒安全 + 原子寫入 + P3 失敗回滾）"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._custom_shelves: list[dict] = []               # [{"id": "shelf_...", "name": "..."}]
        self._manual_members: dict[str, list[str]] = {}     # shelf_id -> [manga_id, ...]
        self._excluded_members: dict[str, list[str]] = {}   # auto_shelf_id -> [manga_id, ...]
        USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.load()

    # ------------------------------------------------------------------
    # 持久化：載入與原子寫入
    # ------------------------------------------------------------------
    def load(self) -> None:
        """從 user_config/shelves.json 載入自訂書架與手動歸屬對應。"""
        with self._lock:
            if not SHELVES_FILE.exists():
                self._custom_shelves = []
                self._manual_members = {}
                self._excluded_members = {}
                return

            try:
                with open(SHELVES_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, dict):
                    raise TypeError("shelves root must be dict")

                raw_shelves = data.get("shelves", [])
                cleaned_shelves: list[dict] = []
                seen_ids: set[str] = set()
                if isinstance(raw_shelves, list):
                    for item in raw_shelves:
                        if not isinstance(item, dict):
                            continue
                        sid = str(item.get("id", "")).strip()
                        name = str(item.get("name", "")).strip()
                        if sid and name and sid not in seen_ids:
                            seen_ids.add(sid)
                            cleaned_shelves.append({"id": sid, "name": name})

                self._custom_shelves = cleaned_shelves
                self._manual_members = self._sanitize_member_map(data.get("manual_members"))
                self._excluded_members = self._sanitize_member_map(data.get("excluded_members"))
            except (json.JSONDecodeError, OSError, TypeError) as e:
                _safe_print(f"[shelves] load failed, using empty state: {e}")
                self._custom_shelves = []
                self._manual_members = {}
                self._excluded_members = {}

    @staticmethod
    def _sanitize_member_map(raw: object) -> dict[str, list[str]]:
        """清理載入的 {shelf_id: [manga_id, ...]} 對應表，確保格式正確且去重。"""
        result: dict[str, list[str]] = {}
        if not isinstance(raw, dict):
            return result
        for sid, mids in raw.items():
            if not isinstance(sid, str) or not sid.strip() or not isinstance(mids, list):
                continue
            deduped = list(dict.fromkeys(
                str(m).strip() for m in mids if isinstance(m, str) and m.strip()
            ))
            if deduped:
                result[sid.strip()] = deduped
        return result

    def save(self) -> bool:
        """將書架資料原子寫回 shelves.json；寫入失敗回傳 False（呼叫方須檢查）。"""
        with self._lock:
            payload = {
                "shelves": self._custom_shelves,
                "manual_members": self._manual_members,
                "excluded_members": self._excluded_members,
            }
            try:
                atomic_write_json(SHELVES_FILE, payload)
                return True
            except OSError as e:
                _safe_print(f"[shelves] write failed: {e}")
                return False

    def _snapshot(self) -> tuple[list[dict], dict[str, list[str]], dict[str, list[str]]]:
        """建立內部狀態深拷貝快照，供寫入失敗時完整回滾（P3）。"""
        return (
            [dict(s) for s in self._custom_shelves],
            {k: list(v) for k, v in self._manual_members.items()},
            {k: list(v) for k, v in self._excluded_members.items()},
        )

    def _restore(self, snap: tuple[list[dict], dict[str, list[str]], dict[str, list[str]]]) -> None:
        """從快照還原內部狀態。"""
        self._custom_shelves, self._manual_members, self._excluded_members = snap

    # ------------------------------------------------------------------
    # 書架查詢（整合自動資料夾書架與自訂書架）
    # ------------------------------------------------------------------
    def _effective_members_locked(
        self,
        shelf_id: str,
        auto_member_ids: set[str],
        valid_ids: set[str],
    ) -> set[str]:
        """計算單一書架在目前漫畫庫中的有效漫畫 ID 集合（須已持有鎖）。"""
        excluded = set(self._excluded_members.get(shelf_id, []))
        manual = set(self._manual_members.get(shelf_id, []))
        return ((auto_member_ids - excluded) | manual) & valid_ids

    def list_shelves(self, manga_list: list[dict]) -> list[dict]:
        """
        回傳目前所有可用書架（預設資料夾書架在前，自訂書架在後），
        每筆附帶該書架在目前漫畫庫中的有效漫畫數 count。
        """
        valid_ids = {m["id"] for m in manga_list if m.get("id")}
        auto_shelves = derive_auto_shelves(manga_list)

        with self._lock:
            result: list[dict] = []
            for shelf in auto_shelves:
                sid = shelf["id"]
                members = self._effective_members_locked(sid, shelf["auto_member_ids"], valid_ids)
                result.append({
                    "id": sid,
                    "name": shelf["name"],
                    "is_auto": True,
                    "count": len(members),
                })

            for shelf in self._custom_shelves:
                sid = shelf["id"]
                members = self._effective_members_locked(sid, set(), valid_ids)
                result.append({
                    "id": sid,
                    "name": shelf["name"],
                    "is_auto": False,
                    "count": len(members),
                })

            return result

    def get_shelf_manga_ids(
        self,
        shelf_id: str,
        manga_list: list[dict],
    ) -> Optional[set[str]]:
        """
        取得指定書架在目前漫畫庫中的有效漫畫 ID 集合。
        若書架 ID 不存在則回傳 None。
        """
        valid_ids = {m["id"] for m in manga_list if m.get("id")}
        auto_map = {s["id"]: s for s in derive_auto_shelves(manga_list)}

        with self._lock:
            if shelf_id in auto_map:
                return self._effective_members_locked(
                    shelf_id, auto_map[shelf_id]["auto_member_ids"], valid_ids
                )
            if any(s["id"] == shelf_id for s in self._custom_shelves):
                return self._effective_members_locked(shelf_id, set(), valid_ids)
            return None

    def get_manga_shelf_ids(self, manga_id: str, manga_list: list[dict]) -> list[str]:
        """取得指定漫畫目前所屬的所有書架 ID 清單（依 list_shelves 順序）。"""
        valid_ids = {m["id"] for m in manga_list if m.get("id")}
        if manga_id not in valid_ids:
            return []

        auto_shelves = derive_auto_shelves(manga_list)
        with self._lock:
            owned: list[str] = []
            for shelf in auto_shelves:
                sid = shelf["id"]
                if manga_id in self._effective_members_locked(sid, shelf["auto_member_ids"], valid_ids):
                    owned.append(sid)
            for shelf in self._custom_shelves:
                sid = shelf["id"]
                if manga_id in self._effective_members_locked(sid, set(), valid_ids):
                    owned.append(sid)
            return owned

    def is_auto_shelf(self, shelf_id: str, manga_list: list[dict]) -> bool:
        """判斷指定 ID 是否為目前的預設資料夾書架。"""
        return any(s["id"] == shelf_id for s in derive_auto_shelves(manga_list))

    # ------------------------------------------------------------------
    # 自訂書架 CRUD
    # ------------------------------------------------------------------
    @staticmethod
    def validate_shelf_name(raw_name: object) -> str:
        """清理並驗證書架名稱；不合法時擲出 ValueError。"""
        if not isinstance(raw_name, str):
            raise ValueError("書架名稱必須為文字")
        cleaned = raw_name.strip()
        if not cleaned:
            raise ValueError("請輸入書架名稱")
        if len(cleaned) > MAX_SHELF_NAME_LEN:
            raise ValueError(f"書架名稱不可超過 {MAX_SHELF_NAME_LEN} 個字元")
        return cleaned

    def _name_exists_locked(
        self,
        name: str,
        manga_list: list[dict],
        exclude_id: Optional[str] = None,
    ) -> bool:
        """檢查書架名稱是否已存在（不分大小寫，包含自動與自訂書架）。"""
        target = name.lower()
        for auto_s in derive_auto_shelves(manga_list):
            if auto_s["id"] != exclude_id and auto_s["name"].lower() == target:
                return True
        for custom_s in self._custom_shelves:
            if custom_s["id"] != exclude_id and custom_s["name"].lower() == target:
                return True
        return False

    def create_shelf(self, name: str, manga_list: list[dict]) -> Optional[dict]:
        """
        建立新的自訂書架並立即寫盤。
        - 名稱不合法擲出 ValueError
        - 名稱重複擲出 FileExistsError
        - 寫入失敗回滾並回傳 None
        """
        cleaned = self.validate_shelf_name(name)
        with self._lock:
            if self._name_exists_locked(cleaned, manga_list):
                raise FileExistsError("書架名稱已存在")

            snap = self._snapshot()
            new_shelf = {
                "id": f"{CUSTOM_SHELF_PREFIX}{uuid.uuid4().hex[:8]}",
                "name": cleaned,
            }
            self._custom_shelves.append(new_shelf)
            if not self.save():
                self._restore(snap)
                return None

            return {
                "id": new_shelf["id"],
                "name": new_shelf["name"],
                "is_auto": False,
                "count": 0,
            }

    def rename_shelf(
        self,
        shelf_id: str,
        new_name: str,
        manga_list: list[dict],
    ) -> Optional[dict]:
        """
        重新命名自訂書架並立即寫盤。
        - 名稱不合法擲出 ValueError
        - 目標為自動書架擲出 PermissionError
        - 找不到書架擲出 KeyError
        - 名稱重複擲出 FileExistsError
        - 寫入失敗回滾並回傳 None
        """
        cleaned = self.validate_shelf_name(new_name)
        if self.is_auto_shelf(shelf_id, manga_list):
            raise PermissionError("預設資料夾書架無法修改名稱")

        with self._lock:
            target = next((s for s in self._custom_shelves if s["id"] == shelf_id), None)
            if target is None:
                raise KeyError("找不到指定的書架")

            if self._name_exists_locked(cleaned, manga_list, exclude_id=shelf_id):
                raise FileExistsError("書架名稱已存在")

            snap = self._snapshot()
            target["name"] = cleaned
            if not self.save():
                self._restore(snap)
                return None

            valid_ids = {m["id"] for m in manga_list if m.get("id")}
            members = self._effective_members_locked(shelf_id, set(), valid_ids)
            return {
                "id": target["id"],
                "name": target["name"],
                "is_auto": False,
                "count": len(members),
            }

    def delete_shelf(self, shelf_id: str, manga_list: list[dict]) -> Optional[bool]:
        """
        刪除自訂書架並清理其成員對應表。
        - 目標為自動書架擲出 PermissionError
        - 找不到書架擲出 KeyError
        - 成功回傳 True，寫入失敗回滾並回傳 False
        """
        if self.is_auto_shelf(shelf_id, manga_list):
            raise PermissionError("預設資料夾書架無法刪除")

        with self._lock:
            idx = next((i for i, s in enumerate(self._custom_shelves) if s["id"] == shelf_id), None)
            if idx is None:
                raise KeyError("找不到指定的書架")

            snap = self._snapshot()
            self._custom_shelves.pop(idx)
            self._manual_members.pop(shelf_id, None)
            self._excluded_members.pop(shelf_id, None)

            if not self.save():
                self._restore(snap)
                return False
            return True

    # ------------------------------------------------------------------
    # 漫畫加入 / 移出書架
    # ------------------------------------------------------------------
    def _set_membership_locked(
        self,
        shelf_id: str,
        manga_id: str,
        included: bool,
        is_auto_member: bool,
    ) -> None:
        """在記憶體中更新單一 (shelf_id, manga_id) 的歸屬狀態（須已持有鎖）。"""
        manual = self._manual_members.get(shelf_id, [])
        excluded = self._excluded_members.get(shelf_id, [])

        if included:
            # 確保不在排除清單中
            if manga_id in excluded:
                excluded = [m for m in excluded if m != manga_id]
                if excluded:
                    self._excluded_members[shelf_id] = excluded
                else:
                    self._excluded_members.pop(shelf_id, None)
            # 若非自動歸屬，需加入手動清單
            if not is_auto_member and manga_id not in manual:
                self._manual_members[shelf_id] = manual + [manga_id]
        else:
            # 從手動清單移除
            if manga_id in manual:
                manual = [m for m in manual if m != manga_id]
                if manual:
                    self._manual_members[shelf_id] = manual
                else:
                    self._manual_members.pop(shelf_id, None)
            # 若原本是自動歸屬，需加入排除清單
            if is_auto_member and manga_id not in excluded:
                self._excluded_members[shelf_id] = excluded + [manga_id]

    def set_manga_shelves(
        self,
        manga_id: str,
        target_shelf_ids: list[str],
        manga_list: list[dict],
    ) -> bool:
        """
        設定指定漫畫歸屬的所有書架（覆蓋式，可同時加入／移出多個書架）。
        寫入失敗時回滾並回傳 False。
        """
        auto_map = {s["id"]: s["auto_member_ids"] for s in derive_auto_shelves(manga_list)}
        wanted = set(target_shelf_ids)

        with self._lock:
            all_shelf_ids = list(auto_map.keys()) + [s["id"] for s in self._custom_shelves]
            snap = self._snapshot()

            for sid in all_shelf_ids:
                is_auto_member = manga_id in auto_map.get(sid, set())
                self._set_membership_locked(
                    shelf_id=sid,
                    manga_id=manga_id,
                    included=(sid in wanted),
                    is_auto_member=is_auto_member,
                )

            if not self.save():
                self._restore(snap)
                return False
            return True

    def add_manga_to_shelf(
        self,
        shelf_id: str,
        manga_id: str,
        manga_list: list[dict],
    ) -> bool:
        """將漫畫加入指定書架；書架不存在擲出 KeyError，寫入失敗回滾並回傳 False。"""
        auto_map = {s["id"]: s["auto_member_ids"] for s in derive_auto_shelves(manga_list)}
        with self._lock:
            if shelf_id not in auto_map and not any(s["id"] == shelf_id for s in self._custom_shelves):
                raise KeyError("找不到指定的書架")

            snap = self._snapshot()
            is_auto_member = manga_id in auto_map.get(shelf_id, set())
            self._set_membership_locked(shelf_id, manga_id, True, is_auto_member)
            if not self.save():
                self._restore(snap)
                return False
            return True

    def remove_manga_from_shelf(
        self,
        shelf_id: str,
        manga_id: str,
        manga_list: list[dict],
    ) -> bool:
        """將漫畫從指定書架移出；書架不存在擲出 KeyError，寫入失敗回滾並回傳 False。"""
        auto_map = {s["id"]: s["auto_member_ids"] for s in derive_auto_shelves(manga_list)}
        with self._lock:
            if shelf_id not in auto_map and not any(s["id"] == shelf_id for s in self._custom_shelves):
                raise KeyError("找不到指定的書架")

            snap = self._snapshot()
            is_auto_member = manga_id in auto_map.get(shelf_id, set())
            self._set_membership_locked(shelf_id, manga_id, False, is_auto_member)
            if not self.save():
                self._restore(snap)
                return False
            return True

    # ------------------------------------------------------------------
    # 漫畫刪除清理 / 改名遷移 / 全域重置
    # ------------------------------------------------------------------
    def remove_manga(self, manga_id: str) -> bool:
        """刪除漫畫時清理其在所有書架中的手動／排除紀錄（無異動不寫盤）。"""
        with self._lock:
            changed = False
            snap = self._snapshot()

            for mapping in (self._manual_members, self._excluded_members):
                empty_keys: list[str] = []
                for sid, mids in mapping.items():
                    if manga_id in mids:
                        new_mids = [m for m in mids if m != manga_id]
                        if new_mids:
                            mapping[sid] = new_mids
                        else:
                            empty_keys.append(sid)
                        changed = True
                for sid in empty_keys:
                    mapping.pop(sid, None)

            if not changed:
                return True
            if not self.save():
                self._restore(snap)
                return False
            return True

    def migrate_manga(self, old_id: str, new_id: str) -> bool:
        """漫畫重新命名導致 ID 變更時，同步遷移其手動／排除書架紀錄。"""
        if not old_id or not new_id or old_id == new_id:
            return True

        with self._lock:
            changed = False
            snap = self._snapshot()

            for mapping in (self._manual_members, self._excluded_members):
                for sid, mids in list(mapping.items()):
                    if old_id in mids:
                        updated = list(dict.fromkeys(
                            new_id if m == old_id else m for m in mids
                        ))
                        mapping[sid] = updated
                        changed = True

            if not changed:
                return True
            if not self.save():
                self._restore(snap)
                return False
            return True

    def reset(self) -> bool:
        """清空所有自訂書架與成員歸屬紀錄並寫回磁碟；失敗回滾並回傳 False。"""
        with self._lock:
            snap = self._snapshot()
            self._custom_shelves = []
            self._manual_members = {}
            self._excluded_members = {}
            if not self.save():
                self._restore(snap)
                return False
            return True
