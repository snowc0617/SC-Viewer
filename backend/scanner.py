"""
SC-Viewer 漫畫掃描模組
======================
負責遞迴掃描使用者指定的「漫畫總資料夾」，找出所有含圖片的資料夾、壓縮檔與 PDF（漫畫），
並為每個漫畫提取封面圖片、計算檔案數量等中繼資料。

目錄判定規則：
- 含有圖片的資料夾會列為漫畫；若其下仍有子資料夾／壓縮檔／PDF（混合資料夾），會同時繼續向下遞迴掃描
- 僅含子項目而無直接圖片的分類資料夾視為容器，僅遞迴深入、不列為 0 頁漫畫
- 完全空的資料夾（無圖片亦無子漫畫）直接忽略
- 具備最大深度限制（MAX_SCAN_DEPTH）與符號連結循環／越界防護

封面提取優先順序：
1. cover.* / Cover.* / COVER.*
2. folder.* / Folder.*
3. 001.* / 0001.* / 01.* / vol.01.* / vol_01.*
4. 自然排序後的第一個圖片檔（natsort）
5. 使用者自訂封面（若以上皆無且使用者曾手動設定）

支援格式：
- 實體資料夾（傳統漫畫目錄，支援多層巢狀分類）
- ZIP / CBZ 壓縮檔
- RAR / CBR 壓縮檔（需安裝 unrar 命令列工具）
- PDF 檔（需安裝 pypdfium2，頁面於記憶體渲染為圖片）
"""

import copy
import hashlib
import io
import os
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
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

