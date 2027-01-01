"""遞迴子資料夾掃描、混合資料夾、空資料夾忽略與快取升級單元測試"""

import io
import os
import shutil
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import backend.bookmarks as bookmarks_mod
import backend.covers as covers_mod
import backend.main as main_mod
import backend.metadata as metadata_mod
import backend.tags as tags_mod
from backend.bookmarks import BookmarkManager
from backend.covers import CoverManager
from backend.metadata import MetadataManager
from backend.page_cache import PageListCache
from backend.scan_cache import SCAN_CACHE_VERSION, ScanCacheManager
from backend.scanner import MangaScanner
from backend.tags import TagManager
from backend.thumbnail import ThumbnailManager


def _jpg(path: Path, color=(180, 60, 60)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (400, 600), color).save(path, "JPEG", quality=80)


def _cbz(path: Path, count: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for i in range(count):
            buf = io.BytesIO()
            Image.new("RGB", (400, 600), (40, 40 + i * 50, 120)).save(buf, "JPEG")
            zf.writestr(f"{i + 1:03d}.jpg", buf.getvalue())


@pytest.fixture()
def scan_env(tmp_path, monkeypatch):
    """隔離的掃描與 API 環境"""
    cfg = tmp_path / "cfg"
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", cfg / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", cfg / "manga_tags.json")
    thumb = ThumbnailManager(tmp_path / "thumbs")
    cache = ScanCacheManager(tmp_path / "scan_cache.json")
    return {"tmp": tmp_path, "cfg": cfg, "thumb": thumb, "cache": cache}


def test_recursive_categories_mixed_folders_and_empty_dirs_ignored(scan_env):
    """
    驗證：
    1. 多層分類資料夾（純容器）不列為 0 頁漫畫，深層漫畫全部掃出
    2. 混合資料夾（本身含圖片且底下有子作品）同時列為漫畫並繼續往下掃
    3. 完全空資料夾、巢狀空資料夾、僅含非圖片檔資料夾、根目錄零散圖片皆忽略
    4. 不同分類下同名漫畫（第01卷）ID 互不衝突
    """
    root = scan_env["tmp"] / "library"
    root.mkdir()

    # 根目錄直接放的圖片不應讓根目錄本身成為漫畫
    _jpg(root / "wallpaper.jpg")

    # 1. 純分類容器（兩層與三層）
    _jpg(root / "作者A" / "作品1" / "cover.jpg")
    _jpg(root / "作者A" / "作品1" / "002.jpg")
    _cbz(root / "作者A" / "單行本" / "合集.cbz", count=3)

    # 2. 混合資料夾：系列B 本身有圖片，底下同時有子漫畫資料夾與壓縮檔
    _jpg(root / "系列B" / "cover.jpg")
    _jpg(root / "系列B" / "第01卷" / "001.jpg")
    _jpg(root / "系列B" / "第02卷" / "001.jpg")
    _cbz(root / "系列B" / "番外篇.cbz", count=2)

    # 3. 不同父目錄下同名的「第01卷」
    _jpg(root / "系列C" / "第01卷" / "001.jpg")

    # 4. 應被忽略的各種空／非漫畫／系統目錄
    (root / "完全空資料夾").mkdir()
    (root / "巢狀空容器" / "空子目錄").mkdir(parents=True)
    only_txt = root / "只有文字檔"
    only_txt.mkdir()
    (only_txt / "readme.txt").write_text("hello", encoding="utf-8")
    _jpg(root / "作者A" / "@eaDir" / "thumb.jpg")
    _jpg(root / "作者A" / ".hidden" / "001.jpg")

    scanner = MangaScanner(str(root), scan_env["thumb"])
    mlist = scanner.scan()

    by_rel = {m["relative_path"]: m for m in mlist}
    expected_rels = {
        "作者A/作品1",
        "作者A/單行本/合集.cbz",
        "系列B",
        "系列B/第01卷",
        "系列B/第02卷",
        "系列B/番外篇.cbz",
        "系列C/第01卷",
    }
    assert set(by_rel.keys()) == expected_rels

    # 驗證混合資料夾的頁數僅算自身直接圖片，不混入子資料夾圖片
    assert by_rel["系列B"]["file_count"] == 1
    assert by_rel["系列B"]["type"] == "folder"
    assert by_rel["作者A/作品1"]["file_count"] == 2
    assert by_rel["作者A/單行本/合集.cbz"]["file_count"] == 3
    assert by_rel["作者A/單行本/合集.cbz"]["type"] == "archive"

    # 同名子資料夾 ID 各自獨立
    assert by_rel["系列B/第01卷"]["id"] != by_rel["系列C/第01卷"]["id"]
    assert by_rel["系列B/第01卷"]["name"] == "第01卷"
    assert by_rel["系列C/第01卷"]["name"] == "第01卷"


