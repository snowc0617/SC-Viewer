"""
SC-Viewer 漫畫掃描模組
======================
負責掃描使用者指定的「漫畫總資料夾」，找出所有子資料夾與壓縮檔（漫畫），
並為每個漫畫提取封面圖片、計算檔案數量等中繼資料。

封面提取優先順序：
1. cover.* / Cover.* / COVER.*
2. 01.* / 001.* / 0001.*
3. 自然排序後的第一個圖片檔（natsort）
4. 使用者自訂封面（若以上皆無且使用者曾手動設定）

無封面的漫畫仍會顯示在清單中，讓使用者可以手動新增封面。

支援格式：
- 實體資料夾（傳統漫畫目錄）
- ZIP / CBZ 壓縮檔
- RAR / CBR 壓縮檔（需安裝 unrar 命令列工具）
"""

import hashlib
import io
import os
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .covers import CoverManager
from .tags import TagManager
from .thumbnail import ThumbnailManager, ALLOWED_EXTENSIONS
from .utils import safe_print as _safe_print

# 嘗試匯入 RAR 支援（非必要，若 unrar 未安裝則跳過 RAR 檔案）
try:
    import rarfile
    _RARFILE_AVAILABLE = True
except ImportError:
    rarfile = None  # type: ignore
    _RARFILE_AVAILABLE = False

# 嘗試匯入自然排序（用於封面偵測 fallback）
try:
    import natsort
    _NATSORT_AVAILABLE = True
except ImportError:
    natsort = None  # type: ignore
    _NATSORT_AVAILABLE = False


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

# ------------------------------------------------------------------
# 壓縮檔副檔名（視為一部漫畫）
# ------------------------------------------------------------------
ARCHIVE_EXTENSIONS = {".zip", ".cbz", ".rar", ".cbr"}
# RAR 格式需要 unrar 工具
_RAR_EXTENSIONS = {".rar", ".cbr"}

# 圖片副檔名（用於過濾壓縮檔內的圖片檔案）
_IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


# ------------------------------------------------------------------
# 自動標籤提取 — 從漫畫（檔案/資料夾）名稱中的 [xxx] 解析標籤
# ------------------------------------------------------------------
_AUTO_TAG_RE = re.compile(r"\[([^\]]+)\]")
_AUTO_TAG_BLACKLIST = {
    # 不具語義的雜訊標籤（數字編號、日期、尺寸等）
    "DL版", "DLsite",
    # 單字元無意義標籤
    "0", "1", "2", "3", "4", "5", "6", "7", "8", "9",
    "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M",
    "N", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z",
}


def _parse_auto_tags(name: str) -> list[str]:
    """
    從漫畫名稱中提取所有以 [...] 包裹的文字作為「預設標籤」。
    例如 [黒本君] JCわからせ性教育 [無修正] [DL版]
    → ["黒本君", "無修正", "DL版"]

    只回傳使用者在掃描時一眼就能看到的推測標籤，
    不進行任何外部查詢或 AI 推斷。
    """
    raw_matches = _AUTO_TAG_RE.findall(name)
    seen: set[str] = set()
    tags: list[str] = []
    for raw in raw_matches:
        tag = raw.strip()
        if not tag:
            continue
        if len(tag) > 80:
            continue
        if tag.lower() in (t.lower() for t in _AUTO_TAG_BLACKLIST):
            continue
        if tag.lower() not in (t.lower() for t in seen):
            tags.append(tag)
            seen.add(tag)
    return tags


# ------------------------------------------------------------------
# 通用封面尋找函數（兩段式偵測）
# ------------------------------------------------------------------
def get_cover_filename(file_list: list[str]) -> Optional[str]:
    """
    通用的兩段式封面偵測函數。
    適用於壓縮檔的 namelist() 清單或實體資料夾的檔案路徑清單。

    階段一（精準打擊）：使用 Regex 比對檔名（忽略路徑前綴，只看 basename）
    階段二（終極防線）：過濾出所有圖片檔，以 natsort 自然排序後，
                       強制回傳排序後的第一張圖片

    :param file_list: 檔案名稱清單（可含路徑前綴，例如 "vol01/cover.jpg"）
    :return: 最適合當封面的檔案名稱，找不到圖片則回傳 None
    """
    if not file_list:
        return None

    # --- 階段一：Regex 精準比對 ---
    # 只比對純檔名（去除路徑），避免資料夾名稱干擾
    for pattern in COVER_PRIORITY_PATTERNS:
        for fname in file_list:
            basename = os.path.basename(fname)
            if pattern.match(basename):
                return fname

    # --- 階段二：natsort 自然排序 fallback ---
    # 過濾出所有圖片檔案
    imgs = [
        f for f in file_list
        if os.path.splitext(f)[1].lower() in _IMG_EXTS
    ]
    if not imgs:
        return None

    # 使用 natsort 做自然排序（人類直覺的數字順序）
    # 例如：page_2.jpg → page_9.jpg → page_10.jpg（而非 page_10, page_2, page_9）
    if _NATSORT_AVAILABLE and natsort is not None:
        return natsort.natsorted(imgs)[0]
    else:
        # fallback：標準字母排序（無 natsort 時）
        return sorted(imgs, key=lambda f: os.path.basename(f).lower())[0]


