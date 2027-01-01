"""
SC-Viewer 掃描清單快取模組
==========================
將掃描結果（漫畫中繼資料清單）持久化到本機 user_config/scan_cache.json，
讓應用程式第二次啟動時可跳過完整的 NAS/SMB 重新掃描。

驗證策略（v2，支援遞迴子資料夾）：
- 完整／增量掃描時記錄所有漫畫項目的正規化相對路徑（`top_level`）與葉目錄 `mtime_ns`（`leaf_dirs`）
- 啟動時透過 `MangaScanner.collect_entry_relpaths()` 驗證：未變更的葉目錄直接由父目錄列舉結果跳過，
  單層書庫仍維持 1 次頂層列舉秒開，多層分類書庫也只走訪容器目錄
- 項目集合一致 → 直接載入快取的漫畫清單
- 項目集合不一致 → 交由增量掃描只掃描新增項目、剔除已移除項目
- 舊版快取（無 `cache_version: 2`）→ 自動失效並觸發一次完整重掃，無縫升級至遞迴掃描

格式：
{
  "roots": {
    "/path/to/root": {
      "cache_version": 2,
      "saved_at": "ISO 8601",
      "top_level": ["作者A/作品1", "作者A/作品2.cbz", ...],
      "leaf_dirs": {"作者A/作品1": 1735624800000000000},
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

from .paths import CONFIG_DIR
from .scanner import MangaScanner
from .utils import atomic_write_json, safe_print as _safe_print

SCAN_CACHE_FILE = CONFIG_DIR / "scan_cache.json"
MAX_ROOTS = 5  # 最多保留幾個根目錄的快取（避免檔案無限增長）
SCAN_CACHE_VERSION = 2  # v2：遞迴相對路徑清單 + 葉目錄 mtime_ns 捷徑


class ScanCacheManager:
    """管理掃描結果快取的讀寫與頂層驗證（執行緒安全 + 原子寫入）"""

    def __init__(self, cache_file: Optional[Path] = None) -> None:
        self.cache_file = cache_file or SCAN_CACHE_FILE
        self._data: dict[str, Any] = {"roots": {}}
        self._lock = threading.RLock()
        self.load()

    # ------------------------------------------------------------------
    # 讀取 / 寫入快取檔
    # ------------------------------------------------------------------
    def load(self) -> None:
        """從 scan_cache.json 載入快取資料（檔案不存在或損毀時使用空資料）"""
        with self._lock:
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
        """將快取資料原子寫回 scan_cache.json"""
        with self._lock:
            try:
                atomic_write_json(self.cache_file, self._data)
                return True
            except OSError as e:
                _safe_print(f"[scan-cache] write failed: {e}")
                return False

    # ------------------------------------------------------------------
    # 查詢與儲存單一根目錄的快取
    # ------------------------------------------------------------------
    def get(self, root: str) -> Optional[dict]:
        """取得指定根目錄的快取資料副本（無快取時回傳 None）"""
        with self._lock:
            entry = self._data.get("roots", {}).get(root)
            return copy.deepcopy(entry) if isinstance(entry, dict) else None

    def store(
        self,
        root: str,
        top_level: list[str],
        manga_list: list[dict],
        leaf_dirs: Optional[dict[str, int]] = None,
    ) -> bool:
        """
        儲存指定根目錄的掃描結果。
        :param root: 根目錄絕對路徑
        :param top_level: 掃描時收集到的漫畫項目正規化相對路徑清單（含資料夾/壓縮檔/PDF）
        :param manga_list: 掃描產生的漫畫中繼資料清單
        :param leaf_dirs: 掃描時記錄的葉目錄 mtime_ns 對應表（供啟動驗證加速）
        :return: 是否儲存成功
        """
        with self._lock:
            roots = self._data.setdefault("roots", {})
            roots[root] = {
                "cache_version": SCAN_CACHE_VERSION,
                "saved_at": datetime.now(timezone.utc).isoformat(),
                "top_level": sorted(set(top_level)),
                "leaf_dirs": dict(leaf_dirs) if isinstance(leaf_dirs, dict) else {},
                "manga_list": manga_list,
            }
            # 修剪過舊的根目錄快取（保留最近 MAX_ROOTS 個）
            if len(roots) > MAX_ROOTS:
                newest = sorted(roots.items(), key=lambda kv: kv[1].get("saved_at", ""), reverse=True)
                for stale_root, _ in newest[MAX_ROOTS:]:
                    del roots[stale_root]
            return self.save()

    # ------------------------------------------------------------------
    # 項目路徑驗證（遞迴支援 + 葉目錄 mtime 捷徑）
    # ------------------------------------------------------------------
    @staticmethod
    def list_top_level_names(
        root: Path,
        *,
        leaf_dir_mtimes: Optional[dict[str, int]] = None,
        previous_entries: Optional[set[str]] = None,
    ) -> Optional[list[str]]:
        """
        遞迴列出根目錄下所有漫畫項目的正規化相對路徑（與 MangaScanner 完全一致）。
        若提供 leaf_dir_mtimes 與 previous_entries，未變更的葉目錄將跳過 scandir。
        :param root: 根目錄路徑
        :return: 正規化相對路徑清單；目錄不存在/不可讀時回傳 None
        """
        if not root.is_dir():
            return None
        relpaths, _ = MangaScanner.collect_entry_relpaths(
            root,
            leaf_dir_mtimes=leaf_dir_mtimes,
            previous_entries=previous_entries,
        )
        return relpaths

    def is_valid(self, root: str, saved: dict) -> bool:
        """
        驗證快取是否仍與磁碟現況一致（檢查版本與遞迴漫畫項目集合）。
        舊版快取（cache_version != SCAN_CACHE_VERSION）直接判定無效以觸發升級重掃。
        """
        if saved.get("cache_version") != SCAN_CACHE_VERSION:
            return False
        if not Path(root).is_dir():
            return False
        saved_top = saved.get("top_level")
        manga_list = saved.get("manga_list")
        if not isinstance(saved_top, list) or not isinstance(manga_list, list):
            return False
        leaf_dirs = saved.get("leaf_dirs")
        leaf_map = leaf_dirs if isinstance(leaf_dirs, dict) else None
        actual = self.list_top_level_names(
            Path(root),
            leaf_dir_mtimes=leaf_map,
            previous_entries=set(saved_top),
        )
        if actual is None:
            return False
        return set(actual) == set(saved_top)

    def restore_manga_list(self, root: str) -> Optional[list[dict]]:
        """
        嘗試從快取恢復漫畫清單（先於鎖內取得深層副本，驗證頂層一致後回傳）。
        驗證失敗或快取不存在時回傳 None。
        """
        saved = self.get(root)
        if not saved or not self.is_valid(root, saved):
            return None
        manga_list = saved.get("manga_list")
        if not isinstance(manga_list, list):
            return None
        return manga_list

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
