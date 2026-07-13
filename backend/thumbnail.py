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

import hashlib
import io
import os
from pathlib import Path
from typing import Optional

from PIL import Image, UnidentifiedImageError

from .utils import safe_print as _safe_print

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = PROJECT_ROOT / ".thumb_cache"

# 縮圖參數
MAX_WIDTH = 400          # 縮圖最大寬度（px）
JPEG_QUALITY = 75        # JPEG 壓縮品質（1-100）
ALLOWED_EXTENSIONS = {   # 允許的圖片副檔名
    ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff", ".tif"
}

# 頁面預覽縮圖參數
PAGE_THUMB_WIDTH = 200   # 頁面縮圖最大寬度（px）
PAGE_THUMB_QUALITY = 60  # 頁面縮圖 JPEG 品質（1-100）


class ThumbnailManager:
    """縮圖管理器：生成、快取、提供壓縮後的封面縮圖"""

    def __init__(self, cache_dir: Optional[Path] = None) -> None:
        """
        初始化縮圖管理器
        :param cache_dir: 快取目錄路徑，預設為專案根目錄下的 .thumb_cache
        """
        self.cache_dir = Path(cache_dir) if cache_dir else DEFAULT_CACHE_DIR
        self.cache_dir.mkdir(parents=True, exist_ok=True)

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

        cache_path = self.get_cache_path(manga_id)

        try:
            with Image.open(source_path) as img:
                # 轉換為 RGB（處理 RGBA / P 模式等，JPEG 不支援透明通道）
                if img.mode in ("RGBA", "P", "LA"):
                    img = img.convert("RGB")
                elif img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")

                # 等比例縮小：寬度不超過 MAX_WIDTH，高度自動計算
                orig_width, orig_height = img.size
                if orig_width > MAX_WIDTH:
                    ratio = MAX_WIDTH / orig_width
                    new_height = int(orig_height * ratio)
                    img = img.resize((MAX_WIDTH, new_height), Image.LANCZOS)
                    _safe_print(f"[thumb] {source_path.name}: {orig_width}x{orig_height} -> {MAX_WIDTH}x{new_height}")
                else:
                    _safe_print(f"[thumb] {source_path.name}: {orig_width}x{orig_height} (no resize)")

                # 以 JPEG 格式存入快取目錄
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                img.save(cache_path, "JPEG", quality=JPEG_QUALITY, optimize=True)
                _safe_print(f"[thumb] cached -> {cache_path}")

                return cache_path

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
        cache_path = self.get_cache_path(manga_id)

        try:
            with Image.open(io.BytesIO(data)) as img:
                # 轉換為 RGB（JPEG 不支援透明通道）
                if img.mode in ("RGBA", "P", "LA"):
                    img = img.convert("RGB")
                elif img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")

                # 等比例縮小至寬度 400px
                orig_width, orig_height = img.size
                if orig_width > MAX_WIDTH:
                    ratio = MAX_WIDTH / orig_width
                    new_height = int(orig_height * ratio)
                    img = img.resize((MAX_WIDTH, new_height), Image.LANCZOS)
                else:
                    img.thumbnail((MAX_WIDTH, MAX_WIDTH), Image.LANCZOS)

                # 存入快取
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                img.save(cache_path, "JPEG", quality=JPEG_QUALITY, optimize=True)
                _safe_print(f"[thumb] cached from bytes -> {cache_path}")

                return cache_path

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
        """根據漫畫 ID 與頁碼計算頁面縮圖的快取檔案路徑"""
        return self.page_thumb_dir / f"{manga_id}_{page_index}.jpg"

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

        cache_path = self.get_page_thumb_cache_path(manga_id, page_index)

        try:
            with Image.open(source_path) as img:
                if img.mode in ("RGBA", "P", "LA"):
                    img = img.convert("RGB")
                elif img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")

                orig_width, orig_height = img.size
                if orig_width > PAGE_THUMB_WIDTH:
                    ratio = PAGE_THUMB_WIDTH / orig_width
                    new_height = int(orig_height * ratio)
                    img = img.resize((PAGE_THUMB_WIDTH, new_height), Image.LANCZOS)

                cache_path.parent.mkdir(parents=True, exist_ok=True)
                img.save(cache_path, "JPEG", quality=PAGE_THUMB_QUALITY, optimize=True)

                return cache_path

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
        cache_path = self.get_page_thumb_cache_path(manga_id, page_index)

        try:
            with Image.open(io.BytesIO(data)) as img:
                if img.mode in ("RGBA", "P", "LA"):
                    img = img.convert("RGB")
                elif img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")

                orig_width, orig_height = img.size
                if orig_width > PAGE_THUMB_WIDTH:
                    ratio = PAGE_THUMB_WIDTH / orig_width
                    new_height = int(orig_height * ratio)
                    img = img.resize((PAGE_THUMB_WIDTH, new_height), Image.LANCZOS)

                cache_path.parent.mkdir(parents=True, exist_ok=True)
                img.save(cache_path, "JPEG", quality=PAGE_THUMB_QUALITY, optimize=True)

                return cache_path

        except (UnidentifiedImageError, OSError) as e:
            _safe_print(f"[thumb] page thumb from bytes failed: {e}")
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