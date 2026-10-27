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
- PDF 檔（需安裝 pypdfium2，頁面於記憶體渲染為圖片）
"""

import copy
import hashlib
import io
import os
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .covers import CoverManager
from .pdf import _PDF_AVAILABLE, get_pdf_page_count, render_pdf_cover_png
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
# PDF 副檔名（視為一部漫畫，需要 pypdfium2）
PDF_EXTENSIONS = {".pdf"}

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
        # 掃描時收集的頂層項目名稱（供掃描清單快取驗證使用）
        self._top_level_names: list[str] = []
        # 自動標籤批次緩衝區：manga_id → 合併後的 tag_id 清單（掃描結束後一次寫入）
        self._pending_tag_updates: dict[str, list[str]] = {}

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
    def _apply_auto_tags(self, manga_id: str, name: str) -> tuple[list[str], list[str]]:
        """
        從漫畫名稱解析自動標籤，建立標籤定義（若不存在），
        並將標記對應累積到批次緩衝區（由 scan() 結束時一次寫入磁碟）。

        :return: (自動標籤文字清單, 合併後的標籤 ID 清單)
        """
        tags = _parse_auto_tags(name)
        if not tags:
            return [], []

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
        self._pending_tag_updates[manga_id] = merged
        return tags, merged

    def _flush_auto_tags(self) -> None:
        """
        將批次累積的自動標籤標記一次寫入磁碟。
        僅在標記有實際變更時才寫入 manga_tags.json，
        避免每次掃描都對每部漫畫觸發一次 JSON 檔案寫入。
        """
        if not self._pending_tag_updates:
            return

        changed = False
        for manga_id, tag_ids in self._pending_tag_updates.items():
            current = self.tag_mgr.get_manga_tags(manga_id)
            if set(current) != set(tag_ids):
                self.tag_mgr.batch_set_manga_tags(manga_id, tag_ids)
                changed = True
        self._pending_tag_updates.clear()

        if changed and not self.tag_mgr.save_mappings():
            _safe_print("[scan] batch save manga tags failed")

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
        source_mtime: Optional[float] = None
        if cover_path and cover_path.exists():
            source_mtime = cover_path.stat().st_mtime
            if not self.thumbnail_mgr.is_cached(manga_id, source_mtime):
                self.thumbnail_mgr.generate(cover_path, manga_id)

        # --- 建立漫畫中繼資料 ---
        parsed_auto_tags, _ = self._apply_auto_tags(manga_id, folder.name)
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
            "auto_tags": parsed_auto_tags,
            "source_mtime": source_mtime,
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
            # 檔案的修改時間只需 stat 一次，供縮圖快取驗證與中繼資料共用
            source_mtime = archive_path.stat().st_mtime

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
            source_mtime = None

        # --- 檢查是否有自訂封面 ---
        cover_path = None
        if not has_cover:
            custom_cover = self.cover_mgr.get_cover_path(manga_id)
            if custom_cover:
                cover_path = custom_cover
                has_cover = True
                _safe_print(f"[scan] using custom cover for archive: {archive_path.name}")

        # --- 建立漫畫中繼資料 ---
        parsed_auto_tags, _ = self._apply_auto_tags(manga_id, archive_path.stem)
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
                source_mtime if source_mtime is not None else archive_path.stat().st_mtime,
                tz=timezone.utc,
            ).isoformat(),
            "type": "archive",
            "auto_tags": parsed_auto_tags,
            "source_mtime": source_mtime,
        }
        self._manga_list.append(manga_info)

    # ------------------------------------------------------------------
    # 掃描單一 PDF 檔
    # ------------------------------------------------------------------
    def _scan_single_pdf(self, pdf_path: Path, valid_ids: set) -> None:
        """
        掃描單一 PDF 漫畫檔。
        封面取自第一頁（記憶體渲染），檔案數量為 PDF 頁數。

        需要 pypdfium2 支援；未安裝時由 scan() 直接跳過。
        """
        if not _PDF_AVAILABLE:
            _safe_print(f"[scan] skipping PDF (pypdfium2 not installed): {pdf_path.name}")
            return

        # 產生漫畫 ID
        relative = pdf_path.relative_to(self.root)
        manga_id = self.make_id(relative)
        valid_ids.add(manga_id)

        has_cover = True
        page_count = 0

        try:
            source_mtime = pdf_path.stat().st_mtime
            page_count = get_pdf_page_count(pdf_path)

            if page_count > 0 and not self.thumbnail_mgr.is_cached(manga_id, source_mtime):
                cover_bytes = render_pdf_cover_png(pdf_path)
                if cover_bytes:
                    self.thumbnail_mgr.generate_from_bytes(cover_bytes, manga_id)
                else:
                    has_cover = False
            elif page_count == 0:
                has_cover = False
                _safe_print(f"[scan] no pages in pdf: {pdf_path.name}")
        except Exception as e:
            _safe_print(f"[scan] pdf read error {pdf_path.name}: {e}")
            # 即使讀取失敗，仍納入清單（讓使用者知道該檔案存在）
            has_cover = False
            source_mtime = None

        # --- 檢查是否有自訂封面 ---
        cover_path = None
        if not has_cover:
            custom_cover = self.cover_mgr.get_cover_path(manga_id)
            if custom_cover:
                cover_path = custom_cover
                has_cover = True
                _safe_print(f"[scan] using custom cover for pdf: {pdf_path.name}")

        # --- 建立漫畫中繼資料 ---
        parsed_auto_tags, _ = self._apply_auto_tags(manga_id, pdf_path.stem)
        manga_info = {
            "id": manga_id,
            "name": pdf_path.stem,  # 檔名不含副檔名
            "relative_path": str(relative).replace("\\", "/"),
            "full_path": str(pdf_path),
            "cover_path": str(cover_path) if cover_path else None,
            "has_cover": has_cover,
            "is_custom_cover": (
                cover_path is not None
                and self.cover_mgr.has_custom_cover(manga_id)
            ),
            "file_count": page_count,
            "date_modified": datetime.fromtimestamp(
                source_mtime if source_mtime is not None else pdf_path.stat().st_mtime,
                tz=timezone.utc,
            ).isoformat(),
            "type": "pdf",
            "auto_tags": parsed_auto_tags,
            "source_mtime": source_mtime,
        }
        self._manga_list.append(manga_info)

    # ------------------------------------------------------------------
    # 收集根目錄頂層項目（單次 scandir 遍歷）
    # ------------------------------------------------------------------
    @staticmethod
    def collect_root_entries(root: Path) -> tuple[list[Path], list[Path], list[Path]]:
        """
        以單次 os.scandir 收集根目錄的頂層項目（子資料夾、壓縮檔、PDF）。
        取代原本三次 iterdir() 遍歷，減少 SMB/NAS 上的網路往返次數。
        過濾規則與 scan() 一致：排除 .開頭與 __MACOSX。

        :param root: 根目錄路徑
        :return: (subdirs, archives, pdfs) 各自排序後的清單
        """
        subdirs: list[Path] = []
        archives: list[Path] = []
        pdfs: list[Path] = []

        try:
            with os.scandir(root) as entries:
                for e in entries:
                    name = e.name
                    if name.startswith(".") or name.lower() == "__macosx":
                        continue
                    try:
                        if e.is_dir():
                            subdirs.append(Path(e.path))
                        elif e.is_file():
                            ext = os.path.splitext(name)[1].lower()
                            if ext in ARCHIVE_EXTENSIONS:
                                archives.append(Path(e.path))
                            elif ext in PDF_EXTENSIONS:
                                pdfs.append(Path(e.path))
                    except OSError:
                        continue
        except OSError as e:
            _safe_print(f"[scan] scandir error {root}: {e}")
            return [], [], []

        subdirs.sort(key=lambda d: d.name.lower())
        archives.sort(key=lambda f: f.name.lower())
        pdfs.sort(key=lambda f: f.name.lower())
        return subdirs, archives, pdfs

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

        # 單次 scandir 收集所有頂層項目（子資料夾 + 壓縮檔 + PDF）
        subdirs, archives, pdfs = self.collect_root_entries(self.root)
        # 記錄頂層項目名稱（供 scan_cache 驗證使用）
        self._top_level_names = [p.name for p in (subdirs + archives + pdfs)]

        total = len(subdirs) + len(archives) + len(pdfs)
        _safe_print(f"[scan] found {len(subdirs)} dirs + {len(archives)} archives + {len(pdfs)} pdfs in: {self.root}")

        self._manga_list = []
        self._pending_tag_updates = {}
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

        # 掃描 PDF 檔
        offset = len(subdirs) + len(archives)
        for idx, pdf in enumerate(pdfs):
            try:
                self._scan_single_pdf(pdf, valid_ids)
            except Exception as e:
                _safe_print(f"[scan] skipped bad pdf {pdf.name}: {e}")

            if progress_callback:
                progress_callback(offset + idx + 1, total)

        # 批次寫入自動標籤標記（僅在掃描結束時寫入一次）
        try:
            self._flush_auto_tags()
        except Exception as e:
            _safe_print(f"[scan] flush auto tags failed: {e}")

        # 清理不再有效的孤立快取
        self.thumbnail_mgr.clean_orphans(valid_ids)

        coverless = sum(1 for m in self._manga_list if not m["has_cover"])
        _safe_print(f"[scan] done: {len(self._manga_list)} manga ({coverless} without cover)")
        return self._manga_list

    @property
    def manga_list(self) -> list[dict]:
        """取得掃描後的漫畫清單"""
        return self._manga_list

    @property
    def top_level_names(self) -> list[str]:
        """取得掃描時收集到的頂層項目名稱（供 scan_cache 驗證）"""
        return list(self._top_level_names)

    # ------------------------------------------------------------------
    # 增量掃描（頂層有增刪時，只掃描變更的項目）
    # ------------------------------------------------------------------
    def scan_incremental(self, previous: list[dict], previous_top_level: list[str]) -> list[dict]:
        """
        以先前快取的漫畫清單為基礎做增量掃描：
        - 頂層被移除的項目 → 直接從清單剔除
        - 頂層新增的項目 → 只掃描這些項目（資料夾/壓縮檔/PDF）
        - 未變更的項目 → 沿用快取的中繼資料（不重新列舉/生成縮圖）

        :param previous: 先前掃描的漫畫清單（來自 scan_cache）
        :param previous_top_level: 先前掃描時的頂層項目名稱
        :return: 更新後的漫畫清單
        """
        subdirs, archives, pdfs = self.collect_root_entries(self.root)
        self._top_level_names = [p.name for p in (subdirs + archives + pdfs)]

        current_names = set(self._top_level_names)
        new_names = current_names - set(previous_top_level)

        # 保留頂層仍然存在的項目（防禦：依 relative_path 第一段比對，不存在則剔除）
        kept = [
            copy.deepcopy(m)
            for m in previous
            if m.get("relative_path", "").split("/", 1)[0] in current_names
        ]

        # 只掃描頂層新增的項目
        new_subdirs = [d for d in subdirs if d.name in new_names]
        new_archives = [a for a in archives if a.name in new_names]
        new_pdfs = [p for p in pdfs if p.name in new_names]
        total_new = len(new_subdirs) + len(new_archives) + len(new_pdfs)

        _safe_print(
            f"[scan] incremental: keep {len(kept)}, scan {total_new} new items "
            f"({len(new_subdirs)} dirs + {len(new_archives)} archives + {len(new_pdfs)} pdfs)"
        )

        self._manga_list = kept
        self._pending_tag_updates = {}
        valid_ids: set[str] = {m["id"] for m in kept}

        for folder in new_subdirs:
            try:
                self._scan_single_folder(folder, valid_ids)
            except Exception as e:
                _safe_print(f"[scan] skipped bad folder {folder.name}: {e}")

        for archive in new_archives:
            try:
                self._scan_single_archive(archive, valid_ids)
            except Exception as e:
                _safe_print(f"[scan] skipped bad archive {archive.name}: {e}")

        for pdf in new_pdfs:
            try:
                self._scan_single_pdf(pdf, valid_ids)
            except Exception as e:
                _safe_print(f"[scan] skipped bad pdf {pdf.name}: {e}")

        # 批次寫入自動標籤標記（僅寫一次）
        try:
            self._flush_auto_tags()
        except Exception as e:
            _safe_print(f"[scan] flush auto tags failed: {e}")

        # 清理被移除項目的孤立縮圖
        self.thumbnail_mgr.clean_orphans(valid_ids)

        return self._manga_list