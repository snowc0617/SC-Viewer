"""
本地資料完整重置功能測試（POST /api/app/reset 與各管理器 reset()）
=================================================================
驗證：
1. 各管理器 reset() 正確恢復初始狀態，寫入失敗時必須回滾並回傳 False（AGENTS.md P3）。
2. POST /api/app/reset 清除縮圖、頁面縮圖、自訂封面、書籤、標籤、掃描快取、
   日誌、個人化設定與記憶體清單。
3. 使用者的漫畫資料夾與漫畫檔案（資料夾／壓縮檔／PDF）完全不被刪除或修改。
4. 掃描進行中呼叫重置會被拒絕（409 Conflict）。
"""

import asyncio
import builtins
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

import backend.bookmarks as bookmarks_mod
import backend.covers as covers_mod
import backend.main as main_mod
import backend.metadata as metadata_mod
import backend.scan_cache as scan_cache_mod
import backend.scrapers.ehtag_dict as ehtag_dict_mod
import backend.settings as settings_mod
import backend.tags as tags_mod
from backend.bookmarks import BookmarkManager
from backend.covers import CoverManager
from backend.metadata import MetadataManager
from backend.scan_cache import ScanCacheManager
from backend.scrapers.manager import ScrapeManager
from backend.settings import DEFAULT_SETTINGS, SettingsManager
from backend.tags import TagManager
from backend.thumbnail import ThumbnailManager


def _failing_open(target_file: Path):
    """僅對指定檔案及其原子寫入暫存檔拋出 OSError"""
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


# ----------------------------------------------------------------------
# 各管理器 reset() 單元測試（含寫入失敗回滾）
# ----------------------------------------------------------------------
def test_settings_reset_and_rollback(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")

    mgr = SettingsManager()
    assert mgr.set_bulk({"theme": "prism", "per_page": 60, "root_folder": "D:/manga"}) is True

    # 寫入失敗必須回滾
    monkeypatch.setattr(builtins, "open", _failing_open(settings_mod.SETTINGS_FILE))
    assert mgr.reset() is False
    assert mgr.get("theme") == "prism"
    assert mgr.get("root_folder") == "D:/manga"

    # 恢復可寫入後成功重置
    monkeypatch.undo()
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")
    assert mgr.reset() is True
    assert mgr.get_all() == DEFAULT_SETTINGS


def test_bookmarks_reset_and_rollback(tmp_path, monkeypatch):
    monkeypatch.setattr(bookmarks_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(bookmarks_mod, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")

    mgr = BookmarkManager()
    assert mgr.add("m1") is True
    assert mgr.add("m2") is True

    monkeypatch.setattr(builtins, "open", _failing_open(bookmarks_mod.BOOKMARKS_FILE))
    assert mgr.reset() is False
    assert mgr.get_all() == {"m1", "m2"}

    monkeypatch.undo()
    monkeypatch.setattr(bookmarks_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(bookmarks_mod, "BOOKMARKS_FILE", tmp_path / "bookmarks.json")
    assert mgr.reset() is True
    assert mgr.get_all() == set()


def test_covers_reset_removes_images_and_rolls_back_on_failure(tmp_path, monkeypatch):
    config_dir = tmp_path / "user_config"
    covers_dir = tmp_path / ".thumb_cache" / "custom_covers"
    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", config_dir / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", covers_dir)

    src_img = tmp_path / "sample.jpg"
    src_img.write_bytes(b"\xff\xd8\xff\xd9")

    mgr = CoverManager()
    saved = mgr.set_cover("manga123", src_img)
    assert saved is not None and saved.exists()

    # 寫入失敗時必須回滾且保留原圖
    monkeypatch.setattr(builtins, "open", _failing_open(covers_mod.COVERS_FILE))
    assert mgr.reset() is False
    assert mgr.has_custom_cover("manga123") is True
    assert saved.exists()

    # 成功重置後對應表與圖片檔皆被清除
    monkeypatch.undo()
    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", config_dir / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", covers_dir)
    assert mgr.reset() is True
    assert mgr.has_custom_cover("manga123") is False
    assert list(covers_dir.iterdir()) == []


def test_tags_reset_and_rollback(tmp_path, monkeypatch):
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", tmp_path / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", tmp_path / "manga_tags.json")

    mgr = TagManager()
    tag = mgr.add_definition("最愛", "#ff0000")
    assert tag is not None
    assert mgr.set_manga_tags("manga1", [tag["id"]]) is True

    # 模擬 mappings 寫入失敗 → 兩者皆需回滾
    monkeypatch.setattr(builtins, "open", _failing_open(tags_mod.MANGA_TAGS_FILE))
    assert mgr.reset() is False
    assert len(mgr.get_all_definitions()) == 1
    assert mgr.get_manga_tags("manga1") == [tag["id"]]

    # 恢復寫入後成功重置
    monkeypatch.undo()
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", tmp_path / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", tmp_path / "manga_tags.json")
    assert mgr.reset() is True
    assert mgr.get_all_definitions() == []
    assert mgr.get_all_manga_ids_with_tags() == set()


