"""
資料管理器儲存失敗處理測試（AGENTS.md P3）
==========================================
`save()` 必須回傳 boolean，且呼叫方（API 端點）能依此回應錯誤；
寫入失敗時記憶體狀態必須回滾，不得與磁碟內容不一致。
"""

import builtins

import pytest

import backend.bookmarks as bookmarks_mod
import backend.covers as covers_mod
import backend.settings as settings_mod
from backend.bookmarks import BookmarkManager
from backend.covers import CoverManager
from backend.settings import SettingsManager


def _failing_open(target_file):
    """只對指定檔案及其原子寫入暫存檔拋 OSError，其餘（含 pytest 自身）照常開啟"""

    real_open = builtins.open
    target_path = str(target_file)
    tmp_prefix = f".{target_file.name}."

    def _open(file, *args, **kwargs):
        file_str = str(file)
        if file_str == target_path or (
            tmp_prefix in file_str and file_str.endswith(".tmp")
        ):
            raise OSError("simulated disk full")
        return real_open(file, *args, **kwargs)

    return _open


def _failing_dump(*args, **kwargs):
    """模擬寫入階段（open 成功、json.dump 失敗）的磁碟錯誤"""
    raise OSError("simulated write failure")


# ----------------------------------------------------------------------
# SettingsManager
# ----------------------------------------------------------------------
@pytest.fixture()
def settings_mgr(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")
    return SettingsManager()


def test_settings_save_returns_true_on_success(settings_mgr):
    assert settings_mgr.save() is True


def test_settings_save_returns_false_when_open_fails(settings_mgr, monkeypatch):
    monkeypatch.setattr(builtins, "open", _failing_open(settings_mod.SETTINGS_FILE))

    assert settings_mgr.save() is False
    assert settings_mgr.set("theme", "prism") is False
    assert settings_mgr.set_bulk({"sort": "random"}) is False


def test_settings_save_returns_false_when_dump_fails(settings_mgr, monkeypatch):
    """open 成功但寫入內容時失敗（磁碟滿）也必須回傳 False"""
    monkeypatch.setattr(settings_mod.json, "dump", _failing_dump)

    assert settings_mgr.save() is False


# ----------------------------------------------------------------------
# BookmarkManager
# ----------------------------------------------------------------------
@pytest.fixture()
def bookmark_mgr(tmp_path, monkeypatch):
    monkeypatch.setattr(bookmarks_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(bookmarks_mod, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    return BookmarkManager()


def test_bookmark_add_and_remove_report_success(bookmark_mgr):
    assert bookmark_mgr.add("manga-a") is True
    assert bookmark_mgr.is_bookmarked("manga-a") is True
    assert bookmark_mgr.remove("manga-a") is True
    assert bookmark_mgr.is_bookmarked("manga-a") is False


def test_bookmark_toggle_rolls_back_on_write_failure(bookmark_mgr, monkeypatch):
    monkeypatch.setattr(builtins, "open", _failing_open(bookmarks_mod.BOOKMARKS_FILE))

    assert bookmark_mgr.toggle("manga-a") is None
    # 加入失敗 → 記憶體不得留下已書籤狀態
    assert bookmark_mgr.is_bookmarked("manga-a") is False


def test_bookmark_remove_rolls_back_on_write_failure(bookmark_mgr, monkeypatch):
    assert bookmark_mgr.add("manga-a") is True

    monkeypatch.setattr(builtins, "open", _failing_open(bookmarks_mod.BOOKMARKS_FILE))

    assert bookmark_mgr.remove("manga-a") is False
    # 移除失敗 → 狀態必須還原
    assert bookmark_mgr.is_bookmarked("manga-a") is True


def test_bookmark_toggle_returns_none_when_removing_fails(bookmark_mgr, monkeypatch):
    assert bookmark_mgr.add("manga-a") is True

    monkeypatch.setattr(builtins, "open", _failing_open(bookmarks_mod.BOOKMARKS_FILE))

    assert bookmark_mgr.toggle("manga-a") is None
    assert bookmark_mgr.is_bookmarked("manga-a") is True


# ----------------------------------------------------------------------
# CoverManager
# ----------------------------------------------------------------------
@pytest.fixture()
def cover_mgr(tmp_path, monkeypatch):
    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", tmp_path / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", tmp_path / "custom_covers")
    return CoverManager()


def _make_source_image(tmp_path):
    src = tmp_path / "source.png"
    src.write_bytes(b"fake image bytes")
    return src


def test_cover_set_returns_path_on_success(cover_mgr, tmp_path):
    src = _make_source_image(tmp_path)

    saved = cover_mgr.set_cover("manga-a", src)

    assert saved is not None
    assert saved.exists()
    assert cover_mgr.has_custom_cover("manga-a") is True


def test_cover_set_rolls_back_and_leaves_no_orphan(cover_mgr, tmp_path, monkeypatch):
    src = _make_source_image(tmp_path)
    monkeypatch.setattr(builtins, "open", _failing_open(covers_mod.COVERS_FILE))

    assert cover_mgr.set_cover("manga-a", src) is None
    assert cover_mgr.has_custom_cover("manga-a") is False
    # 暫存檔與目標檔都不得殘留
    assert list((tmp_path / "custom_covers").glob("manga-a.*")) == []


def test_cover_remove_keeps_record_and_file_when_save_fails(
    cover_mgr, tmp_path, monkeypatch
):
    src = _make_source_image(tmp_path)
    saved = cover_mgr.set_cover("manga-a", src)
    assert saved is not None

    monkeypatch.setattr(builtins, "open", _failing_open(covers_mod.COVERS_FILE))

    assert cover_mgr.remove_cover("manga-a") is False
    # 記錄與檔案都必須保留，讓使用者可重試
    assert cover_mgr.has_custom_cover("manga-a") is True
    assert saved.exists()


def test_cover_remove_reports_success(cover_mgr, tmp_path):
    src = _make_source_image(tmp_path)
    saved = cover_mgr.set_cover("manga-a", src)
    assert saved is not None

    assert cover_mgr.remove_cover("manga-a") is True
    assert cover_mgr.has_custom_cover("manga-a") is False
    assert not saved.exists()


def test_cover_remove_unknown_id_is_noop(cover_mgr):
    assert cover_mgr.remove_cover("not-exist") is True
