"""
SC-Viewer 後端 API 伺服器
=========================
FastAPI 應用程式，提供漫畫掃描、縮圖提供、書籤管理、設定同步等 REST API。
所有 API 均以 /api/ 為前綴，僅供本機前端網頁調用。
"""

import io
import os
import random
import sys
import zipfile
from pathlib import Path
from typing import Optional

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response

# 確保 backend 目錄在 sys.path 中（供直接執行此檔時使用）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.bookmarks import BookmarkManager
from backend.covers import CoverManager
from backend.scanner import MangaScanner
from backend.settings import SettingsManager
from backend.thumbnail import ThumbnailManager
from backend.utils import safe_print as _safe_print

# 嘗試匯入 RAR 與 natsort（用於壓縮檔內頁面讀取）
try:
    import rarfile as _rarfile
    _RARFILE_AVAILABLE = True
except ImportError:
    _rarfile = None  # type: ignore
    _RARFILE_AVAILABLE = False

try:
    import natsort as _natsort
    _NATSORT_AVAILABLE = True
except ImportError:
    _natsort = None  # type: ignore
    _NATSORT_AVAILABLE = False

# ------------------------------------------------------------------
# 全域管理器實例（單一使用者，無需複雜的並行控制）
# ------------------------------------------------------------------
settings_mgr = SettingsManager()
bookmark_mgr = BookmarkManager()
cover_mgr = CoverManager()
thumbnail_mgr = ThumbnailManager()

# 當前掃描結果（記憶體中的漫畫清單）
_manga_list: list[dict] = []
# 當前根目錄
_current_root: Optional[str] = None

# 圖片副檔名（與 scanner.py 保持一致）
_IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


# ------------------------------------------------------------------
# 壓縮檔輔助函式（記憶體操作，不解壓到硬碟）
# ------------------------------------------------------------------

