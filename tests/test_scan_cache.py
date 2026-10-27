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
    """測試用漫畫庫：2 個資料夾 + 1 個壓縮檔 + 1 個無關檔案 + 1 個隱藏資料夾"""
    root = tmp_path / "library"
    root.mkdir()
    (root / "漫畫A").mkdir()
    (root / "漫畫B").mkdir()
    (root / "系列C.cbz").touch()
    (root / "readme.txt").touch()   # 非漫畫檔案不應進入頂層清單
    (root / ".hidden").mkdir()
    return root


def _top_level_names(root: Path) -> list[str]:
    """以與掃描器相同的規則取得頂層項目名稱"""
    subdirs, archives, pdfs = MangaScanner.collect_root_entries(root)
    return [p.name for p in (subdirs + archives + pdfs)]


def _store(root: Path, cache_file: Path, manga_list) -> ScanCacheManager:
    mgr = ScanCacheManager(cache_file)
    mgr.store(str(root), _top_level_names(root), manga_list)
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
    names = _top_level_names(library)
    assert set(names) == {"漫畫A", "漫畫B", "系列C.cbz"}
    assert "readme.txt" not in names
    assert ".hidden" not in names


def test_restore_valid_when_unchanged(cache_file, library):
    mgr = _store(library, cache_file, [{"id": "a", "name": "漫畫A"}])
    restored = mgr.restore_manga_list(str(library))
    assert restored == [{"id": "a", "name": "漫畫A"}]


def test_restore_none_when_new_item_added(cache_file, library):
    mgr = _store(library, cache_file, [{"id": "a", "name": "漫畫A"}])
    (library / "新漫畫").mkdir()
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