# 冷掃描併發執行緒上限：保守取 4 以兼顧 SSD 多核提速與 HDD/NAS 避免磁頭劇烈尋道
SCAN_MAX_WORKERS = min(4, max(1, os.cpu_count() or 4))
# 項目數達到此門檻才啟用執行緒池，極小目錄走同步路徑免除建池開銷
_SCAN_PARALLEL_THRESHOLD = 3
# 遞迴掃描最大深度（根目錄 depth=0，頂層子目錄 depth=1，防止異常超深目錄樹）
MAX_SCAN_DEPTH = 10
# 葉目錄 mtime 捷徑的安全緩衝視窗（2 秒內剛異動過的目錄不走捷徑，防止同秒時間戳競態漏掃）
_LEAF_MTIME_GRACE_NS = 2_000_000_000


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
        # 掃描時收集的漫畫項目相對路徑清單（供掃描清單快取與增量掃描比對）
        self._top_level_names: list[str] = []
        # 掃描時記錄的葉目錄 mtime_ns（無子資料夾／壓縮檔／PDF 的目錄，供快取驗證快速跳過）
        self._leaf_dirs: dict[str, int] = {}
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

    @staticmethod
    def _pick_cover_from_candidates(
        cover_candidates: list[tuple[str, str]],
    ) -> Optional[Path]:
        """從 (檔名, 完整路徑) 候選清單中依優先規則選出最佳封面路徑。"""
        if not cover_candidates:
            return None
        file_names = [name for name, _ in cover_candidates]
        best_name = get_cover_filename(file_names)
        if best_name:
            for name, path in cover_candidates:
                if name == best_name:
                    return Path(path)
        return Path(cover_candidates[0][1])

    # ------------------------------------------------------------------
    # 單次 os.scandir() 同時尋找封面圖片與計算圖片總數（取代 1 次 scandir + 8 次 glob）
    # ------------------------------------------------------------------
    @staticmethod
    def _inspect_folder_images(folder: Path) -> tuple[Optional[Path], int]:
        """
        以單次 os.scandir() 同時完成「封面偵測」與「圖片總數統計」，
        將原本每部資料夾漫畫 9 次目錄列舉（1 次 scandir + 8 次 glob）降至 1 次。

        :param folder: 漫畫資料夾路徑
        :return: (封面圖片路徑或 None, 圖片檔案總數)
        """
        cover_candidates: list[tuple[str, str]] = []  # (name, full_path)
        image_count = 0

        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        if not entry.is_file():
                            continue
                    except OSError:
                        continue
                    ext = os.path.splitext(entry.name)[1].lower()
                    if ext in ALLOWED_EXTENSIONS:
                        image_count += 1
                    if ext in _IMG_EXTS:
                        cover_candidates.append((entry.name, entry.path))
        except OSError as e:
            _safe_print(f"[scan] scandir error {folder}: {e}")
            return None, 0

        return MangaScanner._pick_cover_from_candidates(cover_candidates), image_count

    def _find_cover(self, folder: Path) -> Optional[Path]:
        """在資料夾中尋找封面圖片（委派給單次 scandir 的 _inspect_folder_images）"""
        cover_path, _ = self._inspect_folder_images(folder)
        return cover_path

    # ------------------------------------------------------------------
    # 自動標籤處理 — 解析並建立標籤定義 + 對應（批次寫盤）
    # ------------------------------------------------------------------
    def _apply_auto_tags(self, manga_id: str, name: str) -> tuple[list[str], list[str]]:
        """
        從漫畫名稱解析自動標籤，建立標籤定義（僅更新記憶體，掃描結束由
        _flush_auto_tags 一次寫盤），並將標記對應累積到批次緩衝區。

        :return: (自動標籤文字清單, 合併後的標籤 ID 清單)
        """
        tags = _parse_auto_tags(name)
        if not tags:
            return [], []

        ensure_fn = getattr(
            self.tag_mgr,
            "batch_ensure_auto_definition",
            self.tag_mgr.ensure_auto_definition,
        )
        tag_ids = []
        for tag_name in tags:
            tid = ensure_fn(tag_name)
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
        將批次累積的自動標籤定義與標記對應各一次寫入磁碟。
        先落盤 tag_definitions.json（失敗會自動回滾無效定義），再落盤 manga_tags.json，
        確保不會寫出懸空的標籤 ID，且僅在有實際變更時才觸發磁碟 I/O。
        """
        if hasattr(self.tag_mgr, "save_definitions"):
            if not self.tag_mgr.save_definitions():
                _safe_print("[scan] batch save tag definitions failed")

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
    # 計算資料夾中的圖片數量（單次 scandir）
    # ------------------------------------------------------------------
    @staticmethod
    def _count_images(folder: Path) -> int:
        """計算資料夾中所有圖片檔的數量（單次 scandir）"""
        _, count = MangaScanner._inspect_folder_images(folder)
        return count

    # ------------------------------------------------------------------
    # 掃描單一資料夾（Map-Reduce：_prepare_* 純 I/O 可並行，_commit_* 主執行緒寫入）
    # ------------------------------------------------------------------
    def _prepare_folder_item(
        self,
        folder: Path,
        precomputed: Optional[tuple[Optional[Path], int]] = None,
    ) -> dict:
        """
        Worker 安全：掃描單一資料夾、生成封面縮圖並組裝中繼資料（不修改任何共享狀態）。
        若呼叫端已於目錄走訪時完成 scandir，可透過 precomputed 重用 (cover_path, image_count)
        避免重複列舉目錄。
        """
        relative = folder.relative_to(self.root)
        manga_id = self.make_id(relative)

        # 重用走訪結果或單次 scandir 同時找封面與計數
        if precomputed is not None:
            cover_path, image_count = precomputed
        else:
            cover_path, image_count = self._inspect_folder_images(folder)
        has_cover = True

        if cover_path is None:
            custom_cover = self.cover_mgr.get_cover_path(manga_id)
            if custom_cover:
                cover_path = custom_cover
                has_cover = True
                try:
                    _safe_print(f"[scan] using custom cover: {folder.name}")
                except UnicodeEncodeError:
                    pass
            else:
                has_cover = False
                try:
                    _safe_print(f"[scan] no cover: {folder.name}")
                except UnicodeEncodeError:
                    pass

        source_mtime: Optional[float] = None
        if cover_path and cover_path.exists():
            source_mtime = cover_path.stat().st_mtime
            if not self.thumbnail_mgr.is_cached(manga_id, source_mtime):
                self.thumbnail_mgr.generate(cover_path, manga_id)

        return {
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
            "file_count": image_count,
            "date_modified": datetime.fromtimestamp(
                folder.stat().st_mtime, tz=timezone.utc
            ).isoformat(),
            "type": "folder",
            "auto_tags": [],
            "source_mtime": source_mtime,
        }

    def _commit_prepared_item(self, manga_info: Optional[dict], valid_ids: set) -> None:
        """
        在主掃描執行緒依序提交單筆掃描結果：登錄 valid_ids、套用自動標籤、加入 _manga_list。
        """
        if manga_info is None:
            return
        manga_id = manga_info["id"]
        valid_ids.add(manga_id)
        parsed_auto_tags, _ = self._apply_auto_tags(manga_id, manga_info["name"])
        manga_info["auto_tags"] = parsed_auto_tags
        self._manga_list.append(manga_info)

    def _scan_single_folder(self, folder: Path, valid_ids: set) -> None:
        """
        掃描單一漫畫資料夾，提取封面、生成縮圖、建立中繼資料。
        此方法內部的任何例外都會被 scan() 捕獲，
        確保一個資料夾出錯不會導致整個掃描失敗。
        """
        manga_info = self._prepare_folder_item(folder)
        self._commit_prepared_item(manga_info, valid_ids)

    # ------------------------------------------------------------------
    # 掃描單一壓縮檔（ZIP/CBZ/RAR/CBR）
    # ------------------------------------------------------------------
    def _prepare_archive_item(self, archive_path: Path) -> Optional[dict]:
        """
        Worker 安全：掃描單一漫畫壓縮檔（絕不解壓到硬碟，不修改任何共享狀態）。
        """
        ext = archive_path.suffix.lower()

        if ext in _RAR_EXTENSIONS and not _RARFILE_AVAILABLE:
            _safe_print(f"[scan] skipping RAR (unrar not installed): {archive_path.name}")
            return None

        relative = archive_path.relative_to(self.root)
        manga_id = self.make_id(relative)

        has_cover = True
        image_count = 0

        try:
            source_mtime: Optional[float] = archive_path.stat().st_mtime

            if ext in (".zip", ".cbz"):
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
            has_cover = False
            source_mtime = None

        cover_path = None
        if not has_cover:
            custom_cover = self.cover_mgr.get_cover_path(manga_id)
            if custom_cover:
                cover_path = custom_cover
                has_cover = True
                _safe_print(f"[scan] using custom cover for archive: {archive_path.name}")

        return {
            "id": manga_id,
            "name": archive_path.stem,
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
            "auto_tags": [],
            "source_mtime": source_mtime,
        }

    def _scan_single_archive(self, archive_path: Path, valid_ids: set) -> None:
        """
        掃描單一漫畫壓縮檔。
        核心要求：絕不解壓到實體硬碟，所有操作在記憶體中完成。
        """
        manga_info = self._prepare_archive_item(archive_path)
        self._commit_prepared_item(manga_info, valid_ids)

    # ------------------------------------------------------------------
    # 掃描單一 PDF 檔
    # ------------------------------------------------------------------
    def _prepare_pdf_item(self, pdf_path: Path) -> Optional[dict]:
        """
        Worker 安全：掃描單一 PDF 漫畫檔（記憶體渲染封面，不修改任何共享狀態）。
        """
        if not _PDF_AVAILABLE:
            _safe_print(f"[scan] skipping PDF (pypdfium2 not installed): {pdf_path.name}")
            return None

        relative = pdf_path.relative_to(self.root)
        manga_id = self.make_id(relative)

        has_cover = True
        page_count = 0

        try:
            source_mtime: Optional[float] = pdf_path.stat().st_mtime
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
            has_cover = False
            source_mtime = None

        cover_path = None
        if not has_cover:
            custom_cover = self.cover_mgr.get_cover_path(manga_id)
            if custom_cover:
                cover_path = custom_cover
                has_cover = True
                _safe_print(f"[scan] using custom cover for pdf: {pdf_path.name}")

        return {
            "id": manga_id,
            "name": pdf_path.stem,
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
            "auto_tags": [],
            "source_mtime": source_mtime,
        }

    def _scan_single_pdf(self, pdf_path: Path, valid_ids: set) -> None:
        """
        掃描單一 PDF 漫畫檔。
        封面取自第一頁（記憶體渲染），檔案數量為 PDF 頁數。
        """
        manga_info = self._prepare_pdf_item(pdf_path)
        self._commit_prepared_item(manga_info, valid_ids)

    # ------------------------------------------------------------------
    # 收集根目錄頂層項目（單次 scandir 遍歷）
    # ------------------------------------------------------------------
    IGNORED_ENTRY_NAMES = frozenset({
        "__macosx",
        "@eadir",
        "#recycle",
        "@recycle",
        ".@__thumb",
        "lost+found",
        "$recycle.bin",
        "system volume information",
    })

    @staticmethod
    def is_ignored_entry_name(name: str) -> bool:
        """判斷檔案／資料夾名稱是否為隱藏檔或 NAS／作業系統暫存目錄。"""
        return (not name) or name.startswith(".") or (name.lower() in MangaScanner.IGNORED_ENTRY_NAMES)

    @staticmethod
    def collect_root_entries(root: Path) -> tuple[list[Path], list[Path], list[Path]]:
        """
        以單次 os.scandir 收集根目錄的頂層項目（子資料夾、壓縮檔、PDF）。
        取代原本三次 iterdir() 遍歷，減少 SMB/NAS 上的網路往返次數。
        過濾規則統一由 is_ignored_entry_name() 判斷（含 .開頭、__MACOSX 與常見 NAS 系統目錄）。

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
                    if MangaScanner.is_ignored_entry_name(name):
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

    @staticmethod
    def _collect_entries_recursive(
        root: Path,
        *,
        max_depth: int = MAX_SCAN_DEPTH,
        leaf_dir_mtimes: Optional[dict[str, int]] = None,
        previous_entries: Optional[set[str]] = None,
    ) -> tuple[
        list[Path],
        list[Path],
        list[Path],
        dict[Path, tuple[Optional[Path], int]],
        dict[str, int],
    ]:
        """
        遞迴收集根目錄下所有漫畫項目（含圖片的資料夾、壓縮檔、PDF）：
        - 含直接圖片的資料夾列為漫畫；若底下同時有子資料夾／壓縮檔／PDF（混合資料夾），
          會繼續向下遞迴掃描，不會遺漏子作品
        - 無直接圖片的資料夾視為分類容器（若無任何子項目則為空資料夾），本身不列為漫畫
        - 跳過隱藏／NAS 系統目錄、防止符號連結循環或逃出根目錄，並受 max_depth 上限保護
        - 若提供 leaf_dir_mtimes 與 previous_entries，對 mtime_ns 未變且超過安全緩衝期的
          葉目錄直接略過 os.scandir()，維持單層／分類書庫的啟動秒開效能

        :return: (manga_folders, archives, pdfs, folder_images, leaf_dirs)
        """
        try:
            root_resolved = root.resolve()
        except OSError as e:
            _safe_print(f"[scan] resolve root error {root}: {e}")
            return [], [], [], {}, {}

        if not root_resolved.is_dir():
            return [], [], [], {}, {}

        visited_dirs: set[Path] = {root_resolved}
        manga_folders: list[Path] = []
        archives: list[Path] = []
        pdfs: list[Path] = []
        folder_images: dict[Path, tuple[Optional[Path], int]] = {}
        new_leaf_dirs: dict[str, int] = {}
        now_ns = time.time_ns()

        def _rel_str(path: Path) -> str:
            return str(path.relative_to(root_resolved)).replace("\\", "/")

        def _walk(current_dir: Path, depth: int) -> None:
            cover_candidates: list[tuple[str, str]] = []
            image_count = 0
            child_dirs: list[tuple[Path, str, Optional[int]]] = []
            has_child_items = False

            try:
                with os.scandir(current_dir) as entries:
                    for entry in entries:
                        name = entry.name
                        if MangaScanner.is_ignored_entry_name(name):
                            continue
                        try:
                            is_sym = entry.is_symlink()
                            if entry.is_dir(follow_symlinks=True):
                                entry_path = Path(entry.path)
                                resolved = entry_path.resolve()
                                if is_sym and not resolved.is_relative_to(root_resolved):
                                    continue
                                if resolved in visited_dirs:
                                    continue
                                visited_dirs.add(resolved)
                                has_child_items = True
                                rel = _rel_str(entry_path)
                                try:
                                    mtime_ns = entry.stat(follow_symlinks=False).st_mtime_ns
                                except OSError:
                                    mtime_ns = None
                                child_dirs.append((entry_path, rel, mtime_ns))
                            elif entry.is_file(follow_symlinks=True):
                                entry_path = Path(entry.path)
                                if is_sym:
                                    resolved = entry_path.resolve()
                                    if not resolved.is_relative_to(root_resolved):
                                        continue
                                ext = os.path.splitext(name)[1].lower()
                                if ext in ARCHIVE_EXTENSIONS:
                                    has_child_items = True
                                    archives.append(entry_path)
                                elif ext in PDF_EXTENSIONS:
                                    has_child_items = True
                                    pdfs.append(entry_path)
                                elif depth > 0:
                                    if ext in ALLOWED_EXTENSIONS:
                                        image_count += 1
                                    if ext in _IMG_EXTS:
                                        cover_candidates.append((name, entry.path))
                        except OSError:
                            continue
            except OSError as e:
                _safe_print(f"[scan] scandir error {current_dir}: {e}")
                return

            if depth > 0:
                if image_count > 0:
                    cover_path = MangaScanner._pick_cover_from_candidates(cover_candidates)
                    manga_folders.append(current_dir)
                    folder_images[current_dir] = (cover_path, image_count)
                if not has_child_items:
                    rel = _rel_str(current_dir)
                    try:
                        new_leaf_dirs[rel] = current_dir.stat().st_mtime_ns
                    except OSError:
                        pass

            if depth < max_depth:
                for child_path, child_rel, child_mtime_ns in child_dirs:
                    if (
                        leaf_dir_mtimes is not None
                        and previous_entries is not None
                        and child_mtime_ns is not None
                        and leaf_dir_mtimes.get(child_rel) == child_mtime_ns
                        and (now_ns - child_mtime_ns) >= _LEAF_MTIME_GRACE_NS
                    ):
                        new_leaf_dirs[child_rel] = child_mtime_ns
                        if child_rel in previous_entries:
                            manga_folders.append(child_path)
                        continue
                    _walk(child_path, depth + 1)

        _walk(root_resolved, 0)

        manga_folders.sort(key=lambda p: _rel_str(p).lower())
        archives.sort(key=lambda p: _rel_str(p).lower())
        pdfs.sort(key=lambda p: _rel_str(p).lower())
        return manga_folders, archives, pdfs, folder_images, new_leaf_dirs

    @staticmethod
    def collect_manga_entries(
        root: Path,
        *,
        max_depth: int = MAX_SCAN_DEPTH,
        leaf_dir_mtimes: Optional[dict[str, int]] = None,
        previous_entries: Optional[set[str]] = None,
    ) -> tuple[list[Path], list[Path], list[Path]]:
        """
        遞迴收集根目錄下所有漫畫項目（含圖片的資料夾、壓縮檔、PDF）。
        封裝 _collect_entries_recursive()，供外部與快取驗證共用。
        """
        folders, archives, pdfs, _, _ = MangaScanner._collect_entries_recursive(
            root,
            max_depth=max_depth,
            leaf_dir_mtimes=leaf_dir_mtimes,
            previous_entries=previous_entries,
        )
        return folders, archives, pdfs

    @staticmethod
    def collect_entry_relpaths(
        root: Path,
        *,
        max_depth: int = MAX_SCAN_DEPTH,
        leaf_dir_mtimes: Optional[dict[str, int]] = None,
        previous_entries: Optional[set[str]] = None,
    ) -> tuple[list[str], dict[str, int]]:
        """
        遞迴收集根目錄下所有漫畫項目的正規化相對路徑清單與葉目錄 mtime 對應表，
        供 ScanCacheManager 驗證與儲存使用。
        """
        root_resolved = root.resolve()
        folders, archives, pdfs, _, leaf_dirs = MangaScanner._collect_entries_recursive(
            root_resolved,
            max_depth=max_depth,
            leaf_dir_mtimes=leaf_dir_mtimes,
            previous_entries=previous_entries,
        )
        relpaths = [
            str(p.relative_to(root_resolved)).replace("\\", "/")
            for p in (folders + archives + pdfs)
        ]
        return relpaths, leaf_dirs

    # ------------------------------------------------------------------
    # 共用掃描排程（Map-Reduce 多執行緒 + 順序還原，供 scan / scan_incremental 共用）
    # ------------------------------------------------------------------
    def _has_custom_scan_hooks(self) -> bool:
        """檢查 _scan_single_* 是否被測試 monkeypatch 或子類覆寫"""
        cls = type(self)
        return (
            cls._scan_single_folder is not _DEFAULT_SCAN_SINGLE_FOLDER
            or cls._scan_single_archive is not _DEFAULT_SCAN_SINGLE_ARCHIVE
            or cls._scan_single_pdf is not _DEFAULT_SCAN_SINGLE_PDF
            or "_scan_single_folder" in self.__dict__
            or "_scan_single_archive" in self.__dict__
            or "_scan_single_pdf" in self.__dict__
        )

    def _run_scan_tasks(
        self,
        subdirs: list[Path],
        archives: list[Path],
        pdfs: list[Path],
        valid_ids: set[str],
        progress_callback=None,
        folder_images: Optional[dict[Path, tuple[Optional[Path], int]]] = None,
    ) -> None:
        """
        執行一批掃描任務（資料夾 + 壓縮檔 + PDF）：
        - 項目數 < _SCAN_PARALLEL_THRESHOLD 或被測試覆寫 hook 時走同步路徑
        - 否則使用 ThreadPoolExecutor(max_workers=SCAN_MAX_WORKERS) 並行執行純 I/O 與縮圖生成，
          全部完成後於主執行緒依原順序組裝 _manga_list 與自動標籤（零鎖競爭、順序確定）。
        """
        tasks: list[tuple[str, Path]] = (
            [("folder", p) for p in subdirs]
            + [("archive", p) for p in archives]
            + [("pdf", p) for p in pdfs]
        )
        total = len(tasks)

        # 開始掃描前先回報總數，讓前端能顯示 0 / total 的進度（total 可能為 0）
        if progress_callback:
            progress_callback(0, total, "")

        if total == 0:
            return

        use_parallel = (
            total >= _SCAN_PARALLEL_THRESHOLD
            and SCAN_MAX_WORKERS > 1
            and not self._has_custom_scan_hooks()
        )
        precomputed_map = folder_images or {}

        if not use_parallel:
            has_custom = self._has_custom_scan_hooks()
            handlers = {
                "folder": self._scan_single_folder,
                "archive": self._scan_single_archive,
                "pdf": self._scan_single_pdf,
            }
            for idx, (kind, path) in enumerate(tasks):
                if progress_callback:
                    progress_callback(idx, total, path.name)
                try:
                    if kind == "folder" and not has_custom and path in precomputed_map:
                        item = self._prepare_folder_item(path, precomputed=precomputed_map[path])
                        self._commit_prepared_item(item, valid_ids)
                    else:
                        handlers[kind](path, valid_ids)
                except Exception as e:
                    _safe_print(f"[scan] skipped bad {kind} {path.name}: {e}")
        else:
            def _prepare_folder_with_cache(p: Path) -> dict:
                return self._prepare_folder_item(p, precomputed=precomputed_map.get(p))

            prep_handlers = {
                "folder": _prepare_folder_with_cache,
                "archive": self._prepare_archive_item,
                "pdf": self._prepare_pdf_item,
            }
            prepared: list[Optional[dict]] = [None] * total
            max_workers = min(SCAN_MAX_WORKERS, total)

            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                future_map = {
                    executor.submit(prep_handlers[kind], path): (idx, kind, path)
                    for idx, (kind, path) in enumerate(tasks)
                }
                completed = 0
                for future in as_completed(future_map):
                    idx, kind, path = future_map[future]
                    try:
                        prepared[idx] = future.result()
                    except Exception as e:
                        _safe_print(f"[scan] skipped bad {kind} {path.name}: {e}")
                    if progress_callback:
                        progress_callback(completed, total, path.name)
                    completed += 1

            # 依原始輸入順序在單一主執行緒提交（保證清單順序確定且 TagManager 零競爭）
            for item in prepared:
                self._commit_prepared_item(item, valid_ids)

        # 所有項目完成 → 回報 100%
        if progress_callback:
            progress_callback(total, total, "")

    # ------------------------------------------------------------------
    # 執行掃描
    # ------------------------------------------------------------------
    def scan(self, progress_callback=None) -> list[dict]:
        """
        遞迴掃描漫畫總資料夾中的所有漫畫（含圖片資料夾、壓縮檔、PDF）。
        完全空資料夾與純容器資料夾不會列入清單；混合資料夾會同時列為漫畫並繼續往下掃描。

        :param progress_callback: 可選的進度回呼函式 (current, total, name)，
            current 為已完成項目數，name 為目前正在掃描的漫畫名稱
        :return: 漫畫中繼資料清單
        """
        if not self.root.exists() or not self.root.is_dir():
            _safe_print(f"[scan] directory does not exist: {self.root}")
            return []

        # 遞迴單次 scandir 收集所有漫畫項目（含圖片的資料夾 + 壓縮檔 + PDF）與葉目錄 mtime
        subdirs, archives, pdfs, folder_images, leaf_dirs = self._collect_entries_recursive(
            self.root
        )
        # 記錄所有漫畫項目的正規化相對路徑（供 scan_cache 驗證與增量掃描使用）
        self._top_level_names = [
            str(p.relative_to(self.root)).replace("\\", "/")
            for p in (subdirs + archives + pdfs)
        ]
        self._leaf_dirs = leaf_dirs

        _safe_print(
            f"[scan] found {len(subdirs)} dirs + {len(archives)} archives + {len(pdfs)} pdfs in: {self.root}"
        )

        self._manga_list = []
        self._pending_tag_updates = {}
        valid_ids: set[str] = set()

        self._run_scan_tasks(
            subdirs,
            archives,
            pdfs,
            valid_ids,
            progress_callback,
            folder_images=folder_images,
        )

        # 批次寫入自動標籤定義與標記（僅在掃描結束時各寫入一次）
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
        """取得掃描時收集到的漫畫項目相對路徑清單（供 scan_cache 驗證）"""
        return list(self._top_level_names)

    @property
    def leaf_dirs(self) -> dict[str, int]:
        """取得掃描時記錄的葉目錄 mtime_ns 對應表（供 scan_cache 驗證跳過未變更葉目錄）"""
        return dict(self._leaf_dirs)

    # ------------------------------------------------------------------
    # 增量掃描（有項目增刪時，只掃描變更的項目）
    # ------------------------------------------------------------------
    def scan_incremental(
        self,
        previous: list[dict],
        previous_top_level: list[str],
        progress_callback=None,
        previous_leaf_dirs: Optional[dict[str, int]] = None,
    ) -> list[dict]:
        """
        以先前快取的漫畫清單為基礎做遞迴增量掃描：
        - 已移除（或已清空無圖片）的項目 → 直接從清單剔除
        - 新增的項目（任意層級）→ 只掃描這些項目（資料夾/壓縮檔/PDF）
        - 未變更的項目 → 沿用快取的中繼資料（不重新生成縮圖）

        :param previous: 先前掃描的漫畫清單（來自 scan_cache）
        :param previous_top_level: 先前掃描時的漫畫項目相對路徑清單
        :param progress_callback: 可選的進度回呼函式 (current, total, name)，
            只計算本次新增/需要掃描的項目
        :param previous_leaf_dirs: 先前快取的葉目錄 mtime_ns 對應表（用於跳過未變更葉目錄）
        :return: 更新後的漫畫清單
        """
        prev_known = set(previous_top_level)
        subdirs, archives, pdfs, folder_images, leaf_dirs = self._collect_entries_recursive(
            self.root,
            leaf_dir_mtimes=previous_leaf_dirs,
            previous_entries=prev_known if previous_leaf_dirs is not None else None,
        )

        def _rel(p: Path) -> str:
            return str(p.relative_to(self.root)).replace("\\", "/")

        self._top_level_names = [_rel(p) for p in (subdirs + archives + pdfs)]
        self._leaf_dirs = leaf_dirs

        current_paths = set(self._top_level_names)
        # 保留仍存在於磁碟上的既有漫畫（依完整 relative_path 比對）
        kept: list[dict] = []
        kept_paths: set[str] = set()
        for m in previous:
            rel = str(m.get("relative_path", "")).replace("\\", "/")
            if rel in current_paths and rel not in kept_paths:
                kept.append(copy.deepcopy(m))
                kept_paths.add(rel)

        # 只掃描尚未出現在既有清單的新增項目（涵蓋任意子層級）
        new_paths = current_paths - kept_paths
        new_subdirs = [d for d in subdirs if _rel(d) in new_paths]
        new_archives = [a for a in archives if _rel(a) in new_paths]
        new_pdfs = [p for p in pdfs if _rel(p) in new_paths]
        total_new = len(new_subdirs) + len(new_archives) + len(new_pdfs)

        _safe_print(
            f"[scan] incremental: keep {len(kept)}, scan {total_new} new items "
            f"({len(new_subdirs)} dirs + {len(new_archives)} archives + {len(new_pdfs)} pdfs)"
        )

        self._manga_list = kept
        self._pending_tag_updates = {}
        valid_ids: set[str] = {m["id"] for m in kept}

        self._run_scan_tasks(
            new_subdirs,
            new_archives,
            new_pdfs,
            valid_ids,
            progress_callback,
            folder_images=folder_images,
        )

        # 批次寫入自動標籤定義與標記（僅各寫一次）
        try:
            self._flush_auto_tags()
        except Exception as e:
            _safe_print(f"[scan] flush auto tags failed: {e}")

        # 清理被移除項目的孤立縮圖
        self.thumbnail_mgr.clean_orphans(valid_ids)

        return self._manga_list


# 記錄原始單項掃描函式參考，供 _has_custom_scan_hooks() 偵測測試 monkeypatch
_DEFAULT_SCAN_SINGLE_FOLDER = MangaScanner._scan_single_folder
_DEFAULT_SCAN_SINGLE_ARCHIVE = MangaScanner._scan_single_archive
_DEFAULT_SCAN_SINGLE_PDF = MangaScanner._scan_single_pdf