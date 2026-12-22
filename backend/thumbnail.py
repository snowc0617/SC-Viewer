"""
SC-Viewer 縮圖生成與快取模組
===========================
負責使用 Pillow 將漫畫封面等比例縮小，並以 JPEG 格式存入快取資料夾。
前端只能讀取這些壓縮過的縮圖，嚴禁直接存取原始高解析度圖片，
以避免記憶體溢出與畫面撕裂問題。

快取策略：
- 以漫畫 ID 作為快取檔名（例如 "abc123.jpg"）
- 若快取已存在且原始圖未更新，則跳過重新生成
- 縮圖最大寬度：400px，高度依比例自動計算
- JPEG 品質：75%（在檔案大小與畫質間取得平衡）
"""

import io
import os
import shutil
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from PIL import Image, UnidentifiedImageError

from .paths import BASE_DIR
from .utils import safe_print as _safe_print

DEFAULT_CACHE_DIR = BASE_DIR / ".thumb_cache"

# 縮圖參數
MAX_WIDTH = 400          # 縮圖最大寬度（px）
JPEG_QUALITY = 75        # JPEG 壓縮品質（1-100）
ALLOWED_EXTENSIONS = {   # 允許的圖片副檔名
    ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff", ".tif"
}

# 頁面預覽縮圖參數
PAGE_THUMB_WIDTH = 200   # 頁面縮圖最大寬度（px）
PAGE_THUMB_QUALITY = 60  # 頁面縮圖 JPEG 品質（1-100）
# 頁面縮圖磁碟 LRU 容量水位（超過高水位時淘汰最舊檔案至低水位，避免臨界值反覆刪檔）
PAGE_THUMB_CACHE_MAX_BYTES = 200 * 1024 * 1024      # 200 MB 高水位
PAGE_THUMB_CACHE_TARGET_BYTES = 150 * 1024 * 1024   # 150 MB 低水位
# Windows NTFS 預設關閉 atime 更新，故命中快取超過此間隔時節流觸摸 mtime 作為 LRU 時間戳
PAGE_THUMB_TOUCH_INTERVAL_SEC = 86400               # 24 小時

# 縮圖效能調校常數
# Pillow 兩段式縮放門檻：先快速降採樣至 2× 再做 LANCZOS，兼顧速度與漫畫網點防摩爾紋
RESIZE_REDUCING_GAP = 2.0
# JPEG draft() 啟用門檻：僅在原圖寬度 ≥ max_width * 4 時以 ≥ 2× 目標寬度解碼，
# 確保最終縮放尺寸與未啟用 draft 時完全一致（遵守 P2）
JPEG_DRAFT_MIN_FACTOR = 4
# 同時生成縮圖的並行上限：壓抑記憶體與機械硬碟隨機 I/O 峰值
THUMB_CONCURRENCY_LIMIT = min(6, max(2, os.cpu_count() or 4))


