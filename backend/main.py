"""
SC-Viewer 後端 API 伺服器
=========================
FastAPI 應用程式，提供漫畫掃描、縮圖提供、書籤管理、設定同步等 REST API。
所有 API 均以 /api/ 為前綴，僅供本機前端網頁調用。
"""

import asyncio
import base64
import errno
import io
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import zipfile
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

# 確保 backend 目錄在 sys.path 中（供直接執行此檔時使用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import covers as covers_mod
from backend import logging_setup
from backend import paths as paths_mod
from backend.auth import AuthManager, SESSION_COOKIE_NAME
from backend.bookmarks import BookmarkManager
from backend.covers import CoverManager
from backend.duplicates import find_and_sort_duplicates
from backend.metadata import MetadataManager
from backend.next_episode import find_next_episode
from backend.page_cache import PageListCache
from backend.pdf import (
    PDF_PAGE_MAX_WIDTH,
    render_pdf_cover_png,
    render_pdf_page_pil,
    render_pdf_page_png,
    render_pdf_page_thumb_pil,
)
from backend.scan_cache import SCAN_CACHE_VERSION, ScanCacheManager
from backend.scanner import MangaScanner
from backend.scrapers import DEFAULT_EHTAG_NAMESPACES, VALID_SOURCES, ScraperNetworkError
from backend.scrapers.http_client import validate_proxy_url
from backend.scrapers.manager import BatchScrapeAlreadyRunningError, ScrapeManager
from backend.settings import SettingsManager
from backend.shelves import ShelfManager
from backend.tags import DEFAULT_TAG_COLOR, TagManager, is_valid_hex_color
from backend.thumbnail import (
    PAGE_QUALITY_PROFILES,
    TRANSCODE_FORMATS,
    VALID_PAGE_QUALITIES,
    ThumbnailManager,
    is_valid_cache_id,
    resolve_page_format,
)
from backend.utils import safe_print as _safe_print

# 嘗試匯入 RAR（用於壓縮檔內頁面位元組讀取）
try:
    import rarfile as _rarfile
    _RARFILE_AVAILABLE = True
except ImportError:
    _rarfile = None  # type: ignore
    _RARFILE_AVAILABLE = False

# ------------------------------------------------------------------
# 全域管理器實例（單一使用者，無需複雜的並行控制）
# ------------------------------------------------------------------
settings_mgr = SettingsManager()
bookmark_mgr = BookmarkManager()
cover_mgr = CoverManager()
tag_mgr = TagManager()
metadata_mgr = MetadataManager()
shelf_mgr = ShelfManager()
thumbnail_mgr = ThumbnailManager()
scan_cache_mgr = ScanCacheManager()
page_cache_mgr = PageListCache()
auth_mgr = AuthManager()


# ------------------------------------------------------------------
# 原生選取封面路徑的單次核發白名單（防止 /api/apply-cover 任意檔案讀取）
# ------------------------------------------------------------------
class _PickedCoverRegistry:
    """記錄經由 pick-cover-file 對話框合法選取的封面路徑，限時且單次有效。"""

    TTL_SEC = 600.0
    MAX_ENTRIES = 64

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[str, str], float] = OrderedDict()

    def _prune_locked(self, now: float) -> None:
        expired = [k for k, exp in self._entries.items() if exp <= now]
        for k in expired:
            self._entries.pop(k, None)
        while len(self._entries) > self.MAX_ENTRIES:
            self._entries.popitem(last=False)

    @staticmethod
    def _normalize(manga_id: str, path: Path) -> tuple[str, str]:
        return (manga_id, str(path.resolve()))

    def register(self, manga_id: str, path: Path) -> None:
        now = time.monotonic()
        key = self._normalize(manga_id, path)
        with self._lock:
            self._prune_locked(now)
            self._entries[key] = now + self.TTL_SEC
            self._entries.move_to_end(key)

    def consume(self, manga_id: str, path: Path) -> bool:
        now = time.monotonic()
        try:
            key = self._normalize(manga_id, path)
        except OSError:
            return False
        with self._lock:
            self._prune_locked(now)
            exp = self._entries.pop(key, None)
            return exp is not None and exp > now


_picked_covers = _PickedCoverRegistry()

# 當前掃描結果（記憶體中的漫畫清單）
_manga_list: list[dict] = []
# 當前根目錄
_current_root: Optional[str] = None

# 圖片副檔名（與 scanner.py 保持一致）
_IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


# ------------------------------------------------------------------
# 掃描狀態封裝（遵守 G1：不隨意新增模組層級變數）
# ------------------------------------------------------------------
class _ScanState:
    """封裝掃描狀態標記、進度與完成代號，供前端與 API 端點查詢當前階段"""

    IDLE = "idle"
    RESTORING = "restoring"
    SCANNING = "scanning"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._value: str = _ScanState.IDLE
        # 掃描進度：current = 已完成項目數，total = 本次掃描項目總數
        self._current: int = 0
        self._total: int = 0
        self._current_name: str = ""
        self._phase: str = ""
        # 掃描完成元資訊（供非同步重掃與背景定時掃描追蹤）
        self._generation: int = 0
        self._last_error: Optional[str] = None
        self._last_mode: str = ""
        self._last_finished_at: Optional[str] = None
        self._last_total: int = 0

    @property
    def value(self) -> str:
        with self._lock:
            return self._value

    @value.setter
    def value(self, v: str) -> None:
        with self._lock:
            self._value = v
            if v == _ScanState.IDLE:
                self._reset_progress_locked()

    def begin(self, phase: str = "") -> None:
        """開始新的掃描週期：清除上一輪殘留的進度並記錄階段"""
        with self._lock:
            self._reset_progress_locked()
            self._phase = phase

    def try_begin(
        self,
        state_value: str,
        phase: str = "",
        mode: str = "",
    ) -> bool:
        """
        原子嘗試進入掃描狀態（防止手動重掃、啟動恢復與定時掃描重疊執行）。
        :return: True 表示成功取得掃描權並已切換狀態；False 表示已有掃描進行中
        """
        with self._lock:
            if self._value != _ScanState.IDLE:
                return False
            self._value = state_value
            self._reset_progress_locked()
            self._phase = phase
            self._last_mode = mode
            self._last_error = None
            return True

    def finish(
        self,
        *,
        total: Optional[int] = None,
        error: Optional[str] = None,
        bump_generation: bool = True,
    ) -> None:
        """結束掃描週期並原子記錄結果與完成時間戳"""
        with self._lock:
            self._value = _ScanState.IDLE
            self._reset_progress_locked()
            self._last_error = error
            self._last_finished_at = datetime.now(timezone.utc).isoformat()
            if total is not None:
                self._last_total = max(0, int(total))
            if bump_generation:
                self._generation += 1

    def meta_snapshot(self) -> dict:
        """回傳最近一次掃描的代號、模式、時間戳與錯誤快照"""
        with self._lock:
            return {
                "scan_generation": self._generation,
                "last_scan_error": self._last_error,
                "last_scan_mode": self._last_mode,
                "last_scan_at": self._last_finished_at,
            }

    def update(self, current: int, total: int, name: str = "") -> None:
        """更新掃描進度（供掃描器的 progress_callback 呼叫）"""
        with self._lock:
            self._current = max(0, int(current))
            self._total = max(0, int(total))
            self._current_name = name or ""

    def snapshot(self) -> dict:
        """回傳可安全序列化為 JSON 的進度快照"""
        with self._lock:
            # idle 時一律回報空進度，避免任何殘留值外洩給前端
            if self._value == _ScanState.IDLE:
                return {
                    "current": 0,
                    "total": 0,
                    "percent": 0,
                    "name": "",
                    "phase": "",
                }

            total = self._total
            current = self._current
            percent = int(round(current / total * 100)) if total > 0 else 0
            return {
                "current": current,
                "total": total,
                "percent": max(0, min(100, percent)),
                "name": self._current_name,
                "phase": self._phase,
            }

    def _reset_progress_locked(self) -> None:
        """清除進度欄位（呼叫端必須已持有 lock）"""
        self._current = 0
        self._total = 0
        self._current_name = ""
        self._phase = ""


_scan_state = _ScanState()


# ------------------------------------------------------------------
# 壓縮檔輔助函式（記憶體操作，不解壓到硬碟）
# ------------------------------------------------------------------

def _get_archive_image_list(archive_path: Path) -> list[str]:
    """
    透過 PageListCache 取得壓縮檔內自然排序後的圖片成員名稱清單（以 mtime + size 自動失效）。
    不在記憶體中常駐開啟壓縮檔句柄，避免 Windows 檔案鎖定。
    """
    return page_cache_mgr.get_archive_images(archive_path)


_MAX_ARCHIVE_IMAGE_BYTES = 50 * 1024 * 1024  # 壓縮檔單頁圖片解壓上限（50MB，防壓縮炸彈）
_MAX_TAG_IMPORT_BYTES = 2 * 1024 * 1024      # 標籤匯入 JSON 上傳上限（2MB）
_UPLOAD_CHUNK_BYTES = 64 * 1024              # 分塊讀取上傳串流大小（64KB）
_VALID_THEMES = frozenset({"dark", "light", "sepia", "midnight", "obsidian", "prism"})
_VALID_SORTS = frozenset({"name", "date_modified", "file_count", "random"})
_VALID_ORDERS = frozenset({"asc", "desc"})
_VALID_LANGS = frozenset({"zh-TW", "zh-CN", "en"})
_WIN_ILLEGAL_NAME_CHARS = frozenset('<>:"|?*')
_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


async def _read_upload_limited(
    file: UploadFile, max_bytes: int, too_large_detail: str
) -> bytes:
    """分塊讀取上傳檔案，一旦超出 max_bytes 立即中止並回傳 HTTP 413。"""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_UPLOAD_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail=too_large_detail)
        chunks.append(chunk)
    return b"".join(chunks)


def _encode_header_filename(filename: str) -> str:
    """將檔名進行 RFC 3986 百分號編碼，確保 HTTP 標頭純 ASCII（避免非 ASCII 拋出 500）。"""
    return urllib.parse.quote(filename, safe="")


def _read_archive_file_bytes(
    archive_path: Path, filename: str, max_bytes: int = _MAX_ARCHIVE_IMAGE_BYTES
) -> Optional[bytes]:
    """
    從壓縮檔中讀取指定檔案的內容為位元組（記憶體操作，並限制實際解壓上限防壓縮炸彈）。

    :param archive_path: 壓縮檔路徑
    :param filename: 壓縮檔內的檔案名稱（需與 namelist 中的名稱完全一致）
    :param max_bytes: 單檔解壓位元組上限
    :return: 檔案內容位元組，失敗或超額回傳 None
    """
    ext = archive_path.suffix.lower()

    try:
        if ext in (".zip", ".cbz"):
            with zipfile.ZipFile(archive_path, "r") as zf:
                with zf.open(filename, "r") as fp:
                    data = fp.read(max_bytes + 1)
                if len(data) > max_bytes:
                    _safe_print(f"[archive] file exceeds max size ({max_bytes}): {filename}")
                    return None
                return data
        elif ext in (".rar", ".cbr") and _RARFILE_AVAILABLE and _rarfile is not None:
            with _rarfile.RarFile(archive_path, "r") as rf:
                with rf.open(filename, "r") as fp:
                    data = fp.read(max_bytes + 1)
                if len(data) > max_bytes:
                    _safe_print(f"[archive] file exceeds max size ({max_bytes}): {filename}")
                    return None
                return data
    except Exception as e:
        _safe_print(f"[API] archive read error {archive_path.name}/{filename}: {e}")

    return None


def _read_manga_cover_bytes(manga: dict) -> Optional[bytes]:
    """讀取漫畫原始封面位元組（供 E-Hentai 封面 SHA-1 雜湊檢索，壓縮檔於記憶體讀取不解壓）。"""
    max_cover_hash_bytes = 25 * 1024 * 1024
    manga_type = manga.get("type", "folder")
    if manga_type == "archive":
        archive_path = Path(manga.get("full_path", ""))
        if not archive_path.is_file():
            return None
        member = manga.get("cover_path")
        if not member:
            imgs = _get_archive_image_list(archive_path)
            member = imgs[0] if imgs else None
        if not member:
            return None
        data = _read_archive_file_bytes(archive_path, str(member))
        if data and len(data) <= max_cover_hash_bytes:
            return data
        return None

    if manga_type == "folder":
        cover_path_str = manga.get("cover_path")
        if not cover_path_str:
            return None
        cp = Path(cover_path_str)
        try:
            if cp.is_file() and cp.stat().st_size <= max_cover_hash_bytes:
                return cp.read_bytes()
        except OSError:
            return None
    return None


scrape_mgr = ScrapeManager(
    settings_mgr=settings_mgr,
    metadata_mgr=metadata_mgr,
    tag_mgr=tag_mgr,
    cover_bytes_provider=_read_manga_cover_bytes,
)


# ==================================================================
# 應用生命週期：啟動時自動恢復上次的漫畫掃描
# ==================================================================
def _clean_page_thumbs_cache():
    """
    依容量上限執行頁面預覽縮圖的 LRU 淘汰（啟動與背景定期任務皆呼叫此函式）。
    高水位上限可透過 SCVIEWER_PAGE_THUMB_MAX_MB 設定（預設 200MB），
    超過時依 mtime 淘汰最舊檔案至 75% 低水位（預設 150MB）。
    """
    max_mb = paths_mod.get_page_thumb_max_mb()
    max_bytes = max_mb * 1024 * 1024
    target_bytes = int(max_bytes * 0.75)
    removed, freed = thumbnail_mgr.prune_page_thumbs(
        max_bytes=max_bytes,
        target_bytes=target_bytes,
    )
    if removed > 0:
        size_str = f"{freed / (1024 * 1024):.1f} MB" if freed >= 1024 * 1024 else f"{freed / 1024:.1f} KB"
        _safe_print(f"[cache] pruned {removed} page thumb cache files (LRU), freed {size_str}")


async def _periodic_page_thumb_prune_loop(interval_sec: int) -> None:
    """長期運行（Docker / NAS）下的背景定期縮圖 LRU 淘汰迴圈。"""
    loop = asyncio.get_running_loop()
    try:
        while True:
            await asyncio.sleep(interval_sec)
            try:
                await loop.run_in_executor(None, _clean_page_thumbs_cache)
            except Exception as e:
                _safe_print(f"[cache] periodic prune error: {e}")
    except asyncio.CancelledError:
        return


def _run_auto_scan_once_sync() -> bool:
    """
    執行單次背景定時增量掃描（供定期迴圈與測試呼叫）：
    - 若尚未設定有效目錄或正在掃描中，靜默略過
    - 先透過 ScanCache v2 做輕量無變更檢測，書庫無任何增刪時直接跳過（零寫盤、不遞增代號）
    - 偵測到變更時才進入 SCANNING 執行增量掃描並更新記憶體清單與快取
    :return: True 表示偵測到變更並完成更新；False 表示無變更或略過
    """
    global _manga_list

    root = _current_root
    if not root or not Path(root).is_dir():
        return False
    if _scan_state.value != _ScanState.IDLE:
        return False

    # 快速無變更檢測：快取仍與磁碟完全一致時不進入 SCANNING 也不觸發任何寫盤
    cached_entry = scan_cache_mgr.get(root)
    if cached_entry is not None and scan_cache_mgr.is_valid(root, cached_entry):
        return False

    if not _scan_state.try_begin(_ScanState.SCANNING, phase="auto", mode="incremental"):
        return False

    try:
        mlist = _restore_manga_list_for_root(root)
        # 驗證根目錄於掃描期間未被切換或重置，避免過期結果覆寫新目錄清單
        if _current_root != root:
            _scan_state.finish(error=None, bump_generation=False)
            _safe_print(f"[auto-scan] root changed during scan, discarded stale result for {root}")
            return False
        _manga_list = mlist
        page_cache_mgr.clear()
        _scan_state.finish(total=len(mlist), error=None, bump_generation=True)
        _safe_print(f"[auto-scan] detected changes, updated library: {len(mlist)} manga")
        return True
    except Exception as e:
        _safe_print(f"[auto-scan] incremental scan failed: {e}")
        _scan_state.finish(error=str(e), bump_generation=False)
        return False


async def _periodic_auto_scan_loop(interval_min: int) -> None:
    """長期運行（NAS / Docker）下的背景定時增量掃描迴圈。"""
    loop = asyncio.get_running_loop()
    interval_sec = max(60, int(interval_min) * 60)
    try:
        while True:
            await asyncio.sleep(interval_sec)
            try:
                await loop.run_in_executor(None, _run_auto_scan_once_sync)
            except Exception as e:
                _safe_print(f"[auto-scan] periodic loop error: {e}")
    except asyncio.CancelledError:
        return


