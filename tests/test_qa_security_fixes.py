"""
SC-Viewer QA 與資安漏洞修復回歸測試
====================================
涵蓋 QA / Security Report 全部修補項目：
- [S1] 桌面模式預設 CORS 空清單、/api/folders 與 /api/select-folder-path 僅無頭開放、跨站狀態變更 403
- [S2] /api/thumbnail/{manga_id} 路徑穿越與無效 ID 防護、僅允許清單內有效漫畫
- [S3] 封面標題改用 textContent（無 innerHTML XSS）且語言包不含 <br>
- [S4] 圖片代理拒絕 image/svg+xml、附加 CSP sandbox、防止 gzip bomb OOM
- [S5] /api/set-cover 與 /api/tags/import 分塊大小限制（HTTP 413）、壓縮檔讀取上限防炸彈
- [S7] CSP 回應標頭、PUT /api/settings 白名單驗證、標籤色碼驗證
- [B1] GET /api/manga file_type 依真實掃描器的 type 欄位過濾（folder / archive / pdf）
- [B2] 內頁含中文／日文非 ASCII 檔名時 X-Page-Filename 正確編碼不觸發 500
- [B3] 重新命名保留新自動標籤、同步自訂封面路徑、清理舊快取
- [B4] 標籤定義 API 驗證（null name 422、重複 409、改名重名 409、異常匯入 JSON 400）
- [B6] Windows 大小寫改名允許、非法字元／保留裝置名阻擋、掃描期間改名／刪除回 409
"""

import gzip
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import backend.bookmarks as bookmarks_mod
import backend.covers as covers_mod
import backend.main as main_mod
import backend.metadata as metadata_mod
import backend.paths as paths_mod
import backend.settings as settings_mod
import backend.shelves as shelves_mod
import backend.tags as tags_mod
from backend.bookmarks import BookmarkManager
from backend.covers import CoverManager
from backend.metadata import MetadataManager
from backend.scan_cache import ScanCacheManager
from backend.scanner import MangaScanner
from backend.scrapers.http_client import (
    ScraperHttpClient,
    ScraperNetworkError,
    _decompress_body,
)
from backend.scrapers.local_meta import _MAX_META_FILE_BYTES, _read_archive_meta_file
from backend.settings import SettingsManager
from backend.shelves import ShelfManager
from backend.tags import TagManager
from backend.thumbnail import ThumbnailManager


