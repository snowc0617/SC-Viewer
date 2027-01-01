"""
中繼資料與同人誌刮削 REST API 整合測試
======================================
使用 FastAPI TestClient 驗證：
- GET / PUT /api/manga/{id}/metadata（簡介讀寫）
- GET /api/manga?search=... 同步搜尋漫畫名稱與簡介
- PUT /api/settings 驗證 scraper_proxy / scraper_sources / scraper_delay_sec
- POST /api/scraper/search 與 POST /api/scraper/apply/{id}
- POST /api/scraper/batch/start, GET status, POST cancel
- GET /api/scraper/image-proxy 白名單防 SSRF
- 重新命名漫畫時遷移簡介、刪除漫畫時清除簡介
"""

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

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
from backend.settings import SettingsManager
from backend.tags import TagManager
from backend.thumbnail import ThumbnailManager


@pytest.fixture()
def api_env(tmp_path, monkeypatch):
    config_dir = tmp_path / "user_config"
    cache_dir = tmp_path / ".thumb_cache"
    manga_root = tmp_path / "library"
    m1_dir = manga_root / "[社團] 星光同人誌"
    m1_dir.mkdir(parents=True)
    (m1_dir / "ComicInfo.xml").write_text(
        "<ComicInfo><Summary>本地星光物語簡介</Summary><Tags>純愛, 學園</Tags></ComicInfo>",
        encoding="utf-8",
    )
    (m1_dir / "001.jpg").write_bytes(b"\xff\xd8\xff\xd9")

    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", config_dir / "settings.json")
    monkeypatch.setattr(bookmarks_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(bookmarks_mod, "BOOKMARKS_FILE", config_dir / "bookmarks.json")
    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", config_dir / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", config_dir / "custom_covers")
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
    meta_mgr = MetadataManager()
    thumb_mgr = ThumbnailManager(cache_dir=cache_dir)
    scan_cache_mgr = ScanCacheManager(cache_file=config_dir / "scan_cache.json")
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)

    monkeypatch.setattr(main_mod, "settings_mgr", settings_mgr)
    monkeypatch.setattr(main_mod, "bookmark_mgr", bookmark_mgr)
    monkeypatch.setattr(main_mod, "cover_mgr", cover_mgr)
    monkeypatch.setattr(main_mod, "tag_mgr", tag_mgr)
    monkeypatch.setattr(main_mod, "metadata_mgr", meta_mgr)
    monkeypatch.setattr(main_mod, "thumbnail_mgr", thumb_mgr)
    monkeypatch.setattr(main_mod, "scan_cache_mgr", scan_cache_mgr)
    monkeypatch.setattr(main_mod, "scrape_mgr", scrape_mgr)
    monkeypatch.setattr(main_mod, "_current_root", str(manga_root))
    monkeypatch.setattr(
        main_mod,
        "_manga_list",
        [
            {
                "id": "m1_id_123456",
                "name": "[社團] 星光同人誌",
                "relative_path": "[社團] 星光同人誌",
                "full_path": str(m1_dir),
                "cover_path": str(m1_dir / "001.jpg"),
                "has_cover": True,
                "is_custom_cover": False,
                "file_count": 1,
                "date_modified": "2026-12-29T00:00:00",
                "type": "folder",
                "auto_tags": [],
            }
        ],
    )
    main_mod._scan_state.value = main_mod._ScanState.IDLE

    client = TestClient(main_mod.app)
    return {
        "client": client,
        "meta_mgr": meta_mgr,
        "tag_mgr": tag_mgr,
        "scrape_mgr": scrape_mgr,
        "manga_root": manga_root,
    }


def test_metadata_crud_and_search_integration(api_env):
    client = api_env["client"]

    # 初始簡介為空
    r = client.get("/api/manga/m1_id_123456/metadata")
    assert r.status_code == 200
    assert r.json()["metadata"]["summary"] == ""

    # 手動儲存簡介
    r2 = client.put(
        "/api/manga/m1_id_123456/metadata",
        json={"summary": "在魔導學園發生的奇幻冒險"},
    )
    assert r2.status_code == 200
    assert r2.json()["metadata"]["summary"] == "在魔導學園發生的奇幻冒險"

    # 主搜尋框可透過簡介關鍵字檢索到該漫畫
    search_resp = client.get("/api/manga", params={"search": "魔導學園"})
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] == 1
    assert search_resp.json()["items"][0]["id"] == "m1_id_123456"


