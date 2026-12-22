"""
SC-Viewer 掃描清單快取模組
==========================
將掃描結果（漫畫中繼資料清單）持久化到本機 user_config/scan_cache.json，
讓應用程式第二次啟動時可跳過完整的 NAS/SMB 重新掃描。

驗證策略：啟動時只對根目錄做**一次**頂層列舉（1 次網路 RTT），
比對清單與上次掃描時的頂層項目名稱是否一致：
- 一致 → 直接載入快取的漫畫清單（啟動接近即時）
- 不一致 → 捨棄快取，執行完整重新掃描

頂層項目的收集規則與 MangaScanner 完全一致（共用 collect_root_entries），
避免過濾條件不一致造成每次啟動都誤判為「已變更」。

格式：
{
  "roots": {
    "/path/to/root": {
      "saved_at": "ISO 8601",
      "top_level": ["子資料夾/壓縮檔/PDF 名稱..."],
      "manga_list": [ {manga_info...}, ... ]
    }
  }
}
"""

import copy
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .paths import BASE_DIR
from .scanner import MangaScanner
from .utils import safe_print as _safe_print

SCAN_CACHE_FILE = BASE_DIR / "user_config" / "scan_cache.json"
MAX_ROOTS = 5  # 最多保留幾個根目錄的快取（避免檔案無限增長）


class ScanCacheManager:
    """管理掃描結果快取的讀寫與頂層驗證"""

    def __init__(self, cache_file: Optional[Path] = None) -> None:
        self.cache_file = cache_file or SCAN_CACHE_FILE
        self._data: dict[str, Any] = {"roots": {}}
        self._lock = threading.Lock()
        self.load()

    # ------------------------------------------------------------------
    # 讀取 / 寫入快取檔
    # ------------------------------------------------------------------
    def load(self) -> None:
        """從 scan_cache.json 載入快取資料（檔案不存在或損毀時使用空資料）"""
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        if self.cache_file.exists():
            try:
                with open(self.cache_file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict) and isinstance(loaded.get("roots"), dict):
                    self._data = loaded
            except (json.JSONDecodeError, OSError, TypeError):
                self._data = {"roots": {}}

    def save(self) -> bool:
        """將快取資料寫回 scan_cache.json"""
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.cache_file, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
            return True
        except OSError as e:
            _safe_print(f"[scan-cache] write failed: {e}")
            return False

    # ------------------------------------------------------------------
    # 查詢與儲存單一根目錄的快取
    # ------------------------------------------------------------------
    def get(self, root: str) -> Optional[dict]:
        """取得指定根目錄的快取資料（無快取時回傳 None）"""
        with self._lock:
            entry = self._data.get("roots", {}).get(root)
            return entry if isinstance(entry, dict) else None

    def store(self, root: str, top_level: list[str], manga_list: list[dict]) -> bool:
        """
        儲存指定根目錄的掃描結果。
        :param root: 根目錄絕對路徑
        :param top_level: 掃描時收集到的頂層項目名稱（含資料夾/壓縮檔/PDF）
        :param manga_list: 掃描產生的漫畫中繼資料清單
        :return: 是否儲存成功
        """
        with self._lock:
            roots = self._data.setdefault("roots", {})
            roots[root] = {
                "saved_at": datetime.now(timezone.utc).isoformat(),
                "top_level": sorted(set(top_level)),
                "manga_list": manga_list,
            }
            # 修剪過舊的根目錄快取（保留最近 MAX_ROOTS 個）
            if len(roots) > MAX_ROOTS:
                newest = sorted(roots.items(), key=lambda kv: kv[1].get("saved_at", ""), reverse=True)
                for stale_root, _ in newest[MAX_ROOTS:]:
                    del roots[stale_root]
            return self.save()

    # ------------------------------------------------------------------
    # 頂層驗證
    # ------------------------------------------------------------------
    @staticmethod
    def list_top_level_names(root: Path) -> Optional[list[str]]:
        """
        以單次 os.scandir 列出根目錄的頂層項目名稱。
        收集規則與 MangaScanner 完全一致（子資料夾/壓縮檔/PDF，排除 .開頭與 __MACOSX）。
        :param root: 根目錄路徑
        :return: 項目名稱清單；目錄不存在/不可讀時回傳 None
        """
        subdirs, archives, pdfs = MangaScanner.collect_root_entries(root)
        return [p.name for p in (subdirs + archives + pdfs)]

    def is_valid(self, root: str, saved: dict) -> bool:
        """
        驗證快取是否仍與磁碟現況一致（比對頂層項目名稱集合）。
        只要頂層項目完全一致就視為有效，無需逐部漫畫重新列舉。
        """
        if not Path(root).is_dir():
            return False
        actual = self.list_top_level_names(Path(root))
        if actual is None:
            return False
        saved_top = saved.get("top_level")
        manga_list = saved.get("manga_list")
        if not isinstance(saved_top, list) or not isinstance(manga_list, list):
            return False
        return set(actual) == set(saved_top)

    def restore_manga_list(self, root: str) -> Optional[list[dict]]:
        """
        嘗試從快取恢復漫畫清單（先驗證頂層一致，再回傳深層複製的清單）。
        驗證失敗或快取不存在時回傳 None。
        """
        saved = self.get(root)
        if not saved or not self.is_valid(root, saved):
            return None
        manga_list = saved.get("manga_list")
        if not isinstance(manga_list, list):
            return None
        # 回傳新物件，避免後續變更（書籤標記等）污染快取資料
        return copy.deepcopy(manga_list)

    def remove(self, root: str) -> bool:
        """移除指定根目錄的快取（重新選擇資料夾後清除舊根目錄的殘留資料）"""
        with self._lock:
            roots = self._data.get("roots", {})
            if root in roots:
                del roots[root]
                return self.save()
        return True

    def reset(self) -> bool:
        """
        清空所有根目錄的掃描快取並寫回磁碟。
        寫入失敗時回滾記憶體狀態並回傳 False。
        """
        with self._lock:
            previous = copy.deepcopy(self._data)
            self._data = {"roots": {}}
            if self.save():
                return True
            self._data = previous
            return False
