"""重複漫畫偵測模組與 /api/manga duplicates_only 篩選整合測試"""

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.duplicates import (
    extract_duplicate_features,
    find_and_sort_duplicates,
    find_duplicate_groups,
)
import backend.main as main_mod


def _make_manga(
    manga_id: str,
    name: str,
    *,
    is_archive: bool = False,
    is_pdf: bool = False,
    has_cover: bool = True,
    file_count: int = 20,
    date_modified: str = "2026-01-01",
) -> dict:
    return {
        "id": manga_id,
        "name": name,
        "is_archive": is_archive,
        "is_pdf": is_pdf,
        "has_cover": has_cover,
        "file_count": file_count,
        "date_modified": date_modified,
    }


class _StubTagManager:
    def __init__(self, mappings=None):
        self._mappings = mappings or {}

    def get_manga_tags(self, manga_id):
        return list(self._mappings.get(manga_id, []))


class _StubBookmarkManager:
    def __init__(self, ids=None):
        self._ids = set(ids or [])

    def get_all(self):
        return set(self._ids)

    def is_bookmarked(self, manga_id):
        return manga_id in self._ids


# ------------------------------------------------------------------
# 純邏輯偵測測試（backend/duplicates.py）
# ------------------------------------------------------------------
def test_detect_same_dlsite_code():
    items = [
        _make_manga("a", "[RJ01234567] 魔法少女の休日"),
        _make_manga("b", "(C103) [社團A] 完全不同的中文譯名 [RJ01234567] [中国翻訳]"),
        _make_manga("c", "[RJ99999999] 無關作品"),
    ]
    groups = find_duplicate_groups(items)
    assert len(groups) == 1
    assert groups[0].reason == "dlsite"
    assert {m["id"] for m in groups[0].items} == {"a", "b"}


def test_detect_same_title_with_different_noise_and_formats():
    items = [
        _make_manga("a", "(C103) [社團X (作者Y)] 秘密の放課後 (原神) [中国翻訳]"),
        _make_manga("b", "[社團X] 秘密の放課後 [無修正] [DL版].cbz", is_archive=True),
        _make_manga("c", "[其他作者] 完全無關的作品"),
    ]
    groups = find_duplicate_groups(items)
    assert len(groups) == 1
    assert groups[0].reason == "exact_title"
    assert {m["id"] for m in groups[0].items} == {"a", "b"}


def test_detect_bilingual_and_leading_translation_prefix():
    items = [
        _make_manga("a", "我的秘密生活 [漢化組A] (C105) [社團X (作者Y)] 秘密の放課後 (原創) [中国翻訳]"),
        _make_manga("b", "(C105) [社團X (作者Y)] 秘密の放課後"),
        _make_manga("c", "[漢化組B] 我的秘密生活 [無修正]"),
        _make_manga("d", "其他作品｜Another Story"),
    ]
    groups = find_duplicate_groups(items)
    assert len(groups) == 1
    assert groups[0].reason == "exact_title"
    assert {m["id"] for m in groups[0].items} == {"a", "b", "c"}


def test_detect_same_episode_different_notation():
    items = [
        _make_manga("a", "[漢化組A] 異世界冒險譚 第2話"),
        _make_manga("b", "[漢化組B] 異世界冒險譚 2 [DL版]"),
        _make_manga("c", "[漢化組B] 異世界冒險譚 Vol.2 [無修正]"),
    ]
    groups = find_duplicate_groups(items)
    assert len(groups) == 1
    assert {m["id"] for m in groups[0].items} == {"a", "b", "c"}


def test_do_not_false_positive_different_episodes_or_specials():
    items = [
        _make_manga("ep1", "[作者A] 青春戀愛物語 第1話"),
        _make_manga("ep2", "[作者A] 青春戀愛物語 第2話"),
        _make_manga("ep3", "[作者A] 青春戀愛物語 3"),
        _make_manga("vol_none", "[作者A] 青春戀愛物語"),
        _make_manga("range13", "[作者A] 青春戀愛物語 1-3"),
        _make_manga("extra", "[作者A] 青春戀愛物語 番外編"),
        _make_manga("comp", "[作者A] 青春戀愛物語 総集編"),
        _make_manga("part_a", "[作者B] 雙人旅行 前編"),
        _make_manga("part_b", "[作者B] 雙人旅行 後編"),
    ]
    groups = find_duplicate_groups(items)
    assert groups == []


def test_detect_high_similarity_title():
    items = [
        _make_manga("a", "[作者A] 魔法少女と秘密の図書館"),
        _make_manga("b", "[作者A] 魔法少女と秘密の図書館改"),
        _make_manga("c", "[作者C] 完全不同的長篇故事標題"),
    ]
    groups = find_duplicate_groups(items)
    assert len(groups) == 1
    assert groups[0].reason == "similar_title"
    assert {m["id"] for m in groups[0].items} == {"a", "b"}


def test_short_title_with_different_authors_not_merged():
    items = [
        _make_manga("a", "[作者甲] 夏休み"),
        _make_manga("b", "[作者乙] 夏休み"),
    ]
    groups = find_duplicate_groups(items)
    assert groups == []