async def _run_background_rescan(root: str, mode: str) -> None:
    """
    在背景執行緒執行重新掃描（incremental 或 full），完成後更新全域清單與掃描代號。
    呼叫端必須已透過 _scan_state.try_begin() 進入 SCANNING 狀態。
    """
    global _manga_list
    finished = False
    try:
        loop = asyncio.get_running_loop()
        if mode == "full":
            mlist = await loop.run_in_executor(None, _scan_root_full, root)
        else:
            mlist = await loop.run_in_executor(None, _restore_manga_list_for_root, root)
        # 驗證根目錄於背景掃描期間未被切換或重置，避免過期結果回寫污染新清單
        if _current_root != root:
            _scan_state.finish(error=None, bump_generation=False)
            finished = True
            _safe_print(f"[rescan] root changed during scan, discarded stale result for {root}")
            return
        _manga_list = mlist
        page_cache_mgr.clear()
        _scan_state.finish(total=len(mlist), error=None, bump_generation=True)
        finished = True
        _safe_print(f"[rescan] background {mode} scan finished: {len(mlist)} manga")
    except Exception as e:
        _safe_print(f"[rescan] background {mode} scan failed: {e}\n{traceback.format_exc()}")
        _scan_state.finish(error=str(e), bump_generation=False)
        finished = True
    finally:
        # 任務被 CancelledError（BaseException）中止時仍確保狀態回到 IDLE，不卡死掃描鎖
        if not finished:
            _scan_state.finish(error=None, bump_generation=False)


def _refresh_scan_cache():
    """將目前的記憶體漫畫清單重新寫回掃描清單快取（重新命名/刪除後同步）"""
    if not _current_root:
        return
    root = Path(_current_root)
    if not root.is_dir():
        return
    try:
        entry_paths, leaf_dirs = MangaScanner.collect_entry_relpaths(root)
        scan_cache_mgr.store(_current_root, entry_paths, _manga_list, leaf_dirs=leaf_dirs)
    except Exception as e:
        _safe_print(f"[scan-cache] refresh failed: {e}")


def _regenerate_thumbnail(manga: dict):
    """
    從原始來源重新生成縮圖（資料夾封面 / 壓縮檔第一張圖 / PDF 第一頁），
    成功時更新 manga 記錄中的 source_mtime，並回傳快取路徑。
    """
    manga_id = manga["id"]

    if manga.get("type") == "pdf":
        pdf_path = Path(manga["full_path"])
        if pdf_path.is_file():
            cover_data = render_pdf_cover_png(pdf_path)
            if cover_data:
                thumbnail_mgr.generate_from_bytes(cover_data, manga_id)
                manga["source_mtime"] = pdf_path.stat().st_mtime
    elif manga.get("type") == "archive":
        archive_path = Path(manga["full_path"])
        if archive_path.is_file():
            img_list = _get_archive_image_list(archive_path)
            if img_list:
                cover_data = _read_archive_file_bytes(archive_path, img_list[0])
                if cover_data:
                    thumbnail_mgr.generate_from_bytes(cover_data, manga_id)
                    manga["source_mtime"] = archive_path.stat().st_mtime
    else:
        cover = Path(manga.get("cover_path", ""))
        if cover.exists():
            thumbnail_mgr.generate(cover, manga_id)
            manga["source_mtime"] = cover.stat().st_mtime

    return thumbnail_mgr.get_cache_path(manga_id)


def _refresh_stale_thumbnail(manga: dict) -> None:
    """
    惰性驗證縮圖是否過期：封面來源檔案的 mtime 若比掃描時記錄的 source_mtime 新，
    則重新生成縮圖。僅在縮圖被前端實際請求時才檢查，避免啟動階段逐部 stat 造成延遲。
    來源檔案消失時保留舊快取，避免瀏覽中斷。
    """
    recorded = manga.get("source_mtime")
    if recorded is None:
        return

    cache_path = thumbnail_mgr.get_cache_path(manga["id"])
    if not cache_path.exists():
        return

    if manga.get("type") in ("archive", "pdf"):
        src = Path(manga.get("full_path", ""))
    else:
        src = Path(manga.get("cover_path", ""))

    if not src or not src.is_file():
        return  # 來源消失：保留舊快取

    try:
        current_mtime = src.stat().st_mtime
    except OSError as e:
        _safe_print(f"[thumb] stale check stat failed {src}: {e}")
        return

    if current_mtime <= recorded:
        return

    _safe_print(f"[thumb] source updated, regenerating thumbnail: {manga['id']}")
    try:
        with thumbnail_mgr.acquire_cache_lock(cache_path):
            # 取鎖後再次確認，避免多執行緒重複生成同一張封面
            if manga.get("source_mtime") is not None and current_mtime <= manga["source_mtime"]:
                return
            with thumbnail_mgr.worker_slot():
                _regenerate_thumbnail(manga)
    except Exception as e:
        _safe_print(f"[thumb] regenerate failed {manga['id']}: {e}")


def _scan_root_full(root: str) -> list[dict]:
    """
    對指定根目錄執行完整掃描並同步更新掃描清單快取。
    獨立為同步函式，供啟動恢復與 API 端點透過執行緒呼叫（避免阻塞事件迴圈）。
    """
    scanner = MangaScanner(root, thumbnail_mgr, cover_mgr, tag_manager=tag_mgr)
    mlist = scanner.scan(progress_callback=_scan_state.update)
    scan_cache_mgr.store(root, scanner.top_level_names, mlist, leaf_dirs=scanner.leaf_dirs)
    _safe_print(f"[scan] full scan done: {len(mlist)} manga")
    return mlist


def _restore_manga_list_for_root(root: str) -> list[dict]:
    """
    依三階段路徑取得指定根目錄的漫畫清單（啟動恢復與選擇資料夾共用）：
    1. 快取有效 → 直接恢復（未變更葉目錄跳過 scandir，秒開）
    2. 快取版本相容但有項目增刪 → 遞迴增量掃描（只掃描新增項目、剔除已移除項目）
    3. 無快取、快取結構無效或為舊版格式 → 完整重新掃描
    完整/增量掃描完成後會同步更新 scan_cache。
    """
    root_path = str(Path(root).resolve())

    # --- 階段 1：快取有效 → 直接恢復 ---
    cached_list = scan_cache_mgr.restore_manga_list(root_path)
    if cached_list is not None:
        _safe_print(f"[scan] restored {len(cached_list)} manga from scan cache")
        return cached_list

    # --- 階段 2：快取版本相容但有項目增刪 → 增量掃描 ---
    cached_entry = scan_cache_mgr.get(root_path)
    if (
        cached_entry is not None
        and cached_entry.get("cache_version") == SCAN_CACHE_VERSION
        and isinstance(cached_entry.get("manga_list"), list)
    ):
        try:
            scanner = MangaScanner(root_path, thumbnail_mgr, cover_mgr, tag_manager=tag_mgr)
            prev_leaf_dirs = cached_entry.get("leaf_dirs")
            mlist = scanner.scan_incremental(
                cached_entry["manga_list"],
                cached_entry.get("top_level", []),
                progress_callback=_scan_state.update,
                previous_leaf_dirs=prev_leaf_dirs if isinstance(prev_leaf_dirs, dict) else None,
            )
            scan_cache_mgr.store(
                root_path,
                scanner.top_level_names,
                mlist,
                leaf_dirs=scanner.leaf_dirs,
            )
            _safe_print(f"[scan] incremental scan done: {len(mlist)} manga")
            return mlist
        except Exception as e:
            _safe_print(f"[scan] incremental scan failed, fallback to full scan: {e}")

    # --- 階段 3：完整重新掃描 ---
    return _scan_root_full(root_path)


def _resolve_startup_root() -> Optional[Path]:
    """
    解析啟動時的漫畫根目錄：
    - 若設定 SCVIEWER_MANGA_DIR 且鎖定：一律使用該目錄
    - 若設定 SCVIEWER_MANGA_DIR 且未鎖定：若已儲存目錄位於其下且存在則沿用，否則回退為該目錄
    - 未設定 SCVIEWER_MANGA_DIR：沿用 settings.json 中的 root_folder
    """
    manga_dir = paths_mod.get_manga_dir()
    saved_root = settings_mgr.get("root_folder")

    if manga_dir is not None:
        if paths_mod.is_manga_dir_locked():
            return manga_dir if manga_dir.is_dir() else None
        if saved_root:
            saved_path = Path(saved_root).expanduser()
            try:
                resolved = saved_path.resolve()
                if resolved.is_dir() and resolved.is_relative_to(manga_dir):
                    return resolved
            except OSError:
                pass
        return manga_dir if manga_dir.is_dir() else None

    if not saved_root:
        _safe_print("[startup] no saved root folder")
        return None

    root_path = Path(saved_root)
    if not root_path.is_dir():
        _safe_print(f"[startup] saved root folder not found: {saved_root}")
        return None
    return root_path.resolve()


def _do_startup_scan_sync():
    """執行啟動時的漫畫目錄恢復掃描（同步區塊，在背景執行緒中執行）"""
    global _current_root, _manga_list

    # 每次啟動時自動檢查並依 LRU 水位淘汰頁面預覽縮圖
    _clean_page_thumbs_cache()

    root_path = _resolve_startup_root()
    if root_path is None:
        return

    _current_root = str(root_path.resolve())
    _scan_state.begin("startup")

    try:
        _manga_list = _restore_manga_list_for_root(_current_root)
        _safe_print(f"[startup] restored {len(_manga_list)} manga")
    except Exception as e:
        _safe_print(f"[startup] restore failed: {e}\n{traceback.format_exc()}")
        _current_root = str(root_path.resolve())
        _manga_list = []


async def _background_startup_scan(already_started: bool = False):
    """
    在背景執行緒中非同步執行啟動掃描，避免阻塞伺服器啟動。
    :param already_started: True 表示呼叫端（如 reset_app）已透過 try_begin() 預先進入 RESTORING
    """
    _safe_print("[startup] background scan task started")
    if not already_started:
        if not _scan_state.try_begin(_ScanState.RESTORING, phase="startup", mode="incremental"):
            _safe_print(f"[startup] skipped startup scan because state={_scan_state.value}")
            return
    finished = False
    try:
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _do_startup_scan_sync)
        _scan_state.finish(total=len(_manga_list), error=None, bump_generation=True)
        finished = True
    except Exception as e:
        _safe_print(f"[startup] background scan error: {e}")
        _scan_state.finish(error=str(e), bump_generation=False)
        finished = True
    finally:
        # 任務被 CancelledError 中止時仍須釋放狀態鎖，避免 _scan_state 永久停留於 RESTORING
        if not finished:
            _scan_state.finish(error=None, bump_generation=False)
        _safe_print(f"[startup] background scan finished, state={_scan_state.value}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI 生命週期管理：初始化日誌、背景恢復掃描、定期縮圖淘汰與定時增量掃描"""
    file_ok = logging_setup.setup_logging()
    _safe_print(
        f"[啟動] SC-Viewer 後端啟動，日誌檔：{logging_setup.get_log_file_path()}"
        f"（{'已啟用' if file_ok else '無法寫入，僅終端機輸出'}）"
    )
    if paths_mod.is_headless():
        if paths_mod.get_manga_dir() is None:
            _safe_print(
                "[安全提醒] 無頭模式未設定 SCVIEWER_MANGA_DIR，網頁目錄選擇器未啟用沙盒上限，建議指定漫畫根目錄"
            )
        if not auth_mgr.is_enabled():
            _safe_print(
                "[安全提醒] 無頭模式未設定 SCVIEWER_AUTH_PASS，若暴露至區網或外網建議啟用登入認證"
            )
    asyncio.create_task(_background_startup_scan())

    prune_task: Optional[asyncio.Task] = None
    prune_interval = paths_mod.get_cache_prune_interval_sec()
    if prune_interval > 0:
        prune_task = asyncio.create_task(_periodic_page_thumb_prune_loop(prune_interval))

    auto_scan_task: Optional[asyncio.Task] = None
    auto_scan_interval = paths_mod.get_auto_scan_interval_min()
    if auto_scan_interval > 0:
        _safe_print(f"[auto-scan] 背景定時增量掃描已啟用（間隔 {auto_scan_interval} 分鐘）")
        auto_scan_task = asyncio.create_task(_periodic_auto_scan_loop(auto_scan_interval))

    try:
        yield
    finally:
        # 伺服器關閉時中止進行中的整庫批次刮削，避免殘留背景連線或未落盤資料
        try:
            scrape_mgr.cancel_batch()
        except Exception as e:
            _safe_print(f"[關閉] 中止批次刮削失敗：{e}")
        for bg_task in (prune_task, auto_scan_task):
            if bg_task is not None:
                bg_task.cancel()
                try:
                    await bg_task
                except asyncio.CancelledError:
                    pass


# ------------------------------------------------------------------
# 建立 FastAPI 應用實例（使用 lifespan）
# ------------------------------------------------------------------
app = FastAPI(
    title="SC-Viewer API",
    description="本機漫畫管理工具後端服務",
    version="0.9.2-alpha",
    lifespan=lifespan,
)

# 動態 CORS 設定：僅在明確設定 SCVIEWER_CORS_ORIGINS 時開放跨來源，預設僅允許同源請求
_cors_origins = paths_mod.get_cors_origins()
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=("*" not in _cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )

_DEFAULT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'self'"
)
_STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "DELETE", "PATCH"})


def _apply_security_headers(response: Response) -> Response:
    """為回應補上基礎安全標頭（防止 MIME 嗅探、點擊劫持與未授權腳本載入）。"""
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Content-Security-Policy", _DEFAULT_CSP)
    return response


def _is_cross_origin_state_change(request: Request) -> bool:
    """
    檢查對 /api/* 的狀態變更請求（POST/PUT/DELETE/PATCH）是否來自未獲允許的跨站來源，
    防止使用者瀏覽外部惡意網頁時觸發本機 127.0.0.1 API 刪除或修改檔案。
    """
    if request.method.upper() not in _STATE_CHANGING_METHODS:
        return False
    if not request.url.path.startswith("/api/"):
        return False

    allowed_origins = paths_mod.get_cors_origins()
    if "*" in allowed_origins:
        return False

    origin = (request.headers.get("origin") or "").strip()
    if origin and origin in allowed_origins:
        return False

    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site == "cross-site":
        return True

    if origin:
        if origin.lower() == "null":
            return True
        parsed_origin = urllib.parse.urlparse(origin)
        host_header = (request.headers.get("host") or "").strip().lower()
        origin_netloc = (parsed_origin.netloc or "").strip().lower()
        if not origin_netloc or (host_header and origin_netloc != host_header):
            return True

    return False


# ------------------------------------------------------------------
# 認證中介層與端點（未設定 SCVIEWER_AUTH_PASS 時完全停用）
# ------------------------------------------------------------------
class _LoginRequest(BaseModel):
    """登入請求體。"""

    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    """強制跨站狀態變更防護、保護非白名單 /api/* 認證端點並附加安全標頭。"""
    if _is_cross_origin_state_change(request):
        return _apply_security_headers(
            JSONResponse(
                status_code=403,
                content={"detail": "拒絕跨來源的狀態變更請求"},
            )
        )

    if not auth_mgr.is_enabled() or auth_mgr.is_public_request(
        request.url.path, request.method
    ):
        response = await call_next(request)
        return _apply_security_headers(response)

    token = request.cookies.get(SESSION_COOKIE_NAME)
    if auth_mgr.verify_session_token(token) is None:
        return _apply_security_headers(
            JSONResponse(
                status_code=401,
                content={"detail": "需要登入驗證", "auth_required": True},
            )
        )
    response = await call_next(request)
    return _apply_security_headers(response)


@app.get("/api/auth/status")
async def get_auth_status(request: Request):
    """回傳目前的認證啟用狀態與登入身分（公開白名單端點）。"""
    enabled = auth_mgr.is_enabled()
    if not enabled:
        return {"enabled": False, "authenticated": True, "username": None}

    username = auth_mgr.verify_session_token(request.cookies.get(SESSION_COOKIE_NAME))
    return {
        "enabled": True,
        "authenticated": username is not None,
        "username": username,
    }


@app.post("/api/auth/login")
async def auth_login(req: _LoginRequest, request: Request):
    """驗證帳密並簽發 HttpOnly Session Cookie（含反向代理 IP 解析與滑動視窗限流）。"""
    if not auth_mgr.is_enabled():
        return {"ok": True, "enabled": False}

    remote_host = request.client.host if request.client else "unknown"
    client_ip = auth_mgr.resolve_client_ip(
        remote_host,
        request.headers.get("x-forwarded-for"),
        paths_mod.get_trusted_proxies(),
    )
    if auth_mgr.is_rate_limited(client_ip):
        retry_after = auth_mgr.retry_after_seconds(client_ip)
        raise HTTPException(
            status_code=429,
            detail="登入失敗次數過多，請稍後再試",
            headers={"Retry-After": str(retry_after)},
        )

    if not auth_mgr.verify_credentials(req.username, req.password):
        auth_mgr.record_failure(client_ip)
        raise HTTPException(status_code=401, detail="帳號或密碼錯誤")

    auth_mgr.clear_failures(client_ip)
    username = auth_mgr.get_username()
    token = auth_mgr.create_session_token(username)
    response = JSONResponse(
        content={"ok": True, "enabled": True, "username": username}
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=auth_mgr.get_session_ttl_sec(),
        httponly=True,
        samesite="lax",
        secure=auth_mgr.cookie_secure(),
        path="/",
    )
    return response


@app.post("/api/auth/logout")
async def auth_logout():
    """清除 Session Cookie 登出目前裝置（屬性與簽發一致以確保 HTTPS 下正確移除）。"""
    response = JSONResponse(content={"ok": True})
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=auth_mgr.cookie_secure(),
    )
    return response