class MangaScanner:
    """漫畫掃描器：掃描目錄結構、提取封面、建立漫畫清單"""

    def __init__(
        self,
        root_folder: str,
        thumbnail_manager: ThumbnailManager,
        cover_manager: Optional[CoverManager] = None,
        tag_manager: Optional[TagManager] = None,
    ) -> None:
        """
        初始化掃描器
        :param root_folder: 漫畫總資料夾的絕對路徑
        :param thumbnail_manager: ThumbnailManager 實例，用於生成縮圖
        :param cover_manager: CoverManager 實例，用於查詢自訂封面
        :param tag_manager: TagManager 實例，用於自動標籤建立
        """
        self.root = Path(root_folder).resolve()
        self.thumbnail_mgr = thumbnail_manager
        self.cover_mgr = cover_manager or CoverManager()
        self.tag_mgr = tag_manager or TagManager()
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
    # 在資料夾中尋找封面圖片（fast path，使用 scandir + early exit）
    # ------------------------------------------------------------------
    # 快速掃描上限，減少 SMB/NAS 網路往返延遲
    _COVER_SCAN_MAX_ENTRIES = 60
    _COVER_SCAN_MAX_IMAGES = 15

    def _find_cover(self, folder: Path) -> Optional[Path]:
        """
        使用 os.scandir() 單次遍歷搭配 early exit 尋找封面圖片。
        收集到足夠圖片後即停止遍歷，避免在大型目錄或 SMB/NAS 上
        產生大量不必要的網路往返延遲（RTT）。

        :param folder: 漫畫資料夾路徑
        :return: 封面圖片路徑，找不到則回傳 None
        """
        image_entries: list[os.DirEntry] = []

        try:
            with os.scandir(folder) as entries:
                for i, entry in enumerate(entries):
                    if i >= self._COVER_SCAN_MAX_ENTRIES:
                        break
                    if not entry.is_file():
                        continue
                    ext = os.path.splitext(entry.name)[1].lower()
                    if ext not in _IMG_EXTS:
                        continue
                    image_entries.append(entry)
                    if len(image_entries) >= self._COVER_SCAN_MAX_IMAGES:
                        break
        except OSError as e:
            _safe_print(f"[scan] scandir error {folder}: {e}")
            return None

        if not image_entries:
            return None

        # 使用自然排序確保圖片順序一致性
        if _NATSORT_AVAILABLE and natsort is not None:
            image_entries = natsort.natsorted(image_entries, key=lambda e: e.name)
        else:
            image_entries.sort(key=lambda e: e.name.lower())

        # 使用通用兩段式封面偵測
        file_names = [e.name for e in image_entries]
        best_name = get_cover_filename(file_names)

        if best_name:
            for entry in image_entries:
                if entry.name == best_name:
                    return Path(entry.path)

        # 最終 fallback：取排序後第一張圖片
        return Path(image_entries[0].path)

    # ------------------------------------------------------------------
    # 自動標籤處理 — 解析並建立標籤定義 + 對應
    # ------------------------------------------------------------------
    def _apply_auto_tags(self, manga_id: str, name: str) -> list[str]:
        """
        從漫畫名稱解析自動標籤，建立標籤定義（若不存在），
        並在 manga_tags.json 中建立對應。
        :return: 自動標籤文字清單
        """
        tags = _parse_auto_tags(name)
        if not tags:
            return []
        tag_ids = []
        for tag_name in tags:
            tid = self.tag_mgr.ensure_auto_definition(tag_name)
            if tid and tid not in tag_ids:
                tag_ids.append(tid)
        # 合併現有標記（保留使用者手動設定的標籤）
        existing = self.tag_mgr.get_manga_tags(manga_id)
        existing_user = [tid for tid in existing
                         if not any(t.get("id") == tid and t.get("is_auto")
                                    for t in self.tag_mgr._definitions)]
        merged = list(dict.fromkeys(tag_ids + existing_user))
        self.tag_mgr.set_manga_tags(manga_id, merged)
        return tags

    # ------------------------------------------------------------------
    # 計算資料夾中的圖片數量（原方法）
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
            "type": "folder",
            "auto_tags": self._apply_auto_tags(manga_id, folder.name),
        }
        self._manga_list.append(manga_info)

    # ------------------------------------------------------------------
    # 掃描單一壓縮檔（ZIP/CBZ/RAR/CBR）
    # ------------------------------------------------------------------
    def _scan_single_archive(self, archive_path: Path, valid_ids: set) -> None:
        """
        掃描單一漫畫壓縮檔。
        核心要求：絕不解壓到實體硬碟，所有操作在記憶體中完成。

        流程：
        1. 讀取壓縮檔內檔案清單
        2. 使用 get_cover_filename() 找出封面
        3. 從記憶體讀取封面 → 直接生成縮圖快取
        4. 計算內部圖片數量
        """
        ext = archive_path.suffix.lower()

        # 檢查 RAR 支援
        if ext in _RAR_EXTENSIONS and not _RARFILE_AVAILABLE:
            _safe_print(f"[scan] skipping RAR (unrar not installed): {archive_path.name}")
            return

        # 產生漫畫 ID
        relative = archive_path.relative_to(self.root)
        manga_id = self.make_id(relative)
        valid_ids.add(manga_id)

        has_cover = True
        image_count = 0

        try:
            if ext in (".zip", ".cbz"):
                # --- ZIP / CBZ 處理 ---
                with zipfile.ZipFile(archive_path, "r") as zf:
                    file_list = zf.namelist()
                    cover_name = get_cover_filename(file_list)
                    image_count = sum(
                        1 for f in file_list
                        if os.path.splitext(f)[1].lower() in _IMG_EXTS
                    )

                    if cover_name:
                        source_mtime = archive_path.stat().st_mtime
                        if not self.thumbnail_mgr.is_cached(manga_id, source_mtime):
                            cover_bytes = zf.read(cover_name)
                            self.thumbnail_mgr.generate_from_bytes(cover_bytes, manga_id)
                    else:
                        has_cover = False
                        _safe_print(f"[scan] no cover in archive: {archive_path.name}")

            elif ext in _RAR_EXTENSIONS and _RARFILE_AVAILABLE and rarfile is not None:
                # --- RAR / CBR 處理 ---
                with rarfile.RarFile(archive_path, "r") as rf:
                    file_list = rf.namelist()
                    cover_name = get_cover_filename(file_list)
                    image_count = sum(
                        1 for f in file_list
                        if os.path.splitext(f)[1].lower() in _IMG_EXTS
                    )

                    if cover_name:
                        source_mtime = archive_path.stat().st_mtime
                        if not self.thumbnail_mgr.is_cached(manga_id, source_mtime):
                            cover_bytes = rf.read(cover_name)
                            self.thumbnail_mgr.generate_from_bytes(cover_bytes, manga_id)
                    else:
                        has_cover = False
                        _safe_print(f"[scan] no cover in archive: {archive_path.name}")

        except Exception as e:
            _safe_print(f"[scan] archive read error {archive_path.name}: {e}")
            # 即使讀取失敗，仍納入清單（讓使用者知道該檔案存在）
            has_cover = False

        # --- 檢查是否有自訂封面 ---
        cover_path = None
        if not has_cover:
            custom_cover = self.cover_mgr.get_cover_path(manga_id)
            if custom_cover:
                cover_path = custom_cover
                has_cover = True
                _safe_print(f"[scan] using custom cover for archive: {archive_path.name}")

        # --- 建立漫畫中繼資料 ---
        manga_info = {
            "id": manga_id,
            "name": archive_path.stem,  # 檔名不含副檔名
            "relative_path": str(relative).replace("\\", "/"),
            "full_path": str(archive_path),
            "cover_path": str(cover_path) if cover_path else None,
            "has_cover": has_cover,
            "is_custom_cover": (
                cover_path is not None
                and self.cover_mgr.has_custom_cover(manga_id)
            ),
            "file_count": image_count,
            "date_modified": datetime.fromtimestamp(
                archive_path.stat().st_mtime, tz=timezone.utc
            ).isoformat(),
            "type": "archive",
            "auto_tags": self._apply_auto_tags(manga_id, archive_path.stem),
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

        # 收集所有壓縮檔（ZIP/CBZ/RAR/CBR）
        archives = [
            f for f in self.root.iterdir()
            if f.is_file()
            and f.suffix.lower() in ARCHIVE_EXTENSIONS
            and not f.name.startswith(".")        # 跳過隱藏檔案
        ]
        archives.sort(key=lambda f: f.name.lower())

        total = len(subdirs) + len(archives)
        _safe_print(f"[scan] found {len(subdirs)} dirs + {len(archives)} archives in: {self.root}")

        self._manga_list = []
        valid_ids: set[str] = set()

        # 掃描實體資料夾
        for idx, folder in enumerate(subdirs):
            try:
                self._scan_single_folder(folder, valid_ids)
            except Exception as e:
                _safe_print(f"[scan] skipped bad folder {folder.name}: {e}")

            if progress_callback:
                progress_callback(idx + 1, total)

        # 掃描壓縮檔
        offset = len(subdirs)
        for idx, archive in enumerate(archives):
            try:
                self._scan_single_archive(archive, valid_ids)
            except Exception as e:
                _safe_print(f"[scan] skipped bad archive {archive.name}: {e}")

            if progress_callback:
                progress_callback(offset + idx + 1, total)

        # 清理不再有效的孤立快取
        self.thumbnail_mgr.clean_orphans(valid_ids)

        coverless = sum(1 for m in self._manga_list if not m["has_cover"])
        _safe_print(f"[scan] done: {len(self._manga_list)} manga ({coverless} without cover)")
        return self._manga_list

    @property
    def manga_list(self) -> list[dict]:
        """取得掃描後的漫畫清單"""
        return self._manga_list