def _get_archive_image_list(archive_path: Path) -> list[str]:
    """
    讀取壓縮檔內所有圖片檔案的檔名，並以自然排序後回傳。
    僅回傳純檔名清單（以 os.path.basename 去除路徑前綴），
    用於比對時不受壓縮檔內部目錄結構影響。

    :param archive_path: 壓縮檔路徑
    :return: 排序後的圖片檔名清單
    """
    ext = archive_path.suffix.lower()
    file_list: list[str] = []

    if ext in (".zip", ".cbz"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            file_list = zf.namelist()
    elif ext in (".rar", ".cbr") and _RARFILE_AVAILABLE and _rarfile is not None:
        with _rarfile.RarFile(archive_path, "r") as rf:
            file_list = rf.namelist()
    else:
        return []

    # 過濾圖片檔案
    imgs = [f for f in file_list if Path(f).suffix.lower() in _IMG_EXTS]

    # 自然排序
    if _NATSORT_AVAILABLE and _natsort is not None:
        return _natsort.natsorted(imgs)  # type: ignore[no-any-return]
    else:
        return sorted(imgs, key=lambda f: Path(f).name.lower())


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
def _do_startup_scan():
    """執行啟動時的漫畫目錄恢復掃描（內部函式）"""
    global _current_root, _manga_list

    saved_root = settings_mgr.get("root_folder")
    if not saved_root:
        _safe_print("[startup] no saved root folder")
        return

    root_path = Path(saved_root)
    if not root_path.is_dir():
        _safe_print(f"[startup] saved root folder not found: {saved_root}")
        return

    try:
        _safe_print(f"[startup] restoring scan from: {saved_root}")
        _current_root = str(root_path.resolve())
        scanner = MangaScanner(_current_root, thumbnail_mgr, cover_mgr)
        _manga_list = scanner.scan()
        _safe_print(f"[startup] restored {len(_manga_list)} manga")
    except Exception as e:
        _safe_print(f"[startup] restore failed: {e}")
        import traceback
        traceback.print_exc()
        # 保留 root_folder 設定，讓前端可以手動重試
        _current_root = str(root_path.resolve())
        _manga_list = []


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI 生命週期管理：啟動時恢復掃描，關閉時清理資源"""
    # 啟動：自動恢復上次的漫畫掃描
    _do_startup_scan()
    yield
    # 關閉：此處可放置清理邏輯（目前無需特別處理）


# ------------------------------------------------------------------
# 建立 FastAPI 應用實例（使用 lifespan）
# ------------------------------------------------------------------
app = FastAPI(
    title="SC-Viewer API",
    description="本機漫畫管理工具後端服務",
    version="1.0.0",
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
    - 縮圖快取路徑
    """
    return {
        "ready": _current_root is not None,
        "root_folder": _current_root,
        "manga_count": len(_manga_list),
        "thumb_cache": str(thumbnail_mgr.cache_dir),
    }


# ------------------------------------------------------------------
# 選擇漫畫資料夾並掃描
# ------------------------------------------------------------------
@app.post("/api/select-folder")
async def select_folder():
    """
    開啟原生系統資料夾對話框供使用者選擇漫畫總資料夾，
    選取後自動掃描子目錄並生成縮圖快取。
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
    folder_path = Path(folder).resolve()
    _current_root = str(folder_path)

    scanner = MangaScanner(str(folder_path), thumbnail_mgr, cover_mgr)
    _manga_list = scanner.scan()

    # 儲存根目錄設定
    settings_mgr.set("root_folder", str(folder_path))

    return {
        "cancelled": False,
        "root_folder": str(folder_path),
        "manga_list": _manga_list,
        "total": len(_manga_list),
    }


# ------------------------------------------------------------------
# 重新掃描目前目錄
# ------------------------------------------------------------------
@app.post("/api/rescan")
async def rescan():
    """重新掃描目前已選擇的漫畫根目錄（用於新增漫畫後更新）"""
    global _manga_list

    if not _current_root:
        raise HTTPException(status_code=400, detail="尚未選擇漫畫目錄")

    scanner = MangaScanner(_current_root, thumbnail_mgr, cover_mgr)
    _manga_list = scanner.scan()

    return {
        "manga_list": _manga_list,
        "total": len(_manga_list),
    }


# ------------------------------------------------------------------
# 取得漫畫清單（支援搜尋、排序、分頁、書籤過濾）
# ------------------------------------------------------------------
@app.get("/api/manga")
async def list_manga(
    page: int = Query(1, ge=1, description="頁碼（從 1 開始）"),
    per_page: int = Query(28, ge=1, le=100, description="每頁數量"),
    search: str = Query("", description="搜尋關鍵字（比對漫畫名稱）"),
    sort: str = Query("name", description="排序欄位：name, date_modified, file_count"),
    order: str = Query("asc", description="排序方向：asc, desc"),
    bookmarked_only: bool = Query(False, description="僅顯示已加入書籤的漫畫"),
):
    """
    回傳經過搜尋、排序、分頁處理後的漫畫清單。
    前端使用 Intersection Observer 延遲載入，後端僅回傳中繼資料，
    縮圖由前端個別請求 /api/thumbnail/{id} 取得。
    """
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

    # --- 步驟 3：套用排序 ---
    reverse = order.lower() == "desc"
    if sort == "date_modified":
        items = sorted(items, key=lambda m: m.get("date_modified", ""), reverse=reverse)
    elif sort == "file_count":
        items = sorted(items, key=lambda m: m.get("file_count", 0), reverse=reverse)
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
async def get_thumbnail(manga_id: str):
    """
    回傳指定漫畫的縮圖（JPEG 格式）。
    前端嚴禁直接請求原始圖片，所有縮圖均由此端點提供，
    確保只回傳經過 Pillow 壓縮的快取版本。

    若快取不存在，會嘗試重新生成：
    - 實體資料夾 → 從 cover_path 重新生成
    - 壓縮檔 → 從壓縮檔記憶體讀取封面重新生成
    """
    cache_path = thumbnail_mgr.get_cache_path(manga_id)

    if not cache_path.exists():
        # 嘗試重新生成（漫畫可能仍在清單中但快取被刪除）
        manga = next((m for m in _manga_list if m["id"] == manga_id), None)
        if manga:
            if manga.get("type") == "archive":
                # 壓縮檔：從記憶體讀取封面並重新生成縮圖
                archive_path = Path(manga["full_path"])
                if archive_path.is_file():
                    img_list = _get_archive_image_list(archive_path)
                    if img_list:
                        # 使用第一張圖片作為封面
                        cover_data = _read_archive_file_bytes(archive_path, img_list[0])
                        if cover_data:
                            thumbnail_mgr.generate_from_bytes(cover_data, manga_id)
                            cache_path = thumbnail_mgr.get_cache_path(manga_id)
            else:
                # 實體資料夾：從 cover_path 重新生成
                cover = Path(manga.get("cover_path", ""))
                if cover.exists():
                    thumbnail_mgr.generate(cover, manga_id)
                    cache_path = thumbnail_mgr.get_cache_path(manga_id)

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
# 自訂封面上傳（供無封面的漫畫手動新增封面）
# ------------------------------------------------------------------
@app.post("/api/set-cover/{manga_id}")
async def set_cover(manga_id: str, file: UploadFile = File(...)):
    """
    為無封面的漫畫上傳自訂封面圖片。
    接收使用者選擇的圖片檔案，儲存到 custom_covers 目錄，
    生成縮圖快取，並立即更新記憶體中的漫畫資料。
    """
    # 驗證漫畫存在
    manga = next((m for m in _manga_list if m["id"] == manga_id), None)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    # 驗證檔案類型
    if not file.filename:
        raise HTTPException(status_code=400, detail="未選擇檔案")

    ext = Path(file.filename).suffix.lower()
    allowed = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
    if ext not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"不支援的圖片格式：{ext}，請使用 JPG/PNG/WebP/BMP/GIF",
        )

    # 將上傳檔案暫存到臨時目錄
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = Path(tmp.name)

    try:
        # 使用 CoverManager 儲存自訂封面
        saved_path = cover_mgr.set_cover(manga_id, tmp_path)

        # 刪除舊的縮圖快取（強制重新生成）
        old_cache = thumbnail_mgr.get_cache_path(manga_id)
        if old_cache.exists():
            old_cache.unlink()

        # 從自訂封面生成新的縮圖
        thumbnail_mgr.generate(saved_path, manga_id)

        # 更新記憶體中的漫畫資料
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

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"設定封面失敗：{e}")

    finally:
        # 清理暫存檔案
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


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
    可更新的欄位：theme, sort, order, per_page, last_page
    """
    allowed_keys = {"theme", "sort", "order", "per_page", "last_page"}
    filtered = {k: v for k, v in updates.items() if k in allowed_keys}
    if filtered:
        settings_mgr.set_bulk(filtered)
    return settings_mgr.get_all()


# ------------------------------------------------------------------
# 漫畫閱讀器 — 取得漫畫資料夾內的所有圖片頁面
# ------------------------------------------------------------------
@app.get("/api/manga/{manga_id}/pages")
async def get_manga_pages(manga_id: str):
    """
    回傳指定漫畫內所有圖片檔案的資訊，供前端閱讀器依序顯示每一頁。
    支援實體資料夾與壓縮檔（ZIP/CBZ/RAR/CBR）。
    """
    # 尋找對應漫畫
    manga = next((m for m in _manga_list if m["id"] == manga_id), None)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    # --- 壓縮檔：從記憶體讀取檔案清單 ---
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

    # --- 實體資料夾 ---
    folder_path = Path(manga["full_path"])
    if not folder_path.is_dir():
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")

    # 收集所有圖片檔案（依檔名字母排序）
    images = sorted(
        [
            f for f in folder_path.iterdir()
            if f.is_file() and f.suffix.lower() in _IMG_EXTS
        ],
        key=lambda f: f.name.lower(),
    )

    return {
        "manga_id": manga_id,
        "manga_name": manga["name"],
        "total_pages": len(images),
        "pages": [
            {
                "index": i,
                "filename": img.name,
                "size_bytes": img.stat().st_size,
            }
            for i, img in enumerate(images)
        ],
    }


@app.get("/api/manga/{manga_id}/page/{page_index}")
async def get_manga_page(manga_id: str, page_index: int):
    """
    回傳漫畫的指定頁面圖片（原始檔案）。
    page_index 從 0 開始，對應 get_manga_pages 回傳的 index。

    支援實體資料夾與壓縮檔：
    - 資料夾 → 直接回傳 FileResponse
    - 壓縮檔 → 從記憶體讀取後以 Response(bytes) 回傳（不解壓到硬碟）
    """
    # 尋找對應漫畫
    manga = next((m for m in _manga_list if m["id"] == manga_id), None)
    if not manga:
        raise HTTPException(status_code=404, detail="找不到指定的漫畫")

    # 根據副檔名決定 MIME 類型
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
        ".gif": "image/gif",
    }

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
        media_type = mime_map.get(ext, "image/jpeg")

        return Response(
            content=data,
            media_type=media_type,
            headers={
                "Cache-Control": "public, max-age=3600",
                "X-Page-Index": str(page_index),
                "X-Page-Filename": Path(target_file).name,
            },
        )

    # --- 實體資料夾 ---
    folder_path = Path(manga["full_path"])
    if not folder_path.is_dir():
        raise HTTPException(status_code=404, detail="漫畫資料夾已不存在")

    # 重新排序取得目標檔案
    images = sorted(
        [
            f for f in folder_path.iterdir()
            if f.is_file() and f.suffix.lower() in _IMG_EXTS
        ],
        key=lambda f: f.name.lower(),
    )

    if page_index < 0 or page_index >= len(images):
        raise HTTPException(status_code=404, detail="頁碼超出範圍")

    img_path = images[page_index]
    ext = img_path.suffix.lower()
    media_type = mime_map.get(ext, "image/jpeg")

    return FileResponse(
        path=str(img_path),
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=3600",
            "X-Page-Index": str(page_index),
            "X-Page-Filename": img_path.name,
        },
    )