# ------------------------------------------------------------------
# 狀態檢查
# ------------------------------------------------------------------
@app.get("/api/status")
async def get_status():
    """
    回傳伺服器狀態與執行環境能力，包含：
    - 是否已選擇漫畫目錄與漫畫總數
    - 掃描狀態（idle / restoring / scanning）與進度快照
    - 縮圖快取路徑
    - 無頭模式、目錄鎖定、唯讀模式與認證旗標
    """
    headless = paths_mod.is_headless()
    manga_dir = paths_mod.get_manga_dir()
    locked = paths_mod.is_manga_dir_locked()
    read_only = paths_mod.is_read_only()

    return {
        "ready": _current_root is not None,
        "root_folder": _current_root,
        "manga_count": len(_manga_list),
        "scan_state": _scan_state.value,
        "scan_progress": _scan_state.snapshot(),
        **_scan_state.meta_snapshot(),
        "auto_scan_interval_min": paths_mod.get_auto_scan_interval_min(),
        "thumb_cache": str(thumbnail_mgr.cache_dir),
        "headless": headless,
        "can_open_folder": not headless,
        "can_change_folder": not locked,
        "use_web_folder_picker": headless and not locked,
        "manga_base_dir": str(manga_dir) if manga_dir is not None else None,
        "read_only": read_only,
        "can_modify_files": not read_only,
        "auth_enabled": auth_mgr.is_enabled(),
    }


# ------------------------------------------------------------------
# 應用程式日誌
# ------------------------------------------------------------------
@app.get("/api/logs")
async def get_logs(
    lines: int = Query(200, ge=1, le=1000, description="回傳最近的日誌行數（1-1000）")
):
    """
    回傳最近的應用程式日誌（純文字行，UTF-8）。

    :param lines: 最多回傳的行數
    :return: {lines: [...], count, truncated, log_file}
    """
    try:
        entries, truncated = logging_setup.read_log_tail(lines)
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"讀取日誌失敗：{e}")

    return {
        "lines": entries,
        "count": len(entries),
        "truncated": truncated,
        "log_file": str(logging_setup.LOG_FILE),
    }


@app.delete("/api/logs")
async def clear_logs():
    """
    清除目前的應用程式日誌與輪替備份。

    :return: {cleared: True}
    """
    if not logging_setup.clear_log():
        raise HTTPException(
            status_code=500,
            detail="清除日誌失敗，請確認 user_config/logs/ 的寫入權限與磁碟空間",
        )
    return {"cleared": True}


# ------------------------------------------------------------------
# 選擇漫畫資料夾並掃描（原生對話框 + 網頁版目錄瀏覽器）
# ------------------------------------------------------------------
class _SelectFolderPathRequest(BaseModel):
    """網頁版目錄選擇器確認選取的資料夾路徑請求。"""

    path: str = Field(..., min_length=1, description="要設為漫畫根目錄的資料夾路徑")


def _resolve_browse_path(raw_path: Optional[str]) -> tuple[Path, Optional[Path]]:
    """
    解析並驗證網頁版目錄瀏覽器目標路徑。
    若設定 SCVIEWER_MANGA_DIR，則限制只能瀏覽該根目錄及其子目錄（沙盒保護）。

    :return: (解析後的目標路徑, 沙盒根目錄或 None)
    """
    base_dir = paths_mod.get_manga_dir()
    if raw_path and raw_path.strip():
        target = Path(raw_path.strip()).expanduser().resolve()
    elif base_dir is not None:
        target = base_dir
    elif _current_root and Path(_current_root).is_dir():
        target = Path(_current_root).resolve()
    else:
        target = Path.home().resolve()

    if base_dir is not None and not target.is_relative_to(base_dir):
        raise HTTPException(
            status_code=403,
            detail="不允許存取漫畫根目錄以外的路徑",
        )
    return target, base_dir


async def _apply_selected_root(folder_path: Path) -> dict:
    """
    套用新的漫畫根目錄並執行三階段恢復掃描（供原生對話框與網頁版目錄選擇器共用，遵守 P1）。
    """
    global _current_root, _manga_list

    if not folder_path.is_dir():
        raise HTTPException(status_code=400, detail="選擇的資料夾不存在")

    resolved_folder = folder_path.resolve()
    if paths_mod.is_headless():
        for internal_dir in (paths_mod.get_config_dir(), paths_mod.get_cache_dir()):
            try:
                if resolved_folder.is_relative_to(internal_dir.resolve()):
                    raise HTTPException(
                        status_code=403,
                        detail="不允許將應用程式設定或快取目錄選為漫畫根目錄",
                    )
            except OSError:
                continue

    if not _scan_state.try_begin(_ScanState.SCANNING, phase="select", mode="incremental"):
        raise HTTPException(
            status_code=409,
            detail="目前正在掃描漫畫目錄，請等待掃描完成後再切換目錄",
        )
    _current_root = str(resolved_folder)

    try:
        # 三階段恢復：快取有效 → 直接恢復；否則增量/完整掃描。
        # 掃描可能耗時數十秒（NAS），放到執行緒執行，讓 /api/status 能即時回報進度。
        loop = asyncio.get_running_loop()
        _manga_list = await loop.run_in_executor(
            None, _restore_manga_list_for_root, _current_root
        )
        page_cache_mgr.clear()

        # 儲存根目錄設定（失敗僅警告：本次瀏覽仍可用，但下次啟動不會自動載入）
        settings_saved = settings_mgr.set("root_folder", _current_root)
        if not settings_saved:
            _safe_print("[settings] 根目錄儲存失敗：本次瀏覽不受影響，但下次啟動不會自動恢復")

        _scan_state.finish(total=len(_manga_list), error=None, bump_generation=True)
        return {
            "cancelled": False,
            "root_folder": _current_root,
            "settings_saved": settings_saved,
            "manga_list": _manga_list,
            "total": len(_manga_list),
        }
    except Exception as e:
        _scan_state.finish(error=str(e), bump_generation=False)
        raise


@app.get("/api/folders")
async def list_folders(
    path: Optional[str] = Query(None, description="要瀏覽的目錄路徑；省略時從漫畫根目錄或主目錄開始"),
):
    """
    列出指定目錄下的子資料夾清單，供無頭／Web 模式網頁版目錄選擇器使用。
    桌面模式禁止呼叫此端點；若設定 SCVIEWER_MANGA_DIR，僅允許瀏覽該目錄及其子目錄。
    """
    if not paths_mod.is_headless():
        raise HTTPException(status_code=403, detail="僅無頭伺服器模式提供網頁版目錄選擇器")
    if paths_mod.is_manga_dir_locked():
        raise HTTPException(status_code=403, detail="漫畫目錄已由伺服器鎖定，無法變更")

    target, base_dir = _resolve_browse_path(path)
    if not target.is_dir():
        raise HTTPException(status_code=400, detail="指定的目錄不存在")

    folders: list[dict[str, str]] = []
    try:
        with os.scandir(target) as entries:
            for entry in entries:
                name = entry.name
                if MangaScanner.is_ignored_entry_name(name):
                    continue
                try:
                    if entry.is_dir():
                        resolved_entry = Path(entry.path).resolve()
                        # 過濾指向沙盒外部的符號連結，避免洩漏容器外部真實路徑
                        if base_dir is not None and not resolved_entry.is_relative_to(base_dir):
                            continue
                        folders.append({"name": name, "path": str(resolved_entry)})
                except OSError:
                    continue
    except OSError as e:
        raise HTTPException(status_code=403, detail=f"無法讀取目錄內容：{e}")

    folders.sort(key=lambda item: item["name"].lower())
    parent_path = target.parent
    if (base_dir is not None and target == base_dir) or parent_path == target:
        parent: Optional[str] = None
    else:
        parent = str(parent_path)

    return {
        "current": str(target),
        "parent": parent,
        "base_dir": str(base_dir) if base_dir is not None else None,
        "folders": folders,
    }


@app.post("/api/select-folder-path")
async def select_folder_path(req: _SelectFolderPathRequest):
    """
    直接以伺服器端路徑選擇漫畫根目錄並掃描（僅供無頭伺服器模式網頁版目錄選擇器使用）。
    """
    if not paths_mod.is_headless():
        raise HTTPException(status_code=403, detail="僅無頭伺服器模式提供網頁版目錄選擇器")
    if paths_mod.is_manga_dir_locked():
        raise HTTPException(status_code=403, detail="漫畫目錄已由伺服器鎖定，無法變更")

    target, _ = _resolve_browse_path(req.path)
    return await _apply_selected_root(target)


@app.post("/api/select-folder")
async def select_folder():
    """
    開啟原生系統資料夾對話框供使用者選擇漫畫總資料夾，
    選取後自動掃描子目錄並生成縮圖快取。

    無頭模式或目錄已鎖定時會直接拒絕並回傳明確錯誤碼，避免呼叫 tkinter 失敗。
    """
    if paths_mod.is_manga_dir_locked():
        raise HTTPException(status_code=403, detail="漫畫目錄已由伺服器鎖定，無法變更")
    if paths_mod.is_headless():
        raise HTTPException(
            status_code=400,
            detail="無頭模式不支援原生資料夾對話框，請改用網頁目錄選擇器",
        )

    # 使用 tkinter 開啟資料夾選擇對話框
    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()  # 隱藏主視窗
        root.attributes("-topmost", True)  # 確保對話框在最上層

        folder = filedialog.askdirectory(
            title="請選擇漫畫總資料夾",
            initialdir=_current_root or os.path.expanduser("~"),
        )
        root.destroy()

    except ImportError:
        raise HTTPException(
            status_code=500,
            detail="無法載入 tkinter，請確認 Python 安裝完整",
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"無法開啟原生資料夾對話框：{e}",
        )

    if not folder:
        return JSONResponse(
            status_code=200,
            content={"cancelled": True, "message": "使用者取消選擇"},
        )

    return await _apply_selected_root(Path(folder).resolve())


# ------------------------------------------------------------------
# 重新掃描目前目錄（非同步背景任務 + 增量／完整雙模式，避免反向代理 504 逾時）
# ------------------------------------------------------------------
@app.post("/api/rescan", status_code=202)
async def rescan(
    mode: str = Query(
        "incremental",
        description="掃描模式：incremental（快速增量掃描，預設）或 full（強制完整重新掃描）",
    ),
):
    """
    觸發背景重新掃描目前已選擇的漫畫根目錄並立即回傳 HTTP 202 Accepted。
    前端透過輪詢 GET /api/status 追蹤 scan_state / scan_progress 與完成代號，
    避免大型 NAS 書庫掃描超過反向代理（Nginx / Cloudflare Tunnel）60 秒逾時。
    """
    if not _current_root:
        raise HTTPException(status_code=400, detail="尚未選擇漫畫目錄")

    norm_mode = (mode or "incremental").strip().lower()
    if norm_mode not in ("incremental", "full"):
        raise HTTPException(
            status_code=400,
            detail="mode 必須為 incremental 或 full",
        )

    if not _scan_state.try_begin(_ScanState.SCANNING, phase="rescan", mode=norm_mode):
        return JSONResponse(
            status_code=202,
            content={
                "accepted": True,
                "already_running": True,
                "mode": norm_mode,
                "scan_state": _scan_state.value,
            },
        )

    asyncio.create_task(_run_background_rescan(_current_root, norm_mode))
    return JSONResponse(
        status_code=202,
        content={
            "accepted": True,
            "already_running": False,
            "mode": norm_mode,
            "scan_state": _ScanState.SCANNING,
        },
    )


# ------------------------------------------------------------------
# 取得漫畫清單（支援搜尋、排序、分頁、書籤過濾）
# ------------------------------------------------------------------
def _get_manga_file_type(manga: dict) -> str:
    """取得漫畫項目的正規化檔案類型（folder / archive / pdf），相容舊式旗標。"""
    mtype = str(manga.get("type") or "").strip().lower()
    if mtype in ("folder", "archive", "pdf"):
        return mtype
    if manga.get("is_pdf"):
        return "pdf"
    if manga.get("is_archive"):
        return "archive"
    return "folder"