def test_recursive_incremental_scan_nested_add_and_remove(scan_env):
    """子分類與混合資料夾內新增／移除漫畫時，增量掃描只重掃新增項目並清理孤立縮圖"""
    root = scan_env["tmp"] / "lib"
    _jpg(root / "作者A" / "作品1" / "001.jpg")
    _jpg(root / "系列B" / "cover.jpg")
    _jpg(root / "系列B" / "第01卷" / "001.jpg")

    scanner = MangaScanner(str(root), scan_env["thumb"])
    mlist = scanner.scan()
    old_map = {m["relative_path"]: m for m in mlist}
    old_top = scanner.top_level_names
    old_leaf_dirs = scanner.leaf_dirs

    # 在子分類下新增作品、在混合資料夾下新增壓縮檔、移除第01卷
    _jpg(root / "作者A" / "作品2" / "001.jpg")
    _cbz(root / "系列B" / "特典.cbz", count=2)
    removed_id = old_map["系列B/第01卷"]["id"]
    shutil.rmtree(root / "系列B" / "第01卷")

    scanner2 = MangaScanner(str(root), scan_env["thumb"])
    updated = scanner2.scan_incremental(
        mlist,
        old_top,
        previous_leaf_dirs=old_leaf_dirs,
    )
    new_map = {m["relative_path"]: m for m in updated}

    assert set(new_map.keys()) == {
        "作者A/作品1",
        "作者A/作品2",
        "系列B",
        "系列B/特典.cbz",
    }
    # 既有項目保留原 ID 與 mtime
    assert new_map["作者A/作品1"]["id"] == old_map["作者A/作品1"]["id"]
    assert new_map["系列B"]["id"] == old_map["系列B"]["id"]
    # 被移除的子漫畫縮圖已被 clean_orphans 清除
    assert not scan_env["thumb"].get_cache_path(removed_id).exists()
    # 新增項目的縮圖已產生
    assert scan_env["thumb"].get_cache_path(new_map["作者A/作品2"]["id"]).exists()
    assert scan_env["thumb"].get_cache_path(new_map["系列B/特典.cbz"]["id"]).exists()


def test_legacy_v1_cache_auto_upgrades_to_recursive_scan(scan_env, monkeypatch):
    """舊版 v1 快取（將分類資料夾記成 0 頁漫畫）升級啟動時必須自動走完整遞迴重掃"""
    root = scan_env["tmp"] / "lib"
    _jpg(root / "作者A" / "作品1" / "001.jpg")
    _jpg(root / "作者A" / "作品2" / "001.jpg")

    monkeypatch.setattr(main_mod, "scan_cache_mgr", scan_env["cache"])
    monkeypatch.setattr(main_mod, "thumbnail_mgr", scan_env["thumb"])

    root_str = str(root.resolve())
    # 寫入模擬舊版 v1 快取（無 cache_version，僅頂層 0 頁分類資料夾）
    scan_env["cache"]._data["roots"][root_str] = {
        "saved_at": "2026-01-01T00:00:00+00:00",
        "top_level": ["作者A"],
        "manga_list": [
            {
                "id": MangaScanner.make_id(Path("作者A")),
                "name": "作者A",
                "relative_path": "作者A",
                "full_path": str(root / "作者A"),
                "has_cover": False,
                "file_count": 0,
                "type": "folder",
            }
        ],
    }
    scan_env["cache"].save()

    restored = main_mod._restore_manga_list_for_root(root_str)
    rels = {m["relative_path"] for m in restored}
    assert rels == {"作者A/作品1", "作者A/作品2"}
    # 快取已升級為最新版本
    saved = scan_env["cache"].get(root_str)
    assert saved is not None and saved.get("cache_version") == SCAN_CACHE_VERSION


def test_max_scan_depth_limit(scan_env):
    """超過 MAX_SCAN_DEPTH 的超深子目錄不應無限深入"""
    root = scan_env["tmp"] / "deep"
    _jpg(root / "d1" / "d2" / "ok" / "001.jpg")
    _jpg(root / "d1" / "d2" / "d3" / "too_deep" / "001.jpg")

    folders, archives, pdfs = MangaScanner.collect_manga_entries(root, max_depth=3)
    rels = {str(p.relative_to(root.resolve())).replace("\\", "/") for p in folders}
    assert "d1/d2/ok" in rels
    assert "d1/d2/d3/too_deep" not in rels
    assert archives == [] and pdfs == []


