"""
MetadataManager 單元測試
========================
驗證：
- 基本讀取、設定簡介、批次寫入、空簡介清理
- save() 回傳 bool，寫盤失敗時回滾記憶體狀態（AGENTS.md P3）
- migrate()（漫畫改名後遷移 ID）與 remove()（刪除漫畫清理）
- reset() 與寫盤失敗回滾
"""

import builtins
from pathlib import Path

import pytest

import backend.metadata as metadata_mod
from backend.metadata import MetadataManager


def _failing_open(target_file: Path):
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


@pytest.fixture()
def meta_mgr(tmp_path, monkeypatch):
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", tmp_path / "metadata.json")
    return MetadataManager()


def test_get_empty_and_set_summary(meta_mgr):
    empty = meta_mgr.get("unknown")
    assert empty["summary"] == ""
    assert meta_mgr.is_scraped("unknown") is False

    assert meta_mgr.set_summary("m1", "  這是一本精彩的同人誌  ") is True
    rec = meta_mgr.get("m1")
    assert rec["summary"] == "這是一本精彩的同人誌"
    assert rec["source"] == "manual"
    assert meta_mgr.get_summary("m1") == "這是一本精彩的同人誌"

    # 清空純手動簡介且無其他欄位時保留 source 或整筆清理，確認 summary 為空
    assert meta_mgr.set_summary("m1", "   ") is True
    assert meta_mgr.get_summary("m1") == ""


def test_set_summary_rolls_back_on_write_failure(meta_mgr, monkeypatch):
    assert meta_mgr.set_summary("m1", "原始簡介") is True

    monkeypatch.setattr(builtins, "open", _failing_open(metadata_mod.METADATA_FILE))
    assert meta_mgr.set_summary("m1", "寫入會失敗的新簡介") is False
    assert meta_mgr.get_summary("m1") == "原始簡介"


def test_set_metadata_mark_scraped_and_persistence(tmp_path, monkeypatch):
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", tmp_path / "metadata.json")

    mgr = MetadataManager()
    assert mgr.set_metadata(
        "m2",
        {
            "summary": "DLsite 簡介",
            "source": "dlsite",
            "source_id": "RJ01234567",
            "source_url": "https://www.dlsite.com/maniax/work/=/product_id/RJ01234567.html",
        },
        mark_scraped=True,
    ) is True
    assert mgr.is_scraped("m2") is True

    # 重新實例化驗證磁碟持久化
    reloaded = MetadataManager()
    rec = reloaded.get("m2")
    assert rec["summary"] == "DLsite 簡介"
    assert rec["source"] == "dlsite"
    assert rec["source_id"] == "RJ01234567"
    assert reloaded.is_scraped("m2") is True


def test_migrate_and_remove_with_rollback(meta_mgr, monkeypatch):
    assert meta_mgr.set_metadata("old_id", {"summary": "舊簡介", "source": "dlsite"}, mark_scraped=True) is True

    # migrate 失敗時保留舊 ID
    monkeypatch.setattr(builtins, "open", _failing_open(metadata_mod.METADATA_FILE))
    assert meta_mgr.migrate("old_id", "new_id") is False
    assert meta_mgr.get_summary("old_id") == "舊簡介"
    assert meta_mgr.get_summary("new_id") == ""

    # 恢復寫入後成功 migrate
    monkeypatch.undo()
    assert meta_mgr.migrate("old_id", "new_id") is True
    assert meta_mgr.get_summary("old_id") == ""
    assert meta_mgr.get_summary("new_id") == "舊簡介"

    # remove 失敗回滾
    monkeypatch.setattr(builtins, "open", _failing_open(metadata_mod.METADATA_FILE))
    assert meta_mgr.remove("new_id") is False
    assert meta_mgr.get_summary("new_id") == "舊簡介"

    # 恢復寫入後成功 remove
    monkeypatch.undo()
    assert meta_mgr.remove("new_id") is True
    assert meta_mgr.get_summary("new_id") == ""


def test_reset_and_rollback(meta_mgr, monkeypatch):
    assert meta_mgr.set_summary("m1", "測試簡介") is True

    monkeypatch.setattr(builtins, "open", _failing_open(metadata_mod.METADATA_FILE))
    assert meta_mgr.reset() is False
    assert meta_mgr.get_summary("m1") == "測試簡介"

    monkeypatch.undo()
    assert meta_mgr.reset() is True
    assert meta_mgr.get_summary("m1") == ""