@app.get("/api/manga")
async def list_manga(
    page: int = Query(1, ge=1, description="頁碼（從 1 開始）"),
    per_page: int = Query(28, ge=1, le=100, description="每頁數量"),
    search: str = Query("", description="搜尋關鍵字（比對漫畫名稱）"),
    sort: str = Query("name", description="排序欄位：name, date_modified, file_count, random"),
    order: str = Query("asc", description="排序方向：asc, desc"),
    random_seed: Optional[int] = Query(None, description="隨機排序種子（sort=random 時使用，相同種子產生相同順序；省略時每次請求順序皆不同）"),
    bookmarked_only: bool = Query(False, description="僅顯示已加入書籤的漫畫"),
    tag_ids: str = Query("", description="僅顯示帶有指定標籤的漫畫（逗號分隔多個 tag_id）"),
    tag_mode: str = Query("or", description="多標籤比對模式：or（符合任一）或 and（符合全部）"),
    file_type: str = Query("", description="檔案類型過濾：folder, archive, pdf"),
    no_cover_only: bool = Query(False, description="僅顯示無封面的漫畫"),
    duplicates_only: bool = Query(False, description="僅顯示可能重複的漫畫（依重複群組相鄰排列）"),
    shelf_id: str = Query("", description="僅顯示指定書架內的漫畫（書架 ID）"),
):
    """
    回傳經過搜尋、排序、分頁處理後的漫畫清單。
    前端使用 Intersection Observer 延遲載入，後端僅回傳中繼資料，
    縮圖由前端個別請求 /api/thumbnail/{id} 取得。

    若處於 restoring 狀態，回傳 status 欄位供前端顯示進度提示。
    """
    if _scan_state.value == _ScanState.RESTORING:
        return {
            "status": "restoring",
            "items": [],
            "total": 0,
            "page": page,
            "per_page": per_page,
            "total_pages": 0,
        }

    if not _manga_list:
        return {
            "items": [],
            "total": 0,
            "page": page,
            "per_page": per_page,
            "total_pages": 0,
        }

    # --- 步驟 1：套用書架與搜尋過濾（同時比對漫畫名稱與簡介內容）---
    items = _manga_list
    shelf_filter = shelf_id.strip() if isinstance(shelf_id, str) else ""
    if shelf_filter:
        allowed_ids = shelf_mgr.get_shelf_manga_ids(shelf_filter, _manga_list)
        if allowed_ids is None:
            items = []
        else:
            items = [m for m in items if m["id"] in allowed_ids]

    if search.strip():
        keyword = search.strip().lower()
        items = [
            m for m in items
            if keyword in m["name"].lower()
            or keyword in metadata_mgr.get_summary(m["id"]).lower()
        ]

    # --- 步驟 2：套用書籤過濾 ---
    if bookmarked_only:
        bookmarked_ids = bookmark_mgr.get_all()
        items = [m for m in items if m["id"] in bookmarked_ids]

    # --- 步驟 2.5：套用標籤過濾（支援 or / and 模式）---
    if tag_ids.strip():
        wanted = {tid.strip() for tid in tag_ids.split(",") if tid.strip()}
        if wanted:
            if tag_mode.lower() == "and":
                items = [m for m in items if wanted.issubset(set(tag_mgr.get_manga_tags(m["id"])))]
            else:
                items = [m for m in items if wanted & set(tag_mgr.get_manga_tags(m["id"]))]

    # --- 步驟 2.6：套用檔案類型過濾 ---
    ft = file_type.strip().lower()
    if ft in ("folder", "archive", "pdf"):
        items = [m for m in items if _get_manga_file_type(m) == ft]

    # --- 步驟 2.7：套用無封面過濾 ---
    if no_cover_only:
        items = [m for m in items if not m.get("has_cover")]

    # --- 步驟 2.8 & 步驟 3：重複漫畫偵測或一般排序 ---
    # 以 `is True` 判斷，避免測試直接呼叫函式未傳參數時把 Query(False) 當成 truthy
    is_dup_mode = duplicates_only is True
    duplicate_groups_count = 0
    if is_dup_mode:
        items, duplicate_groups_count = find_and_sort_duplicates(
            items,
            sort=sort,
            order=order,
            random_seed=random_seed,
        )
    else:
        reverse = order.lower() == "desc"
        if sort == "date_modified":
            items = sorted(items, key=lambda m: m.get("date_modified", ""), reverse=reverse)
        elif sort == "file_count":
            items = sorted(items, key=lambda m: m.get("file_count", 0), reverse=reverse)
        elif sort == "random":
            # 隨機排序：以 random_seed 產生穩定順序（同 seed 同順序，翻頁不重複）
            # 前端在切換到隨機排序時產生新 seed，因此每次「打開」隨機排序順序皆不同。
            # 注意：必須先複製清單再 shuffle，避免原地污染全域 _manga_list。
            seed = random_seed if random_seed is not None else random.randrange(1 << 32)
            rng = random.Random(seed)
            items = list(items)
            rng.shuffle(items)
        else:
            # 預設依名稱排序（不區分大小寫）
            items = sorted(items, key=lambda m: m["name"].lower(), reverse=reverse)

    # --- 步驟 4：套用分頁 ---
    total = len(items)
    total_pages = max(1, (total + per_page - 1) // per_page)
    start = (page - 1) * per_page
    end = start + per_page
    paged_items = items[start:end]

    # 為每個漫畫附加書籤狀態
    for m in paged_items:
        m["bookmarked"] = bookmark_mgr.is_bookmarked(m["id"])

    payload = {
        "items": paged_items,
        "total": total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
    }
    if is_dup_mode:
        payload["duplicate_groups"] = duplicate_groups_count
    return payload


# ------------------------------------------------------------------
# 取得縮圖（僅提供壓縮後的快取縮圖）
# ------------------------------------------------------------------
@app.get("/api/thumbnail/{manga_id}")
def get_thumbnail(manga_id: str):
    """
    回傳指定漫畫的縮圖（JPEG 格式）。
    前端嚴禁直接請求原始圖片，所有縮圖均由此端點提供，
    確保只回傳經過 Pillow 壓縮的快取版本。

    使用同步 def 由 FastAPI 執行緒池並行處理，避免阻塞 asyncio 事件迴圈；
    搭配單鍵鎖與原子寫入防止多執行緒競爭。

    若快取不存在，會嘗試重新生成：
    - 實體資料夾 → 從 cover_path 重新生成
    - 壓縮檔 → 從壓縮檔記憶體讀取封面重新生成

    若快取存在但來源檔案自掃描後有更新，也會在此處重新生成
    （惰性驗證，僅對前端實際顯示的封面做 1 次 stat）。
    """
    if not is_valid_cache_id(manga_id):
        raise HTTPException(status_code=400, detail="無效的漫畫 ID")

    manga = _find_manga(manga_id)
    if manga is None:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    try:
        cache_path = thumbnail_mgr.get_cache_path(manga_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="無效的漫畫 ID")

    if cache_path.exists():
        # 惰性驗證：來源檔案更新後重新生成縮圖（掃描清單快取恢復的資料同樣適用）
        _refresh_stale_thumbnail(manga)
        cache_path = thumbnail_mgr.get_cache_path(manga_id)

    if not cache_path.exists():
        # 嘗試重新生成（漫畫可能仍在清單中但快取被刪除）
        with thumbnail_mgr.acquire_cache_lock(cache_path):
            if not cache_path.exists():
                with thumbnail_mgr.worker_slot():
                    new_cache_path = _regenerate_thumbnail(manga)
                    if new_cache_path is not None:
                        cache_path = new_cache_path

    if not cache_path.exists():
        raise HTTPException(status_code=404, detail="縮圖不存在")

    return FileResponse(
        path=str(cache_path),
        media_type="image/jpeg",
        headers={
            "Cache-Control": "public, max-age=86400",  # 瀏覽器快取 24 小時
            "X-Thumbnail-ID": manga_id,
        },
    )


# ------------------------------------------------------------------
# 在系統檔案總管中開啟漫畫資料夾
# ------------------------------------------------------------------
@app.post("/api/open/{manga_id}")
async def open_manga_folder(manga_id: str):
    """
    使用作業系統的檔案總管開啟指定漫畫的資料夾或壓縮檔。
    - 實體資料夾 → 開啟檔案總管
    - 壓縮檔 → 使用系統預設程式（漫畫閱讀器或解壓縮軟體）開啟
    - 無頭伺服器模式 → 回傳 400（不支援遠端開啟伺服器桌面）
    Windows → os.startfile, macOS → open, Linux → xdg-open（使用參數清單避免命令注入）
    """
    if paths_mod.is_headless():
        raise HTTPException(status_code=400, detail="無頭伺服器模式不支援開啟本機檔案總管")

    # 尋找對應漫畫
    manga = _get_manga_or_404(manga_id)
    target_path = manga["full_path"]

    # 壓縮檔／PDF：檢查檔案存在；實體資料夾：檢查目錄存在
    manga_type = manga.get("type")
    if manga_type in ("archive", "pdf"):
        if not os.path.isfile(target_path):
            not_found_label = "PDF 已不存在" if manga_type == "pdf" else "壓縮檔已不存在"
            raise HTTPException(status_code=404, detail=not_found_label)
        error_label = "無法開啟 PDF" if manga_type == "pdf" else "無法開啟壓縮檔"
    else:
        if not os.path.isdir(target_path):
            raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")
        error_label = "無法開啟資料夾"

    try:
        if sys.platform == "win32":
            os.startfile(target_path)
        elif sys.platform == "darwin":
            subprocess.Popen(
                ["open", target_path],
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            subprocess.Popen(
                ["xdg-open", target_path],
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return {"success": True, "path": target_path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"{error_label}：{e}")


# ------------------------------------------------------------------
# 隨機選擇一部漫畫
# ------------------------------------------------------------------
@app.get("/api/random")
async def random_manga(
    shelf_id: str = Query("", description="選填：限制僅從指定書架中隨機抽取"),
):
    """
    從目前的漫畫清單中隨機選出一部漫畫（若指定 shelf_id 則僅從該書架抽取）。
    常用於「不知道要看什麼」的情境。
    """
    if not _manga_list:
        raise HTTPException(status_code=404, detail="漫畫清單為空")

    pool = _manga_list
    shelf_filter = shelf_id.strip() if isinstance(shelf_id, str) else ""
    if shelf_filter:
        allowed_ids = shelf_mgr.get_shelf_manga_ids(shelf_filter, _manga_list)
        if not allowed_ids:
            raise HTTPException(status_code=404, detail="此書架內目前沒有漫畫")
        pool = [m for m in _manga_list if m["id"] in allowed_ids]
        if not pool:
            raise HTTPException(status_code=404, detail="此書架內目前沒有漫畫")

    manga = random.choice(pool)
    manga["bookmarked"] = bookmark_mgr.is_bookmarked(manga["id"])
    return manga


# ------------------------------------------------------------------
# 下一話推薦（v0.6.1）
# ------------------------------------------------------------------
@app.get("/api/manga/{manga_id}/next-episode")
async def get_next_episode(manga_id: str):
    """
    推薦指定漫畫的「下一話」候選。

    以漫畫名稱解析系列與話數（backend/next_episode.py），依四階段管線：
    精確系列（N+1）→ 精確系列（最近大於 N）→ 模糊續作語意，
    回傳最高分候選；找不到明確下一話時 next 為 null。
    """
    manga = _find_manga(manga_id)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    try:
        candidates = [m["name"] for m in _manga_list if m["id"] != manga_id]
        result = find_next_episode(manga["name"], candidates)
    except Exception as e:
        # 錯誤隔離：解析失敗不應讓端點 500
        _safe_print(f"[next-episode] 推薦計算失敗: {e}")
        result = None

    if result is None:
        return {"found": False, "next": None}

    next_manga = next(
        (m for m in _manga_list if m["name"] == result.candidate_title), None
    )
    if next_manga is None:
        return {"found": False, "next": None}

    return {
        "found": True,
        "next": {
            "id": next_manga["id"],
            "name": next_manga["name"],
            "score": result.score,
            "level": result.level,
        },
    }


# ------------------------------------------------------------------
# 自訂封面（供無封面的漫畫手動新增封面）
# ------------------------------------------------------------------
_MAX_COVER_BYTES = 20 * 1024 * 1024  # 封面圖片大小上限（與前端一致）

_COVER_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".gif": "image/gif",
}


def _get_manga_or_404(manga_id: str) -> dict:
    """依 ID 查詢記憶體中的漫畫，找不到時拋出 404。"""
    manga = _find_manga(manga_id)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")
    return manga


def _manga_initialdir(manga: dict) -> str:
    """取得檔案對話框的初始目錄：漫畫資料夾（壓縮檔/PDF 取其父目錄）。"""
    folder = Path(manga.get("full_path", ""))
    if folder.is_dir():
        return str(folder)
    if folder.parent.is_dir():
        return str(folder.parent)
    return os.path.expanduser("~")


def _ask_open_filename(title: str, initialdir: str) -> str:
    """
    開啟 tkinter 原生檔案對話框（與 select-folder 相同模式）。
    :param title: 對話框標題
    :param initialdir: 初始目錄
    :return: 選取的檔案路徑；使用者取消時回傳空字串
    :raises HTTPException: 無頭模式 / tkinter 無法載入或初始化失敗時
    """
    if paths_mod.is_headless():
        raise HTTPException(
            status_code=400,
            detail="無頭模式不支援原生檔案對話框，請直接上傳圖片",
        )

    try:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()  # 隱藏主視窗
        root.attributes("-topmost", True)  # 確保對話框在最上層

        selected = filedialog.askopenfilename(
            title=title,
            initialdir=initialdir,
            filetypes=[
                ("圖片檔案", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"),
                ("所有檔案", "*.*"),
            ],
        )
        root.destroy()
        return selected or ""

    except ImportError:
        raise HTTPException(
            status_code=500,
            detail="無法載入 tkinter，請確認 Python 安裝完整",
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"無法開啟原生檔案對話框：{e}",
        )


def _finalize_custom_cover(manga: dict, manga_id: str, saved_path: Path) -> dict:
    """
    自訂封面共用收尾（P1）：刪除舊封面縮圖 → 重新生成縮圖 → 更新記憶體中繼資料。
    """
    old_cache = thumbnail_mgr.get_cache_path(manga_id)
    if old_cache.exists():
        old_cache.unlink()

    thumbnail_mgr.generate(saved_path, manga_id)

    manga["cover_path"] = str(saved_path)
    manga["has_cover"] = True
    manga["is_custom_cover"] = True

    _safe_print(f"[API] set custom cover for: {manga['name']}")
    return {
        "success": True,
        "manga_id": manga_id,
        "cover_path": str(saved_path),
        "message": "封面已設定完成",
    }


def _apply_custom_cover(manga_id: str, source_path: Path) -> dict:
    """
    將來源圖片套用為指定漫畫的自訂封面：
    儲存到 custom_covers → 刪除舊縮圖 → 生成新縮圖 → 更新記憶體中繼資料。

    :param manga_id: 漫畫 ID
    :param source_path: 來源圖片的絕對路徑
    :return: 成功後的回應 payload（與 set-cover 一致）
    :raises HTTPException: 漫畫不存在 / 格式不支援 / 套用失敗
    """
    manga = _get_manga_or_404(manga_id)

    ext = source_path.suffix.lower()
    if ext not in _IMG_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"不支援的圖片格式：{ext}，請使用 JPG/PNG/WebP/BMP/GIF",
        )
    if not source_path.is_file():
        raise HTTPException(status_code=400, detail="選擇的圖片檔案不存在")
    if source_path.stat().st_size > _MAX_COVER_BYTES:
        raise HTTPException(status_code=400, detail="圖片檔案過大，請選擇小於 20MB 的圖片")

    try:
        saved_path = cover_mgr.set_cover(manga_id, source_path)
        if saved_path is None:
            raise HTTPException(
                status_code=500,
                detail="封面對應表寫入失敗，請確認 user_config/ 的寫入權限與磁碟空間",
            )
        return _finalize_custom_cover(manga, manga_id, saved_path)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"設定封面失敗：{e}")


def _apply_custom_cover_bytes(manga_id: str, image_bytes: bytes, ext: str) -> dict:
    """
    將記憶體中的圖片位元組套用為指定漫畫的自訂封面（供壓縮檔／PDF 內頁選取使用，
    絕不將壓縮檔解壓至硬碟）。
    """
    manga = _get_manga_or_404(manga_id)
    norm_ext = (ext or "").lower()
    if norm_ext not in _IMG_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"不支援的圖片格式：{norm_ext}，請使用 JPG/PNG/WebP/BMP/GIF",
        )
    if not image_bytes:
        raise HTTPException(status_code=400, detail="圖片內容為空")
    if len(image_bytes) > _MAX_COVER_BYTES:
        raise HTTPException(status_code=400, detail="圖片檔案過大，請選擇小於 20MB 的圖片")

    try:
        saved_path = cover_mgr.set_cover_bytes(manga_id, image_bytes, norm_ext)
        if saved_path is None:
            raise HTTPException(
                status_code=500,
                detail="封面對應表寫入失敗，請確認 user_config/ 的寫入權限與磁碟空間",
            )
        return _finalize_custom_cover(manga, manga_id, saved_path)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"設定封面失敗：{e}")


