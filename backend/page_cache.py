"""
SC-Viewer 漫畫頁面清單快取模組
==============================
以 LRU 記憶體快取保存最近開啟漫畫的「已排序頁面清單」（或 PDF 頁數），
避免點開預覽頁時 21 張縮圖請求重複列舉資料夾、重複開啟壓縮檔並執行 natsort。

安全設計：
- 僅快取純字串／整數中繼資料，絕不常駐檔案句柄（避免 Windows 檔案鎖定）
- 每次讀取皆以來源的 (st_mtime_ns, st_size) 驗證新鮮度，外部增刪檔案會自動失效
- 內部以 threading.Lock 保護 OrderedDict，磁碟 I/O 於鎖外執行，確保高併發不互擋
"""

import os
import threading
import zipfile
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, TypeVar

from .pdf import get_pdf_page_count as _read_pdf_page_count
from .utils import safe_print as _safe_print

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

# 圖片副檔名（與 scanner.py / main.py 一致）
_IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}

# LRU 記憶體快取上限（128 部漫畫約佔 1~2 MB）
DEFAULT_MAX_ENTRIES = 128

_T = TypeVar("_T")


def list_folder_images(folder_path: Path) -> list[tuple[str, int]]:
    """
    以單次 os.scandir() 收集資料夾內所有圖片檔名與大小，並依檔名不分大小寫排序。
    在 Windows 上 DirEntry.is_file() / entry.stat().st_size 直接使用目錄列舉快取，
    避免逐檔額外呼叫 stat()。
    """
    entries: list[tuple[str, int]] = []
    try:
        with os.scandir(folder_path) as it:
            for entry in it:
                try:
                    if not entry.is_file():
                        continue
                    ext = os.path.splitext(entry.name)[1].lower()
                    if ext not in _IMG_EXTS:
                        continue
                    size_bytes = entry.stat().st_size
                    entries.append((entry.name, size_bytes))
                except OSError:
                    continue
    except OSError as e:
        _safe_print(f"[page-cache] scandir failed {folder_path}: {e}")
        return []

    entries.sort(key=lambda item: item[0].lower())
    return entries


def list_archive_images(archive_path: Path) -> list[str]:
    """
    讀取壓縮檔（ZIP/CBZ/RAR/CBR）內所有圖片成員名稱並自然排序。
    讀取完畢立即關閉檔案句柄，不常駐開啟。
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

    imgs = [f for f in file_list if Path(f).suffix.lower() in _IMG_EXTS]

    if _NATSORT_AVAILABLE and _natsort is not None:
        return _natsort.natsorted(imgs)  # type: ignore[no-any-return]
    return sorted(imgs, key=lambda f: Path(f).name.lower())


class PageListCache:
    """漫畫頁面清單的執行緒安全 LRU 快取（以 mtime + size 自動驗證失效）"""

    def __init__(self, max_entries: int = DEFAULT_MAX_ENTRIES) -> None:
        self._max_entries = max(1, int(max_entries))
        self._lock = threading.Lock()
        # (kind, resolved_path_str) -> (fingerprint, value)
        self._entries: OrderedDict[tuple[str, str], tuple[tuple[int, int], Any]] = OrderedDict()

    @staticmethod
    def _normalize_path(path: Path | str) -> str:
        """統一快取鍵路徑格式，避免相對路徑或大小寫造成重複項目"""
        try:
            return str(Path(path).resolve())
        except OSError:
            return str(path)

    @staticmethod
    def _fingerprint(path: Path, include_size: bool) -> tuple[int, int]:
        """取得來源檔案／資料夾的變更指紋（st_mtime_ns + 可選 st_size）"""
        st = path.stat()
        return (st.st_mtime_ns, st.st_size if include_size else 0)

    def _get_or_load(
        self,
        kind: str,
        path: Path,
        *,
        include_size: bool,
        loader: Callable[[Path], _T],
    ) -> _T:
        key = (kind, self._normalize_path(path))
        fingerprint = self._fingerprint(path, include_size=include_size)

        with self._lock:
            cached = self._entries.get(key)
            if cached is not None and cached[0] == fingerprint:
                self._entries.move_to_end(key)
                return cached[1]

        # 實際磁碟／壓縮檔讀取於鎖外執行，避免拖慢其他漫畫的快取查詢
        value = loader(path)

        with self._lock:
            self._entries[key] = (fingerprint, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

        return value

    def get_folder_images(self, folder_path: Path) -> list[tuple[str, int]]:
        """取得資料夾內排序後的 (檔名, 大小) 清單（命中快取時僅 1 次 stat）"""
        return list(
            self._get_or_load(
                "folder",
                folder_path,
                include_size=False,
                loader=list_folder_images,
            )
        )

    def get_archive_images(self, archive_path: Path) -> list[str]:
        """取得壓縮檔內自然排序後的圖片成員名稱清單（命中快取時僅 1 次 stat）"""
        return list(
            self._get_or_load(
                "archive",
                archive_path,
                include_size=True,
                loader=list_archive_images,
            )
        )

    def get_pdf_page_count(self, pdf_path: Path) -> int:
        """取得 PDF 總頁數（命中快取時僅 1 次 stat）"""
        return int(
            self._get_or_load(
                "pdf",
                pdf_path,
                include_size=True,
                loader=_read_pdf_page_count,
            )
        )

    def invalidate(self, path: Path | str) -> None:
        """移除指定路徑的所有快取項目（刪除／重新命名漫畫後呼叫）"""
        norm = self._normalize_path(path)
        with self._lock:
            stale_keys = [k for k in self._entries if k[1] == norm]
            for k in stale_keys:
                del self._entries[k]

    def clear(self) -> None:
        """清空所有頁面清單快取（重新掃描／切換目錄／重置時呼叫）"""
        with self._lock:
            self._entries.clear()
