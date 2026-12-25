"""
SC-Viewer 後端 API 伺服器
=========================
FastAPI 應用程式，提供漫畫掃描、縮圖提供、書籤管理、設定同步等 REST API。
所有 API 均以 /api/ 為前綴，僅供本機前端網頁調用。
"""

import asyncio
import base64
import io
import os
import random
import shutil
import sys
import threading
import traceback
import zipfile
from pathlib import Path
from typing import Optional

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

# 確保 backend 目錄在 sys.path 中（供直接執行此檔時使用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import logging_setup
from backend.bookmarks import BookmarkManager
from backend.covers import CoverManager
from backend.next_episode import find_next_episode
from backend.page_cache import PageListCache
from backend.pdf import (
    render_pdf_cover_png,
    render_pdf_page_png,
    render_pdf_page_thumb_pil,
)
from backend.scan_cache import ScanCacheManager
from backend.scanner import MangaScanner
from backend.settings import SettingsManager
from backend.tags import TagManager
from backend.thumbnail import ThumbnailManager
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
thumbnail_mgr = ThumbnailManager()
scan_cache_mgr = ScanCacheManager()
page_cache_mgr = PageListCache()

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
    """封裝掃描狀態標記與進度，供前端與 API 端點查詢當前階段"""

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


def _read_archive_file_bytes(archive_path: Path, filename: str) -> Optional[bytes]:
    """
    從壓縮檔中讀取指定檔案的內容為位元組（記憶體操作）。

    :param archive_path: 壓縮檔路徑
    :param filename: 壓縮檔內的檔案名稱（需與 namelist 中的名稱完全一致）
    :return: 檔案內容位元組，失敗回傳 None
    """
    ext = archive_path.suffix.lower()

    try:
        if ext in (".zip", ".cbz"):
            with zipfile.ZipFile(archive_path, "r") as zf:
                return zf.read(filename)
        elif ext in (".rar", ".cbr") and _RARFILE_AVAILABLE and _rarfile is not None:
            with _rarfile.RarFile(archive_path, "r") as rf:
                return rf.read(filename)
    except Exception as e:
        _safe_print(f"[API] archive read error {archive_path.name}/{filename}: {e}")

    return None


# ==================================================================
# 應用生命週期：啟動時自動恢復上次的漫畫掃描
# ==================================================================
def _clean_page_thumbs_cache():
    """
    依容量上限執行頁面預覽縮圖的 LRU 淘汰（啟動時於背景執行緒呼叫）。
    未超過高水位（200MB）時保留既有縮圖，使重啟後看過的漫畫可秒開預覽；
    超過時依 mtime 淘汰最舊檔案至低水位（150MB）。
    """
    removed, freed = thumbnail_mgr.prune_page_thumbs()
    if removed > 0:
        size_str = f"{freed / (1024 * 1024):.1f} MB" if freed >= 1024 * 1024 else f"{freed / 1024:.1f} KB"
        _safe_print(f"[startup] pruned {removed} page thumb cache files (LRU), freed {size_str}")


def _refresh_scan_cache():
    """將目前的記憶體漫畫清單重新寫回掃描清單快取（重新命名/刪除後同步）"""
    if not _current_root:
        return
    root = Path(_current_root)
    if not root.is_dir():
        return
    try:
        subdirs, archives, pdfs = MangaScanner.collect_root_entries(root)
        top_level = [p.name for p in (subdirs + archives + pdfs)]
        scan_cache_mgr.store(_current_root, top_level, _manga_list)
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
    scan_cache_mgr.store(root, scanner.top_level_names, mlist)
    _safe_print(f"[scan] full scan done: {len(mlist)} manga")
    return mlist


