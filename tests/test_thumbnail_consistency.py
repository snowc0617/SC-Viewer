"""
縮圖處理一致性測試（AGENTS.md P2）
=================================
`generate()` 與 `generate_from_bytes()` 對同一張圖必須產生相同尺寸，
`generate_page_thumb()` 與 `generate_page_thumb_from_bytes()` 亦然。

規則：僅在寬度超過上限時等比例縮小；未超過則不縮放（不放大、也不塞進方框）。
"""

import io

import pytest
from PIL import Image

from backend.thumbnail import MAX_WIDTH, PAGE_THUMB_WIDTH, ThumbnailManager


def _png_bytes(size: tuple[int, int], mode: str = "RGB") -> bytes:
    """產生指定尺寸的 PNG 位元組（純白底）"""
    buf = io.BytesIO()
    Image.new(mode, size, "white").convert("RGB").save(buf, "PNG")
    return buf.getvalue()


def _size_of(path) -> tuple[int, int]:
    """讀出快取檔的實際像素尺寸"""
    with Image.open(path) as img:
        return img.size


@pytest.fixture()
def manager(tmp_path):
    """使用暫存目錄的 ThumbnailManager，避免污染 .thumb_cache/"""
    return ThumbnailManager(cache_dir=tmp_path / "cache")


@pytest.mark.parametrize(
    "size, expected",
    [
        ((800, 600), (MAX_WIDTH, 300)),          # 超寬 → 等比縮到 400 寬
        ((MAX_WIDTH, 100), (MAX_WIDTH, 100)),    # 剛好等於上限 → 不處理
        ((300, 200), (300, 200)),                # 小圖 → 不放大
        ((300, 900), (300, 900)),                # 細長圖 → 不強制塞進 400×400 方框
    ],
)
def test_cover_variants_produce_identical_size(manager, tmp_path, size, expected):
    """封面縮圖：檔案來源與位元組來源結果必須一致"""
    data = _png_bytes(size)
    src = tmp_path / "cover.png"
    src.write_bytes(data)

    from_file = manager.generate(src, "file_id")
    from_bytes = manager.generate_from_bytes(data, "bytes_id")

    assert from_file is not None and from_bytes is not None
    assert _size_of(from_file) == expected
    assert _size_of(from_bytes) == expected


@pytest.mark.parametrize(
    "size, expected",
    [
        ((500, 700), (PAGE_THUMB_WIDTH, 280)),   # 超寬 → 等比縮到 200 寬
        ((150, 100), (150, 100)),                # 小圖 → 不放大
    ],
)
def test_page_thumb_variants_produce_identical_size(manager, tmp_path, size, expected):
    """頁面縮圖：檔案來源與位元組來源結果必須一致"""
    data = _png_bytes(size)
    src = tmp_path / "page.png"
    src.write_bytes(data)

    from_file = manager.generate_page_thumb(src, "manga_id", 0)
    from_bytes = manager.generate_page_thumb_from_bytes(data, "manga_id_b", 0)

    assert from_file is not None and from_bytes is not None
    assert _size_of(from_file) == expected
    assert _size_of(from_bytes) == expected


def test_rgba_input_is_converted_and_keeps_size(manager, tmp_path):
    """RGBA 來源（JPEG 不支援透明通道）仍需正常輸出且尺寸規則一致"""
    data = _png_bytes((300, 300), mode="RGBA")
    from_bytes = manager.generate_from_bytes(data, "rgba_id")

    assert from_bytes is not None
    with Image.open(from_bytes) as img:
        assert img.mode == "RGB"
        assert img.size == (300, 300)


def test_manifest_asset_is_not_upscaled(manager, tmp_path):
    """寬度遠小於上限時不得放大（避免小圖被糊化）"""
    src = tmp_path / "tiny.png"
    src.write_bytes(_png_bytes((50, 50)))

    cached = manager.generate(src, "tiny_id")

    assert cached is not None
    assert _size_of(cached) == (50, 50)