def test_scraper_single_search_and_apply_api(api_env):
    client = api_env["client"]

    r = client.post(
        "/api/scraper/search",
        json={"manga_id": "m1_id_123456", "sources": ["local"]},
    )
    assert r.status_code == 200
    data = r.json()
    assert len(data["candidates"]) == 1
    cand = data["candidates"][0]
    assert cand["summary"] == "本地星光物語簡介"

    apply_resp = client.post(
        "/api/scraper/apply/m1_id_123456",
        json={
            "summary": cand["summary"],
            "tags": cand["tags"],
            "apply_summary": True,
            "apply_tags": True,
            "tag_mode": "append",
            "source": cand["source"],
            "source_id": cand["source_id"],
        },
    )
    assert apply_resp.status_code == 200
    body = apply_resp.json()
    assert body["metadata"]["summary"] == "本地星光物語簡介"
    assert sorted(t["name"] for t in body["tags"]) == ["學園", "純愛"]


def test_settings_validation_and_image_proxy_ssrf_guard(api_env):
    client = api_env["client"]

    # 合法代理與設定（包含 bangumi 來源）
    ok = client.put(
        "/api/settings",
        json={
            "scraper_sources": ["local", "dlsite", "bangumi"],
            "scraper_delay_sec": 2.5,
            "scraper_proxy": "http://127.0.0.1:7890",
        },
    )
    assert ok.status_code == 200
    assert ok.json()["scraper_sources"] == ["local", "dlsite", "bangumi"]
    assert ok.json()["scraper_proxy"] == "http://127.0.0.1:7890"
    assert ok.json()["scraper_delay_sec"] == 2.5

    # 非法代理被擋下（400）
    bad_proxy = client.put("/api/settings", json={"scraper_proxy": "file:///etc/passwd"})
    assert bad_proxy.status_code == 400

    # image-proxy 阻擋非白名單網域（防 SSRF）
    bad_img = client.get("/api/scraper/image-proxy", params={"url": "http://127.0.0.1:8765/api/settings"})
    assert bad_img.status_code == 400