def test_leaf_dir_mtime_shortcut_skips_unchanged_leaf_scandir(scan_env, monkeypatch):
    """未變動且超過緩衝期的葉目錄在快取驗證時應直接略過 os.scandir()"""
    root = scan_env["tmp"] / "flat_lib"
    for i in range(5):
        _jpg(root / f"漫畫_{i}" / "001.jpg")

    # 將葉目錄 mtime 調舊 60 秒，脫離 2 秒 racy 緩衝視窗
    past = time.time() - 60
    for i in range(5):
        d = root / f"漫畫_{i}"
        os.utime(d, (past, past))

    scanner = MangaScanner(str(root), scan_env["thumb"])
    mlist = scanner.scan()
    scan_env["cache"].store(
        str(root.resolve()),
        scanner.top_level_names,
        mlist,
        leaf_dirs=scanner.leaf_dirs,
    )

    scandir_targets: list[Path] = []
    real_scandir = os.scandir

    def spy_scandir(path):
        scandir_targets.append(Path(path).resolve())
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", spy_scandir)

    restored = scan_env["cache"].restore_manga_list(str(root.resolve()))
    assert restored is not None and len(restored) == 5
    # 單層未變更書庫只應對根目錄執行 1 次 scandir，5 個葉目錄全數略過
    assert scandir_targets == [root.resolve()]


def test_mixed_folder_rename_and_delete_cascade_children(scan_env, monkeypatch):
    """混合資料夾重新命名與刪除時，應同步遷移／清理底下子漫畫的路徑、ID 與關聯資料"""
    cfg = scan_env["cfg"]
    monkeypatch.setattr(bookmarks_mod, "BOOKMARKS_FILE", cfg / "bookmarks.json")
    monkeypatch.setattr(covers_mod, "COVERS_FILE", cfg / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", cfg / "custom_covers")
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", cfg / "metadata.json")

    bm = BookmarkManager()
    cm = CoverManager()
    tm = TagManager()
    mm = MetadataManager()
    pc = PageListCache()

    monkeypatch.setattr(main_mod, "bookmark_mgr", bm)
    monkeypatch.setattr(main_mod, "cover_mgr", cm)
    monkeypatch.setattr(main_mod, "tag_mgr", tm)
    monkeypatch.setattr(main_mod, "metadata_mgr", mm)
    monkeypatch.setattr(main_mod, "thumbnail_mgr", scan_env["thumb"])
    monkeypatch.setattr(main_mod, "scan_cache_mgr", scan_env["cache"])
    monkeypatch.setattr(main_mod, "page_cache_mgr", pc)
    monkeypatch.delenv("SCVIEWER_READ_ONLY", raising=False)
    monkeypatch.delenv("SCVIEWER_AUTH_PASS", raising=False)

    root = scan_env["tmp"] / "mixed_api"
    _jpg(root / "系列舊名" / "cover.jpg")
    _jpg(root / "系列舊名" / "第01卷" / "001.jpg")
    _jpg(root / "獨立作品" / "001.jpg")

    scanner = MangaScanner(str(root), scan_env["thumb"], cover_manager=cm, tag_manager=tm)
    mlist = scanner.scan()
    monkeypatch.setattr(main_mod, "_current_root", str(root.resolve()))
    monkeypatch.setattr(main_mod, "_manga_list", mlist)

    parent_item = next(m for m in mlist if m["relative_path"] == "系列舊名")
    child_item = next(m for m in mlist if m["relative_path"] == "系列舊名/第01卷")
    child_old_id = child_item["id"]
    assert bm.add(child_old_id) is True
    assert mm.set_summary(child_old_id, "第一卷簡介") is True

    client = TestClient(main_mod.app)

    # 1. 重新命名混合父資料夾：子漫畫的 relative_path、full_path、ID 與書籤／簡介必須一併遷移
    r_ren = client.put(
        f"/api/manga/{parent_item['id']}/rename",
        json={"new_name": "系列新名"},
    )
    assert r_ren.status_code == 200
    child_after = next(m for m in main_mod._manga_list if m["name"] == "第01卷")
    assert child_after["relative_path"] == "系列新名/第01卷"
    assert Path(child_after["full_path"]).is_dir()
    assert child_after["id"] == MangaScanner.make_id(Path("系列新名/第01卷"))
    assert bm.is_bookmarked(child_after["id"]) is True
    assert bm.is_bookmarked(child_old_id) is False
    assert mm.get_summary(child_after["id"]) == "第一卷簡介"

    # 2. 刪除混合父資料夾：子漫畫必須一併從記憶體清單與關聯資料移除，不可殘留幽靈項
    parent_new_id = r_ren.json()["manga"]["id"]
    r_del = client.delete(f"/api/manga/{parent_new_id}")
    assert r_del.status_code == 200
    assert [m["relative_path"] for m in main_mod._manga_list] == ["獨立作品"]
    assert bm.is_bookmarked(child_after["id"]) is False
    assert mm.get_summary(child_after["id"]) == ""
