"""
SC-Viewer PDF 輔助模組
=====================
負責 PDF 漫畫的頁面計數與頁面渲染。

使用 pypdfium2（Apache-2.0 / BSD-3-Clause 授權，閉源/開源散布皆合規）
將 PDF 頁面在記憶體中渲染為 PNG 位元組，不寫入硬碟。

與 rarfile 相同為「可選依賴」：若 pypdfium2 未安裝，
_PDF_AVAILABLE 設為 False，掃描時直接跳過 PDF 檔案。
"""

import io
import threading
from pathlib import Path
from typing import Optional

from PIL import Image

from .utils import safe_print as _safe_print

# 嘗試匯入 PDF 支援（可選依賴，未安裝時跳過 PDF 檔案）
try:
    import pypdfium2 as _pdfium
    _PDF_AVAILABLE = True
except ImportError:
    _pdfium = None  # type: ignore
    _PDF_AVAILABLE = False

# ------------------------------------------------------------------
# 渲染參數（魔術數字定義為命名常數）
# ------------------------------------------------------------------
PDF_PAGE_MAX_WIDTH = 1600   # 閱讀用頁面渲染最大寬度（px）
PDF_PAGE_MAX_SCALE = 2.0    # 渲染倍率上限（72 DPI 基準，防超大頁面吃爆記憶體）
PDF_COVER_MAX_WIDTH = 400   # 封面渲染最大寬度（px，與 ThumbnailManager.MAX_WIDTH 一致）
PDF_THUMB_MAX_WIDTH = 240   # 頁面縮圖渲染最大寬度（px，略大於 PAGE_THUMB_WIDTH 再精細縮放）

# PDFium 底層 C 函式庫並非執行緒安全，多執行緒併發渲染時須以鎖序列化
_PDF_LOCK = threading.Lock()


def get_pdf_page_count(pdf_path: Path) -> int:
    """
    取得 PDF 檔案的頁數（執行緒安全）。
    :param pdf_path: PDF 檔案路徑
    :return: 頁數，失敗回傳 0
    """
    if not _PDF_AVAILABLE or _pdfium is None:
        return 0

    try:
        with _PDF_LOCK:
            with _pdfium.PdfDocument(str(pdf_path)) as doc:
                return len(doc)
    except Exception as e:
        _safe_print(f"[pdf] page count failed {pdf_path.name}: {e}")
        return 0


def _render_pdf_pil(pdf_path: Path, page_index: int, max_width: int) -> Optional[Image.Image]:
    """
    將 PDF 指定頁面渲染為獨立的 PIL Image（記憶體操作，不寫入硬碟，執行緒安全）。

    :param pdf_path: PDF 檔案路徑
    :param page_index: 頁碼索引（從 0 開始）
    :param max_width: 渲染後的最大寬度（px）
    :return: PIL.Image 實例，失敗回傳 None
    """
    if not _PDF_AVAILABLE or _pdfium is None:
        return None

    try:
        with _PDF_LOCK:
            with _pdfium.PdfDocument(str(pdf_path)) as doc:
                if page_index < 0 or page_index >= len(doc):
                    return None

                page = doc[page_index]
                page_width_pt, _ = page.get_size()

                # 以寬度為基準計算渲染倍率（72 DPI 基準，最多放大到 max_width 對應倍率）
                scale = (
                    min(max_width / page_width_pt, PDF_PAGE_MAX_SCALE)
                    if page_width_pt > 0
                    else 1.0
                )
                if scale < 0.1:
                    scale = 0.1

                bitmap = page.render(scale=scale)
                # copy() 脫離底層 bitmap buffer，離開 _PDF_LOCK 後仍可安全交由其他執行緒轉存
                return bitmap.to_pil().copy()

    except Exception as e:
        _safe_print(f"[pdf] render failed {pdf_path.name} page {page_index}: {e}")
        return None


def _render_pdf_page(pdf_path: Path, page_index: int, max_width: int) -> Optional[bytes]:
    """
    將 PDF 指定頁面渲染為 PNG 位元組（記憶體操作，不寫入硬碟）。

    :param pdf_path: PDF 檔案路徑
    :param page_index: 頁碼索引（從 0 開始）
    :param max_width: 渲染後的最大寬度（px）
    :return: PNG 位元組，失敗回傳 None
    """
    pil_image = _render_pdf_pil(pdf_path, page_index, max_width)
    if pil_image is None:
        return None

    try:
        buffer = io.BytesIO()
        pil_image.save(buffer, "PNG")
        return buffer.getvalue()
    except Exception as e:
        _safe_print(f"[pdf] png encode failed {pdf_path.name} page {page_index}: {e}")
        return None
    finally:
        pil_image.close()


def render_pdf_page_png(pdf_path: Path, page_index: int) -> Optional[bytes]:
    """渲染 PDF 頁面為閱讀用 PNG（最大寬度 PDF_PAGE_MAX_WIDTH）"""
    return _render_pdf_page(pdf_path, page_index, PDF_PAGE_MAX_WIDTH)


def render_pdf_page_pil(
    pdf_path: Path, page_index: int, max_width: int = PDF_PAGE_MAX_WIDTH
) -> Optional[Image.Image]:
    """
    渲染 PDF 頁面為閱讀用 PIL Image（略過 PNG 中間編解碼，
    供 ThumbnailManager 直接編碼為 WebP／JPEG 並落盤快取）。
    """
    effective_width = max_width if max_width and max_width > 0 else PDF_PAGE_MAX_WIDTH
    return _render_pdf_pil(pdf_path, page_index, effective_width)


def render_pdf_page_thumb_pil(pdf_path: Path, page_index: int) -> Optional[Image.Image]:
    """渲染 PDF 頁面為縮圖用 PIL Image（略過 PNG 編解碼，供 ThumbnailManager 直接存 JPEG）"""
    return _render_pdf_pil(pdf_path, page_index, PDF_THUMB_MAX_WIDTH)


def render_pdf_page_thumb_png(pdf_path: Path, page_index: int) -> Optional[bytes]:
    """渲染 PDF 頁面為縮圖用 PNG（小尺寸渲染，保留供既有呼叫相容）"""
    return _render_pdf_page(pdf_path, page_index, PDF_THUMB_MAX_WIDTH)


def render_pdf_cover_png(pdf_path: Path) -> Optional[bytes]:
    """渲染 PDF 第一頁為封面 PNG（最大寬度 PDF_COVER_MAX_WIDTH）"""
    return _render_pdf_page(pdf_path, 0, PDF_COVER_MAX_WIDTH)
