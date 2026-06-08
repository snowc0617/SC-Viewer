"""
SC-Viewer 漫畫掃描模組
======================
負責掃描使用者指定的「漫畫總資料夾」，找出所有子資料夾（漫畫），
並為每個漫畫提取封面圖片、計算檔案數量等中繼資料。

封面提取優先順序：
1. cover.* / Cover.* / COVER.*
2. 01.* / 001.* / 0001.*
3. 資料夾內第一個圖片檔（依檔名字母排序）
4. 使用者自訂封面（若以上皆無且使用者曾手動設定）

無封面的漫畫仍會顯示在清單中，讓使用者可以手動新增封面。
"""

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .covers import CoverManager
from .thumbnail import ThumbnailManager, ALLOWED_EXTENSIONS
from .utils import safe_print as _safe_print


# ------------------------------------------------------------------
# 封面檔案名稱優先清單（不分大小寫比對）
# ------------------------------------------------------------------
COVER_PRIORITY_PATTERNS = [
    re.compile(r"^cover\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^folder\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^00+1\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^01\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^vol\.?00*1\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
    re.compile(r"^vol_00*1\.(jpg|jpeg|png|webp|bmp|gif)$", re.IGNORECASE),
]


class MangaScanner:
    """漫畫掃描器：掃描目錄結構、提取封面、建立漫畫清單"""

    def __init__(
        self,
        root_folder: str,
        thumbnail_manager: ThumbnailManager,
        cover_manager: Optional[CoverManager] = None,
    ) -> None:
        """
        初始化掃描器
        :param root_folder: 漫畫總資料夾的絕對路徑
        :param thumbnail_manager: ThumbnailManager 實例，用於生成縮圖
        :param cover_manager: CoverManager 實例，用於查詢自訂封面
        """
        self.root = Path(root_folder).resolve()
        self.thumbnail_mgr = thumbnail_manager
        self.cover_mgr = cover_manager or CoverManager()
        self._manga_list: list[dict] = []

    # ------------------------------------------------------------------
    # 產生漫畫 ID（base64 編碼的相對路徑，URL-safe）
    # ------------------------------------------------------------------
    @staticmethod
    def make_id(relative_path: Path) -> str:
        """
        將相對路徑編碼為簡短的漫畫唯一識別碼。
        使用 MD5 雜湊確保 ID 簡短（12 字元）且 URL-safe，
        避免 base64 編碼導致 Windows 路徑過長（260 字元限制）。
        """
        raw = str(relative_path).replace("\\", "/")
        return hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]

    @staticmethod
    def decode_id(manga_id: str) -> str:
        """
        ⚠️ 使用 MD5 雜湊後無法反向解碼。
        此方法僅為相容性保留，回傳原始 ID。
        """
        return manga_id

    # ------------------------------------------------------------------
    # 在資料夾中尋找封面圖片
    # ------------------------------------------------------------------
    def _find_cover(self, folder: Path) -> Optional[Path]:
        """
        依照優先順序尋找資料夾中的封面圖片
        :param folder: 漫畫資料夾路徑
        :return: 封面圖片路徑，找不到則回傳 None
        """
        # 收集該資料夾中所有圖片檔
        images: list[Path] = []
        for ext in ALLOWED_EXTENSIONS:
            for f in folder.glob(f"*{ext}"):
                images.append(f)
            # 也搜尋大寫副檔名
            for f in folder.glob(f"*{ext.upper()}"):
                if f not in images:
                    images.append(f)

        if not images:
            return None

        # 按檔名排序（確保一致性）
        images.sort(key=lambda p: p.name.lower())

        # 步驟 1：嘗試比對優先封面名稱
        for pattern in COVER_PRIORITY_PATTERNS:
            for img in images:
                if pattern.match(img.name):
                    return img

        # 步驟 2：回傳第一個圖片檔（字母排序）
        return images[0] if images else None

    # ------------------------------------------------------------------
    # 計算資料夾中的圖片數量
    # ------------------------------------------------------------------
    @staticmethod
    def _count_images(folder: Path) -> int:
        """計算資料夾中所有圖片檔的數量"""
        count = 0
        for ext in ALLOWED_EXTENSIONS:
            try:
                count += len(list(folder.glob(f"*{ext}")))
            except OSError:
                pass
        return count

    # ------------------------------------------------------------------
    # 掃描單一資料夾（封裝為獨立方法，讓個別錯誤不影響整體掃描）
    # ------------------------------------------------------------------
    def _scan_single_folder(self, folder: Path, valid_ids: set) -> None:
        """
        掃描單一漫畫資料夾，提取封面、生成縮圖、建立中繼資料。
        此方法內部的任何例外都會被 scan() 捕獲，
        確保一個資料夾出錯不會導致整個掃描失敗。
        """
        # 產生漫畫 ID
        relative = folder.relative_to(self.root)
        manga_id = self.make_id(relative)
        valid_ids.add(manga_id)

        # --- 尋找封面圖片 ---
        cover_path = self._find_cover(folder)
        has_cover = True

        if cover_path is None:
            # 資料夾內無圖片，檢查是否有使用者自訂封面
            custom_cover = self.cover_mgr.get_cover_path(manga_id)
            if custom_cover:
                cover_path = custom_cover
                has_cover = True
                # 使用 ASCII-safe 輸出避免編碼問題
                try:
                    _safe_print(f"[scan] using custom cover: {folder.name}")
                except UnicodeEncodeError:
                    pass
            else:
                # 完全沒有封面，仍納入清單
                has_cover = False
                try:
                    _safe_print(f"[scan] no cover: {folder.name}")
                except UnicodeEncodeError:
                    pass

        # --- 生成縮圖（僅當有封面時）---
        if cover_path and cover_path.exists():
            source_mtime = cover_path.stat().st_mtime
            if not self.thumbnail_mgr.is_cached(manga_id, source_mtime):
                self.thumbnail_mgr.generate(cover_path, manga_id)

        # --- 建立漫畫中繼資料 ---
        manga_info = {
            "id": manga_id,
            "name": folder.name,
            "relative_path": str(relative).replace("\\", "/"),
            "full_path": str(folder),
            "cover_path": str(cover_path) if cover_path else None,
            "has_cover": has_cover,
            "is_custom_cover": (
                cover_path is not None
                and self.cover_mgr.has_custom_cover(manga_id)
            ),
            "file_count": self._count_images(folder),
            "date_modified": datetime.fromtimestamp(
                folder.stat().st_mtime, tz=timezone.utc
            ).isoformat(),
        }
        self._manga_list.append(manga_info)

    # ------------------------------------------------------------------
    # 執行掃描
    # ------------------------------------------------------------------
    def scan(self, progress_callback=None) -> list[dict]:
        """
        掃描漫畫總資料夾中的所有子資料夾。
        注意：沒有圖片的資料夾不會被跳過，
        使用者可以透過前端為它們手動設定封面。

        :param progress_callback: 可選的進度回呼函式 (current, total)
        :return: 漫畫中繼資料清單
        """
        if not self.root.exists() or not self.root.is_dir():
            _safe_print(f"[scan] directory does not exist: {self.root}")
            return []

        # 收集所有子資料夾（排除隱藏資料夾和快取目錄）
        subdirs = [
            d for d in self.root.iterdir()
            if d.is_dir()
            and not d.name.startswith(".")       # 跳過隱藏資料夾
            and d.name.lower() != "__macosx"      # 跳過 macOS 垃圾資料夾
        ]
        subdirs.sort(key=lambda d: d.name.lower())

        total = len(subdirs)
        _safe_print(f"[scan] found {total} subdirectories in: {self.root}")

        self._manga_list = []
        valid_ids: set[str] = set()

        for idx, folder in enumerate(subdirs):
            try:
                self._scan_single_folder(folder, valid_ids)
            except Exception as e:
                _safe_print(f"[scan] skipped bad folder {folder.name}: {e}")

            # 回報進度
            if progress_callback:
                progress_callback(idx + 1, total)

        # 清理不再有效的孤立快取
        self.thumbnail_mgr.clean_orphans(valid_ids)

        coverless = sum(1 for m in self._manga_list if not m["has_cover"])
        _safe_print(f"[scan] done: {len(self._manga_list)} manga ({coverless} without cover)")
        return self._manga_list

    @property
    def manga_list(self) -> list[dict]:
        """取得掃描後的漫畫清單"""
        return self._manga_list