def test_fuzzy_different_authors_not_merged():
    items = [
        _make_manga("a", "[作者甲] 星空的約束物語"),
        _make_manga("b", "[作者乙] 星空的約束物語改"),
    ]
    groups = find_duplicate_groups(items)
    assert groups == []


def test_dlsite_same_code_different_explicit_volumes_not_merged():
    items = [
        _make_manga("a", "[RJ01234567] 自拆長篇 Vol.1"),
        _make_manga("b", "[RJ01234567] 自拆長篇 Vol.2"),
    ]
    groups = find_duplicate_groups(items)
    assert groups == []


def test_sort_keeps_group_members_adjacent_and_does_not_mutate_input():
    raw_items = [
        _make_manga("g1_b", "[Z漢化組] 作品甲 [無修正]", date_modified="2026-01-05", file_count=10),
        _make_manga("solo", "獨一無二的作品", date_modified="2026-01-03", file_count=99),
        _make_manga("g1_a", "[A社團] 作品甲", date_modified="2026-01-01", file_count=20),
        _make_manga("g2_a", "[B社團] [RJ00112233] 作品乙", date_modified="2026-01-04", file_count=30),
        _make_manga("g2_b", "[Y漢化組] [RJ00112233] 別名乙", date_modified="2026-01-02", file_count=40),
    ]

    flat, group_count = find_and_sort_duplicates(raw_items, sort="name", order="asc")
    assert group_count == 2
    assert len(flat) == 4
    # 確認同組相鄰且編號連貫
    assert [m["duplicate_group"] for m in flat] == [1, 1, 2, 2]
    assert {flat[0]["id"], flat[1]["id"]} == {"g1_a", "g1_b"}
    assert {flat[2]["id"], flat[3]["id"]} == {"g2_a", "g2_b"}
    assert flat[0]["duplicate_group_size"] == 2
    assert flat[2]["duplicate_reason"] == "dlsite"

    # 確保不原地污染原始 dict
    for orig in raw_items:
        assert "duplicate_group" not in orig
        assert "duplicate_reason" not in orig


def test_extract_features_handles_empty_input():
    feat = extract_duplicate_features("")
    assert feat.dlsite_code is None
    assert feat.core_norm == ""
    assert feat.segment_norms == ()


def test_normal_words_ending_with_direction_kanji_not_misread_as_episode():
    # 「放課後」「途中」「世界一」等詞尾漢字不應被誤判為序號
    feat = extract_duplicate_features("[社團] 秘密の放課後")
    assert feat.episode_key == ""
    assert "放" in feat.core_norm and ("後" in feat.core_norm or "后" in feat.core_norm)


# ------------------------------------------------------------------
# API 整合測試（GET /api/manga?duplicates_only=true）
# ------------------------------------------------------------------
def test_api_list_manga_duplicates_only(monkeypatch):
    manga_list = [
        _make_manga("m1", "[漢化A] 星空下的少女", is_archive=False, file_count=24, date_modified="2026-01-01"),
        _make_manga("m2", "[漢化B] 星空下的少女 [無修正]", is_archive=True, file_count=25, date_modified="2026-01-02"),
        _make_manga("m3", "[作者Z] 獨立作品", is_archive=False, file_count=12, date_modified="2026-01-03"),
        _make_manga("m4", "[RJ123456] 同編號作品A", is_archive=True, file_count=40, date_modified="2026-01-04"),
        _make_manga("m5", "[RJ123456] 同編號作品B", is_archive=True, file_count=41, date_modified="2026-01-05"),
    ]
    monkeypatch.setattr(main_mod, "_manga_list", manga_list)
    monkeypatch.setattr(main_mod, "tag_mgr", _StubTagManager())
    monkeypatch.setattr(main_mod, "bookmark_mgr", _StubBookmarkManager({"m1"}))
    monkeypatch.setattr(main_mod._scan_state, "value", main_mod._ScanState.IDLE)

    res = asyncio.run(
        main_mod.list_manga(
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
            duplicates_only=True,
        )
    )
    assert res["total"] == 4
    assert res["duplicate_groups"] == 2
    assert [m["duplicate_group"] for m in res["items"]] == [1, 1, 2, 2]
    assert {m["id"] for m in res["items"]} == {"m1", "m2", "m4", "m5"}
    # 搭配檔案類型過濾：僅在壓縮檔之間找重複（m1 是資料夾，故只剩 m4+m5 一組）
    res_archive = asyncio.run(
        main_mod.list_manga(
            page=1,
            per_page=28,
            search="",
            sort="name",
            order="asc",
            random_seed=None,
            bookmarked_only=False,
            tag_ids="",
            tag_mode="or",
            file_type="archive",
            no_cover_only=False,
            duplicates_only=True,
        )
    )
    assert res_archive["total"] == 2
    assert res_archive["duplicate_groups"] == 1
    assert {m["id"] for m in res_archive["items"]} == {"m4", "m5"}

    # 原全域 _manga_list 未被加上 duplicate_group 欄位
    for raw in manga_list:
        assert "duplicate_group" not in raw