def _make_jpeg_bytes(size=(120, 160), color=(80, 140, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


@pytest.fixture
def isolated_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """完整隔離使用者設定、快取、漫畫清單與環境變數。"""
    cfg = tmp_path / "user_config"
    cache = tmp_path / "cache"
    manga_root = tmp_path / "manga"
    cfg.mkdir()
    cache.mkdir()
    manga_root.mkdir()

    monkeypatch.delenv("SCVIEWER_AUTH_PASS", raising=False)
    monkeypatch.delenv("SCVIEWER_CORS_ORIGINS", raising=False)
    monkeypatch.delenv("SCVIEWER_READ_ONLY", raising=False)
    monkeypatch.delenv("SCVIEWER_LOCK_MANGA_DIR", raising=False)
    monkeypatch.delenv("SCVIEWER_MANGA_DIR", raising=False)
    monkeypatch.setenv("SCVIEWER_HEADLESS", "0")

    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", cfg / "settings.json")
    monkeypatch.setattr(bookmarks_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(bookmarks_mod, "BOOKMARKS_FILE", cfg / "bookmarks.json")
    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", cfg / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", cfg / "custom_covers")
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", cfg / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", cfg / "manga_tags.json")
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", cfg / "metadata.json")
    monkeypatch.setattr(shelves_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(shelves_mod, "SHELVES_FILE", cfg / "shelves.json")

    monkeypatch.setattr(main_mod, "settings_mgr", SettingsManager())
    monkeypatch.setattr(main_mod, "bookmark_mgr", BookmarkManager())
    monkeypatch.setattr(main_mod, "cover_mgr", CoverManager())
    monkeypatch.setattr(main_mod, "tag_mgr", TagManager())
    monkeypatch.setattr(main_mod, "metadata_mgr", MetadataManager())
    monkeypatch.setattr(main_mod, "shelf_mgr", ShelfManager())
    monkeypatch.setattr(main_mod, "thumbnail_mgr", ThumbnailManager(cache_dir=cache))
    monkeypatch.setattr(main_mod, "scan_cache_mgr", ScanCacheManager(cache_file=cfg / "scan_cache.json"))
    monkeypatch.setattr(main_mod, "_current_root", str(manga_root.resolve()))
    monkeypatch.setattr(main_mod, "_manga_list", [])
    monkeypatch.setattr(main_mod, "_scan_state", main_mod._ScanState())
    main_mod.page_cache_mgr.clear()

    return manga_root, cache, cfg


# ------------------------------------------------------------------
# [S1] 桌面模式 CORS、無頭目錄端點限制、跨站狀態變更防護
# ------------------------------------------------------------------
def test_s1_desktop_cors_and_folder_endpoints_and_csrf(isolated_app, monkeypatch):
    manga_root, _, _ = isolated_app
    client = TestClient(main_mod.app)

    # 桌面模式預設不回傳跨站 CORS
    assert paths_mod.get_cors_origins() == []

    # 桌面模式禁止呼叫無頭目錄瀏覽與路徑選取 API
    assert client.get("/api/folders").status_code == 403
    assert client.post("/api/select-folder-path", json={"path": str(manga_root)}).status_code == 403

    # 跨站狀態變更請求必須回 403（防外部網站打 localhost API）
    r_cross_origin = client.post(
        "/api/tags/definition",
        json={"name": "惡意標籤", "color": "#ff0000"},
        headers={"Origin": "https://evil.example", "Host": "127.0.0.1:8765"},
    )
    assert r_cross_origin.status_code == 403

    r_cross_site = client.delete(
        "/api/manga/nonexistent",
        headers={"Sec-Fetch-Site": "cross-site", "Host": "127.0.0.1:8765"},
    )
    assert r_cross_site.status_code == 403

    # 同源請求放行
    r_same_origin = client.post(
        "/api/tags/definition",
        json={"name": "合法標籤", "color": "#112233"},
        headers={
            "Origin": "http://127.0.0.1:8765",
            "Host": "127.0.0.1:8765",
            "Sec-Fetch-Site": "same-origin",
        },
    )
    assert r_same_origin.status_code == 200


# ------------------------------------------------------------------
# [S2] /api/thumbnail/{manga_id} 路徑穿越防護
# ------------------------------------------------------------------
def test_s2_thumbnail_path_traversal_blocked(isolated_app):
    _, cache, _ = isolated_app
    secret_jpg = cache.parent / "secret.jpg"
    secret_jpg.write_bytes(_make_jpeg_bytes())

    client = TestClient(main_mod.app)

    # 各種路徑穿越與非法 ID 形式皆須拒絕（400 或 404，絕不回 200）
    for payload in [
        "..%5Csecret",
        "..%2Fsecret",
        "../secret",
        "a.b",
        "unknown_id_123",
    ]:
        r = client.get(f"/api/thumbnail/{payload}")
        assert r.status_code in (400, 404), f"Unexpected {r.status_code} for {payload}"

    # 直接呼叫 ThumbnailManager.get_cache_path 也須阻擋穿越
    with pytest.raises(ValueError):
        main_mod.thumbnail_mgr.get_cache_path("..\\secret")
    with pytest.raises(ValueError):
        main_mod.thumbnail_mgr.get_cache_path("../secret")


# ------------------------------------------------------------------
# [S4] 圖片代理禁止 SVG 與防止 Gzip Bomb
# ------------------------------------------------------------------
def test_s4_image_proxy_blocks_svg_and_adds_csp_and_gzip_bomb(isolated_app, monkeypatch):
    # 1. 解壓大小限制防 gzip bomb
    huge_zeros = b"\x00" * (2 * 1024 * 1024)
    compressed = gzip.compress(huge_zeros)
    assert len(compressed) < 20_000  # 壓縮後極小
    with pytest.raises(ScraperNetworkError):
        _decompress_body(compressed, "gzip", max_bytes=64 * 1024)

    # 2. get_image_bytes 拒絕 image/svg+xml
    http = ScraperHttpClient()
    monkeypatch.setattr(
        http,
        "_request_raw",
        lambda *a, **kw: (b"<svg onload=alert(1)></svg>", {"content-type": "image/svg+xml"}),
    )
    with pytest.raises(ScraperNetworkError):
        http.get_image_bytes("https://img.dlsite.jp/modpub/images2/work/doujin/RJ001/RJ001_img_main.jpg")

    # 3. /api/scraper/image-proxy 回應附加 CSP sandbox 標頭
    monkeypatch.setattr(
        main_mod.scrape_mgr,
        "fetch_proxy_image",
        lambda url: (_make_jpeg_bytes(), "image/jpeg"),
    )
    client = TestClient(main_mod.app)
    r = client.get(
        "/api/scraper/image-proxy",
        params={"url": "https://img.dlsite.jp/modpub/images2/work/doujin/RJ001/RJ001_img_main.jpg"},
    )
    assert r.status_code == 200
    assert "default-src 'none'" in r.headers.get("content-security-policy", "")
    assert "sandbox" in r.headers.get("content-security-policy", "")


# ------------------------------------------------------------------
# [S5] 上傳分塊上限（413）與壓縮檔讀取上限
# ------------------------------------------------------------------
def test_s5_upload_limits_and_archive_read_cap(isolated_app, monkeypatch):
    manga_root, _, _ = isolated_app
    book = manga_root / "Book1"
    book.mkdir()
    (book / "01.jpg").write_bytes(_make_jpeg_bytes())
    main_mod._manga_list = [{
        "id": "book00000001",
        "name": "Book1",
        "type": "folder",
        "full_path": str(book),
        "relative_path": "Book1",
        "has_cover": True,
    }]

    client = TestClient(main_mod.app)

    # 縮小上傳上限以便測試 HTTP 413
    monkeypatch.setattr(main_mod, "_MAX_COVER_BYTES", 1024)
    r_cover = client.post(
        "/api/set-cover/book00000001",
        files={"file": ("big.jpg", b"x" * 2048, "image/jpeg")},
    )
    assert r_cover.status_code == 413

    monkeypatch.setattr(main_mod, "_MAX_TAG_IMPORT_BYTES", 512)
    r_tags = client.post(
        "/api/tags/import",
        files={"file": ("tags.json", b"{" + b" " * 1024 + b"}", "application/json")},
    )
    assert r_tags.status_code == 413

    # 壓縮檔讀取超過 max_bytes 回傳 None（不一次載入整份超大成員）
    zp = manga_root / "big.cbz"
    with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("01.jpg", b"A" * 4096)
    assert main_mod._read_archive_file_bytes(zp, "01.jpg", max_bytes=1024) is None
    assert main_mod._read_archive_file_bytes(zp, "01.jpg", max_bytes=8192) == b"A" * 4096

    # local_meta 超限檔案安全略過
    zp_meta = manga_root / "bigmeta.cbz"
    with zipfile.ZipFile(zp_meta, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ComicInfo.xml", b"X" * (_MAX_META_FILE_BYTES + 100))
    assert _read_archive_meta_file(zp_meta) is None


# ------------------------------------------------------------------
# [S7] CSP 標頭與 PUT /api/settings 嚴格驗證
# ------------------------------------------------------------------
def test_s7_csp_header_and_settings_validation(isolated_app):
    client = TestClient(main_mod.app)

    r_status = client.get("/api/status")
    assert r_status.status_code == 200
    csp = r_status.headers.get("content-security-policy", "")
    assert "script-src 'self'" in csp
    assert "object-src 'none'" in csp

    # 非法設定值皆應回傳 HTTP 400
    for bad_payload in [
        {"theme": "hacker_theme"},
        {"sort": "invalid_sort"},
        {"order": "sideways"},
        {"lang": "xx-YY"},
        {"last_page": "not_an_int"},
        {"last_page": 0},
        {"last_page": -5},
        {"last_page": True},
    ]:
        r = client.put("/api/settings", json=bad_payload)
        assert r.status_code == 400, f"Expected 400 for {bad_payload}, got {r.status_code}"

    # 合法設定應成功保存
    r_ok = client.put(
        "/api/settings",
        json={"theme": "obsidian", "sort": "file_count", "order": "desc", "lang": "en", "last_page": 3},
    )
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["theme"] == "obsidian"
    assert data["last_page"] == 3


# ------------------------------------------------------------------
# [B1] 檔案類型過濾（真實 MangaScanner 產出的 type 欄位）
# ------------------------------------------------------------------
def test_b1_file_type_filter_matches_scanner_type_field(isolated_app):
    manga_root, cache, _ = isolated_app
    # 建立真實資料夾與 ZIP 壓縮檔並透過 MangaScanner 掃描
    folder = manga_root / "FolderBook"
    folder.mkdir()
    (folder / "01.jpg").write_bytes(_make_jpeg_bytes())

    arc = manga_root / "ArchiveBook.cbz"
    with zipfile.ZipFile(arc, "w") as zf:
        zf.writestr("01.jpg", _make_jpeg_bytes())

    scanner = MangaScanner(
        str(manga_root),
        thumbnail_manager=main_mod.thumbnail_mgr,
        cover_manager=main_mod.cover_mgr,
        tag_manager=main_mod.tag_mgr,
    )
    main_mod._manga_list = scanner.scan()
    assert len(main_mod._manga_list) == 2

    client = TestClient(main_mod.app)
    r_folder = client.get("/api/manga", params={"file_type": "folder"}).json()
    r_archive = client.get("/api/manga", params={"file_type": "archive"}).json()
    r_pdf = client.get("/api/manga", params={"file_type": "pdf"}).json()

    assert [m["name"] for m in r_folder["items"]] == ["FolderBook"]
    assert [m["name"] for m in r_archive["items"]] == ["ArchiveBook"]
    assert r_pdf["items"] == []


# ------------------------------------------------------------------
# [B2] 內頁含中文／日文非 ASCII 檔名正常回傳 HTTP 200
# ------------------------------------------------------------------
def test_b2_non_ascii_page_filename_returns_200(isolated_app):
    manga_root, _, _ = isolated_app
    folder = manga_root / "中文漫畫"
    folder.mkdir()
    (folder / "封面01.jpg").write_bytes(_make_jpeg_bytes())

    arc = manga_root / "日文壓縮.cbz"
    with zipfile.ZipFile(arc, "w") as zf:
        zf.writestr("第01頁_あいう.jpg", _make_jpeg_bytes())

    scanner = MangaScanner(
        str(manga_root),
        thumbnail_manager=main_mod.thumbnail_mgr,
        cover_manager=main_mod.cover_mgr,
        tag_manager=main_mod.tag_mgr,
    )
    main_mod._manga_list = scanner.scan()

    client = TestClient(main_mod.app)
    for m in main_mod._manga_list:
        r_orig = client.get(f"/api/manga/{m['id']}/page/0")
        assert r_orig.status_code == 200
        assert "x-page-filename" in r_orig.headers
        # 標頭值必須可純 ASCII 編碼
        r_orig.headers["x-page-filename"].encode("ascii")

        r_bal = client.get(f"/api/manga/{m['id']}/page/0", params={"quality": "balanced"})
        assert r_bal.status_code == 200


# ------------------------------------------------------------------
# [B3] 重新命名保留新自動標籤、同步自訂封面與清理舊快取
# ------------------------------------------------------------------
def test_b3_rename_preserves_new_auto_tags_cover_and_cleans_cache(isolated_app):
    manga_root, cache, _ = isolated_app
    book = manga_root / "[舊標籤] 原作品"
    book.mkdir()
    (book / "01.jpg").write_bytes(_make_jpeg_bytes())

    scanner = MangaScanner(
        str(manga_root),
        thumbnail_manager=main_mod.thumbnail_mgr,
        cover_manager=main_mod.cover_mgr,
        tag_manager=main_mod.tag_mgr,
    )
    main_mod._manga_list = scanner.scan()
    manga = main_mod._manga_list[0]
    old_id = manga["id"]

    # 加上使用者手動標籤與自訂封面與舊快取
    manual_tag = main_mod.tag_mgr.add_definition("最愛", "#ff0000", is_auto=False)
    main_mod.tag_mgr.add_manga_tag(old_id, manual_tag["id"])
    custom_saved = main_mod.cover_mgr.set_cover_bytes(old_id, _make_jpeg_bytes(), ".jpg")
    assert custom_saved is not None
    manga["cover_path"] = str(custom_saved)
    manga["is_custom_cover"] = True
    old_thumb = main_mod.thumbnail_mgr.get_cache_path(old_id)
    old_thumb.write_bytes(_make_jpeg_bytes())

    client = TestClient(main_mod.app)
    r = client.put(f"/api/manga/{old_id}/rename", json={"new_name": "[新標籤] 新作品"})
    assert r.status_code == 200
    updated = r.json()["manga"]
    new_id = updated["id"]
    assert new_id != old_id

    # 新自動標籤存在、舊自動標籤移除、使用者手動標籤保留
    new_tags = main_mod.tag_mgr.get_tags_for_manga_with_names(new_id)
    tag_names = {t["name"] for t in new_tags}
    assert "新標籤" in tag_names
    assert "最愛" in tag_names
    assert "舊標籤" not in tag_names

    # 自訂封面已同步更新至新路徑且檔案存在
    assert main_mod.cover_mgr.has_custom_cover(new_id)
    assert not main_mod.cover_mgr.has_custom_cover(old_id)
    assert Path(updated["cover_path"]).exists()
    assert updated["cover_path"] == str(main_mod.cover_mgr.get_cover_path(new_id))

    # 舊縮圖快取已清理
    assert not old_thumb.exists()


# ------------------------------------------------------------------
# [B4] 標籤定義 API 驗證與正確狀態碼
# ------------------------------------------------------------------
def test_b4_tag_definition_api_validation_and_status_codes(isolated_app):
    client = TestClient(main_mod.app)

    # null name → 422（不再 500）
    assert client.post("/api/tags/definition", json={"name": None}).status_code == 422
    # 空名稱 → 400
    assert client.post("/api/tags/definition", json={"name": "   "}).status_code == 400
    # 非法色碼 → 400
    assert client.post("/api/tags/definition", json={"name": "測試", "color": "red"}).status_code == 400

    # 正常新增 → 200
    r1 = client.post("/api/tags/definition", json={"name": "標籤A", "color": "#123456"})
    assert r1.status_code == 200
    tag_a_id = r1.json()["tag"]["id"]

    # 重複新增 → 409（不再誤回 200）
    r_dup = client.post("/api/tags/definition", json={"name": "標籤a", "color": "#654321"})
    assert r_dup.status_code == 409

    # 建第二個標籤並嘗試改名為重複名稱 → 409
    r2 = client.post("/api/tags/definition", json={"name": "標籤B", "color": "#abcdef"})
    assert r2.status_code == 200
    tag_b_id = r2.json()["tag"]["id"]
    assert client.put(f"/api/tags/definition/{tag_b_id}", json={"name": "標籤A"}).status_code == 409
    assert client.put(f"/api/tags/definition/{tag_b_id}", json={"color": "invalid"}).status_code == 400
    assert client.put(f"/api/tags/definition/{tag_b_id}", json={"name": 123}).status_code == 422
    assert client.put("/api/tags/definition/not_exist", json={"name": "X"}).status_code == 404

    # 匯入異常頂層 JSON（[] 或非 JSON）→ 400（不再 500）
    assert client.post(
        "/api/tags/import",
        files={"file": ("bad.json", b"[]", "application/json")},
    ).status_code == 400
    assert client.post(
        "/api/tags/import",
        files={"file": ("bad2.json", b"{not json", "application/json")},
    ).status_code == 400
    # 含非法色碼與混入非物件元素仍能安全匯入合法項目並回退預設色碼
    payload = json.dumps({"tags": [123, {"name": "匯入標籤", "color": "javascript:alert(1)"}]}).encode("utf-8")
    r_imp = client.post(
        "/api/tags/import",
        files={"file": ("ok.json", payload, "application/json")},
    )
    assert r_imp.status_code == 200
    assert r_imp.json()["added"] == 1
    imported_def = next(t for t in main_mod.tag_mgr.get_all_definitions() if t["name"] == "匯入標籤")
    assert imported_def["color"] == "#6366f1"


# ------------------------------------------------------------------
# [B6] Windows 改名邊界條件與掃描期間互斥
# ------------------------------------------------------------------
def test_b6_rename_validation_case_only_and_scan_mutex(isolated_app):
    manga_root, _, _ = isolated_app
    book = manga_root / "abc"
    book.mkdir()
    (book / "01.jpg").write_bytes(_make_jpeg_bytes())

    scanner = MangaScanner(
        str(manga_root),
        thumbnail_manager=main_mod.thumbnail_mgr,
        cover_manager=main_mod.cover_mgr,
        tag_manager=main_mod.tag_mgr,
    )
    main_mod._manga_list = scanner.scan()
    manga_id = main_mod._manga_list[0]["id"]

    client = TestClient(main_mod.app)

    # 非法 Windows 字元、尾點與保留裝置名應被阻擋（400）
    for bad_name in ["a<b", "a>b", "a:b", 'a"b', "a|b", "a?b", "a*b", "trail.", "CON", "nul.txt", "COM1"]:
        r_bad = client.put(f"/api/manga/{manga_id}/rename", json={"new_name": bad_name})
        assert r_bad.status_code == 400, f"Expected 400 for {bad_name!r}, got {r_bad.status_code}"

    # 背景掃描進行中拒絕改名與刪除（409）
    assert main_mod._scan_state.try_begin(main_mod._ScanState.SCANNING, phase="rescan", mode="full")
    try:
        assert client.put(f"/api/manga/{manga_id}/rename", json={"new_name": "newname"}).status_code == 409
        assert client.delete(f"/api/manga/{manga_id}").status_code == 409
    finally:
        main_mod._scan_state.finish(bump_generation=False)

    # Windows 僅改大小寫（abc -> ABC）不應誤報 409
    r_case = client.put(f"/api/manga/{manga_id}/rename", json={"new_name": "ABC"})
    assert r_case.status_code == 200
    assert r_case.json()["manga"]["name"] == "ABC"


# ------------------------------------------------------------------
# [S3 / S6 / S7 前端回歸靜態驗證]
# ------------------------------------------------------------------
def test_frontend_security_invariants():
    root = Path(__file__).resolve().parent.parent
    app_js = (root / "frontend/js/app.js").read_text(encoding="utf-8")
    tags_js = (root / "frontend/js/tags.js").read_text(encoding="utf-8")
    style_css = (root / "frontend/css/style.css").read_text(encoding="utf-8")
    index_html = (root / "frontend/index.html").read_text(encoding="utf-8")

    # S3: 不再對 coverUploadTitle 寫入 innerHTML，且語言包不含 <br>
    assert "coverUploadTitle.innerHTML" not in app_js
    for lang in ("zh-TW", "zh-CN", "en"):
        data = json.loads((root / f"frontend/lang/{lang}.json").read_text(encoding="utf-8"))
        assert "<br>" not in data["modal.cover_change_title"]
        assert "<br>" not in data["modal.cover_add_title"]

    # S6: 登入模態框 z-index 高於右鍵選單 (2500)
    assert "z-index: 2600;" in style_css

    # S7: 匯出標籤 window.open 帶 noopener,noreferrer
    assert '"noopener,noreferrer"' in tags_js

    # B6: index.html 不含空白 src="" 圖片標籤
    assert 'src=""' not in index_html
