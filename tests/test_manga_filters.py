"""漫畫篩選 API 測試（tag_mode OR/AND、file_type、no_cover_only 與標籤漫畫數統計）"""

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import backend.main as main_mod


class _StubTagManager:
    def __init__(self, definitions, mappings):
        self._definitions = definitions
        self._mappings = mappings

    def get_all_definitions(self):
        return list(self._definitions)

    def get_manga_tags(self, manga_id):
        return list(self._mappings.get(manga_id, []))


class _StubBookmarkManager:
    def __init__(self, ids=None):
        self._ids = set(ids or [])

    def get_all(self):
        return set(self._ids)

    def is_bookmarked(self, manga_id):
        return manga_id in self._ids


@pytest.fixture
def sample_library(monkeypatch):
    manga_list = [
        {
            "id": "m1",
            "name": "Alpha Folder",
            "is_archive": False,
            "is_pdf": False,
            "has_cover": True,
            "file_count": 20,
            "date_modified": "2026-01-01",
        },
        {
            "id": "m2",
            "name": "Beta Archive",
            "is_archive": True,
            "is_pdf": False,
            "has_cover": False,
            "file_count": 15,
            "date_modified": "2026-01-02",
        },
        {
            "id": "m3",
            "name": "Gamma PDF",
            "is_archive": False,
            "is_pdf": True,
            "has_cover": True,
            "file_count": 30,
            "date_modified": "2026-01-03",
        },
        {
            "id": "m4",
            "name": "Delta Folder NoCover",
            "is_archive": False,
            "is_pdf": False,
            "has_cover": False,
            "file_count": 5,
            "date_modified": "2026-01-04",
        },
    ]
    defs = [
        {"id": "t1", "name": "奇幻", "color": "#6366f1", "is_auto": False},
        {"id": "t2", "name": "作者A", "color": "#6366f1", "is_auto": True},
        {"id": "t3", "name": "空標籤", "color": "#6366f1", "is_auto": False},
    ]
    mappings = {
        "m1": ["t1", "t2"],
        "m2": ["t1"],
        "m3": ["t2"],
    }

    monkeypatch.setattr(main_mod, "_manga_list", manga_list)
    monkeypatch.setattr(main_mod, "tag_mgr", _StubTagManager(defs, mappings))
    monkeypatch.setattr(main_mod, "bookmark_mgr", _StubBookmarkManager({"m1", "m3"}))
    monkeypatch.setattr(main_mod._scan_state, "value", main_mod._ScanState.IDLE)
    return defs


def _call_list_manga(**kwargs):
    defaults = dict(
        page=1,
        per_page=28,
        search="",
        sort="name",
        order="asc",
        random_seed=None,
        bookmarked_only=False,
        tag_ids="",
        tag_mode="or",
        file_type="",
        no_cover_only=False,
    )
    defaults.update(kwargs)
    return asyncio.run(main_mod.list_manga(**defaults))


def test_tag_filter_or_and_modes(sample_library):
    res_or = _call_list_manga(tag_ids="t1,t2", tag_mode="or")
    assert [m["id"] for m in res_or["items"]] == ["m1", "m2", "m3"]

    res_and = _call_list_manga(tag_ids="t1,t2", tag_mode="and")
    assert [m["id"] for m in res_and["items"]] == ["m1"]


def test_file_type_filter(sample_library):
    res_folder = _call_list_manga(file_type="folder")
    assert [m["id"] for m in res_folder["items"]] == ["m1", "m4"]

    res_archive = _call_list_manga(file_type="archive")
    assert [m["id"] for m in res_archive["items"]] == ["m2"]

    res_pdf = _call_list_manga(file_type="pdf")
    assert [m["id"] for m in res_pdf["items"]] == ["m3"]


def test_no_cover_only_and_combined_filters(sample_library):
    res_no_cover = _call_list_manga(no_cover_only=True)
    assert [m["id"] for m in res_no_cover["items"]] == ["m2", "m4"]

    res_combined = _call_list_manga(file_type="archive", no_cover_only=True, tag_ids="t1")
    assert [m["id"] for m in res_combined["items"]] == ["m2"]


def test_tag_definitions_include_counts_without_mutating(sample_library):
    res = asyncio.run(main_mod.get_tag_definitions())
    by_id = {t["id"]: t for t in res["tags"]}
    assert by_id["t1"]["count"] == 2
    assert by_id["t2"]["count"] == 2
    assert by_id["t3"]["count"] == 0
    # 確保原始定義未被原地加入 count 欄位
    for raw in sample_library:
        assert "count" not in raw
