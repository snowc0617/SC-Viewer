"""
P1 效能優化與防護單元測試
========================
涵蓋：
1. 頁面縮圖 LRU 淘汰（高／低水位、清理殘留 .tmp、節流觸摸 mtime）
2. 頁面縮圖跨重啟持久化下的來源 mtime 新鮮度驗證（ZIP 替換與資料夾換圖自動重算）
3. 掃描器單次 os.scandir() 合併找封面與計數（零 folder.glob()）
4. Map-Reduce 多執行緒冷掃描：結果順序確定、無重複自動標籤、tag_definitions.json 僅寫入一次、失敗回滾
"""

import io
import os
import time
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from backend import main as main_mod
from backend import tags as tags_mod
from backend.page_cache import PageListCache
from backend.scanner import MangaScanner
from backend.tags import TagManager
from backend.thumbnail import ThumbnailManager


def _make_jpg(color: tuple[int, int, int], size: tuple[int, int] = (300, 400)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_prune_page_thumbs_lru_watermarks_and_tmp_cleanup(tmp_path):
    tm = ThumbnailManager(cache_dir=tmp_path / "cache")
    page_dir = tm.page_thumb_dir

    # 建立 4 個頁面縮圖（每個 1000 bytes）+ 1 個異常殘留 .tmp
    now = time.time()
    files = []
    for idx, age_sec in enumerate([400, 300, 200, 100]):
        p = page_dir / f"m_{idx}.jpg"
        p.write_bytes(b"x" * 1000)
        os.utime(p, (now - age_sec, now - age_sec))
        files.append(p)
    stray_tmp = page_dir / ".m_0.jpg.123.tmp"
    stray_tmp.write_bytes(b"y" * 200)

    # 未超過高水位（5000 bytes）：不刪有效縮圖，但會順手清掉 .tmp
    removed, freed = tm.prune_page_thumbs(max_bytes=5000, target_bytes=3000)
    assert removed == 1 and freed == 200
    assert not stray_tmp.exists()
    assert all(p.exists() for p in files)

    # 超過高水位（3500 bytes），清到低水位（2000 bytes）：應依 mtime 刪掉最舊的 2 個
    removed2, freed2 = tm.prune_page_thumbs(max_bytes=3500, target_bytes=2000)
    assert removed2 == 2 and freed2 == 2000
    assert not files[0].exists() and not files[1].exists()
    assert files[2].exists() and files[3].exists()


def test_touch_page_thumb_throttles_mtime_updates(tmp_path):
    tm = ThumbnailManager(cache_dir=tmp_path / "cache")
    p = tm.page_thumb_dir / "m_0.jpg"
    p.write_bytes(b"abc")

    # 剛建立的檔案未達間隔 → 不觸發 utime
    assert tm.touch_page_thumb(p, min_interval_sec=3600) is False

    # 把 mtime 調舊 2 小時 → 應觸發 utime 更新至目前時間
    old = time.time() - 7200
    os.utime(p, (old, old))
    assert tm.touch_page_thumb(p, min_interval_sec=3600) is True
    assert time.time() - p.stat().st_mtime < 10


def test_page_thumb_regenerates_when_source_modified(monkeypatch, tmp_path):
    tm = ThumbnailManager(cache_dir=tmp_path / "cache")
    pc = PageListCache(max_entries=16)
    monkeypatch.setattr(main_mod, "thumbnail_mgr", tm)
    monkeypatch.setattr(main_mod, "page_cache_mgr", pc)

    # 1. ZIP 來源：先放純紅頁，之後替換為純藍頁
    archive = tmp_path / "book.cbz"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("001.jpg", _make_jpg((230, 20, 20)))

    # 2. 資料夾來源：先放純紅頁，之後原地覆蓋為純綠頁
    folder = tmp_path / "dir_book"
    folder.mkdir()
    page0 = folder / "001.jpg"
    page0.write_bytes(_make_jpg((230, 20, 20)))

    monkeypatch.setattr(
        main_mod,
        "_manga_list",
        [
            {"id": "z_fresh", "name": "book", "type": "archive", "full_path": str(archive)},
            {"id": "f_fresh", "name": "dir_book", "type": "folder", "full_path": str(folder)},
        ],
    )

    client = TestClient(main_mod.app)

    # 首次請求應為紅色主導
    r_z1 = client.get("/api/manga/z_fresh/page/0/thumb")
    r_f1 = client.get("/api/manga/f_fresh/page/0/thumb")
    assert r_z1.status_code == 200 and r_f1.status_code == 200
    with Image.open(io.BytesIO(r_z1.content)) as im:
        r, g, b = im.getpixel((50, 50))
        assert r > 180 and b < 80

    # 外部替換 ZIP 與資料夾圖片並把 mtime 推後 5 秒 → 快取應自動判定過期並重算
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("001.jpg", _make_jpg((20, 30, 230)))
    future = time.time() + 5
    os.utime(archive, (future, future))

    page0.write_bytes(_make_jpg((20, 220, 30)))
    os.utime(page0, (future, future))

    r_z2 = client.get("/api/manga/z_fresh/page/0/thumb")
    r_f2 = client.get("/api/manga/f_fresh/page/0/thumb")
    assert r_z2.status_code == 200 and r_f2.status_code == 200
    with Image.open(io.BytesIO(r_z2.content)) as im:
        r, g, b = im.getpixel((50, 50))
        assert b > 180 and r < 80
    with Image.open(io.BytesIO(r_f2.content)) as im:
        r, g, b = im.getpixel((50, 50))
        assert g > 170 and r < 80


def test_single_scandir_finds_cover_and_counts_without_glob(monkeypatch, tmp_path):
    folder = tmp_path / "big_folder"
    folder.mkdir()
    img_bytes = _make_jpg((100, 100, 100), (200, 200))
    for i in range(25):
        (folder / f"page_{i:03d}.jpg").write_bytes(img_bytes)
    (folder / "cover.jpg").write_bytes(img_bytes)
    (folder / "note.txt").write_text("ignored", encoding="utf-8")

    # 禁用 Path.glob，確保完全不走原本 8 次 glob 路徑
    def forbid_glob(*args, **kwargs):
        raise AssertionError("不應再呼叫 Path.glob() 計算圖片數量")

    monkeypatch.setattr(Path, "glob", forbid_glob)

    cover, count = MangaScanner._inspect_folder_images(folder)
    assert cover is not None and cover.name == "cover.jpg"
    assert count == 26


def test_parallel_scan_deterministic_order_and_single_tag_def_write(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg"
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", cfg / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", cfg / "manga_tags.json")

    tm = ThumbnailManager(cache_dir=tmp_path / "thumbs")
    tag_mgr = TagManager()

    # 建立 8 個資料夾 + 2 個 ZIP（共 10 項，遠高於並行門檻），共用 [共通作者] 與獨立標籤
    root = tmp_path / "library"
    root.mkdir()
    sample = _make_jpg((150, 120, 90), (500, 700))
    for i in range(8):
        d = root / f"[共通作者] 作品_{i:02d} [標籤{i}]"
        d.mkdir()
        (d / "001.jpg").write_bytes(sample)
    for i in range(2):
        z = root / f"[共通作者] 壓縮_{i:02d}.cbz"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("001.jpg", sample)

    def_writes = 0
    orig_save_defs = tag_mgr._save_definitions

    def counting_save_defs():
        nonlocal def_writes
        def_writes += 1
        return orig_save_defs()

    monkeypatch.setattr(tag_mgr, "_save_definitions", counting_save_defs)

    progress_events = []
    scanner = MangaScanner(str(root), tm, tag_manager=tag_mgr)
    result = scanner.scan(
        progress_callback=lambda cur, tot, name: progress_events.append((cur, tot, name))
    )

    assert len(result) == 10
    # 順序必須嚴格依照資料夾排序後接壓縮檔排序（確定性，不受多執行緒完成順序影響）
    folder_names = [m["name"] for m in result if m["type"] == "folder"]
    archive_names = [m["name"] for m in result if m["type"] == "archive"]
    assert folder_names == sorted(folder_names, key=str.lower)
    assert archive_names == sorted(archive_names, key=str.lower)

    # 9 個不重複自動標籤（1 個共通 + 8 個獨立），不可重複建立，且只寫盤 1 次
    auto_names = [t["name"] for t in tag_mgr.get_all_definitions() if t.get("is_auto")]
    assert len(auto_names) == 9
    assert len(set(auto_names)) == 9
    assert def_writes == 1

    # 進度起迄必為 (0, 10, "") 與 (10, 10, "")
    assert progress_events[0] == (0, 10, "")
    assert progress_events[-1] == (10, 10, "")


def test_tag_manager_batch_save_definitions_rollback_on_failure(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg"
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", cfg / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", cfg / "manga_tags.json")

    tag_mgr = TagManager()
    assert tag_mgr.add_definition("既有標籤") is not None

    tid = tag_mgr.batch_ensure_auto_definition("臨時自動標籤")
    assert tid is not None
    assert len(tag_mgr.get_all_definitions()) == 2

    # 模擬寫盤失敗 → 應回滾本次批次新增的自動標籤，保留既有標籤
    monkeypatch.setattr(tag_mgr, "_save_definitions", lambda: False)
    assert tag_mgr.save_definitions() is False
    names = [t["name"] for t in tag_mgr.get_all_definitions()]
    assert names == ["既有標籤"]