@app.post("/api/set-cover/{manga_id}")
async def set_cover(manga_id: str, file: UploadFile = File(...)):
    """
    為無封面的漫畫上傳自訂封面圖片。
    先驗證副檔名並分塊控管 20MB 上限，再寫入 custom_covers 目錄、
    生成縮圖快取，並立即更新記憶體中的漫畫資料。
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="未選擇檔案")

    ext = Path(file.filename).suffix.lower()
    if ext not in _IMG_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"不支援的圖片格式：{ext}，請使用 JPG/PNG/WebP/BMP/GIF",
        )

    _get_manga_or_404(manga_id)
    content = await _read_upload_limited(
        file, _MAX_COVER_BYTES, "圖片檔案過大，請選擇小於 20MB 的圖片"
    )
    return _apply_custom_cover_bytes(manga_id, content, ext)


@app.post("/api/pick-cover/{manga_id}")
async def pick_cover(
    manga_id: str,
    title: str = Query("請選擇封面圖片", description="檔案對話框標題"),
):
    """
    開啟原生檔案對話框供使用者選擇封面圖片，選取後直接套用（跳過前端預覽）。

    初始目錄預設為該漫畫的資料夾（full_path，壓縮檔/PDF 取其父目錄），
    避免每次都要從使用者預設位置翻找。
    """
    manga = _get_manga_or_404(manga_id)
    selected = _ask_open_filename(title, _manga_initialdir(manga))
    if not selected:
        return {"cancelled": True, "message": "使用者取消選擇"}

    return {"cancelled": False, **_apply_custom_cover(manga_id, Path(selected))}


@app.post("/api/pick-cover-file/{manga_id}")
async def pick_cover_file(
    manga_id: str,
    title: str = Query("請選擇封面圖片", description="檔案對話框標題"),
):
    """
    開啟原生檔案對話框（初始目錄為該漫畫的資料夾）供使用者選擇封面圖片，
    僅回傳選取結果與 base64 預覽資料，不立即套用（配合前端「預覽 → 確認」流程）。
    """
    manga = _get_manga_or_404(manga_id)
    selected = _ask_open_filename(title, _manga_initialdir(manga))
    if not selected:
        return {"cancelled": True, "message": "使用者取消選擇"}

    path = Path(selected)
    ext = path.suffix.lower()
    if ext not in _IMG_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"不支援的圖片格式：{ext}，請使用 JPG/PNG/WebP/BMP/GIF",
        )
    if not path.is_file():
        raise HTTPException(status_code=400, detail="選擇的圖片檔案不存在")
    if path.stat().st_size > _MAX_COVER_BYTES:
        raise HTTPException(status_code=400, detail="圖片檔案過大，請選擇小於 20MB 的圖片")

    _picked_covers.register(manga_id, path)

    data_url = (
        f"data:{_COVER_MIME[ext]};base64,"
        f"{base64.b64encode(path.read_bytes()).decode('ascii')}"
    )
    return {
        "cancelled": False,
        "path": str(path),
        "name": path.name,
        "size": path.stat().st_size,
        "data_url": data_url,
    }


class _CoverPathRequest(BaseModel):
    """pick-cover-file 選取後交由 apply-cover 套用的圖片路徑請求。"""

    path: str


class _CoverFromPageRequest(BaseModel):
    """直接從漫畫內頁挑選封面的頁碼請求（0-based）。"""

    page_index: int = Field(..., ge=0, description="頁面索引（從 0 開始）")


def _get_folder_image_list(folder_path: Path) -> list[Path]:
    """取得實體資料夾內所有圖片檔案清單（透過 PageListCache 快取，排序與 pages / page API 一致）。"""
    return [folder_path / name for name, _ in page_cache_mgr.get_folder_images(folder_path)]


@app.post("/api/apply-cover/{manga_id}")
async def apply_cover(manga_id: str, req: _CoverPathRequest):
    """
    將先前經由 pick-cover-file 選取的圖片路徑套用為自訂封面
    （前端完成預覽確認後呼叫，僅接受單次核發白名單內的路徑以防 LFI）。
    """
    if paths_mod.is_headless():
        raise HTTPException(
            status_code=400,
            detail="無頭模式不支援伺服器路徑套用封面，請使用檔案上傳",
        )
    target = Path(req.path)
    if not _picked_covers.consume(manga_id, target):
        raise HTTPException(
            status_code=403,
            detail="拒絕套用未經對話框選取的檔案路徑",
        )
    return _apply_custom_cover(manga_id, target)


@app.post("/api/manga/{manga_id}/cover-from-page")
def set_cover_from_page(manga_id: str, req: _CoverFromPageRequest):
    """
    將指定漫畫的第 page_index 頁（0-based）直接設為該漫畫的自訂封面。
    同時支援實體資料夾、壓縮檔（ZIP/CBZ/RAR/CBR，於記憶體讀取不解壓）與 PDF。
    """
    manga = _get_manga_or_404(manga_id)
    page_index = req.page_index

    if manga.get("type") == "archive":
        archive_path = Path(manga["full_path"])
        if not archive_path.is_file():
            raise HTTPException(status_code=404, detail="壓縮檔已不存在")
        img_names = _get_archive_image_list(archive_path)
        if page_index >= len(img_names):
            raise HTTPException(status_code=404, detail="頁碼超出範圍")
        target_file = img_names[page_index]
        data = _read_archive_file_bytes(archive_path, target_file)
        if data is None:
            raise HTTPException(status_code=500, detail="無法從壓縮檔讀取圖片")
        ext = Path(target_file).suffix.lower()
        return _apply_custom_cover_bytes(manga_id, data, ext)

    if manga.get("type") == "pdf":
        pdf_path = Path(manga["full_path"])
        if not pdf_path.is_file():
            raise HTTPException(status_code=404, detail="PDF 已不存在")
        total = page_cache_mgr.get_pdf_page_count(pdf_path)
        if page_index >= total:
            raise HTTPException(status_code=404, detail="頁碼超出範圍")
        data = render_pdf_page_png(pdf_path, page_index)
        if data is None:
            raise HTTPException(status_code=500, detail="無法渲染 PDF 頁面")
        return _apply_custom_cover_bytes(manga_id, data, ".png")

    folder_path = Path(manga["full_path"])
    if not folder_path.is_dir():
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")
    images = _get_folder_image_list(folder_path)
    if page_index >= len(images):
        raise HTTPException(status_code=404, detail="頁碼超出範圍")
    return _apply_custom_cover(manga_id, images[page_index])


# ------------------------------------------------------------------
# 書籤操作
# ------------------------------------------------------------------
@app.post("/api/bookmark/{manga_id}")
async def toggle_bookmark(manga_id: str):
    """
    切換指定漫畫的書籤狀態。
    已書籤 → 取消書籤，未書籤 → 加入書籤。
    """
    # 確認漫畫存在
    manga = next((m for m in _manga_list if m["id"] == manga_id), None)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    is_now_bookmarked = bookmark_mgr.toggle(manga_id)
    if is_now_bookmarked is None:
        raise HTTPException(
            status_code=500,
            detail="書籤寫入失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return {
        "manga_id": manga_id,
        "bookmarked": is_now_bookmarked,
    }


@app.get("/api/bookmarks")
async def get_bookmarks():
    """取得所有已加入書籤的漫畫 ID 清單"""
    return {
        "ids": sorted(bookmark_mgr.get_all()),
        "count": len(bookmark_mgr.get_all()),
    }


# ------------------------------------------------------------------
# 設定管理
# ------------------------------------------------------------------
@app.get("/api/settings")
async def get_settings():
    """取得目前的使用者設定"""
    return settings_mgr.get_all()


@app.put("/api/settings")
async def update_settings(updates: dict):
    """
    更新使用者設定（部分更新）
    可更新的欄位：theme, sort, order, per_page, last_page, lang,
    scraper_sources, scraper_delay_sec, scraper_proxy, scraper_ehtag_namespaces,
    reader_double_first_single, reader_double_direction, reader_page_turn_anim,
    reader_single_page_anim, reader_spine_shadow, reader_image_quality
    """
    allowed_keys = {
        "theme",
        "sort",
        "order",
        "per_page",
        "last_page",
        "lang",
        "scraper_sources",
        "scraper_delay_sec",
        "scraper_proxy",
        "scraper_ehtag_namespaces",
        "reader_double_first_single",
        "reader_double_direction",
        "reader_page_turn_anim",
        "reader_single_page_anim",
        "reader_spine_shadow",
        "reader_image_quality",
    }
    filtered: dict = {}
    for k, v in updates.items():
        if k not in allowed_keys:
            continue
        if k == "scraper_sources":
            if not isinstance(v, list):
                raise HTTPException(status_code=400, detail="scraper_sources 必須為來源名稱陣列")
            cleaned_sources = []
            for s in v:
                if isinstance(s, str):
                    low = s.strip().lower()
                    if low in VALID_SOURCES and low not in cleaned_sources:
                        cleaned_sources.append(low)
            if not cleaned_sources:
                raise HTTPException(status_code=400, detail="至少須保留一個有效的刮削來源")
            filtered[k] = cleaned_sources
        elif k == "scraper_delay_sec":
            try:
                delay_val = float(v)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="scraper_delay_sec 必須為數字")
            filtered[k] = round(max(1.0, min(10.0, delay_val)), 1)
        elif k == "scraper_proxy":
            if not isinstance(v, str):
                raise HTTPException(status_code=400, detail="scraper_proxy 必須為字串")
            try:
                filtered[k] = validate_proxy_url(v)
            except ValueError as e:
                raise HTTPException(status_code=400, detail=str(e))
        elif k == "scraper_ehtag_namespaces":
            if not isinstance(v, list):
                raise HTTPException(status_code=400, detail="scraper_ehtag_namespaces 必須為陣列")
            ns_clean = [
                str(x).strip().lower()
                for x in v
                if isinstance(x, str) and x.strip()
            ]
            filtered[k] = ns_clean or list(DEFAULT_EHTAG_NAMESPACES)
        elif k in (
            "reader_double_first_single",
            "reader_page_turn_anim",
            "reader_single_page_anim",
            "reader_spine_shadow",
        ):
            if not isinstance(v, bool):
                raise HTTPException(status_code=400, detail=f"{k} 必須為布林值")
            filtered[k] = v
        elif k == "reader_double_direction":
            if not isinstance(v, str) or v.strip().lower() not in ("rtl", "ltr"):
                raise HTTPException(status_code=400, detail="reader_double_direction 必須為 rtl 或 ltr")
            filtered[k] = v.strip().lower()
        elif k == "per_page":
            if isinstance(v, bool) or not isinstance(v, int) or v < 10 or v > 100:
                raise HTTPException(
                    status_code=400,
                    detail="per_page 必須為 10 到 100 之間的整數",
                )
            filtered[k] = v
        elif k == "theme":
            if not isinstance(v, str) or v.strip().lower() not in _VALID_THEMES:
                raise HTTPException(status_code=400, detail="無效的主題名稱")
            filtered[k] = v.strip().lower()
        elif k == "sort":
            if not isinstance(v, str) or v.strip().lower() not in _VALID_SORTS:
                raise HTTPException(status_code=400, detail="無效的排序欄位")
            filtered[k] = v.strip().lower()
        elif k == "order":
            if not isinstance(v, str) or v.strip().lower() not in _VALID_ORDERS:
                raise HTTPException(status_code=400, detail="order 必須為 asc 或 desc")
            filtered[k] = v.strip().lower()
        elif k == "lang":
            if not isinstance(v, str) or v.strip() not in _VALID_LANGS:
                raise HTTPException(status_code=400, detail="不支援的語言代碼")
            filtered[k] = v.strip()
        elif k == "last_page":
            if isinstance(v, bool) or not isinstance(v, int) or v < 1:
                raise HTTPException(status_code=400, detail="last_page 必須為大於等於 1 的整數")
            filtered[k] = v
        elif k == "reader_image_quality":
            if not isinstance(v, str) or v.strip().lower() not in VALID_PAGE_QUALITIES:
                raise HTTPException(
                    status_code=400,
                    detail="reader_image_quality 必須為 original、high、balanced 或 saver",
                )
            filtered[k] = v.strip().lower()
        else:
            filtered[k] = v

    if filtered and not settings_mgr.set_bulk(filtered):
        raise HTTPException(
            status_code=500,
            detail="設定儲存失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return settings_mgr.get_all()


# ------------------------------------------------------------------
# 漫畫閱讀器 — 取得漫畫資料夾內的所有圖片頁面
# ------------------------------------------------------------------
@app.get("/api/manga/{manga_id}/pages")
def get_manga_pages(manga_id: str):
    """
    回傳指定漫畫內所有圖片檔案的資訊，供前端閱讀器依序顯示每一頁。
    支援實體資料夾、壓縮檔（ZIP/CBZ/RAR/CBR）與 PDF（渲染為頁面清單）。
    使用同步 def + PageListCache 避免阻塞事件迴圈，並為後續 21 頁預覽縮圖預熱清單快取。
    """
    manga = _get_manga_or_404(manga_id)

    # --- 壓縮檔：從快取／記憶體讀取檔案清單 ---
    if manga.get("type") == "archive":
        archive_path = Path(manga["full_path"])
        if not archive_path.is_file():
            raise HTTPException(status_code=404, detail="壓縮檔已不存在")

        img_names = _get_archive_image_list(archive_path)

        return {
            "manga_id": manga_id,
            "manga_name": manga["name"],
            "total_pages": len(img_names),
            "pages": [
                {
                    "index": i,
                    "filename": Path(fname).name,
                    "size_bytes": 0,  # 壓縮檔內無法取得精確解壓後大小
                }
                for i, fname in enumerate(img_names)
            ],
        }

    # --- PDF 檔：從快取／記憶體讀取頁數清單 ---
    if manga.get("type") == "pdf":
        pdf_path = Path(manga["full_path"])
        if not pdf_path.is_file():
            raise HTTPException(status_code=404, detail="PDF 已不存在")

        total = page_cache_mgr.get_pdf_page_count(pdf_path)
        if total <= 0:
            raise HTTPException(status_code=500, detail="無法讀取 PDF 頁數")

        return {
            "manga_id": manga_id,
            "manga_name": manga["name"],
            "total_pages": total,
            "pages": [
                {
                    "index": i,
                    "filename": f"page_{i + 1:04d}.png",  # 渲染後頁面為 PNG
                    "size_bytes": 0,  # 渲染於記憶體，無精確檔案大小
                }
                for i in range(total)
            ],
        }

    # --- 實體資料夾（單次 scandir 並快取檔名與大小）---
    folder_path = Path(manga["full_path"])
    if not folder_path.is_dir():
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")

    images = page_cache_mgr.get_folder_images(folder_path)

    return {
        "manga_id": manga_id,
        "manga_name": manga["name"],
        "total_pages": len(images),
        "pages": [
            {
                "index": i,
                "filename": name,
                "size_bytes": size_bytes,
            }
            for i, (name, size_bytes) in enumerate(images)
        ],
    }


def _page_transcode_response(
    cache_path: Path,
    page_index: int,
    filename: str,
    quality: str,
    target_fmt: str,
    *,
    vary_accept: bool,
) -> FileResponse:
    """建立壓縮轉檔閱讀頁的標準 FileResponse（P1 共用）。"""
    _, media_type, _ = TRANSCODE_FORMATS.get(target_fmt, TRANSCODE_FORMATS["jpeg"])
    headers = {
        "Cache-Control": "public, max-age=3600",
        "X-Page-Index": str(page_index),
        "X-Page-Filename": _encode_header_filename(filename),
        "X-Page-Quality": quality,
    }
    if vary_accept:
        headers["Vary"] = "Accept"
    return FileResponse(path=str(cache_path), media_type=media_type, headers=headers)


@app.get("/api/manga/{manga_id}/page/{page_index}")
def get_manga_page(
    manga_id: str,
    page_index: int,
    request: Request,
    quality: str = Query(
        "original",
        description="圖片畫質檔位：original（原圖）/ high（1600px）/ balanced（1280px）/ saver（960px）",
    ),
    fmt: str = Query(
        "auto",
        description="壓縮輸出格式：auto（依瀏覽器 Accept 優先 WebP）/ webp / jpeg",
    ),
):
    """
    回傳漫畫的指定頁面圖片（支援選配即時壓縮轉檔與磁碟快取）。
    page_index 從 0 開始，對應 get_manga_pages 回傳的 index。

    - 資料夾／壓縮檔：quality=original 時零重壓原檔直出；其餘檔位走 WebP／JPEG 轉檔並快取於 page_transcode/
      （動態 GIF 與小於 150KB 且未超寬之 JPEG/WebP 自動智慧旁路透傳原檔）
    - PDF 檔：全檔位預設以高效率 WebP（不支援時回退 JPEG）取代龐大無損 PNG 並快取於 page_transcode/
    """
    norm_quality = (quality or "original").strip().lower()
    if norm_quality not in VALID_PAGE_QUALITIES:
        raise HTTPException(
            status_code=400,
            detail="quality 必須為 original、high、balanced 或 saver",
        )
    norm_fmt = (fmt or "auto").strip().lower()
    if norm_fmt not in ("auto", "webp", "jpeg"):
        raise HTTPException(status_code=400, detail="fmt 必須為 auto、webp 或 jpeg")

    manga = _get_manga_or_404(manga_id)
    target_fmt = resolve_page_format(norm_fmt, request.headers.get("accept", ""))
    vary_accept = norm_fmt == "auto"

    # --- 壓縮檔：從記憶體讀取（必要時轉檔快取，絕不解壓原始檔）---
    if manga.get("type") == "archive":
        archive_path = Path(manga["full_path"])
        try:
            source_mtime = archive_path.stat().st_mtime
        except OSError:
            raise HTTPException(status_code=404, detail="壓縮檔已不存在")
        if not archive_path.is_file():
            raise HTTPException(status_code=404, detail="壓縮檔已不存在")

        img_names = _get_archive_image_list(archive_path)
        if page_index < 0 or page_index >= len(img_names):
            raise HTTPException(status_code=404, detail="頁碼超出範圍")

        target_file = img_names[page_index]
        display_name = Path(target_file).name

        if norm_quality != "original":
            cache_path = thumbnail_mgr.get_page_transcode_cache_path(
                manga_id, page_index, norm_quality, target_fmt
            )
            if thumbnail_mgr.is_cache_file_fresh(cache_path, source_mtime):
                thumbnail_mgr.touch_page_thumb(cache_path)
                return _page_transcode_response(
                    cache_path,
                    page_index,
                    display_name,
                    norm_quality,
                    target_fmt,
                    vary_accept=vary_accept,
                )

            with thumbnail_mgr.acquire_cache_lock(cache_path):
                if thumbnail_mgr.is_cache_file_fresh(cache_path, source_mtime):
                    thumbnail_mgr.touch_page_thumb(cache_path)
                    return _page_transcode_response(
                        cache_path,
                        page_index,
                        display_name,
                        norm_quality,
                        target_fmt,
                        vary_accept=vary_accept,
                    )
                with thumbnail_mgr.worker_slot():
                    data = _read_archive_file_bytes(archive_path, target_file)
                    if data is None:
                        raise HTTPException(status_code=500, detail="無法從壓縮檔讀取圖片")
                    saved_path, passthrough = thumbnail_mgr.transcode_page_from_bytes(
                        data, manga_id, page_index, norm_quality, target_fmt
                    )
                    if saved_path is not None and not passthrough:
                        return _page_transcode_response(
                            saved_path,
                            page_index,
                            display_name,
                            norm_quality,
                            target_fmt,
                            vary_accept=vary_accept,
                        )
                    # 動畫圖／小檔智慧旁路或轉檔失敗：優雅回退原圖
                    ext = Path(target_file).suffix.lower()
                    return Response(
                        content=data,
                        media_type=_COVER_MIME.get(ext, "image/jpeg"),
                        headers={
                            "Cache-Control": "public, max-age=3600",
                            "X-Page-Index": str(page_index),
                            "X-Page-Filename": _encode_header_filename(display_name),
                            "X-Page-Quality": "original",
                        },
                    )

        data = _read_archive_file_bytes(archive_path, target_file)
        if data is None:
            raise HTTPException(status_code=500, detail="無法從壓縮檔讀取圖片")

        ext = Path(target_file).suffix.lower()
        return Response(
            content=data,
            media_type=_COVER_MIME.get(ext, "image/jpeg"),
            headers={
                "Cache-Control": "public, max-age=3600",
                "X-Page-Index": str(page_index),
                "X-Page-Filename": _encode_header_filename(display_name),
                "X-Page-Quality": "original",
            },
        )

    # --- PDF 檔：全檔位預設輸出高效率 WebP／JPEG 並快取於 page_transcode/ ---
    if manga.get("type") == "pdf":
        pdf_path = Path(manga["full_path"])
        try:
            source_mtime = pdf_path.stat().st_mtime
        except OSError:
            raise HTTPException(status_code=404, detail="PDF 已不存在")
        if not pdf_path.is_file():
            raise HTTPException(status_code=404, detail="PDF 已不存在")

        total = page_cache_mgr.get_pdf_page_count(pdf_path)
        if page_index < 0 or page_index >= total:
            raise HTTPException(status_code=404, detail="頁碼超出範圍")

        _, _, out_ext = TRANSCODE_FORMATS.get(target_fmt, TRANSCODE_FORMATS["jpeg"])
        display_name = f"page_{page_index + 1:04d}{out_ext}"
        cache_path = thumbnail_mgr.get_page_transcode_cache_path(
            manga_id, page_index, norm_quality, target_fmt
        )

        if thumbnail_mgr.is_cache_file_fresh(cache_path, source_mtime):
            thumbnail_mgr.touch_page_thumb(cache_path)
            return _page_transcode_response(
                cache_path,
                page_index,
                display_name,
                norm_quality,
                target_fmt,
                vary_accept=vary_accept,
            )

        profile = PAGE_QUALITY_PROFILES[norm_quality]
        render_width = profile["max_width"] or PDF_PAGE_MAX_WIDTH

        with thumbnail_mgr.acquire_cache_lock(cache_path):
            if thumbnail_mgr.is_cache_file_fresh(cache_path, source_mtime):
                thumbnail_mgr.touch_page_thumb(cache_path)
                return _page_transcode_response(
                    cache_path,
                    page_index,
                    display_name,
                    norm_quality,
                    target_fmt,
                    vary_accept=vary_accept,
                )
            with thumbnail_mgr.worker_slot():
                pil_img = render_pdf_page_pil(pdf_path, page_index, max_width=render_width)
                if pil_img is None:
                    raise HTTPException(status_code=500, detail="無法渲染 PDF 頁面")
                try:
                    saved_path = thumbnail_mgr.transcode_page_from_pil(
                        pil_img, manga_id, page_index, norm_quality, target_fmt
                    )
                finally:
                    pil_img.close()
                if saved_path is None:
                    raise HTTPException(status_code=500, detail="無法編碼 PDF 頁面")
                return _page_transcode_response(
                    saved_path,
                    page_index,
                    display_name,
                    norm_quality,
                    target_fmt,
                    vary_accept=vary_accept,
                )

    # --- 實體資料夾 ---
    folder_path = Path(manga["full_path"])
    try:
        folder_mtime = folder_path.stat().st_mtime
    except OSError:
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")
    if not folder_path.is_dir():
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")

    images = page_cache_mgr.get_folder_images(folder_path)
    if page_index < 0 or page_index >= len(images):
        raise HTTPException(status_code=404, detail="頁碼超出範圍")

    img_name = images[page_index][0]
    img_path = folder_path / img_name
    try:
        img_mtime = img_path.stat().st_mtime
    except OSError:
        raise HTTPException(status_code=404, detail="圖片檔案已不存在")
    if not img_path.is_file():
        raise HTTPException(status_code=404, detail="圖片檔案已不存在")

    if norm_quality != "original":
        source_mtime = max(folder_mtime, img_mtime)
        cache_path = thumbnail_mgr.get_page_transcode_cache_path(
            manga_id, page_index, norm_quality, target_fmt
        )
        if thumbnail_mgr.is_cache_file_fresh(cache_path, source_mtime):
            thumbnail_mgr.touch_page_thumb(cache_path)
            return _page_transcode_response(
                cache_path,
                page_index,
                img_path.name,
                norm_quality,
                target_fmt,
                vary_accept=vary_accept,
            )

        with thumbnail_mgr.acquire_cache_lock(cache_path):
            if thumbnail_mgr.is_cache_file_fresh(cache_path, source_mtime):
                thumbnail_mgr.touch_page_thumb(cache_path)
                return _page_transcode_response(
                    cache_path,
                    page_index,
                    img_path.name,
                    norm_quality,
                    target_fmt,
                    vary_accept=vary_accept,
                )
            with thumbnail_mgr.worker_slot():
                saved_path, passthrough = thumbnail_mgr.transcode_page(
                    img_path, manga_id, page_index, norm_quality, target_fmt
                )
                if saved_path is not None and not passthrough:
                    return _page_transcode_response(
                        saved_path,
                        page_index,
                        img_path.name,
                        norm_quality,
                        target_fmt,
                        vary_accept=vary_accept,
                    )

    ext = img_path.suffix.lower()
    media_type = _COVER_MIME.get(ext, "image/jpeg")

    return FileResponse(
        path=str(img_path),
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=3600",
            "X-Page-Index": str(page_index),
            "X-Page-Filename": _encode_header_filename(img_path.name),
            "X-Page-Quality": "original",
        },
    )


def _page_thumb_response(cache_path: Path, page_index: int) -> FileResponse:
    """建立頁面預覽縮圖的標準 FileResponse（P1 共用）"""
    return FileResponse(
        path=str(cache_path),
        media_type="image/jpeg",
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Page-Index": str(page_index),
        },
    )


# ------------------------------------------------------------------
# 頁面預覽縮圖
# ------------------------------------------------------------------
@app.get("/api/manga/{manga_id}/page/{page_index}/thumb")
def get_manga_page_thumb(manga_id: str, page_index: int):
    """
    回傳漫畫指定頁面的預覽縮圖（200px 寬 JPEG）。
    縮圖會跨重啟持久化快取於 .thumb_cache/page_thumbs/ 目錄（200MB LRU 上限），
    命中前會以來源檔案／資料夾的 mtime 驗證新鮮度，避免外部修改後顯示過期舊圖。

    效能與並行設計：
    - 使用同步 def 交由 FastAPI 執行緒池多核並行，不阻塞 asyncio 事件迴圈
    - 頁面清單走 PageListCache（以 mtime 驗證），避免 21 頁預覽重複列舉／開檔
    - 同縮圖以 acquire_cache_lock() 防重複計算，寫入採原子替換，並以 worker_slot() 節流

    支援實體資料夾、壓縮檔與 PDF。
    """
    manga = _get_manga_or_404(manga_id)
    manga_type = manga.get("type")
    cache_path = thumbnail_mgr.get_page_thumb_cache_path(manga_id, page_index)

    if manga_type == "archive":
        archive_path = Path(manga["full_path"])
        try:
            source_mtime = archive_path.stat().st_mtime
        except OSError:
            raise HTTPException(status_code=404, detail="壓縮檔已不存在")
        if not archive_path.is_file():
            raise HTTPException(status_code=404, detail="壓縮檔已不存在")

        # 快速路徑：快取存在且比來源壓縮檔新 → 節流觸摸 LRU 時間戳後直接回傳
        if thumbnail_mgr.is_page_thumb_fresh(manga_id, page_index, source_mtime):
            thumbnail_mgr.touch_page_thumb(cache_path)
            return _page_thumb_response(cache_path, page_index)

        img_names = _get_archive_image_list(archive_path)
        if page_index < 0 or page_index >= len(img_names):
            raise HTTPException(status_code=404, detail="頁碼超出範圍")
        target_member = img_names[page_index]

        with thumbnail_mgr.acquire_cache_lock(cache_path):
            if thumbnail_mgr.is_page_thumb_fresh(manga_id, page_index, source_mtime):
                thumbnail_mgr.touch_page_thumb(cache_path)
                return _page_thumb_response(cache_path, page_index)
            with thumbnail_mgr.worker_slot():
                data = _read_archive_file_bytes(archive_path, target_member)
                if data is None:
                    raise HTTPException(status_code=500, detail="無法從壓縮檔讀取圖片")
                result = thumbnail_mgr.generate_page_thumb_from_bytes(data, manga_id, page_index)
                if result is None:
                    raise HTTPException(status_code=500, detail="無法生成頁面縮圖")
                return _page_thumb_response(result, page_index)

    if manga_type == "pdf":
        pdf_path = Path(manga["full_path"])
        try:
            source_mtime = pdf_path.stat().st_mtime
        except OSError:
            raise HTTPException(status_code=404, detail="PDF 已不存在")
        if not pdf_path.is_file():
            raise HTTPException(status_code=404, detail="PDF 已不存在")

        if thumbnail_mgr.is_page_thumb_fresh(manga_id, page_index, source_mtime):
            thumbnail_mgr.touch_page_thumb(cache_path)
            return _page_thumb_response(cache_path, page_index)

        total = page_cache_mgr.get_pdf_page_count(pdf_path)
        if page_index < 0 or page_index >= total:
            raise HTTPException(status_code=404, detail="頁碼超出範圍")

        with thumbnail_mgr.acquire_cache_lock(cache_path):
            if thumbnail_mgr.is_page_thumb_fresh(manga_id, page_index, source_mtime):
                thumbnail_mgr.touch_page_thumb(cache_path)
                return _page_thumb_response(cache_path, page_index)
            with thumbnail_mgr.worker_slot():
                pil_img = render_pdf_page_thumb_pil(pdf_path, page_index)
                if pil_img is None:
                    raise HTTPException(status_code=500, detail="無法渲染 PDF 頁面")
                try:
                    result = thumbnail_mgr.generate_page_thumb_from_pil(pil_img, manga_id, page_index)
                finally:
                    pil_img.close()
                if result is None:
                    raise HTTPException(status_code=500, detail="無法生成頁面縮圖")
                return _page_thumb_response(result, page_index)

    # --- 實體資料夾 ---
    folder_path = Path(manga["full_path"])
    try:
        folder_mtime = folder_path.stat().st_mtime
    except OSError:
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")
    if not folder_path.is_dir():
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")

    images = page_cache_mgr.get_folder_images(folder_path)
    if page_index < 0 or page_index >= len(images):
        raise HTTPException(status_code=404, detail="頁碼超出範圍")

    img_path = folder_path / images[page_index][0]
    try:
        img_mtime = img_path.stat().st_mtime
    except OSError:
        raise HTTPException(status_code=404, detail="圖片檔案已不存在")
    if not img_path.is_file():
        raise HTTPException(status_code=404, detail="圖片檔案已不存在")

    # 同時取資料夾（增刪頁／頁碼位移）與該圖片（原地覆蓋）兩者較新時間驗證
    source_mtime = max(folder_mtime, img_mtime)
    if thumbnail_mgr.is_page_thumb_fresh(manga_id, page_index, source_mtime):
        thumbnail_mgr.touch_page_thumb(cache_path)
        return _page_thumb_response(cache_path, page_index)

    with thumbnail_mgr.acquire_cache_lock(cache_path):
        if thumbnail_mgr.is_page_thumb_fresh(manga_id, page_index, source_mtime):
            thumbnail_mgr.touch_page_thumb(cache_path)
            return _page_thumb_response(cache_path, page_index)
        with thumbnail_mgr.worker_slot():
            result = thumbnail_mgr.generate_page_thumb(img_path, manga_id, page_index)
            if result is None:
                raise HTTPException(status_code=500, detail="無法生成頁面縮圖")
            return _page_thumb_response(result, page_index)


# ------------------------------------------------------------------
# 快取管理與應用程式重置
# ------------------------------------------------------------------
def _format_bytes(num_bytes: int) -> str:
    """將位元組數格式化為人類可讀的字串（bytes / KB / MB）"""
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes} bytes"


def _clear_thumb_cache(include_custom_covers: bool = False) -> tuple[int, int]:
    """
    清除縮圖快取目錄內的檔案與子目錄。
    :param include_custom_covers: 是否一併清除 custom_covers 目錄內的檔案（預設保留）
    :return: (removed_count, freed_bytes)
    """
    cache_dir = thumbnail_mgr.cache_dir
    removed_count = 0
    freed_bytes = 0

    if not cache_dir.exists():
        return removed_count, freed_bytes

    for item in cache_dir.iterdir():
        if item.name == "custom_covers":
            if not include_custom_covers:
                continue
            if item.is_dir():
                for sub in item.iterdir():
                    try:
                        if sub.is_file():
                            freed_bytes += sub.stat().st_size
                            sub.unlink()
                            removed_count += 1
                        elif sub.is_dir():
                            size = sum(f.stat().st_size for f in sub.rglob("*") if f.is_file())
                            freed_bytes += size
                            shutil.rmtree(sub)
                            removed_count += 1
                    except OSError as e:
                        _safe_print(f"[cache] failed to remove {sub}: {e}")
            continue
        try:
            if item.is_file():
                freed_bytes += item.stat().st_size
                item.unlink()
                removed_count += 1
            elif item.is_dir():
                size = sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
                freed_bytes += size
                shutil.rmtree(item)
                removed_count += 1
        except OSError as e:
            _safe_print(f"[cache] failed to remove {item}: {e}")

    return removed_count, freed_bytes


@app.post("/api/cache/clear")
async def clear_cache():
    """
    清除所有縮圖快取檔案。
    下次瀏覽時會自動重新生成縮圖。
    保留 custom_covers 目錄中的自訂封面圖片。
    """
    removed_count, freed_bytes = _clear_thumb_cache(include_custom_covers=False)
    size_str = _format_bytes(freed_bytes)

    _safe_print(f"[cache] cleared {removed_count} files, freed {size_str}")

    return {
        "success": True,
        "removed_count": removed_count,
        "freed_size": size_str,
        "message": f"已清除 {removed_count} 個快取檔案，釋放 {size_str}",
    }


@app.get("/api/cache/stats")
async def cache_stats():
    """
    回傳快取目錄的統計資訊。
    """
    cache_dir = thumbnail_mgr.cache_dir
    file_count = 0
    total_size = 0

    if cache_dir.exists():
        for item in cache_dir.iterdir():
            if item.name == "custom_covers":
                continue
            if item.is_file():
                file_count += 1
                total_size += item.stat().st_size
            elif item.is_dir():
                # 子目錄（如 page_thumbs）一併統計
                for f in item.rglob("*"):
                    if f.is_file():
                        file_count += 1
                        total_size += f.stat().st_size

    return {
        "file_count": file_count,
        "total_size": _format_bytes(total_size),
    }


@app.post("/api/app/reset")
async def reset_app():
    """
    重置所有本地暫存與個人化資料，讓應用程式回到初始狀態：
    - 清除縮圖快取（封面縮圖、頁面縮圖）與自訂封面圖片
    - 重設個人化設定（主題、排序、每頁數量、語言、漫畫根目錄記憶）
    - 清空書籤、自訂封面記錄、標籤定義與漫畫標記對應、掃描快取、應用程式日誌
    - 清空記憶體中的漫畫清單與目前根目錄

    絕對不會刪除或修改使用者的任何漫畫資料夾、壓縮檔或 PDF 檔案。
    """
    global _manga_list, _current_root

    if _scan_state.value != _ScanState.IDLE:
        raise HTTPException(
            status_code=409,
            detail="目前正在掃描漫畫目錄，請等待掃描完成後再進行重置",
        )
    if scrape_mgr.is_batch_running():
        raise HTTPException(
            status_code=409,
            detail="目前正在執行批次刮削，請先中止或等待完成後再進行重置",
        )

    # 先統計 custom_covers 檔案大小（實際刪檔交由 cover_mgr.reset()，寫入失敗可安全回滾）；
    # 若舊版 .thumb_cache/custom_covers/ 與目前目錄不同，由步驟 2 的 _clear_thumb_cache 一併清除並計數
    custom_covers_dir = covers_mod.CUSTOM_COVERS_DIR
    legacy_covers_dir = thumbnail_mgr.cache_dir / "custom_covers"
    has_distinct_legacy_dir = legacy_covers_dir.resolve() != custom_covers_dir.resolve()
    custom_cover_files = 0
    custom_cover_bytes = 0
    if custom_covers_dir.is_dir():
        for f in custom_covers_dir.rglob("*"):
            if f.is_file():
                try:
                    custom_cover_files += 1
                    custom_cover_bytes += f.stat().st_size
                except OSError:
                    pass

    # 步驟 1：重置各資料管理器（錯誤隔離，記錄失敗項目）
    failed: list[str] = []
    reset_steps = [
        ("settings", settings_mgr.reset),
        ("bookmarks", bookmark_mgr.reset),
        ("covers", cover_mgr.reset),
        ("tags", tag_mgr.reset),
        ("metadata", metadata_mgr.reset),
        ("shelves", shelf_mgr.reset),
        ("scan_cache", scan_cache_mgr.reset),
    ]
    for name, fn in reset_steps:
        try:
            if not fn():
                failed.append(name)
        except Exception as e:
            _safe_print(f"[reset] {name} failed: {e}")
            failed.append(name)

    if failed:
        raise HTTPException(
            status_code=500,
            detail=f"部分本地資料重置失敗（{', '.join(failed)}），請確認 user_config/ 的寫入權限與磁碟空間",
        )

    # 步驟 2：清除其餘縮圖快取（封面縮圖、頁面縮圖與舊版 custom_covers 殘留）
    removed_count, freed_bytes = _clear_thumb_cache(
        include_custom_covers=has_distinct_legacy_dir
    )
    removed_count += custom_cover_files
    freed_bytes += custom_cover_bytes

    # 步驟 3：清除應用程式日誌與翻譯字典快取（不影響主流程）
    if not logging_setup.clear_log():
        _safe_print("[reset] warning: failed to clear application logs")
    if not scrape_mgr.ehtag_dict.clear_cache():
        _safe_print("[reset] warning: failed to clear ehtag dictionary cache")

    # 步驟 4：清空記憶體狀態（不觸碰任何使用者漫畫檔案）；
    # 若伺服器鎖定漫畫根目錄，則保留鎖定目錄並於背景重新掃描，避免介面因無法選取目錄而卡死
    _manga_list = []
    page_cache_mgr.clear()
    locked_root = (
        _resolve_startup_root() if paths_mod.is_manga_dir_locked() else None
    )
    _current_root = str(locked_root) if locked_root is not None else None
    rescan_started = False
    if locked_root is not None:
        # 在建立背景任務前即原子切換狀態，避免前端極快輪詢或並發第二次重置踩到 idle 視窗
        if _scan_state.try_begin(_ScanState.RESTORING, phase="startup", mode="incremental"):
            asyncio.create_task(_background_startup_scan(already_started=True))
            rescan_started = True

    size_str = _format_bytes(freed_bytes)
    _safe_print(f"[reset] completed: removed {removed_count} cache files, freed {size_str}")

    return {
        "success": True,
        "removed_cache_files": removed_count,
        "freed_size": size_str,
        "settings": settings_mgr.get_all(),
        "root_folder": _current_root,
        "rescan_started": rescan_started,
    }


# ------------------------------------------------------------------
# 漫畫標記 / 標籤定義 API（v1.5）
# ------------------------------------------------------------------

@app.get("/api/manga/{manga_id}/tags")
async def get_manga_tags(manga_id: str):
    """
    回傳指定漫畫的所有標記標籤資訊（含名稱與顏色）。
    用於預覽頁標籤區域顯示。
    """
    manga = next((m for m in _manga_list if m["id"] == manga_id), None)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    tags_with_names = tag_mgr.get_tags_for_manga_with_names(manga_id)
    # 附加自動生成的預設標籤清單
    auto_tags = manga.get("auto_tags", [])
    return {
        "manga_id": manga_id,
        "tags": tags_with_names,
        "auto_tags": auto_tags,
    }


@app.post("/api/manga/{manga_id}/tags")
async def set_manga_tags(manga_id: str, tag_ids: list[str]):
    """
    設定漫畫的標記標籤（覆蓋式，以 tag_id 陣列替換現有標記）。
    用於預覽頁快速切換標籤狀態。
    """
    manga = next((m for m in _manga_list if m["id"] == manga_id), None)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    ok = tag_mgr.set_manga_tags(manga_id, tag_ids)
    if not ok:
        raise HTTPException(status_code=500, detail="無法儲存標籤標記")

    tags_with_names = tag_mgr.get_tags_for_manga_with_names(manga_id)
    return {
        "manga_id": manga_id,
        "tags": tags_with_names,
    }


# ------------------------------------------------------------------
# 標籤定義管理 API
# ------------------------------------------------------------------

@app.get("/api/tags/definitions")
async def get_tag_definitions():
    """回傳所有標籤定義，並附帶目前漫畫庫中各標籤的漫畫數量"""
    counts: dict[str, int] = {}
    for m in _manga_list:
        for tid in tag_mgr.get_manga_tags(m["id"]):
            counts[tid] = counts.get(tid, 0) + 1

    enriched = [
        {**tag, "count": counts.get(tag["id"], 0)}
        for tag in tag_mgr.get_all_definitions()
    ]
    return {"tags": enriched}


class _TagCreateRequest(BaseModel):
    """新增標籤定義請求體。"""

    name: str
    color: str = DEFAULT_TAG_COLOR


class _TagUpdateRequest(BaseModel):
    """修改標籤定義請求體。"""

    name: Optional[str] = None
    color: Optional[str] = None


@app.post("/api/tags/definition")
async def create_tag_definition(tag_data: _TagCreateRequest):
    """
    新增標籤定義
    要求：{"name": "標籤名稱", "color": "#RRGGBB"}
    """
    name = tag_data.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="標籤名稱不可為空")

    color = tag_data.color.strip()
    if not is_valid_hex_color(color):
        raise HTTPException(status_code=400, detail="標籤色碼必須為 #RRGGBB 格式")

    if tag_mgr.has_definition_name(name):
        raise HTTPException(status_code=409, detail="標籤名稱已存在")

    result = tag_mgr.add_definition(name, color)
    if result is None:
        raise HTTPException(status_code=500, detail="標籤儲存失敗，請確認寫入權限與磁碟空間")
    return {"tag": result}


@app.put("/api/tags/definition/{tag_id}")
async def update_tag_definition(tag_id: str, tag_data: _TagUpdateRequest):
    """
    修改標籤定義
    要求：{"name": "新名稱（可選）", "color": "#RRGGBB（可選）"}
    """
    name = tag_data.name
    if name is not None:
        name = name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="標籤名稱不可為空")

    color = tag_data.color
    if color is not None:
        color = color.strip()
        if not is_valid_hex_color(color):
            raise HTTPException(status_code=400, detail="標籤色碼必須為 #RRGGBB 格式")

    if tag_mgr.get_definition(tag_id) is None:
        raise HTTPException(status_code=404, detail="找不到指定的標籤定義")

    if name is not None and tag_mgr.has_definition_name(name, exclude_id=tag_id):
        raise HTTPException(status_code=409, detail="標籤名稱已存在")

    ok = tag_mgr.update_definition(tag_id, name=name, color=color)
    if not ok:
        raise HTTPException(status_code=500, detail="標籤儲存失敗，請確認寫入權限與磁碟空間")
    return {"success": True}


@app.delete("/api/tags/definition/{tag_id}")
async def delete_tag_definition(tag_id: str):
    """
    刪除標籤定義，並一併清除所有漫畫上對該標籤的標記。
    """
    ok = tag_mgr.delete_definition(tag_id)
    if not ok:
        raise HTTPException(status_code=500, detail="刪除標籤失敗")
    return {"success": True}


@app.get("/api/tags/export")
async def export_tag_definitions():
    """
    匯出標籤定義 JSON 檔案（僅匯出使用者自訂標籤，不含漫畫標記）。
    回傳 JSON 格式的 attachment 供瀏覽器下載。
    """
    data = tag_mgr.export_definitions_data()
    return Response(
        content=data,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="sc-viewer-tags.json"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/tags/import")
async def import_tag_definitions(file: UploadFile = File(...)):
    """
    從 JSON 檔案匯入標籤定義（合併模式：保留現有，追加新標籤）。
    僅支援 .json 檔案（上限 2MB）。
    """
    if not file.filename or not file.filename.lower().endswith(".json"):
        raise HTTPException(status_code=400, detail="僅支援 .json 格式")

    content = await _read_upload_limited(
        file, _MAX_TAG_IMPORT_BYTES, "匯入檔案過大，上限為 2MB"
    )
    try:
        added, skipped = tag_mgr.import_definitions(content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except OSError:
        raise HTTPException(status_code=500, detail="標籤匯入寫入失敗，請確認寫入權限與磁碟空間")
    return {
        "success": True,
        "added": added,
        "skipped": skipped,
        "message": f"匯入完成：新增 {added} 個標籤，跳過 {skipped} 個重複標籤",
    }


@app.get("/api/tags/manga-ids")
async def get_manga_ids_with_tags():
    """回傳所有有標記標籤的漫畫 ID 集合（用於前端過濾）"""
    return {"ids": sorted(tag_mgr.get_all_manga_ids_with_tags())}


# ==================================================================
# 漫畫檔案操作：刪除與重新命名（v1.5.3）
# ==================================================================

def _find_manga(manga_id: str) -> Optional[dict]:
    """在 _manga_list 中依 ID 尋找漫畫（取當下清單快照，避免背景掃描或刪除替換時競爭）"""
    snapshot = _manga_list
    for m in snapshot:
        if m["id"] == manga_id:
            return m
    return None


def _validate_new_manga_name(raw_name: object) -> str:
    """驗證重新命名輸入，阻擋非字串、路徑穿越字元、Windows 非法字元與保留裝置名。"""
    if raw_name is None:
        raise HTTPException(status_code=400, detail="請提供 new_name")
    if not isinstance(raw_name, str):
        raise HTTPException(status_code=400, detail="new_name 必須為字串")
    cleaned = raw_name.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="請提供 new_name")
    if cleaned in (".", ".."):
        raise HTTPException(status_code=400, detail="名稱不可為 . 或 ..")
    if cleaned.endswith("."):
        raise HTTPException(status_code=400, detail="名稱結尾不可為句點")
    if (
        any(ch in cleaned for ch in ("/", "\\"))
        or any(ch in _WIN_ILLEGAL_NAME_CHARS for ch in cleaned)
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned)
    ):
        raise HTTPException(status_code=400, detail="名稱不可包含非法檔名字元或控制字元")
    stem_upper = cleaned.split(".", 1)[0].strip().upper()
    if stem_upper in _WIN_RESERVED_NAMES:
        raise HTTPException(status_code=400, detail="名稱不可使用系統保留裝置名稱")
    if MangaScanner.is_ignored_entry_name(cleaned):
        raise HTTPException(status_code=400, detail="名稱不可為隱藏檔或系統保留目錄名稱")
    return cleaned


def _ensure_scan_idle_or_409() -> None:
    """檔案刪除或改名前確認目前無背景掃描進行，避免 _manga_list 競態。"""
    if _scan_state.value != _ScanState.IDLE:
        raise HTTPException(status_code=409, detail="正在掃描書庫，請稍候再進行檔案操作")


def _purge_manga_caches(manga_id: str) -> None:
    """清理指定 manga_id 的封面縮圖、頁面縮圖與閱讀器轉檔快取檔。"""
    try:
        cache_path = thumbnail_mgr.get_cache_path(manga_id)
        cache_path.unlink(missing_ok=True)
        page_thumbs_dir = thumbnail_mgr.cache_dir / "page_thumbs"
        if page_thumbs_dir.exists():
            for pt in page_thumbs_dir.glob(f"{manga_id}_*.jpg"):
                pt.unlink(missing_ok=True)
        page_transcode_dir = thumbnail_mgr.cache_dir / "page_transcode"
        if page_transcode_dir.exists():
            for pt in page_transcode_dir.glob(f"{manga_id}_*"):
                pt.unlink(missing_ok=True)
    except Exception:
        pass


def _ensure_writable_or_403() -> None:
    """若啟用唯讀模式則拒絕檔案修改／刪除操作。"""
    if paths_mod.is_read_only():
        raise HTTPException(
            status_code=403,
            detail="唯讀模式已啟用，無法修改或刪除漫畫檔案",
        )


def _raise_fs_error(action: str, err: OSError) -> None:
    """依 OSError 類型轉譯為適當的 HTTPException（唯讀/權限不足回 403）。"""
    if isinstance(err, PermissionError) or err.errno == errno.EROFS:
        raise HTTPException(
            status_code=403,
            detail=f"{action}失敗：目錄為唯讀或權限不足",
        )
    raise HTTPException(status_code=500, detail=f"{action}失敗：{err}")


def _purge_manga_data(manga_id: str) -> None:
    """清除單部漫畫的所有關聯資料（標籤、書籤、自訂封面、簡介、縮圖快取）。"""
    try:
        tag_mgr.set_manga_tags(manga_id, [])
    except Exception as e:
        _safe_print(f"[delete] 標籤清除失敗：{e}")
    if not bookmark_mgr.remove(manga_id):
        _safe_print(f"[delete] 書籤清除失敗（漫畫已刪除）：{manga_id}")
    if not cover_mgr.remove_cover(manga_id):
        _safe_print(f"[delete] 自訂封面清除失敗：{manga_id}")
    if not metadata_mgr.remove(manga_id):
        _safe_print(f"[delete] 中繼資料清除失敗：{manga_id}")
    if not shelf_mgr.remove_manga(manga_id):
        _safe_print(f"[delete] 書架紀錄清除失敗：{manga_id}")
    _purge_manga_caches(manga_id)


@app.delete("/api/manga/{manga_id}")
async def delete_manga(manga_id: str):
    """
    刪除指定漫畫資料夾或壓縮檔，並清除所有關聯資料：
    書籤、標籤、自訂封面、縮圖快取（若為混合資料夾，同步清理其下已被移除的子漫畫）。
    """
    global _manga_list
    _ensure_writable_or_403()
    _ensure_scan_idle_or_409()
    if not _current_root:
        raise HTTPException(status_code=400, detail="尚未選擇漫畫目錄")

    manga = _find_manga(manga_id)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    full_path = Path(manga["full_path"])
    manga_name = manga["name"]
    is_folder = manga.get("type") == "folder"
    old_rel_prefix = str(manga.get("relative_path", "")).replace("\\", "/") + "/"

    # 1. 從檔案系統刪除
    if not full_path.exists():
        raise HTTPException(status_code=404, detail="漫畫檔案/資料夾不存在")

    try:
        if full_path.is_dir():
            shutil.rmtree(full_path)
        else:
            full_path.unlink()
    except OSError as e:
        _raise_fs_error("檔案刪除", e)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"檔案刪除失敗：{e}")

    # 2. 找出受影響的漫畫（本體 + 混合資料夾底下的所有子漫畫）並清除關聯資料
    removed_ids: set[str] = {manga_id}
    if is_folder and old_rel_prefix != "/":
        for item in _manga_list:
            rel = str(item.get("relative_path", "")).replace("\\", "/")
            if rel.startswith(old_rel_prefix):
                removed_ids.add(item["id"])
                child_path = item.get("full_path")
                if child_path:
                    page_cache_mgr.invalidate(Path(child_path))

    for rid in removed_ids:
        _purge_manga_data(rid)

    # 3. 從記憶體清單中移除
    _manga_list = [m for m in _manga_list if m["id"] not in removed_ids]
    page_cache_mgr.invalidate(full_path)
    _refresh_scan_cache()

    _safe_print(f"[delete] 已刪除漫畫：{manga_name}")
    return {"ok": True, "deleted": manga_name}


@app.put("/api/manga/{manga_id}/rename")
async def rename_manga(manga_id: str, body: dict):
    """
    重新命名指定漫畫資料夾或壓縮檔，並重新偵測自動標籤、遷移關聯資料與清理舊快取。
    Body: { "new_name": "新名稱" }
    """
    global _manga_list
    _ensure_writable_or_403()
    _ensure_scan_idle_or_409()
    if not _current_root:
        raise HTTPException(status_code=400, detail="尚未選擇漫畫目錄")

    manga = _find_manga(manga_id)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    new_name = _validate_new_manga_name(body.get("new_name"))
    old_name = manga.get("name", "")

    full_path = Path(manga["full_path"])
    if not full_path.exists():
        raise HTTPException(status_code=404, detail="漫畫檔案/資料夾不存在")

    # 壓縮檔/PDF 需保留原副檔名（e.g. .cbz, .zip, .pdf），否則 with_name() 會吃掉
    if manga.get("type") in ("archive", "pdf"):
        suffix = full_path.suffix
        new_path = full_path.with_name(new_name + suffix)
    else:
        new_path = full_path.with_name(new_name)

    # 邊界檢查：確保目標仍位於同一父目錄且在漫畫根目錄內
    root_resolved = Path(_current_root).resolve()
    new_resolved = new_path.resolve()
    if (
        new_resolved.parent != full_path.resolve().parent
        or not new_resolved.is_relative_to(root_resolved)
    ):
        raise HTTPException(status_code=400, detail="目標名稱超出允許範圍")

    # Windows 不區分大小寫檔案系統下，允許「僅變更大小寫」的原地改名（如 abc -> ABC）
    is_case_only_rename = False
    if new_path.exists():
        try:
            is_case_only_rename = (
                full_path.name != new_path.name
                and os.path.samefile(full_path, new_path)
            )
        except OSError:
            is_case_only_rename = False
        if not is_case_only_rename:
            raise HTTPException(status_code=409, detail="目標名稱已存在")

    try:
        full_path.rename(new_path)
    except OSError as e:
        _raise_fs_error("重新命名", e)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"重新命名失敗：{e}")

    old_rel = str(manga.get("relative_path", "")).replace("\\", "/")
    relative = new_path.relative_to(Path(_current_root))
    new_rel = str(relative).replace("\\", "/")
    new_id = MangaScanner.make_id(relative)
    old_id = manga_id

    manga["id"] = new_id
    manga["name"] = new_name
    manga["relative_path"] = new_rel
    manga["full_path"] = str(new_path)
    if manga.get("type") == "folder" and manga.get("cover_path"):
        try:
            old_cover = Path(manga["cover_path"])
            if old_cover.is_relative_to(full_path):
                manga["cover_path"] = str(new_path / old_cover.relative_to(full_path))
        except OSError:
            pass

    # 先遷移非自動標籤、書籤、自訂封面、簡介與書架並清理舊快取，避免後續覆寫新自動標籤
    migrated_cover = _migrate_manga_data(old_id, new_id, preserve_auto_tags=False)
    if migrated_cover is not None:
        manga["cover_path"] = str(migrated_cover)
        manga["has_cover"] = True
        manga["is_custom_cover"] = True

    # 重新偵測自動標籤並與遷移後的使用者自訂標籤合併
    auto_tags = []
    if tag_mgr:
        try:
            from backend.scanner import _parse_auto_tags
            auto_tags = _parse_auto_tags(new_name)
            auto_tag_ids = []
            for tag_name in auto_tags:
                tid = tag_mgr.ensure_auto_definition(tag_name)
                if tid and tid not in auto_tag_ids:
                    auto_tag_ids.append(tid)
            existing_user = [
                tid for tid in tag_mgr.get_manga_tags(new_id)
                if not tag_mgr.is_auto_tag(tid)
            ]
            merged = list(dict.fromkeys(auto_tag_ids + existing_user))
            tag_mgr.set_manga_tags(new_id, merged)
        except Exception:
            pass
    manga["auto_tags"] = auto_tags

    page_cache_mgr.invalidate(full_path)
    page_cache_mgr.invalidate(new_path)

    # 若重新命名的是混合資料夾，同步更新其下所有子漫畫的路徑、ID 與關聯資料
    if manga.get("type") == "folder" and old_rel:
        old_prefix = old_rel + "/"
        for child in _manga_list:
            if child is manga:
                continue
            child_rel = str(child.get("relative_path", "")).replace("\\", "/")
            if not child_rel.startswith(old_prefix):
                continue
            child_old_id = child["id"]
            child_old_full = Path(child["full_path"])
            child_new_rel = new_rel + child_rel[len(old_rel):]
            child_new_full = Path(_current_root) / Path(*child_new_rel.split("/"))
            child_new_id = MangaScanner.make_id(Path(child_new_rel))

            child["id"] = child_new_id
            child["relative_path"] = child_new_rel
            child["full_path"] = str(child_new_full)
            if child.get("cover_path"):
                try:
                    c_cover = Path(child["cover_path"])
                    if c_cover.is_relative_to(full_path):
                        child["cover_path"] = str(new_path / c_cover.relative_to(full_path))
                except OSError:
                    pass
            child_cover = _migrate_manga_data(child_old_id, child_new_id, preserve_auto_tags=True)
            if child_cover is not None:
                child["cover_path"] = str(child_cover)
                child["has_cover"] = True
                child["is_custom_cover"] = True
            page_cache_mgr.invalidate(child_old_full)
            page_cache_mgr.invalidate(child_new_full)

    _refresh_scan_cache()

    _safe_print(f"[rename] 已重新命名漫畫：{old_name} → {new_name}")
    return {"ok": True, "manga": manga}


def _migrate_manga_data(
    old_id: str, new_id: str, *, preserve_auto_tags: bool = True
) -> Optional[Path]:
    """
    將漫畫關聯資料從舊 ID 遷移到新 ID（重新命名後 ID 會改變）並清理舊 ID 孤兒快取。
    :param preserve_auto_tags: False 時僅遷移使用者手動標籤，交由呼叫方重算新自動標籤
    :return: 若遷移了自訂封面，回傳新的封面路徑，否則回傳 None
    """
    if old_id == new_id:
        return None

    if bookmark_mgr.is_bookmarked(old_id):
        removed = bookmark_mgr.toggle(old_id)
        added = bookmark_mgr.toggle(new_id)
        if removed is None or added is None:
            _safe_print(f"[rename] 書籤遷移未完成：{old_id} -> {new_id}")

    old_tags = tag_mgr.get_manga_tags(old_id)
    migrated_tags = (
        old_tags
        if preserve_auto_tags
        else [tid for tid in old_tags if not tag_mgr.is_auto_tag(tid)]
    )
    tag_mgr.set_manga_tags(old_id, [])
    if migrated_tags:
        existing_new = tag_mgr.get_manga_tags(new_id)
        merged = list(dict.fromkeys(existing_new + migrated_tags))
        tag_mgr.set_manga_tags(new_id, merged)

    migrated_cover_path: Optional[Path] = None
    if cover_mgr.has_custom_cover(old_id):
        old_cover_path = cover_mgr.get_cover_path(old_id)
        if old_cover_path and Path(old_cover_path).exists():
            migrated_cover_path = cover_mgr.set_cover(new_id, Path(old_cover_path))
            if migrated_cover_path is None:
                _safe_print(f"[rename] 自訂封面遷移失敗：{old_id} -> {new_id}")
            elif not cover_mgr.remove_cover(old_id):
                _safe_print(f"[rename] 舊封面記錄移除失敗：{old_id}")

    if not metadata_mgr.migrate(old_id, new_id):
        _safe_print(f"[rename] 中繼資料遷移失敗：{old_id} -> {new_id}")
    if not shelf_mgr.migrate_manga(old_id, new_id):
        _safe_print(f"[rename] 書架紀錄遷移失敗：{old_id} -> {new_id}")

    _purge_manga_caches(old_id)
    return migrated_cover_path


# ==================================================================
# 漫畫中繼資料（簡介）與同人誌刮削 API
# ==================================================================

class _MetadataUpdateRequest(BaseModel):
    """手動編輯漫畫簡介請求"""

    summary: str = Field("", max_length=10000, description="漫畫簡介文字（空字串代表清除簡介）")


class _ScraperSearchRequest(BaseModel):
    """單本同人誌刮削搜尋請求"""

    manga_id: str = Field(..., min_length=1, description="目標漫畫 ID")
    query: Optional[str] = Field(None, max_length=300, description="自訂搜尋關鍵字或 RJ 編號（選填）")
    sources: Optional[list[str]] = Field(None, description="本次搜尋使用的來源清單（選填）")
    use_cover_hash: bool = Field(False, description="是否啟用 E-Hentai 封面圖 SHA-1 以圖搜圖")


class _ScraperApplyRequest(BaseModel):
    """單本刮削結果套用請求"""

    summary: str = Field("", max_length=10000)
    tags: list[str] = Field(default_factory=list)
    apply_summary: bool = True
    apply_tags: bool = True
    tag_mode: str = Field("append", description="append（追加合併）或 replace（覆蓋既有自訂標籤）")
    source: str = Field("", max_length=32)
    source_id: str = Field("", max_length=128)
    source_url: str = Field("", max_length=1000)


class _BatchScrapeStartRequest(BaseModel):
    """整庫批次自動刮削啟動請求"""

    sources: Optional[list[str]] = Field(None, description="覆寫本次批次來源與優先順序（選填）")
    force: bool = Field(False, description="是否強制重新刮削已刮過的漫畫")
    delay_sec: Optional[float] = Field(None, ge=1.0, le=10.0, description="外部請求間隔秒數（1~10）")


@app.get("/api/manga/{manga_id}/metadata")
async def get_manga_metadata(manga_id: str):
    """取得指定漫畫的簡介與刮削中繼資料紀錄。"""
    _get_manga_or_404(manga_id)
    return {
        "manga_id": manga_id,
        "metadata": metadata_mgr.get(manga_id),
    }


@app.put("/api/manga/{manga_id}/metadata")
async def update_manga_metadata(manga_id: str, req: _MetadataUpdateRequest):
    """手動編輯或清空指定漫畫的簡介內容。"""
    _get_manga_or_404(manga_id)
    if not metadata_mgr.set_summary(manga_id, req.summary):
        raise HTTPException(
            status_code=500,
            detail="無法儲存漫畫簡介，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return {
        "manga_id": manga_id,
        "metadata": metadata_mgr.get(manga_id),
    }


@app.post("/api/scraper/search")
def scraper_search_single(req: _ScraperSearchRequest):
    """
    針對單本漫畫在選定來源（本地檔 / DLsite / Bangumi / E-Hentai）執行搜尋並回傳候選清單。
    採同步 def 交由執行緒池執行，避免外部 HTTP I/O 阻塞事件迴圈（P5）。
    """
    manga = _get_manga_or_404(req.manga_id)
    return scrape_mgr.search_single(
        manga,
        query=req.query,
        sources=req.sources,
        use_cover_hash=req.use_cover_hash,
    )


@app.post("/api/scraper/apply/{manga_id}")
async def scraper_apply_single(manga_id: str, req: _ScraperApplyRequest):
    """
    將選中的刮削候選（簡介與／或標籤）套用至指定漫畫。
    標籤直接建立為標準使用者自訂標籤（is_auto=False）。
    """
    _get_manga_or_404(manga_id)
    mode = req.tag_mode.strip().lower()
    if mode not in ("append", "replace"):
        raise HTTPException(status_code=400, detail="tag_mode 僅支援 append 或 replace")

    result = scrape_mgr.apply_result(
        manga_id,
        summary=req.summary,
        tags=req.tags,
        apply_summary=req.apply_summary,
        apply_tags=req.apply_tags,
        tag_mode=mode,
        source=req.source,
        source_id=req.source_id,
        source_url=req.source_url,
    )
    if result is None:
        raise HTTPException(
            status_code=500,
            detail="刮削資料儲存失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return result


@app.post("/api/scraper/batch/start")
async def scraper_batch_start(req: Optional[_BatchScrapeStartRequest] = None):
    """啟動整庫批次自動刮削背景任務（保守高信心度匹配 + 請求節流）。"""
    if _scan_state.value != _ScanState.IDLE:
        raise HTTPException(
            status_code=409,
            detail="目前正在掃描漫畫目錄，請等待掃描完成後再啟動批次刮削",
        )
    if not _manga_list:
        raise HTTPException(status_code=400, detail="目前沒有可刮削的漫畫，請先選擇並掃描漫畫目錄")

    payload = req or _BatchScrapeStartRequest()
    try:
        status = scrape_mgr.start_batch(
            _manga_list,
            sources=payload.sources,
            force=payload.force,
            delay_sec=payload.delay_sec,
        )
    except BatchScrapeAlreadyRunningError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return status


@app.get("/api/scraper/batch/status")
async def scraper_batch_status():
    """查詢整庫批次自動刮削的即時進度、統計與最近處理紀錄。"""
    return scrape_mgr.get_batch_status()


@app.post("/api/scraper/batch/cancel")
async def scraper_batch_cancel():
    """中止進行中的整庫批次自動刮削（已完成項目將保留並落盤）。"""
    return scrape_mgr.cancel_batch()


@app.get("/api/scraper/ehtag-dict/status")
async def scraper_ehtag_dict_status():
    """取得本機 EhTagTranslation 翻譯字典快取狀態。"""
    return scrape_mgr.get_ehtag_dict_status()


@app.post("/api/scraper/ehtag-dict/update")
def scraper_ehtag_dict_update():
    """線上更新 EhTagTranslation 中文標籤翻譯字典至 user_config/ehtag_dict.json。"""
    try:
        return scrape_mgr.update_ehtag_dict()
    except ScraperNetworkError as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.post("/api/scraper/localize-tags")
def scraper_localize_tags():
    """
    依目前介面語系批次中文化既有使用者自訂標籤（英文反查翻譯、繁簡統一與自動合併去重）。
    採同步 def 避免首次自動下載 EhTag 字典時阻塞事件迴圈（P5）。
    """
    result = scrape_mgr.localize_existing_tags()
    if result is None:
        raise HTTPException(
            status_code=500,
            detail="標籤中文化儲存失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return {"success": True, **result}


@app.get("/api/scraper/image-proxy")
def scraper_image_proxy(
    url: str = Query(..., min_length=8, max_length=1500, description="候選封面縮圖 HTTPS URL（僅允許白名單網域）"),
):
    """
    受嚴格白名單保護的候選縮圖代理端點（僅允許 DLsite / Bangumi / E-Hentai 圖片網域），
    解決防盜鏈與需走使用者代理伺服器才能預覽縮圖的問題。
    """
    try:
        img_bytes, content_type = scrape_mgr.fetch_proxy_image(url)
    except ScraperNetworkError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return Response(
        content=img_bytes,
        media_type=content_type,
        headers={
            "Cache-Control": "public, max-age=3600",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )




# ==================================================================
# 書架管理 API（預設資料夾書架 + 自訂書架）
# ==================================================================

class _ShelfNameRequest(BaseModel):
    """建立或重命名書架請求。"""

    name: str = Field(..., min_length=1, max_length=50, description="書架名稱")


class _MangaShelvesUpdateRequest(BaseModel):
    """設定單部漫畫所屬書架清單請求。"""

    shelf_ids: list[str] = Field(default_factory=list, description="目標書架 ID 清單")


@app.get("/api/shelves")
async def get_shelves():
    """
    回傳目前所有書架清單（包含從子資料夾自動產生的預設書架與使用者自訂書架）。
    """
    shelves = shelf_mgr.list_shelves(_manga_list)
    return {
        "shelves": shelves,
        "total_manga": len(_manga_list),
        "has_shelves": len(shelves) > 0,
    }


@app.post("/api/shelves")
async def create_shelf(req: _ShelfNameRequest):
    """建立新的自訂書架。"""
    try:
        created = shelf_mgr.create_shelf(req.name, _manga_list)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e))

    if created is None:
        raise HTTPException(
            status_code=500,
            detail="書架建立失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return {
        "success": True,
        "shelf": created,
        "shelves": shelf_mgr.list_shelves(_manga_list),
    }


@app.put("/api/shelves/{shelf_id}")
async def rename_shelf(shelf_id: str, req: _ShelfNameRequest):
    """重新命名自訂書架（預設資料夾書架不可修改名稱）。"""
    try:
        updated = shelf_mgr.rename_shelf(shelf_id, req.name, _manga_list)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except PermissionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e))

    if updated is None:
        raise HTTPException(
            status_code=500,
            detail="書架重命名失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return {
        "success": True,
        "shelf": updated,
        "shelves": shelf_mgr.list_shelves(_manga_list),
    }


@app.delete("/api/shelves/{shelf_id}")
async def delete_shelf(shelf_id: str):
    """刪除自訂書架（預設資料夾書架不可刪除，亦不會刪除任何漫畫檔案）。"""
    try:
        ok = shelf_mgr.delete_shelf(shelf_id, _manga_list)
    except PermissionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))

    if not ok:
        raise HTTPException(
            status_code=500,
            detail="書架刪除失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return {
        "success": True,
        "deleted_id": shelf_id,
        "shelves": shelf_mgr.list_shelves(_manga_list),
    }


@app.get("/api/manga/{manga_id}/shelves")
async def get_manga_shelves(manga_id: str):
    """查詢指定漫畫目前所屬的書架 ID 清單與全部書架資訊。"""
    _get_manga_or_404(manga_id)
    return {
        "manga_id": manga_id,
        "shelf_ids": shelf_mgr.get_manga_shelf_ids(manga_id, _manga_list),
        "shelves": shelf_mgr.list_shelves(_manga_list),
    }


@app.put("/api/manga/{manga_id}/shelves")
async def update_manga_shelves(manga_id: str, req: _MangaShelvesUpdateRequest):
    """更新指定漫畫所屬的所有書架（覆蓋式）。"""
    _get_manga_or_404(manga_id)
    if not shelf_mgr.set_manga_shelves(manga_id, req.shelf_ids, _manga_list):
        raise HTTPException(
            status_code=500,
            detail="書架更新失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return {
        "success": True,
        "manga_id": manga_id,
        "shelf_ids": shelf_mgr.get_manga_shelf_ids(manga_id, _manga_list),
        "shelves": shelf_mgr.list_shelves(_manga_list),
    }


@app.post("/api/shelves/{shelf_id}/manga/{manga_id}")
async def add_manga_to_shelf(shelf_id: str, manga_id: str):
    """將指定漫畫加入單一書架。"""
    _get_manga_or_404(manga_id)
    try:
        ok = shelf_mgr.add_manga_to_shelf(shelf_id, manga_id, _manga_list)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if not ok:
        raise HTTPException(
            status_code=500,
            detail="加入書架失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return {
        "success": True,
        "shelf_id": shelf_id,
        "manga_id": manga_id,
        "shelf_ids": shelf_mgr.get_manga_shelf_ids(manga_id, _manga_list),
        "shelves": shelf_mgr.list_shelves(_manga_list),
    }


@app.delete("/api/shelves/{shelf_id}/manga/{manga_id}")
async def remove_manga_from_shelf(shelf_id: str, manga_id: str):
    """將指定漫畫從單一書架移出。"""
    _get_manga_or_404(manga_id)
    try:
        ok = shelf_mgr.remove_manga_from_shelf(shelf_id, manga_id, _manga_list)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    if not ok:
        raise HTTPException(
            status_code=500,
            detail="移出書架失敗，請確認 user_config/ 的寫入權限與磁碟空間",
        )
    return {
        "success": True,
        "shelf_id": shelf_id,
        "manga_id": manga_id,
        "shelf_ids": shelf_mgr.get_manga_shelf_ids(manga_id, _manga_list),
        "shelves": shelf_mgr.list_shelves(_manga_list),
    }


# ==================================================================
# 前端靜態資源掛載（集中於此，讓 run.py、server.py 與直接執行 uvicorn 皆可提供網頁）
# ==================================================================
def mount_static_files(target_app: FastAPI = app) -> None:
    """
    將前端 HTML 與靜態資源目錄掛載至指定的 FastAPI 實例（冪等，可重複呼叫）。
    必須在所有 /api/* 路由註冊完畢後呼叫，避免靜態路由干擾 API。
    """
    if getattr(target_app.state, "_static_mounted", False):
        return

    base_dir = paths_mod.BASE_DIR
    frontend_dir = base_dir / "frontend"

    @target_app.get("/")
    async def serve_index():
        """提供 SC-Viewer 前端主頁面"""
        index_path = frontend_dir / "index.html"
        if not index_path.is_file():
            return FileResponse(index_path, status_code=404)
        return FileResponse(
            index_path,
            media_type="text/html; charset=utf-8",
        )

    mounts = {
        "/css": frontend_dir / "css",
        "/js": frontend_dir / "js",
        "/logo": base_dir / "logo",
        "/icon": base_dir / "icon",
        "/lang": frontend_dir / "lang",
    }
    for route, directory in mounts.items():
        if directory.is_dir():
            target_app.mount(route, StaticFiles(directory=directory), name=route.strip("/"))
        else:
            _safe_print(f"[前端] ⚠️ 靜態資源目錄不存在，略過掛載：{route} -> {directory}")

    target_app.state._static_mounted = True
    _safe_print(f"[前端] 靜態檔案目錄：{frontend_dir}")


# 所有 /api/* 路由註冊完畢後預設掛載前端靜態資源
mount_static_files(app)


# ==================================================================
# 直接執行（開發用）
# ==================================================================
if __name__ == "__main__":
    import uvicorn
    host = (os.environ.get("SCVIEWER_HOST") or "127.0.0.1").strip() or "127.0.0.1"
    port = paths_mod.get_port(8765)
    uvicorn.run(app, host=host, port=port, log_level="info")