def test_bangumi_search_and_image_proxy_allowlist_api(api_env, monkeypatch):
    """驗證 /api/scraper/search 支援 bangumi 與 /api/scraper/image-proxy 放行 lain.bgm.tv。"""
    client = api_env["client"]
    scrape_mgr = api_env["scrape_mgr"]
    captured_referers = []

    class _FakeBgmHttp:
        def post_json(self, url, payload, **kwargs):
            return {
                "data": [
                    {
                        "id": 246810,
                        "type": 1,
                        "name": "星光同人誌",
                        "name_cn": "星光同人誌",
                        "summary": "來自 Bangumi API 的簡介",
                        "images": {"common": "https://lain.bgm.tv/r/400/pic/cover/l/01/02/246810.jpg"},
                        "meta_tags": ["漫畫"],
                        "tags": [{"name": "純愛", "count": 42}],
                    }
                ]
            }

        def get_image_bytes(self, url, *, referer=None, max_bytes=5 * 1024 * 1024):
            from backend.scrapers.http_client import is_allowed_image_host
            from backend.scrapers import ScraperNetworkError

            if not is_allowed_image_host(url):
                raise ScraperNetworkError("圖片來源不在允許的白名單網域內")
            captured_referers.append(referer)
            return b"\xff\xd8\xff\xd9", "image/jpeg"

    monkeypatch.setattr(scrape_mgr, "_build_http_client", lambda timeout=15.0: _FakeBgmHttp())

    # 1. 透過 REST API 搜尋 bangumi
    resp = client.post(
        "/api/scraper/search",
        json={"manga_id": "m1_id_123456", "sources": ["bangumi"]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["errors"] == []
    assert len(body["candidates"]) == 1
    cand = body["candidates"][0]
    assert cand["source"] == "bangumi"
    assert cand["source_id"] == "246810"
    assert cand["thumb_url"] == "https://lain.bgm.tv/r/400/pic/cover/l/01/02/246810.jpg"

    # 2. image-proxy 放行 lain.bgm.tv 並附帶 https://bgm.tv/ Referer
    img_resp = client.get(
        "/api/scraper/image-proxy",
        params={"url": "https://lain.bgm.tv/r/400/pic/cover/l/01/02/246810.jpg"},
    )
    assert img_resp.status_code == 200
    assert img_resp.headers["content-type"].startswith("image/jpeg")
    assert captured_referers == ["https://bgm.tv/"]


def test_batch_scrape_api_and_rename_delete_sync(api_env):
    client = api_env["client"]

    start_resp = client.post("/api/scraper/batch/start", json={"sources": ["local"], "force": True})
    assert start_resp.status_code == 200

    deadline = time.monotonic() + 5.0
    st = {}
    while time.monotonic() < deadline:
        st = client.get("/api/scraper/batch/status").json()
        if st["status"] in ("completed", "cancelled", "error"):
            break
        time.sleep(0.05)

    assert st["status"] == "completed"
    assert st["succeeded"] == 1

    # 重新命名漫畫 → 簡介應隨新 ID 遷移
    rename_resp = client.put(
        "/api/manga/m1_id_123456/rename",
        json={"new_name": "[社團] 星光同人誌改"},
    )
    assert rename_resp.status_code == 200
    new_id = rename_resp.json()["manga"]["id"]
    assert new_id != "m1_id_123456"
    assert api_env["meta_mgr"].get_summary(new_id) == "本地星光物語簡介"
    assert api_env["meta_mgr"].get_summary("m1_id_123456") == ""

    # 刪除漫畫 → 簡介應同步清除
    del_resp = client.delete(f"/api/manga/{new_id}")
    assert del_resp.status_code == 200
    assert api_env["meta_mgr"].get_summary(new_id) == ""


def test_localize_existing_tags_api(api_env, monkeypatch):
    """驗證 POST /api/scraper/localize-tags 與 GET /api/scraper/ehtag-dict/status 整合行為。"""
    from backend.scrapers import ScraperNetworkError
    from backend.scrapers.ehtag_builtin import BUILTIN_EHTAG_COUNT, BUILTIN_EHTAG_ENTRIES
    from backend.scrapers.zh_convert import convert_for_lang

    client = api_env["client"]
    tag_mgr = api_env["tag_mgr"]
    scrape_mgr = api_env["scrape_mgr"]

    # 離線環境：確保自動引導下載失敗時仍能優雅使用內建離線字典
    class _OfflineHttp:
        def get_json(self, url, **kwargs):
            raise ScraperNetworkError("offline test")

    monkeypatch.setattr(scrape_mgr, "_build_http_client", lambda timeout=15.0: _OfflineHttp())

    # 1. 檢查字典狀態端點包含新增欄位
    st_resp = client.get("/api/scraper/ehtag-dict/status")
    assert st_resp.status_code == 200
    st_body = st_resp.json()
    assert st_body["installed"] is False
    assert st_body["builtin_count"] == BUILTIN_EHTAG_COUNT
    assert isinstance(st_body["opencc_available"], bool)

    # 2. 建立英文舊標籤、簡體重複標籤、未知英文標籤與自動標籤
    auto_id = tag_mgr.ensure_auto_definition("author_keep")
    t_sole = tag_mgr.add_definition("sole female", is_auto=False)
    t_glasses = tag_mgr.add_definition("glasses", is_auto=False)
    t_sc = tag_mgr.add_definition("眼镜", is_auto=False)
    t_unknown = tag_mgr.add_definition("custom_unmapped_tag", is_auto=False)
    tag_mgr.set_manga_tags(
        "m1_id_123456",
        [auto_id, t_sole["id"], t_glasses["id"], t_sc["id"], t_unknown["id"]],
    )

    # 3. 呼叫一鍵中文化既有標籤 API
    loc_resp = client.post("/api/scraper/localize-tags")
    assert loc_resp.status_code == 200
    loc_body = loc_resp.json()
    assert loc_body["success"] is True
    assert loc_body["lang"] == "zh-TW"
    assert loc_body["scanned"] == 4
    assert loc_body["renamed"] + loc_body["merged"] >= 2
    assert loc_body["dict_status"]["builtin_count"] == BUILTIN_EHTAG_COUNT

    # 驗證漫畫標籤已轉換與合併，自動標籤與未知英文皆保留
    names = [t["name"] for t in tag_mgr.get_tags_for_manga_with_names("m1_id_123456")]
    assert "author_keep" in names
    assert "custom_unmapped_tag" in names
    assert convert_for_lang(BUILTIN_EHTAG_ENTRIES["female:sole female"], "zh-TW") in names
    assert convert_for_lang(BUILTIN_EHTAG_ENTRIES["female:glasses"], "zh-TW") in names
    assert "sole female" not in names
    assert "glasses" not in names
