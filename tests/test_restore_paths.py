"""根目錄三階段恢復路徑測試（backend/main.py _restore_manga_list_for_root）"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from PIL import Image

import backend.main as main_mod
import backend.tags as tags_mod
from backend.scan_cache import ScanCacheManager
from backend.thumbnail import ThumbnailManager


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """隔離環境：標籤檔、縮圖快取、scan_cache 全部指向暫存目錄"""
    cfg = tmp_path / "cfg"
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", cfg / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", cfg / "manga_tags.json")
    monkeypatch.setattr(main_mod, "scan_cache_mgr", ScanCacheManager(tmp_path / "scan_cache.json"))
    monkeypatch.setattr(main_mod, "thumbnail_mgr", ThumbnailManager(tmp_path / "thumbs"))
    return tmp_path


def _jpg(path: Path, color=(200, 30, 30)):
    Image.new("RGB", (800, 600), color).save(path, "JPEG", quality=80)


def _make_lib(root: Path) -> Path:
    root.mkdir()
    (a := root / "漫畫A").mkdir()
    _jpg(a / "cover.jpg")
    return root


def test_first_call_full_scan_then_cache_restore(env):
    root = _make_lib(env / "lib")
    root_str = str(root)

    # 第一次呼叫（無快取）→ 完整掃描
    mlist = main_mod._restore_manga_list_for_root(root_str)
    assert len(mlist) == 1
    first_id = mlist[0]["id"]

    # 第二次呼叫（快取有效）→ 直接恢復，且不重新生成縮圖
    cache_path = main_mod.thumbnail_mgr.get_cache_path(first_id)
    old_mtime = cache_path.stat().st_mtime
    mlist2 = main_mod._restore_manga_list_for_root(root_str)
    assert len(mlist2) == 1
    assert mlist2[0]["id"] == first_id
    assert cache_path.stat().st_mtime == old_mtime  # 縮圖未被重新生成


def test_restore_falls_back_to_incremental_when_top_level_changed(env):
    root = _make_lib(env / "lib")
    root_str = str(root)

    mlist = main_mod._restore_manga_list_for_root(root_str)
    first_id = mlist[0]["id"]

    # 新增一部漫畫 → 應走增量掃描（既有項目 ID 不變）
    (b := root / "漫畫B").mkdir()
    _jpg(b / "001.jpg")

    mlist2 = main_mod._restore_manga_list_for_root(root_str)
    assert len(mlist2) == 2
    assert first_id in {m["id"] for m in mlist2}


def test_restore_invalidates_cache_and_full_rescans(env):
    root = _make_lib(env / "lib")
    root_str = str(root)

    main_mod._restore_manga_list_for_root(root_str)

    # 清除快取檔 → 下一次必須完整重掃（且縮圖會重新生成）
    main_mod.scan_cache_mgr.cache_file.unlink()
    main_mod.scan_cache_mgr.load()

    mlist = main_mod._restore_manga_list_for_root(root_str)
    assert len(mlist) == 1
    assert main_mod.scan_cache_mgr.get(root_str) is not None  # 重掃後重新儲存