def test_scan_cache_reset_and_rollback(tmp_path, monkeypatch):
    cache_file = tmp_path / "scan_cache.json"
    mgr = ScanCacheManager(cache_file=cache_file)
    assert mgr.store("D:/manga", ["A"], [{"id": "1", "name": "A"}]) is True

    monkeypatch.setattr(builtins, "open", _failing_open(cache_file))
    assert mgr.reset() is False
    assert mgr.get("D:/manga") is not None

    monkeypatch.undo()
    assert mgr.reset() is True
    assert mgr.get("D:/manga") is None


# ----------------------------------------------------------------------
# POST /api/app/reset 端點整合測試
# ----------------------------------------------------------------------
def test_api_app_reset_clears_local_resources_and_preserves_manga(tmp_path, monkeypatch):
    # 1. 建立獨立的 user_config / .thumb_cache / 使用者漫畫目錄
    config_dir = tmp_path / "user_config"
    cache_dir = tmp_path / ".thumb_cache"
    custom_covers_dir = cache_dir / "custom_covers"
    page_thumbs_dir = cache_dir / "page_thumbs"
    manga_root = tmp_path / "my_manga_library"

    # 使用者的漫畫檔案（絕對不能被刪除或修改）
    manga_dir = manga_root / "作品A"
    manga_dir.mkdir(parents=True)
    manga_page = manga_dir / "001.jpg"
    manga_page.write_bytes(b"ORIGINAL_MANGA_IMAGE_BYTES")
    manga_cbz = manga_root / "作品B.cbz"
    manga_cbz.write_bytes(b"ORIGINAL_CBZ_BYTES")

    # 隔離所有模組路徑與全域實例
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", config_dir / "settings.json")
    monkeypatch.setattr(bookmarks_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(bookmarks_mod, "BOOKMARKS_FILE", config_dir / "bookmarks.json")
    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", config_dir / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", custom_covers_dir)
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", config_dir / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", config_dir / "manga_tags.json")
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", config_dir / "metadata.json")
    monkeypatch.setattr(ehtag_dict_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(ehtag_dict_mod, "EHTAG_DICT_FILE", config_dir / "ehtag_dict.json")
    monkeypatch.setattr(scan_cache_mod, "SCAN_CACHE_FILE", config_dir / "scan_cache.json")

    settings_mgr = SettingsManager()
    bookmark_mgr = BookmarkManager()
    cover_mgr = CoverManager()
    tag_mgr = TagManager()
    metadata_mgr = MetadataManager()
    thumb_mgr = ThumbnailManager(cache_dir=cache_dir)
    scan_cache_mgr = ScanCacheManager(cache_file=config_dir / "scan_cache.json")
    scrape_mgr = ScrapeManager(settings_mgr, metadata_mgr, tag_mgr)

    monkeypatch.setattr(main_mod, "settings_mgr", settings_mgr)
    monkeypatch.setattr(main_mod, "bookmark_mgr", bookmark_mgr)
    monkeypatch.setattr(main_mod, "cover_mgr", cover_mgr)
    monkeypatch.setattr(main_mod, "tag_mgr", tag_mgr)
    monkeypatch.setattr(main_mod, "metadata_mgr", metadata_mgr)
    monkeypatch.setattr(main_mod, "thumbnail_mgr", thumb_mgr)
    monkeypatch.setattr(main_mod, "scan_cache_mgr", scan_cache_mgr)
    monkeypatch.setattr(main_mod, "scrape_mgr", scrape_mgr)
    monkeypatch.setattr(main_mod.logging_setup, "clear_log", lambda: True)

    # 寫入各類個人化資料與快取
    settings_mgr.set_bulk({"theme": "obsidian", "per_page": 40, "root_folder": str(manga_root)})
    bookmark_mgr.add("id_a")
    tag = tag_mgr.add_definition("精選", "#10b981")
    tag_mgr.set_manga_tags("id_a", [tag["id"]])
    metadata_mgr.set_summary("id_a", "測試重置的簡介")
    scan_cache_mgr.store(str(manga_root), ["作品A", "作品B.cbz"], [{"id": "id_a", "name": "作品A"}])

    src_cover = tmp_path / "custom.jpg"
    src_cover.write_bytes(b"CUSTOM_COVER_DATA")
    cover_mgr.set_cover("id_a", src_cover)

    (cache_dir / "id_a.jpg").write_bytes(b"THUMB_DATA")
    page_thumbs_dir.mkdir(parents=True, exist_ok=True)
    (page_thumbs_dir / "id_a_0.jpg").write_bytes(b"PAGE_THUMB_DATA")

    monkeypatch.setattr(main_mod, "_manga_list", [{"id": "id_a", "name": "作品A"}])
    monkeypatch.setattr(main_mod, "_current_root", str(manga_root))
    main_mod._scan_state.value = main_mod._ScanState.IDLE

    # 2. 執行重置
    resp = asyncio.run(main_mod.reset_app())

    assert resp["success"] is True
    assert resp["removed_cache_files"] >= 3  # id_a.jpg + page_thumbs + custom cover
    assert resp["settings"] == DEFAULT_SETTINGS

    # 3. 驗證所有本地資料已清空/重設
    assert settings_mgr.get_all() == DEFAULT_SETTINGS
    assert bookmark_mgr.get_all() == set()
    assert cover_mgr.has_custom_cover("id_a") is False
    assert tag_mgr.get_all_definitions() == []
    assert tag_mgr.get_all_manga_ids_with_tags() == set()
    assert metadata_mgr.get_summary("id_a") == ""
    assert scan_cache_mgr.get(str(manga_root)) is None
    assert main_mod._manga_list == []
    assert main_mod._current_root is None
    assert not (cache_dir / "id_a.jpg").exists()
    assert not page_thumbs_dir.exists()
    assert list(custom_covers_dir.iterdir()) == []

    # 驗證磁碟 JSON 檔內容一致
    saved_settings = json.loads((config_dir / "settings.json").read_text(encoding="utf-8"))
    assert saved_settings["root_folder"] is None
    assert saved_settings["theme"] == "dark"

    # 4. 關鍵斷言：使用者的漫畫資料夾與檔案完好無損
    assert manga_dir.is_dir()
    assert manga_page.exists()
    assert manga_page.read_bytes() == b"ORIGINAL_MANGA_IMAGE_BYTES"
    assert manga_cbz.exists()
    assert manga_cbz.read_bytes() == b"ORIGINAL_CBZ_BYTES"


def test_api_app_reset_rejected_while_scanning(monkeypatch):
    main_mod._scan_state.value = main_mod._ScanState.SCANNING
    try:
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(main_mod.reset_app())
        assert exc_info.value.status_code == 409
    finally:
        main_mod._scan_state.value = main_mod._ScanState.IDLE