def _restore_manga_list_for_root(root: str) -> list[dict]:
    """
    依三階段路徑取得指定根目錄的漫畫清單（啟動恢復與選擇資料夾共用）：
    1. 快取有效 → 直接恢復（僅 1 次頂層列舉，秒開）
    2. 快取存在但頂層有增刪 → 增量掃描（只掃描變更的項目）
    3. 無快取或快取結構無效 → 完整重新掃描
    完整/增量掃描完成後會同步更新 scan_cache。
    """
    root_path = str(Path(root).resolve())

    # --- 階段 1：快取有效 → 直接恢復 ---
    cached_list = scan_cache_mgr.restore_manga_list(root_path)
    if cached_list is not None:
        _safe_print(f"[scan] restored {len(cached_list)} manga from scan cache")
        return cached_list

    # --- 階段 2：快取存在但頂層有增刪 → 增量掃描 ---
    cached_entry = scan_cache_mgr.get(root_path)
    if cached_entry is not None and isinstance(cached_entry.get("manga_list"), list):
        try:
            scanner = MangaScanner(root_path, thumbnail_mgr, cover_mgr, tag_manager=tag_mgr)
            mlist = scanner.scan_incremental(
                cached_entry["manga_list"],
                cached_entry.get("top_level", []),
                progress_callback=_scan_state.update,
            )
            scan_cache_mgr.store(root_path, scanner.top_level_names, mlist)
            _safe_print(f"[scan] incremental scan done: {len(mlist)} manga")
            return mlist
        except Exception as e:
            _safe_print(f"[scan] incremental scan failed, fallback to full scan: {e}")

    # --- 階段 3：完整重新掃描 ---
    return _scan_root_full(root_path)


def _do_startup_scan_sync():
    """執行啟動時的漫畫目錄恢復掃描（同步區塊，在背景執行緒中執行）"""
    global _current_root, _manga_list

    # 每次啟動時自動清除頁面預覽縮圖（避免快取體積累積）
    _clean_page_thumbs_cache()

    saved_root = settings_mgr.get("root_folder")
    if not saved_root:
        _safe_print("[startup] no saved root folder")
        return

    root_path = Path(saved_root)
    if not root_path.is_dir():
        _safe_print(f"[startup] saved root folder not found: {saved_root}")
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


