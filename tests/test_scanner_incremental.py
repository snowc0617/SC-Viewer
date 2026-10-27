"""掃描器增量掃描單元測試（backend/scanner.py scan_incremental）"""

import io
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from PIL import Image

import backend.tags as tags_mod
from backend.scanner import MangaScanner
from backend.thumbnail import ThumbnailManager


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """隔離的掃描環境：標籤檔與縮圖快取全部指向暫存目錄"""
    cfg = tmp_path / "cfg"
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", cfg / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", cfg / "manga_tags.json")
    thumb = ThumbnailManager(tmp_path / "thumbs")
    return {"thumb": thumb}


def _jpg(path: Path, color=(200, 30, 30)):
    Image.new("RGB", (800, 600), color).save(path, "JPEG", quality=80)


def _zip(path: Path, count=2):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for i in range(count):
            buf = io.BytesIO()
            Image.new("RGB", (600, 800), (30, 30 + i * 40, 30)).save(buf, "JPEG")
            zf.writestr(f"p{i + 1}.jpg", buf.getvalue())


def _make_lib(tmp_path: Path) -> Path:
    root = tmp_path / "lib"
    root.mkdir()
    (a := root / "漫畫A").mkdir()
    (b := root / "漫畫B").mkdir()
    _jpg(a / "cover.jpg")
    _jpg(b / "001.jpg")
    _zip(root / "系列C.cbz")
    return root


def _full_scan(env, root: Path):
    scanner = MangaScanner(str(root), env["thumb"])
    mlist = scanner.scan()
    return scanner, mlist


def test_incremental_adds_new_item(env, tmp_path):
    root = _make_lib(tmp_path)
    scanner, mlist = _full_scan(env, root)
    old_ids = {m["id"] for m in mlist}
    old_top = scanner.top_level_names

    # 新增一個資料夾與一個壓縮檔
    (d := root / "漫畫D").mkdir()
    _jpg(d / "cover.jpg")
    _zip(root / "系列E.cbz")

    scanner2 = MangaScanner(str(root), env["thumb"])
    updated = scanner2.scan_incremental(mlist, old_top)

    assert len(updated) == 5
    assert old_ids <= {m["id"] for m in updated}          # 原有項目保留（ID 不變）
    assert "漫畫D" in {m["name"] for m in updated}
    assert any(m["name"] == "系列E" and m["type"] == "archive" for m in updated)
    # 新增項目的縮圖已生成
    new_ids = {m["id"] for m in updated} - old_ids
    assert all(env["thumb"].get_cache_path(i).exists() for i in new_ids)


def test_incremental_removes_deleted_item(env, tmp_path):
    root = _make_lib(tmp_path)
    scanner, mlist = _full_scan(env, root)
    old_top = scanner.top_level_names
    removed = next(m for m in mlist if m["name"] == "漫畫B")
    removed_cache = env["thumb"].get_cache_path(removed["id"])

    # 刪除一個資料夾
    import shutil
    shutil.rmtree(root / "漫畫B")

    scanner2 = MangaScanner(str(root), env["thumb"])
    updated = scanner2.scan_incremental(mlist, old_top)

    assert len(updated) == 2
    assert all(m["name"] != "漫畫B" for m in updated)
    # 被移除項目的縮圖會被 clean_orphans 清除
    assert not removed_cache.exists()


def test_incremental_reuses_unchanged_metadata(env, tmp_path):
    root = _make_lib(tmp_path)
    scanner, mlist = _full_scan(env, root)
    old_top = scanner.top_level_names
    original_a = next(m for m in mlist if m["name"] == "漫畫A")

    # 頂層無變更但快取被判定無效時（模擬），增量掃描應沿用原資料
    scanner2 = MangaScanner(str(root), env["thumb"])
    updated = scanner2.scan_incremental(mlist, [x for x in old_top if x != "不存在的名字"])
    new_a = next(m for m in updated if m["name"] == "漫畫A")
    assert new_a["id"] == original_a["id"]
    assert new_a["source_mtime"] == original_a["source_mtime"]
    assert new_a["file_count"] == original_a["file_count"]


def test_incremental_all_removed_returns_empty(env, tmp_path):
    root = _make_lib(tmp_path)
    scanner, mlist = _full_scan(env, root)
    old_top = scanner.top_level_names

    import shutil
    for child in root.iterdir():
        shutil.rmtree(child) if child.is_dir() else child.unlink()

    scanner2 = MangaScanner(str(root), env["thumb"])
    updated = scanner2.scan_incremental(mlist, old_top)
    assert updated == []


def test_incremental_applies_auto_tags(env, tmp_path):
    root = tmp_path / "lib"
    root.mkdir()
    (d := root / "[作者A] 新作 [無修正]").mkdir()
    _jpg(d / "cover.jpg")

    scanner = MangaScanner(str(root), env["thumb"])
    mlist = scanner.scan()
    old_top = scanner.top_level_names

    # 新增另一部帶自動標籤的漫畫 → 標記應寫入（批次路徑）
    (e := root / "[作者B] 續作").mkdir()
    _jpg(e / "cover.jpg")
    scanner2 = MangaScanner(str(root), env["thumb"])
    updated = scanner2.scan_incremental(mlist, old_top)

    new_manga = next(m for m in updated if m["name"].startswith("[作者B]"))
    assert new_manga["auto_tags"] == ["作者B"]
    assert tags_mod.MANGA_TAGS_FILE.exists()
    import json
    data = json.loads(tags_mod.MANGA_TAGS_FILE.read_text(encoding="utf-8"))
    assert new_manga["id"] in data.get("mappings", {})
