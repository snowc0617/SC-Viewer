"""
測試「從漫畫內頁挑選封面」（CoverManager.set_cover_bytes 與 POST /api/manga/{id}/cover-from-page）。
"""

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from backend import covers as covers_mod
from backend import main as main_mod
from backend.covers import CoverManager
from backend.thumbnail import ThumbnailManager


def _make_png_bytes(color: tuple[int, int, int], size: tuple[int, int] = (120, 160)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _setup_isolated_env(monkeypatch, tmp_path: Path):
    cfg_dir = tmp_path / "user_config"
    covers_dir = tmp_path / "custom_covers"
    thumbs_dir = tmp_path / "thumbs"
    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", cfg_dir / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", covers_dir)

    cm = CoverManager()
    tm = ThumbnailManager(cache_dir=thumbs_dir)
    monkeypatch.setattr(main_mod, "cover_mgr", cm)
    monkeypatch.setattr(main_mod, "thumbnail_mgr", tm)
    return cm, tm


def test_cover_manager_set_cover_bytes_and_rollback(monkeypatch, tmp_path):
    cm, _ = _setup_isolated_env(monkeypatch, tmp_path)

    saved = cm.set_cover_bytes("abc123", _make_png_bytes((200, 50, 50)), ".png")
    assert saved is not None and saved.is_file()
    assert cm.has_custom_cover("abc123")

    # 模擬寫入失敗：應回滾記憶體狀態且不留下 .tmp 孤兒檔
    monkeypatch.setattr(cm, "save", lambda: False)
    failed = cm.set_cover_bytes("abc123", _make_png_bytes((10, 200, 10)), ".jpg")
    assert failed is None
    assert cm.get_cover_path("abc123") == saved
    assert not list((tmp_path / "custom_covers").glob("*.tmp"))


def test_cover_from_page_folder_and_archive(monkeypatch, tmp_path):
    cm, tm = _setup_isolated_env(monkeypatch, tmp_path)

    # 1. 建立實體資料夾漫畫（兩頁不同顏色）
    folder = tmp_path / "folder_manga"
    folder.mkdir()
    (folder / "01.png").write_bytes(_make_png_bytes((255, 0, 0)))
    (folder / "02.png").write_bytes(_make_png_bytes((0, 0, 255)))

    # 2. 建立 ZIP 壓縮檔漫畫（兩頁不同顏色）
    archive = tmp_path / "archive_manga.cbz"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("001.png", _make_png_bytes((0, 255, 0)))
        zf.writestr("002.png", _make_png_bytes((255, 255, 0)))

    manga_list = [
        {
            "id": "folder000001",
            "name": "folder_manga",
            "type": "folder",
            "full_path": str(folder),
            "has_cover": True,
            "is_custom_cover": False,
        },
        {
            "id": "archive00002",
            "name": "archive_manga",
            "type": "archive",
            "full_path": str(archive),
            "has_cover": True,
            "is_custom_cover": False,
        },
    ]
    monkeypatch.setattr(main_mod, "_manga_list", manga_list)

    client = TestClient(main_mod.app)

    # 資料夾漫畫選第 2 頁（index=1）
    r1 = client.post("/api/manga/folder000001/cover-from-page", json={"page_index": 1})
    assert r1.status_code == 200
    assert r1.json()["success"] is True
    assert manga_list[0]["is_custom_cover"] is True
    assert cm.has_custom_cover("folder000001")
    assert tm.get_cache_path("folder000001").is_file()

    # 壓縮檔漫畫選第 2 頁（index=1，不解壓至硬碟）
    r2 = client.post("/api/manga/archive00002/cover-from-page", json={"page_index": 1})
    assert r2.status_code == 200
    assert r2.json()["success"] is True
    assert manga_list[1]["is_custom_cover"] is True
    assert cm.has_custom_cover("archive00002")
    assert tm.get_cache_path("archive00002").is_file()

    # 頁碼超界 → 404
    r3 = client.post("/api/manga/archive00002/cover-from-page", json={"page_index": 99})
    assert r3.status_code == 404

    # 負頁碼 → Pydantic 422
    r4 = client.post("/api/manga/archive00002/cover-from-page", json={"page_index": -1})
    assert r4.status_code == 422

    # 漫畫不存在 → 404
    r5 = client.post("/api/manga/not_exist_id/cover-from-page", json={"page_index": 0})
    assert r5.status_code == 404