async def _background_startup_scan():
    """在背景執行緒中非同步執行啟動掃描，避免阻塞伺服器啟動"""
    _safe_print("[startup] background scan task started")
    _scan_state.value = _ScanState.RESTORING
    try:
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _do_startup_scan_sync)
    except Exception as e:
        _safe_print(f"[startup] background scan error: {e}")
    finally:
        _scan_state.value = _ScanState.IDLE
        _safe_print(f"[startup] background scan finished, state={_scan_state.value}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI 生命週期管理：初始化日誌，背景非同步恢復掃描，不阻塞伺服器啟動"""
    file_ok = logging_setup.setup_logging()
    _safe_print(
        f"[啟動] SC-Viewer 後端啟動，日誌檔：{logging_setup.get_log_file_path()}"
        f"（{'已啟用' if file_ok else '無法寫入，僅終端機輸出'}）"
    )
    asyncio.create_task(_background_startup_scan())
    yield


# ------------------------------------------------------------------
# 建立 FastAPI 應用實例（使用 lifespan）
# ------------------------------------------------------------------
app = FastAPI(
    title="SC-Viewer API",
    description="本機漫畫管理工具後端服務",
    version="0.7.29-alpha",
    lifespan=lifespan,
)

# 開放 CORS（允許本機前端跨域請求，包括 pywebview 載入的頁面）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ------------------------------------------------------------------
# 狀態檢查
# ------------------------------------------------------------------
@app.get("/api/status")
async def get_status():
    """
    回傳伺服器狀態，包含：
    - 是否已選擇漫畫目錄
    - 漫畫總數
    - 掃描狀態（idle / restoring / scanning）
    - 掃描進度（目前項目數、總數、百分比、目前漫畫名稱）
    - 縮圖快取路徑
    """
    return {
        "ready": _current_root is not None,
        "root_folder": _current_root,
        "manga_count": len(_manga_list),
        "scan_state": _scan_state.value,
        "scan_progress": _scan_state.snapshot(),
        "thumb_cache": str(thumbnail_mgr.cache_dir),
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
# 選擇漫畫資料夾並掃描
# ------------------------------------------------------------------
@app.post("/api/select-folder")
async def select_folder():
    """
    開啟原生系統資料夾對話框供使用者選擇漫畫總資料夾，
    選取後自動掃描子目錄並生成縮圖快取。

    恢復策略（v0.7.0）：與啟動一致的三階段路徑 —
    快取有效時直接恢復（切回舊庫秒開），快取無效才執行完整/增量掃描。
    """
    global _current_root, _manga_list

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

    if not folder:
        return JSONResponse(
            status_code=200,
            content={"cancelled": True, "message": "使用者取消選擇"},
        )

    # 執行掃描
    _scan_state.value = _ScanState.SCANNING
    _scan_state.begin("select")
    folder_path = Path(folder).resolve()
    if not folder_path.is_dir():
        _scan_state.value = _ScanState.IDLE
        raise HTTPException(status_code=400, detail="選擇的資料夾不存在")
    _current_root = str(folder_path)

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

        return {
            "cancelled": False,
            "root_folder": _current_root,
            "settings_saved": settings_saved,
            "manga_list": _manga_list,
            "total": len(_manga_list),
        }
    finally:
        _scan_state.value = _ScanState.IDLE


# ------------------------------------------------------------------
# 重新掃描目前目錄
# ------------------------------------------------------------------
@app.post("/api/rescan")
async def rescan():
    """重新掃描目前已選擇的漫畫根目錄（用於新增漫畫後更新）"""
    global _manga_list

    if not _current_root:
        raise HTTPException(status_code=400, detail="尚未選擇漫畫目錄")

    _scan_state.value = _ScanState.SCANNING
    _scan_state.begin("rescan")
    try:
        # 完整掃描放到執行緒執行，讓 /api/status 能即時回報目前掃描到的漫畫
        loop = asyncio.get_running_loop()
        _manga_list = await loop.run_in_executor(None, _scan_root_full, _current_root)
        page_cache_mgr.clear()

        return {
            "manga_list": _manga_list,
            "total": len(_manga_list),
        }
    finally:
        _scan_state.value = _ScanState.IDLE


# ------------------------------------------------------------------
# 取得漫畫清單（支援搜尋、排序、分頁、書籤過濾）
# ------------------------------------------------------------------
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

    # --- 步驟 1：套用搜尋過濾 ---
    items = _manga_list
    if search.strip():
        keyword = search.strip().lower()
        items = [m for m in items if keyword in m["name"].lower()]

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
    if ft == "folder":
        items = [m for m in items if not m.get("is_archive") and not m.get("is_pdf")]
    elif ft == "archive":
        items = [m for m in items if m.get("is_archive")]
    elif ft == "pdf":
        items = [m for m in items if m.get("is_pdf")]

    # --- 步驟 2.7：套用無封面過濾 ---
    if no_cover_only:
        items = [m for m in items if not m.get("has_cover")]

    # --- 步驟 3：套用排序 ---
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

    return {
        "items": paged_items,
        "total": total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
    }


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
    cache_path = thumbnail_mgr.get_cache_path(manga_id)

    if cache_path.exists():
        # 惰性驗證：來源檔案更新後重新生成縮圖（掃描清單快取恢復的資料同樣適用）
        manga = _find_manga(manga_id)
        if manga is not None:
            _refresh_stale_thumbnail(manga)
            cache_path = thumbnail_mgr.get_cache_path(manga_id)

    if not cache_path.exists():
        # 嘗試重新生成（漫畫可能仍在清單中但快取被刪除）
        manga = _find_manga(manga_id)
        if manga:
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
    Windows → explorer / os.startfile, macOS → open, Linux → xdg-open
    """
    # 尋找對應漫畫
    manga = next((m for m in _manga_list if m["id"] == manga_id), None)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    target_path = manga["full_path"]

    # 壓縮檔：直接用 os.startfile 以預設程式開啟
    if manga.get("type") == "archive":
        if not os.path.isfile(target_path):
            raise HTTPException(status_code=404, detail="壓縮檔已不存在")
        try:
            if sys.platform == "win32":
                os.startfile(target_path)
            elif sys.platform == "darwin":
                os.system(f'open "{target_path}"')
            else:
                os.system(f'xdg-open "{target_path}"')
            return {"success": True, "path": target_path}
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"無法開啟壓縮檔：{e}")

    # 實體資料夾
    if not os.path.isdir(target_path):
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")

    try:
        # 跨平台開啟檔案總管
        if sys.platform == "win32":
            os.startfile(target_path)  # Windows
        elif sys.platform == "darwin":
            os.system(f'open "{target_path}"')  # macOS
        else:
            os.system(f'xdg-open "{target_path}"')  # Linux
        return {"success": True, "path": target_path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"無法開啟資料夾：{e}")


# ------------------------------------------------------------------
# 隨機選擇一部漫畫
# ------------------------------------------------------------------
@app.get("/api/random")
async def random_manga():
    """
    從目前的漫畫清單中隨機選出一部漫畫。
    常用於「不知道要看什麼」的情境。
    """
    if not _manga_list:
        raise HTTPException(status_code=404, detail="漫畫清單為空")

    manga = random.choice(_manga_list)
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
    :raises HTTPException: tkinter 無法載入時
    """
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
    接收使用者選擇的圖片檔案，儲存到 custom_covers 目錄，
    生成縮圖快取，並立即更新記憶體中的漫畫資料。
    """
    # 驗證檔案
    if not file.filename:
        raise HTTPException(status_code=400, detail="未選擇檔案")

    # 將上傳檔案暫存到臨時目錄
    import tempfile
    ext = Path(file.filename).suffix.lower()
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = Path(tmp.name)

    try:
        return _apply_custom_cover(manga_id, tmp_path)

    finally:
        # 清理暫存檔案
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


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
    （前端完成預覽確認後呼叫）。
    """
    return _apply_custom_cover(manga_id, Path(req.path))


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
    可更新的欄位：theme, sort, order, per_page, last_page, lang
    """
    allowed_keys = {"theme", "sort", "order", "per_page", "last_page", "lang"}
    filtered = {k: v for k, v in updates.items() if k in allowed_keys}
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


@app.get("/api/manga/{manga_id}/page/{page_index}")
def get_manga_page(manga_id: str, page_index: int):
    """
    回傳漫畫的指定頁面圖片（原始檔案）。
    page_index 從 0 開始，對應 get_manga_pages 回傳的 index。

    支援實體資料夾與壓縮檔：
    - 資料夾 → 直接回傳 FileResponse
    - 壓縮檔 → 從記憶體讀取後以 Response(bytes) 回傳（不解壓到硬碟）
    - PDF → 於記憶體渲染頁面後以 Response(bytes) 回傳
    """
    manga = _get_manga_or_404(manga_id)

    # --- 壓縮檔：從記憶體讀取 ---
    if manga.get("type") == "archive":
        archive_path = Path(manga["full_path"])
        if not archive_path.is_file():
            raise HTTPException(status_code=404, detail="壓縮檔已不存在")

        img_names = _get_archive_image_list(archive_path)

        if page_index < 0 or page_index >= len(img_names):
            raise HTTPException(status_code=404, detail="頁碼超出範圍")

        target_file = img_names[page_index]
        data = _read_archive_file_bytes(archive_path, target_file)

        if data is None:
            raise HTTPException(status_code=500, detail="無法從壓縮檔讀取圖片")

        ext = Path(target_file).suffix.lower()
        media_type = _COVER_MIME.get(ext, "image/jpeg")

        return Response(
            content=data,
            media_type=media_type,
            headers={
                "Cache-Control": "public, max-age=3600",
                "X-Page-Index": str(page_index),
                "X-Page-Filename": Path(target_file).name,
            },
        )

    # --- PDF 檔：從記憶體渲染指定頁面 ---
    if manga.get("type") == "pdf":
        pdf_path = Path(manga["full_path"])
        if not pdf_path.is_file():
            raise HTTPException(status_code=404, detail="PDF 已不存在")

        total = page_cache_mgr.get_pdf_page_count(pdf_path)
        if page_index < 0 or page_index >= total:
            raise HTTPException(status_code=404, detail="頁碼超出範圍")

        data = render_pdf_page_png(pdf_path, page_index)
        if data is None:
            raise HTTPException(status_code=500, detail="無法渲染 PDF 頁面")

        return Response(
            content=data,
            media_type="image/png",
            headers={
                "Cache-Control": "public, max-age=3600",
                "X-Page-Index": str(page_index),
                "X-Page-Filename": f"page_{page_index + 1:04d}.png",
            },
        )

    # --- 實體資料夾 ---
    folder_path = Path(manga["full_path"])
    if not folder_path.is_dir():
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")

    images = page_cache_mgr.get_folder_images(folder_path)

    if page_index < 0 or page_index >= len(images):
        raise HTTPException(status_code=404, detail="頁碼超出範圍")

    img_name = images[page_index][0]
    img_path = folder_path / img_name
    if not img_path.is_file():
        raise HTTPException(status_code=404, detail="圖片檔案已不存在")

    ext = img_path.suffix.lower()
    media_type = _COVER_MIME.get(ext, "image/jpeg")

    return FileResponse(
        path=str(img_path),
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=3600",
            "X-Page-Index": str(page_index),
            "X-Page-Filename": img_path.name,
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

    # 先統計 custom_covers 檔案大小（實際刪檔交由 cover_mgr.reset()，寫入失敗可安全回滾）
    custom_covers_dir = thumbnail_mgr.cache_dir / "custom_covers"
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

    # 步驟 2：清除其餘縮圖快取（封面縮圖與頁面縮圖）
    removed_count, freed_bytes = _clear_thumb_cache(include_custom_covers=False)
    removed_count += custom_cover_files
    freed_bytes += custom_cover_bytes

    # 步驟 3：清除應用程式日誌（不影響主流程）
    if not logging_setup.clear_log():
        _safe_print("[reset] warning: failed to clear application logs")

    # 步驟 4：清空記憶體狀態（不觸碰任何使用者漫畫檔案）
    _manga_list = []
    _current_root = None
    page_cache_mgr.clear()

    size_str = _format_bytes(freed_bytes)
    _safe_print(f"[reset] completed: removed {removed_count} cache files, freed {size_str}")

    return {
        "success": True,
        "removed_cache_files": removed_count,
        "freed_size": size_str,
        "settings": settings_mgr.get_all(),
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


@app.post("/api/tags/definition")
async def create_tag_definition(tag_data: dict):
    """
    新增標籤定義
    要求：{"name": "標籤名稱", "color": "#hex"}
    """
    name = tag_data.get("name", "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="標籤名稱不可為空")

    color = tag_data.get("color", "#6366f1")
    result = tag_mgr.add_definition(name, color)
    if result is None:
        raise HTTPException(status_code=409, detail="標籤名稱已存在")
    return {"tag": result}


@app.put("/api/tags/definition/{tag_id}")
async def update_tag_definition(tag_id: str, tag_data: dict):
    """
    修改標籤定義
    要求：{"name": "新名稱（可選）", "color": "#hex（可選）"}
    """
    name = tag_data.get("name")
    if name is not None:
        name = name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="標籤名稱不可為空")

    color = tag_data.get("color")
    ok = tag_mgr.update_definition(tag_id, name=name, color=color)
    if not ok:
        raise HTTPException(status_code=404, detail="找不到指定的標籤定義")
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
    僅支援 .json 檔案。
    """
    if not file.filename or not file.filename.lower().endswith(".json"):
        raise HTTPException(status_code=400, detail="僅支援 .json 格式")

    content = await file.read()
    added, skipped = tag_mgr.import_definitions(content)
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


@app.delete("/api/manga/{manga_id}")
async def delete_manga(manga_id: str):
    """
    刪除指定漫畫資料夾或壓縮檔，並清除所有關聯資料：
    書籤、標籤、自訂封面、縮圖快取。
    """
    global _manga_list
    if not _current_root:
        raise HTTPException(status_code=400, detail="尚未選擇漫畫目錄")

    manga = _find_manga(manga_id)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    full_path = Path(manga["full_path"])
    manga_name = manga["name"]

    # 1. 從檔案系統刪除
    if not full_path.exists():
        raise HTTPException(status_code=404, detail="漫畫檔案/資料夾不存在")

    try:
        if full_path.is_dir():
            shutil.rmtree(full_path)
        else:
            full_path.unlink()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"檔案刪除失敗：{e}")

    # 2. 清除關聯資料（漫畫本體已刪除，關聯資料失敗僅記錄、不中斷流程）
    try:
        tag_mgr.set_manga_tags(manga_id, [])
    except Exception as e:
        _safe_print(f"[delete] 標籤清除失敗：{e}")
    if not bookmark_mgr.remove(manga_id):
        _safe_print(f"[delete] 書籤清除失敗（漫畫已刪除）：{manga_id}")
    if not cover_mgr.remove_cover(manga_id):
        _safe_print(f"[delete] 自訂封面清除失敗：{manga_id}")
    # 清除縮圖快取
    try:
        cache_path = thumbnail_mgr.get_cache_path(manga_id)
        cache_path.unlink(missing_ok=True)
        page_thumbs_dir = thumbnail_mgr.cache_dir / "page_thumbs"
        if page_thumbs_dir.exists():
            for pt in page_thumbs_dir.glob(f"{manga_id}_*.jpg"):
                pt.unlink(missing_ok=True)
    except Exception:
        pass

    # 3. 從記憶體清單中移除
    _manga_list = [m for m in _manga_list if m["id"] != manga_id]
    page_cache_mgr.invalidate(full_path)
    _refresh_scan_cache()

    _safe_print(f"[delete] 已刪除漫畫：{manga_name}")
    return {"ok": True, "deleted": manga_name}


@app.put("/api/manga/{manga_id}/rename")
async def rename_manga(manga_id: str, body: dict):
    """
    重新命名指定漫畫資料夾或壓縮檔，並重新偵測自動標籤。
    Body: { "new_name": "新名稱" }
    """
    global _manga_list
    if not _current_root:
        raise HTTPException(status_code=400, detail="尚未選擇漫畫目錄")

    manga = _find_manga(manga_id)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    new_name = (body.get("new_name") or "").strip()
    if not new_name:
        raise HTTPException(status_code=400, detail="請提供 new_name")

    full_path = Path(manga["full_path"])
    if not full_path.exists():
        raise HTTPException(status_code=404, detail="漫畫檔案/資料夾不存在")

    # 壓縮檔/PDF 需保留原副檔名（e.g. .cbz, .zip, .pdf），否則 with_name() 會吃掉
    if manga.get("type") in ("archive", "pdf"):
        suffix = full_path.suffix
        new_path = full_path.with_name(new_name + suffix)
    else:
        new_path = full_path.with_name(new_name)
    if new_path.exists():
        raise HTTPException(status_code=409, detail="目標名稱已存在")

    try:
        full_path.rename(new_path)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"重新命名失敗：{e}")

    relative = new_path.relative_to(Path(_current_root))
    new_id = MangaScanner.make_id(relative)
    old_id = manga_id

    manga["id"] = new_id
    manga["name"] = new_name
    manga["relative_path"] = str(relative).replace("\\", "/")
    manga["full_path"] = str(new_path)

    # 重新偵測自動標籤
    auto_tags = []
    if tag_mgr:
        try:
            from backend.scanner import _parse_auto_tags
            auto_tags = _parse_auto_tags(new_name)
            if auto_tags:
                tag_ids = []
                for tag_name in auto_tags:
                    tid = tag_mgr.ensure_auto_definition(tag_name)
                    if tid and tid not in tag_ids:
                        tag_ids.append(tid)
                existing = tag_mgr.get_manga_tags(new_id)
                existing_user = [tid for tid in existing
                                 if not any(t.get("id") == tid and t.get("is_auto")
                                            for t in tag_mgr._definitions)]
                merged = list(dict.fromkeys(tag_ids + existing_user))
                tag_mgr.set_manga_tags(new_id, merged)
        except Exception:
            pass
    manga["auto_tags"] = auto_tags

    _migrate_manga_data(old_id, new_id)
    page_cache_mgr.invalidate(full_path)
    page_cache_mgr.invalidate(new_path)
    _refresh_scan_cache()

    _safe_print(f"[rename] 已重新命名漫畫：{manga.get('name','')} → {new_name}")
    return {"ok": True, "manga": manga}


def _migrate_manga_data(old_id: str, new_id: str) -> None:
    """將漫畫關聯資料從舊 ID 遷移到新 ID（重新命名後 ID 會改變）"""
    if bookmark_mgr.is_bookmarked(old_id):
        removed = bookmark_mgr.toggle(old_id)
        added = bookmark_mgr.toggle(new_id)
        if removed is None or added is None:
            _safe_print(f"[rename] 書籤遷移未完成：{old_id} -> {new_id}")

    old_tags = tag_mgr.get_manga_tags(old_id)
    tag_mgr.set_manga_tags(old_id, [])
    if old_tags:
        tag_mgr.set_manga_tags(new_id, old_tags)

    if cover_mgr.has_custom_cover(old_id):
        old_cover_path = cover_mgr.get_cover_path(old_id)
        if old_cover_path and Path(old_cover_path).exists():
            if cover_mgr.set_cover(new_id, Path(old_cover_path)) is None:
                _safe_print(f"[rename] 自訂封面遷移失敗：{old_id} -> {new_id}")
            elif not cover_mgr.remove_cover(old_id):
                _safe_print(f"[rename] 舊封面記錄移除失敗：{old_id}")




# ==================================================================
# 直接執行（開發用）
# ==================================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="info")