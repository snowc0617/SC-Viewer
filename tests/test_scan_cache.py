"""掃描清單快取模組單元測試（backend/scan_cache.py）"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from backend.scan_cache import MAX_ROOTS, ScanCacheManager
from backend.scanner import MangaScanner


@pytest.fixture()
def cache_file(tmp_path):
    return tmp_path / "scan_cache.json"


@pytest.fixture()
def library(tmp_path):
    """測試用漫畫庫：2 個含圖片資料夾 + 1 個壓縮檔 + 1 個空資料夾 + 1 個無關檔案 + 1 個隱藏資料夾"""
    root = tmp_path / "library"
    root.mkdir()
    (a := root / "漫畫A").mkdir()
    (a / "001.jpg").write_bytes(b"fake-jpg")
    (b := root / "漫畫B").mkdir()
    (b / "001.jpg").write_bytes(b"fake-jpg")
    (root / "空資料夾").mkdir()        # 空資料夾不應進入快取清單
    (root / "系列C.cbz").touch()
    (root / "readme.txt").touch()     # 非漫畫檔案不應進入快取清單
    (root / ".hidden").mkdir()
    ((root / ".hidden") / "001.jpg").write_bytes(b"fake-jpg")
    return root


def _entry_relpaths(root: Path) -> tuple[list[str], dict[str, int]]:
    """以與掃描器相同的遞迴規則取得漫畫項目相對路徑與葉目錄 mtime"""
    return MangaScanner.collect_entry_relpaths(root)


def _store(root: Path, cache_file: Path, manga_list) -> ScanCacheManager:
    mgr = ScanCacheManager(cache_file)
    names, leaf_dirs = _entry_relpaths(root)
    mgr.store(str(root), names, manga_list, leaf_dirs=leaf_dirs)
    return mgr


def test_store_and_get(cache_file, library):
    mgr = ScanCacheManager(cache_file)
    root = str(library)
    mgr.store(root, ["漫畫A", "漫畫B", "系列C.cbz"], [{"id": "x", "name": "漫畫A"}])
    saved = mgr.get(root)
    assert saved is not None
    assert saved["top_level"] == ["漫畫A", "漫畫B", "系列C.cbz"]  # 依 code point 排序
    assert saved["manga_list"] == [{"id": "x", "name": "漫畫A"}]


def test_top_level_excludes_non_manga_and_hidden(cache_file, library):
    names, _ = _entry_relpaths(library)
    assert set(names) == {"漫畫A", "漫畫B", "系列C.cbz"}
    assert "空資料夾" not in names
    assert "readme.txt" not in names
    assert ".hidden" not in names


def test_restore_valid_when_unchanged(cache_file, library):
    mgr = _store(library, cache_file, [{"id": "a", "name": "漫畫A"}])
    restored = mgr.restore_manga_list(str(library))
    assert restored == [{"id": "a", "name": "漫畫A"}]


def test_restore_none_when_new_item_added(cache_file, library):
    mgr = _store(library, cache_file, [{"id": "a", "name": "漫畫A"}])
    new_dir = library / "新漫畫"
    new_dir.mkdir()
    (new_dir / "001.jpg").write_bytes(b"fake-jpg")
    assert mgr.restore_manga_list(str(library)) is None


def test_restore_none_when_nested_item_added(cache_file, library):
    """子分類資料夾底下新增漫畫時，快取必須失效"""
    cat = library / "作者分類"
    book1 = cat / "作品1"
    book1.mkdir(parents=True)
    (book1 / "001.jpg").write_bytes(b"fake-jpg")

    mgr = _store(library, cache_file, [{"id": "a", "name": "作品1"}])
    assert mgr.restore_manga_list(str(library)) is not None

    book2 = cat / "作品2"
    book2.mkdir()
    (book2 / "001.jpg").write_bytes(b"fake-jpg")
    assert mgr.restore_manga_list(str(library)) is None


def test_restore_none_for_legacy_v1_cache(cache_file, library):
    """舊版未含 cache_version 的快取應視為無效，確保升級後自動觸發遞迴重掃"""
    mgr = _store(library, cache_file, [{"id": "a", "name": "漫畫A"}])
    mgr._data["roots"][str(library)].pop("cache_version", None)
    mgr.save()
    assert mgr.restore_manga_list(str(library)) is None


def test_restore_none_when_item_removed(cache_file, library):
    mgr = _store(library, cache_file, [{"id": "a", "name": "漫畫A"}])
    (library / "系列C.cbz").unlink()
    assert mgr.restore_manga_list(str(library)) is None


def test_restore_none_when_root_missing(cache_file, library):
    mgr = _store(library, cache_file, [{"id": "a", "name": "漫畫A"}])
    import shutil
    shutil.rmtree(library)
    assert mgr.restore_manga_list(str(library)) is None


def test_restore_returns_deep_copy(cache_file, library):
    original = [{"id": "a", "name": "漫畫A", "auto_tags": ["tag1"]}]
    mgr = _store(library, cache_file, original)
    restored = mgr.restore_manga_list(str(library))
    restored[0]["name"] = "被修改"
    # 再次恢復應仍為原始資料（快取未被污染）
    again = mgr.restore_manga_list(str(library))
    assert again[0]["name"] == "漫畫A"


def test_store_prunes_old_roots(cache_file, tmp_path):
    mgr = ScanCacheManager(cache_file)
    for i in range(MAX_ROOTS + 2):
        root = tmp_path / f"root_{i}"
        root.mkdir()
        mgr.store(str(root), [], [])
    roots = mgr._data["roots"]
    assert len(roots) == MAX_ROOTS


def test_remove(cache_file, library):
    mgr = _store(library, cache_file, [{"id": "a", "name": "漫畫A"}])
    assert mgr.get(str(library)) is not None
    assert mgr.remove(str(library)) is True
    assert mgr.get(str(library)) is None


def test_corrupted_cache_file_falls_back_to_empty(cache_file):
    cache_file.write_text("{broken json", encoding="utf-8")
    mgr = ScanCacheManager(cache_file)
    assert mgr._data == {"roots": {}}
