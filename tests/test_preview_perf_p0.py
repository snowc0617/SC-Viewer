"""
P0 後端效能與併發安全測試
========================
涵蓋：
1. PageListCache：資料夾／壓縮檔快取命中、mtime/size 自動失效、LRU 淘汰、無殘留檔案句柄（Windows 可立即刪檔）
2. ThumbnailManager：超大 JPEG draft() 尺寸一致性（P2）、PIL 直出頁面縮圖一致性（P2）、
   原子寫入與失敗清理、同縮圖單鍵鎖 singleflight 防重複生成、多執行緒併發不壞檔
3. API 端點：ZIP 與資料夾 21 頁併發預覽端對端驗證
"""

import io
import os
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from backend import main as main_mod
from backend import page_cache as page_cache_mod
from backend.page_cache import PageListCache
from backend.thumbnail import MAX_WIDTH, PAGE_THUMB_WIDTH, ThumbnailManager


def _jpeg_bytes(size: tuple[int, int], color: tuple[int, int, int] = (120, 180, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def test_page_cache_folder_hit_and_mtime_invalidation(monkeypatch, tmp_path):
    folder = tmp_path / "manga_folder"
    folder.mkdir()
    (folder / "02.jpg").write_bytes(_jpeg_bytes((100, 100)))
    (folder / "01.jpg").write_bytes(_jpeg_bytes((100, 100)))

    calls = 0
    orig_list = page_cache_mod.list_folder_images

    def counting_list(p: Path):
        nonlocal calls
        calls += 1
        return orig_list(p)

    monkeypatch.setattr(page_cache_mod, "list_folder_images", counting_list)
    cache = PageListCache(max_entries=16)

    first = cache.get_folder_images(folder)
    second = cache.get_folder_images(folder)
    assert [name for name, _ in first] == ["01.jpg", "02.jpg"]
    assert first == second
    assert calls == 1  # 第二次命中快取，不重掃目錄

    # 新增檔案並更新目錄 mtime → 應自動失效重讀
    (folder / "03.jpg").write_bytes(_jpeg_bytes((100, 100)))
    st = folder.stat()
    os.utime(folder, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

    third = cache.get_folder_images(folder)
    assert [name for name, _ in third] == ["01.jpg", "02.jpg", "03.jpg"]
    assert calls == 2


def test_page_cache_archive_hit_invalidation_and_no_handle_lock(monkeypatch, tmp_path):
    archive = tmp_path / "book.cbz"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("page_10.jpg", _jpeg_bytes((80, 100)))
        zf.writestr("page_2.jpg", _jpeg_bytes((80, 100)))

    calls = 0
    orig_list = page_cache_mod.list_archive_images

    def counting_list(p: Path):
        nonlocal calls
        calls += 1
        return orig_list(p)

    monkeypatch.setattr(page_cache_mod, "list_archive_images", counting_list)
    cache = PageListCache(max_entries=16)

    first = cache.get_archive_images(archive)
    second = cache.get_archive_images(archive)
    assert first == ["page_2.jpg", "page_10.jpg"]
    assert second == first
    assert calls == 1

    # 覆寫壓縮檔（新增頁面）→ fingerprint (mtime, size) 改變，應自動失效
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("page_1.jpg", _jpeg_bytes((80, 100)))
        zf.writestr("page_2.jpg", _jpeg_bytes((80, 100)))
        zf.writestr("page_10.jpg", _jpeg_bytes((80, 100)))

    third = cache.get_archive_images(archive)
    assert third == ["page_1.jpg", "page_2.jpg", "page_10.jpg"]
    assert calls == 2

    # Windows 檔案鎖定檢查：讀取後不可常駐檔案句柄，應能立即刪除壓縮檔
    archive.unlink()
    assert not archive.exists()


def test_page_cache_lru_eviction(tmp_path):
    cache = PageListCache(max_entries=2)
    dirs = []
    for i in range(3):
        d = tmp_path / f"m{i}"
        d.mkdir()
        (d / "01.jpg").write_bytes(_jpeg_bytes((50, 50)))
        dirs.append(d)

    cache.get_folder_images(dirs[0])
    cache.get_folder_images(dirs[1])
    # 存取 dirs[0] 使其成為最新，接著加入 dirs[2] 應淘汰 dirs[1]
    cache.get_folder_images(dirs[0])
    cache.get_folder_images(dirs[2])

    assert len(cache._entries) == 2
    cached_paths = {k[1] for k in cache._entries}
    assert str(dirs[0].resolve()) in cached_paths
    assert str(dirs[2].resolve()) in cached_paths
    assert str(dirs[1].resolve()) not in cached_paths


def test_large_jpeg_draft_keeps_exact_p2_dimensions(tmp_path):
    tm = ThumbnailManager(cache_dir=tmp_path / "cache")

    # 2000x3000 超大 JPEG（會觸發 draft()）：頁面縮圖應精準為 200x300，封面應為 400x600
    large_data = _jpeg_bytes((2000, 3000))
    src = tmp_path / "large.jpg"
    src.write_bytes(large_data)

    p_file = tm.generate_page_thumb(src, "m1", 0)
    p_bytes = tm.generate_page_thumb_from_bytes(large_data, "m2", 0)
    c_file = tm.generate(src, "m1")
    c_bytes = tm.generate_from_bytes(large_data, "m2")

    assert p_file and p_bytes and c_file and c_bytes
    with Image.open(p_file) as im1, Image.open(p_bytes) as im2:
        assert im1.size == (PAGE_THUMB_WIDTH, 300)
        assert im2.size == (PAGE_THUMB_WIDTH, 300)
    with Image.open(c_file) as im3, Image.open(c_bytes) as im4:
        assert im3.size == (MAX_WIDTH, 600)
        assert im4.size == (MAX_WIDTH, 600)

    # 細長 JPEG（500x2000，未達 4× 門檻）：不得被 draft 縮得小於 200 寬
    tall_data = _jpeg_bytes((500, 2000))
    p_tall = tm.generate_page_thumb_from_bytes(tall_data, "m_tall", 0)
    assert p_tall is not None
    with Image.open(p_tall) as im_tall:
        assert im_tall.size == (PAGE_THUMB_WIDTH, 800)


def test_generate_page_thumb_from_pil_matches_bytes_pipeline(tmp_path):
    tm = ThumbnailManager(cache_dir=tmp_path / "cache")
    pil_img = Image.new("RGBA", (600, 900), (10, 20, 30, 128))
    p_pil = tm.generate_page_thumb_from_pil(pil_img, "pdf1", 0)
    assert p_pil is not None
    with Image.open(p_pil) as out:
        assert out.mode == "RGB"
        assert out.size == (PAGE_THUMB_WIDTH, 300)


def test_atomic_write_cleans_tmp_on_failure(monkeypatch, tmp_path):
    tm = ThumbnailManager(cache_dir=tmp_path / "cache")

    def boom(src, dst):
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", boom)
    res = tm.generate_page_thumb_from_bytes(_jpeg_bytes((300, 400)), "fail_id", 0)
    assert res is None
    page_dir = tmp_path / "cache" / "page_thumbs"
    assert not list(page_dir.glob("*.tmp"))
    assert not tm.get_page_thumb_cache_path("fail_id", 0).exists()


def test_concurrent_same_page_thumb_singleflight(monkeypatch, tmp_path):
    tm = ThumbnailManager(cache_dir=tmp_path / "cache")
    pc = PageListCache(max_entries=16)
    monkeypatch.setattr(main_mod, "thumbnail_mgr", tm)
    monkeypatch.setattr(main_mod, "page_cache_mgr", pc)

    archive = tmp_path / "single.cbz"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("001.jpg", _jpeg_bytes((1200, 1600)))

    monkeypatch.setattr(
        main_mod,
        "_manga_list",
        [{"id": "sf0001", "name": "single", "type": "archive", "full_path": str(archive)}],
    )

    gen_calls = 0
    orig_gen = tm.generate_page_thumb_from_bytes

    def slow_gen(*args, **kwargs):
        nonlocal gen_calls
        gen_calls += 1
        time.sleep(0.05)
        return orig_gen(*args, **kwargs)

    monkeypatch.setattr(tm, "generate_page_thumb_from_bytes", slow_gen)

    client = TestClient(main_mod.app)

    def fetch_one(_):
        resp = client.get("/api/manga/sf0001/page/0/thumb")
        assert resp.status_code == 200
        with Image.open(io.BytesIO(resp.content)) as im:
            assert im.size == (PAGE_THUMB_WIDTH, 266)
        return resp.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(fetch_one, range(8)))

    assert all(code == 200 for code in results)
    assert gen_calls == 1  # 單鍵鎖確保 8 個併發請求只實際生成一次
    assert len(tm._key_locks) == 0  # 鎖池引用計數歸零後自動回收


def test_concurrent_21_page_preview_zip_and_folder(monkeypatch, tmp_path):
    tm = ThumbnailManager(cache_dir=tmp_path / "cache")
    pc = PageListCache(max_entries=16)
    monkeypatch.setattr(main_mod, "thumbnail_mgr", tm)
    monkeypatch.setattr(main_mod, "page_cache_mgr", pc)

    sample_jpg = _jpeg_bytes((1200, 1800))

    # 1. 21 頁 ZIP 漫畫
    archive = tmp_path / "preview_21.cbz"
    with zipfile.ZipFile(archive, "w") as zf:
        for i in range(21):
            zf.writestr(f"page_{i + 1:03d}.jpg", sample_jpg)

    # 2. 21 頁資料夾漫畫
    folder = tmp_path / "folder_21"
    folder.mkdir()
    for i in range(21):
        (folder / f"page_{i + 1:03d}.jpg").write_bytes(sample_jpg)

    monkeypatch.setattr(
        main_mod,
        "_manga_list",
        [
            {"id": "zip21", "name": "preview_21", "type": "archive", "full_path": str(archive)},
            {"id": "dir21", "name": "folder_21", "type": "folder", "full_path": str(folder)},
        ],
    )

    client = TestClient(main_mod.app)

    for manga_id in ("zip21", "dir21"):
        pages_resp = client.get(f"/api/manga/{manga_id}/pages")
        assert pages_resp.status_code == 200
        assert pages_resp.json()["total_pages"] == 21

        def fetch_thumb(idx: int):
            r = client.get(f"/api/manga/{manga_id}/page/{idx}/thumb")
            assert r.status_code == 200
            with Image.open(io.BytesIO(r.content)) as im:
                assert im.size == (PAGE_THUMB_WIDTH, 300)
            return idx

        with ThreadPoolExecutor(max_workers=6) as pool:
            done = list(pool.map(fetch_thumb, range(21)))
        assert done == list(range(21))

    # 不應殘留任何 .tmp 暫存檔，且 ZIP 應可立即刪除（無檔案鎖定）
    page_dir = tmp_path / "cache" / "page_thumbs"
    assert not list(page_dir.glob("*.tmp"))
    archive.unlink()
    assert not archive.exists()