# ------------------------------------------------------------------
# 快取管理
# ------------------------------------------------------------------
@app.post("/api/cache/clear")
async def clear_cache():
    """
    清除所有縮圖快取檔案。
    下次瀏覽時會自動重新生成縮圖。
    保留 custom_covers 目錄中的自訂封面圖片。
    """
    import shutil

    cache_dir = thumbnail_mgr.cache_dir
    removed_count = 0
    freed_bytes = 0

    if cache_dir.exists():
        for item in cache_dir.iterdir():
            # 保留自訂封面目錄
            if item.name == "custom_covers":
                continue
            try:
                if item.is_file():
                    freed_bytes += item.stat().st_size
                    item.unlink()
                    removed_count += 1
                elif item.is_dir():
                    # 移除子目錄及其內容（custom_covers 除外）
                    size = sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
                    freed_bytes += size
                    shutil.rmtree(item)
                    removed_count += 1
            except OSError as e:
                _safe_print(f"[cache] failed to remove {item}: {e}")

    # 格式化釋放的空間
    if freed_bytes >= 1024 * 1024:
        size_str = f"{freed_bytes / (1024 * 1024):.1f} MB"
    elif freed_bytes >= 1024:
        size_str = f"{freed_bytes / 1024:.1f} KB"
    else:
        size_str = f"{freed_bytes} bytes"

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

    if total_size >= 1024 * 1024:
        size_str = f"{total_size / (1024 * 1024):.1f} MB"
    elif total_size >= 1024:
        size_str = f"{total_size / 1024:.1f} KB"
    else:
        size_str = f"{total_size} bytes"

    return {
        "file_count": file_count,
        "total_size": size_str,
    }


# ==================================================================
# 直接執行（開發用）
# ==================================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="info")