class ThumbnailManager:
    """縮圖管理器：生成、快取、提供壓縮後的封面與頁面縮圖（執行緒安全）"""

    def __init__(self, cache_dir: Optional[Path] = None) -> None:
        """
        初始化縮圖管理器
        :param cache_dir: 快取目錄路徑，預設為專案根目錄下的 .thumb_cache
        """
        self.cache_dir = Path(cache_dir) if cache_dir else DEFAULT_CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        # 並行保護：限制同時解碼/縮放的執行緒數，並以單鍵鎖避免同縮圖重複生成
        self._worker_semaphore = threading.Semaphore(THUMB_CONCURRENCY_LIMIT)
        self._key_locks_guard = threading.Lock()
        self._key_locks: dict[Path, list] = {}  # Path -> [threading.Lock, ref_count]

    # ------------------------------------------------------------------
    # 並行協調（單鍵鎖 + 執行緒併發上限）
    # ------------------------------------------------------------------
    @contextmanager
    def acquire_cache_lock(self, cache_path: Path) -> Iterator[None]:
        """
        針對單一快取檔案路徑加鎖（singleflight），避免多執行緒重複生成同一張縮圖；
        不同快取路徑彼此不互斥，可完全並行。
        引用計數歸零時自動移除條目，防止記憶體隨快取檔增長。
        """
        key = cache_path.resolve()
        with self._key_locks_guard:
            entry = self._key_locks.get(key)
            if entry is None:
                entry = [threading.Lock(), 0]
                self._key_locks[key] = entry
            entry[1] += 1
            lock: threading.Lock = entry[0]

        lock.acquire()
        try:
            yield
        finally:
            lock.release()
            with self._key_locks_guard:
                entry = self._key_locks.get(key)
                if entry is not None:
                    entry[1] -= 1
                    if entry[1] <= 0:
                        del self._key_locks[key]

    @contextmanager
    def worker_slot(self) -> Iterator[None]:
        """
        取得一個縮圖生成工作槽，限制同時進行解壓／解碼／縮放的執行緒數，
        避免大量併發請求瞬間拉高記憶體或拖慢機械硬碟。
        鎖序約定：永遠先取 acquire_cache_lock() 再取 worker_slot()，避免死鎖。
        """
        self._worker_semaphore.acquire()
        try:
            yield
        finally:
            self._worker_semaphore.release()

    # ------------------------------------------------------------------
    # 取得快取中的縮圖路徑
    # ------------------------------------------------------------------
    def get_cache_path(self, manga_id: str) -> Path:
        """根據漫畫 ID 計算對應的快取檔案路徑"""
        return self.cache_dir / f"{manga_id}.jpg"

    # ------------------------------------------------------------------
    # 檢查快取是否有效（存在且比原始圖新）
    # ------------------------------------------------------------------
    def is_cached(self, manga_id: str, source_mtime: float) -> bool:
        """
        檢查指定漫畫的縮圖快取是否有效
        :param manga_id: 漫畫 ID
        :param source_mtime: 原始封面圖的修改時間戳記
        :return: True 表示快取有效，不需重新生成
        """
        cache_path = self.get_cache_path(manga_id)
        if not cache_path.exists():
            return False
        # 若原始圖的修改時間比快取新，代表需要重新生成
        return cache_path.stat().st_mtime >= source_mtime

    # ------------------------------------------------------------------
    # 共用圖片處理管線
    # ------------------------------------------------------------------
    # 所有縮圖變體（檔案／位元組、封面／頁面）都必須走同一條管線：
    #   模式轉換 → 僅在寬度超出時等比例縮小 → JPEG 落盤
    # 見 AGENTS.md P2：過去 generate() 與 generate_from_bytes() 對小圖行為不一致。

    @staticmethod
    def _apply_jpeg_draft(img: Image.Image, max_width: int) -> None:
        """
        對超大 JPEG 啟用 libjpeg 解碼期 DCT 降採樣（img.draft）。
        僅在原圖寬度 ≥ max_width * JPEG_DRAFT_MIN_FACTOR 時啟用，
        目標框等比設為 (max_width * 2, 等比高度)，確保解碼後寬度恆 ≥ 2× max_width，
        不會把圖片縮得比目標寬度更小（嚴格遵守 AGENTS.md P2 尺寸規則）。
        """
        if getattr(img, "format", None) != "JPEG":
            return
        orig_width, orig_height = img.size
        if orig_width < max_width * JPEG_DRAFT_MIN_FACTOR:
            return
        draft_w = max_width * 2
        draft_h = max(1, int(orig_height * (draft_w / orig_width)))
        try:
            img.draft("RGB", (draft_w, draft_h))
        except Exception:
            # 少數特殊色彩空間／漸進式 JPEG 不支援 draft 時靜默回退完整解碼
            pass

    @staticmethod
    def _to_rgb(img: Image.Image) -> Image.Image:
        """轉為 JPEG 可用的 RGB；已是 RGB/L 則原樣回傳"""
        if img.mode in ("RGBA", "P", "LA") or img.mode not in ("RGB", "L"):
            return img.convert("RGB")
        return img

    @staticmethod
    def _resize_to_width(img: Image.Image, max_width: int) -> Image.Image:
        """
        僅在寬度超過 max_width 時等比例縮小；未超出則原樣回傳（不放大、不縮放）。
        使用 Pillow reducing_gap=2.0 兩段式縮放：先快速降採樣到 2×，最後仍以 LANCZOS
        精細縮放，兼顧效能與漫畫網點防摩爾紋。
        """
        orig_width, orig_height = img.size
        if orig_width <= max_width:
            return img
        ratio = max_width / orig_width
        new_height = max(1, int(orig_height * ratio))
        return img.resize(
            (max_width, new_height),
            Image.LANCZOS,
            reducing_gap=RESIZE_REDUCING_GAP,
        )

    def _process_and_save(
        self,
        img: Image.Image,
        cache_path: Path,
        max_width: int,
        quality: int,
        *,
        optimize: bool = True,
    ) -> Optional[Path]:
        """
        統一的縮放與原子落盤管線（封面／頁面、檔案／位元組／PIL 共用）。
        寫入同目錄暫存檔後以 os.replace() 原子替換，避免多執行緒併發讀寫造成
        Windows PermissionError 或半殘 JPEG。

        :param img: 已開啟的圖片
        :param cache_path: 快取輸出路徑
        :param max_width: 縮圖最大寬度
        :param quality: JPEG 品質
        :param optimize: 是否啟用 JPEG 雙輪 Huffman 最佳化（封面保留 True，頁面縮圖用 False 換取速度）
        :return: 快取路徑，寫入失敗回傳 None
        """
        tmp_path: Optional[Path] = None
        try:
            orig_width, orig_height = img.size
            self._apply_jpeg_draft(img, max_width)
            img = self._to_rgb(img)
            img = self._resize_to_width(img, max_width)
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = cache_path.with_name(
                f".{cache_path.name}.{threading.get_ident()}.{uuid.uuid4().hex[:6]}.tmp"
            )
            img.save(tmp_path, "JPEG", quality=quality, optimize=optimize)
            os.replace(tmp_path, cache_path)
            tmp_path = None
        except OSError as e:
            _safe_print(f"[thumb] save failed {cache_path}: {e}")
            return None
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

        _safe_print(
            f"[thumb] cached {cache_path.name}: "
            f"{orig_width}x{orig_height} -> {img.width}x{img.height}"
        )
        return cache_path

    # ------------------------------------------------------------------
    # 生成縮圖（核心邏輯）
    # ------------------------------------------------------------------
    def generate(self, source_path: Path, manga_id: str) -> Optional[Path]:
        """
        從原始封面圖片生成壓縮縮圖並存入快取
        :param source_path: 原始圖片完整路徑
        :param manga_id: 漫畫 ID（用作快取檔名）
        :return: 快取縮圖的路徑，失敗時回傳 None
        """
        # 檢查副檔名是否為支援的圖片格式
        if source_path.suffix.lower() not in ALLOWED_EXTENSIONS:
            _safe_print(f"[thumb] unsupported format: {source_path.suffix}")
            return None

        try:
            with Image.open(source_path) as img:
                return self._process_and_save(
                    img,
                    self.get_cache_path(manga_id),
                    MAX_WIDTH,
                    JPEG_QUALITY,
                )

        except (UnidentifiedImageError, OSError) as e:
            _safe_print(f"[thumb] failed {source_path}: {e}")
            return None

    # ------------------------------------------------------------------
    # 從記憶體位元組生成縮圖（用於壓縮檔內的封面圖片）
    # ------------------------------------------------------------------
    def generate_from_bytes(self, data: bytes, manga_id: str) -> Optional[Path]:
        """
        從記憶體中的圖片位元組生成縮圖並存入快取。
        專為壓縮檔（ZIP/CBZ、RAR/CBR）設計：不將圖片解壓到硬碟，
        而是直接在記憶體中讀取 → 縮放 → 存入快取。

        :param data: 圖片的原始位元組（從 zipfile.read() 或 rarfile.read() 取得）
        :param manga_id: 漫畫 ID（用作快取檔名）
        :return: 快取縮圖的路徑，失敗時回傳 None
        """
        try:
            with Image.open(io.BytesIO(data)) as img:
                return self._process_and_save(
                    img,
                    self.get_cache_path(manga_id),
                    MAX_WIDTH,
                    JPEG_QUALITY,
                )

        except (UnidentifiedImageError, OSError) as e:
            _safe_print(f"[thumb] failed from bytes: {e}")
            return None

    # ------------------------------------------------------------------
    # 頁面預覽縮圖
    # ------------------------------------------------------------------
    @property
    def page_thumb_dir(self) -> Path:
        """頁面縮圖快取目錄"""
        p = self.cache_dir / "page_thumbs"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def get_page_thumb_cache_path(self, manga_id: str, page_index: int) -> Path:
        """根據漫畫 ID 與頁碼計算頁面縮圖的快取檔案路徑（不於查詢時重複 mkdir）"""
        return self.cache_dir / "page_thumbs" / f"{manga_id}_{page_index}.jpg"

    def is_page_thumb_fresh(
        self, manga_id: str, page_index: int, source_mtime: float
    ) -> bool:
        """
        檢查頁面縮圖快取是否仍有效（檔案存在且 mtime 不早於來源檔案／資料夾的修改時間）。
        避免跨重啟保留快取時，來源在外部被替換或增刪頁後仍回傳過期縮圖。
        """
        cache_path = self.get_page_thumb_cache_path(manga_id, page_index)
        try:
            return cache_path.stat().st_mtime >= source_mtime
        except OSError:
            return False

    @staticmethod
    def touch_page_thumb(
        cache_path: Path,
        *,
        min_interval_sec: float = PAGE_THUMB_TOUCH_INTERVAL_SEC,
    ) -> bool:
        """
        節流更新頁面縮圖的 mtime 作為 LRU 最近存取時間戳（Windows NTFS 預設關閉 atime）。
        僅在距離上次修改超過 min_interval_sec 時才寫入，避免每次命中快取都觸發磁碟元資料寫入。
        """
        try:
            st = cache_path.stat()
            if time.time() - st.st_mtime >= min_interval_sec:
                os.utime(cache_path, None)
                return True
        except OSError:
            pass
        return False

    def prune_page_thumbs(
        self,
        max_bytes: int = PAGE_THUMB_CACHE_MAX_BYTES,
        target_bytes: int = PAGE_THUMB_CACHE_TARGET_BYTES,
    ) -> tuple[int, int]:
        """
        以容量上限（高／低水位）執行頁面縮圖快取的 LRU 淘汰。
        使用單次 os.scandir() 掃描（Windows 零額外 stat 系統呼叫）：
        - 總體積未超過 max_bytes 時不刪除有效縮圖（僅順手清理遺留的 .tmp 暫存檔）
        - 超過 max_bytes 時依 mtime 由舊到新刪除，直到低於 target_bytes
        :return: (removed_count, freed_bytes)
        """
        page_thumb_dir = self.cache_dir / "page_thumbs"
        if not page_thumb_dir.is_dir():
            return 0, 0

        removed = 0
        freed = 0
        files: list[tuple[int, int, Path]] = []  # (mtime_ns, size, path)
        total_bytes = 0

        try:
            with os.scandir(page_thumb_dir) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir():
                            # 防禦性清理異常子目錄
                            sub_path = Path(entry.path)
                            sub_size = sum(
                                sf.stat().st_size for sf in sub_path.rglob("*") if sf.is_file()
                            )
                            shutil.rmtree(sub_path)
                            removed += 1
                            freed += sub_size
                            continue
                        if not entry.is_file():
                            continue
                        st = entry.stat()
                        # 順手清理上次異常中斷可能殘留的 .tmp 暫存檔
                        if entry.name.endswith(".tmp"):
                            Path(entry.path).unlink(missing_ok=True)
                            removed += 1
                            freed += st.st_size
                            continue
                        files.append((st.st_mtime_ns, st.st_size, Path(entry.path)))
                        total_bytes += st.st_size
                    except OSError:
                        continue
        except OSError as e:
            _safe_print(f"[thumb] prune_page_thumbs scandir failed: {e}")
            return removed, freed

        if total_bytes <= max_bytes:
            return removed, freed

        # 超過高水位：按 mtime_ns 由舊到新刪除，直到降至低水位 target_bytes
        safe_target = max(0, min(target_bytes, max_bytes))
        files.sort(key=lambda item: item[0])
        for _, size, path in files:
            if total_bytes <= safe_target:
                break
            try:
                path.unlink()
                total_bytes -= size
                freed += size
                removed += 1
            except OSError:
                continue

        return removed, freed

    def generate_page_thumb(
        self, source_path: Path, manga_id: str, page_index: int
    ) -> Optional[Path]:
        """
        從原始頁面圖片生成小型預覽縮圖並存入快取。
        :param source_path: 原始圖片完整路徑
        :param manga_id: 漫畫 ID
        :param page_index: 頁碼索引
        :return: 快取縮圖的路徑，失敗時回傳 None
        """
        if source_path.suffix.lower() not in ALLOWED_EXTENSIONS:
            return None

        try:
            with Image.open(source_path) as img:
                return self._process_and_save(
                    img,
                    self.get_page_thumb_cache_path(manga_id, page_index),
                    PAGE_THUMB_WIDTH,
                    PAGE_THUMB_QUALITY,
                    optimize=False,
                )

        except (UnidentifiedImageError, OSError) as e:
            _safe_print(f"[thumb] page thumb failed {source_path}: {e}")
            return None

    def generate_page_thumb_from_bytes(
        self, data: bytes, manga_id: str, page_index: int
    ) -> Optional[Path]:
        """
        從記憶體中的圖片位元組生成頁面預覽縮圖並存入快取。
        專為壓縮檔設計：不將圖片解壓到硬碟。
        :param data: 圖片的原始位元組
        :param manga_id: 漫畫 ID
        :param page_index: 頁碼索引
        :return: 快取縮圖的路徑，失敗時回傳 None
        """
        try:
            with Image.open(io.BytesIO(data)) as img:
                return self._process_and_save(
                    img,
                    self.get_page_thumb_cache_path(manga_id, page_index),
                    PAGE_THUMB_WIDTH,
                    PAGE_THUMB_QUALITY,
                    optimize=False,
                )

        except (UnidentifiedImageError, OSError) as e:
            _safe_print(f"[thumb] page thumb from bytes failed: {e}")
            return None

    def generate_page_thumb_from_pil(
        self, img: Image.Image, manga_id: str, page_index: int
    ) -> Optional[Path]:
        """
        直接從記憶體中的 PIL Image 生成頁面預覽縮圖（供 PDF 渲染略過 PNG 編解碼）。
        與其他變體共用 _process_and_save() 管線（AGENTS.md P2）。
        """
        try:
            return self._process_and_save(
                img,
                self.get_page_thumb_cache_path(manga_id, page_index),
                PAGE_THUMB_WIDTH,
                PAGE_THUMB_QUALITY,
                optimize=False,
            )
        except (UnidentifiedImageError, OSError) as e:
            _safe_print(f"[thumb] page thumb from pil failed: {e}")
            return None

    # ------------------------------------------------------------------
    # 清理無效快取（對應的原始漫畫已不存在）
    # ------------------------------------------------------------------
    def clean_orphans(self, valid_ids: set[str]) -> int:
        """
        刪除不再對應任何漫畫的孤立快取檔案
        :param valid_ids: 目前有效的漫畫 ID 集合
        :return: 刪除的檔案數量
        """
        removed = 0
        for cache_file in self.cache_dir.glob("*.jpg"):
            manga_id = cache_file.stem  # 檔名不含副檔名即為 manga_id
            if manga_id not in valid_ids:
                try:
                    cache_file.unlink()
                    removed += 1
                    _safe_print(f"[thumb] cleaned orphan: {cache_file.name}")
                except OSError:
                    pass

        # 一併清理頁面縮圖
        page_thumb_dir = self.cache_dir / "page_thumbs"
        if page_thumb_dir.is_dir():
            for cache_file in page_thumb_dir.glob("*.jpg"):
                # 檔名格式：{manga_id}_{page_index}.jpg
                parts = cache_file.stem.rsplit("_", 1)
                manga_id = parts[0] if len(parts) == 2 else cache_file.stem
                if manga_id not in valid_ids:
                    try:
                        cache_file.unlink()
                        removed += 1
                        _safe_print(f"[thumb] cleaned orphan page thumb: {cache_file.name}")
                    except OSError:
                        pass

        return removed