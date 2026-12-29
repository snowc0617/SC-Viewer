"""
Linux NAS / Docker P1 安全加固、資料可靠性與長運行穩定性測試
============================================================
涵蓋：
1. 認證模組與中介層（未啟用放行、未登入 401、登入/Cookie/登出、改密碼舊 Cookie 失效、429 限流）
2. 唯讀模式 SCVIEWER_READ_ONLY（狀態旗標、刪除/改名 403 且原檔完好）
3. apply-cover 單次白名單防 LFI 與無頭模式禁用
4. rename 路徑穿越與非法字元防護
5. JSON 原子寫入與多執行緒併發讀寫無損毀
6. NAS 系統隱藏目錄過濾（@eaDir / #recycle / @Recycle / lost+found 等）
7. 頁面縮圖上限與背景定期清理間隔環境變數解析
"""

import errno
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from backend import auth as auth_mod
from backend import bookmarks as bookmarks_mod
from backend import covers as covers_mod
from backend import main as main_mod
from backend import paths as paths_mod
from backend import scan_cache as scan_cache_mod
from backend import settings as settings_mod
from backend import tags as tags_mod
from backend.bookmarks import BookmarkManager
from backend.covers import CoverManager
from backend.scan_cache import ScanCacheManager
from backend.scanner import MangaScanner
from backend.settings import SettingsManager
from backend.tags import TagManager
from backend.thumbnail import ThumbnailManager


# ----------------------------------------------------------------------
# 1. 認證模組與 HTTP 中介層
# ----------------------------------------------------------------------
def test_auth_flow_cookie_password_rotation_and_rate_limit(monkeypatch, tmp_path):
    monkeypatch.setenv("SCVIEWER_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("SCVIEWER_AUTH_USER", "reader")
    monkeypatch.setenv("SCVIEWER_AUTH_PASS", "s3cr3t!")
    monkeypatch.setattr(main_mod, "auth_mgr", auth_mod.AuthManager())

    client = TestClient(main_mod.app)

    # 靜態首頁與認證狀態端點維持公開
    assert client.get("/").status_code == 200
    st = client.get("/api/auth/status").json()
    assert st == {"enabled": True, "authenticated": False, "username": None}

    # 未登入存取受保護 API → 401
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/manga").status_code == 401

    # 錯誤密碼 → 401
    assert client.post("/api/auth/login", json={"username": "reader", "password": "wrong"}).status_code == 401

    # 正確帳密登入 → 取得 HttpOnly Cookie 並放行 API
    r_ok = client.post("/api/auth/login", json={"username": "reader", "password": "s3cr3t!"})
    assert r_ok.status_code == 200
    assert auth_mod.SESSION_COOKIE_NAME in client.cookies
    assert client.get("/api/auth/status").json()["authenticated"] is True
    assert client.get("/api/status").status_code == 200

    # 更換密碼後，既有 Cookie 指紋不符應立即失效 → 401
    monkeypatch.setenv("SCVIEWER_AUTH_PASS", "new-password-456")
    assert client.get("/api/status").status_code == 401

    # 重新登入後，若僅更換帳號（未改密碼），舊 Cookie 亦應立即失效 → 401
    r_relogin = client.post("/api/auth/login", json={"username": "reader", "password": "new-password-456"})
    assert r_relogin.status_code == 200
    assert client.get("/api/status").status_code == 200
    monkeypatch.setenv("SCVIEWER_AUTH_USER", "admin2")
    assert client.get("/api/status").status_code == 401
    monkeypatch.setenv("SCVIEWER_AUTH_USER", "reader")

    # 登出清除 Cookie，並檢查回應安全標頭與 Cookie 屬性
    monkeypatch.setenv("SCVIEWER_COOKIE_SECURE", "1")
    r_logout = client.post("/api/auth/logout")
    assert r_logout.status_code == 200
    set_cookie_hdr = r_logout.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie_hdr
    assert "samesite=lax" in set_cookie_hdr
    assert "secure" in set_cookie_hdr
    assert r_logout.headers.get("x-content-type-options") == "nosniff"
    assert r_logout.headers.get("x-frame-options") == "SAMEORIGIN"
    assert client.get("/api/auth/status").json()["authenticated"] is False

    # 連續失敗達上限後觸發 429 限流並帶上 Retry-After
    for _ in range(auth_mod.RATE_LIMIT_MAX_ATTEMPTS):
        res = client.post("/api/auth/login", json={"username": "reader", "password": "bad"})
        assert res.status_code == 401
    res_limited = client.post("/api/auth/login", json={"username": "reader", "password": "bad"})
    assert res_limited.status_code == 429
    assert int(res_limited.headers.get("retry-after", "0")) >= 1


def test_auth_token_expiry_tamper_and_trusted_proxy_ip(monkeypatch, tmp_path):
    monkeypatch.setenv("SCVIEWER_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("SCVIEWER_AUTH_USER", "admin")
    monkeypatch.setenv("SCVIEWER_AUTH_PASS", "pw-123")
    mgr = auth_mod.AuthManager()

    # 有效 token 可通過，竄改簽章或 payload 皆失敗
    tok = mgr.create_session_token("admin")
    assert mgr.verify_session_token(tok) == "admin"
    encoded, sig = tok.split(".", 1)
    assert mgr.verify_session_token(f"{encoded}.{'0' * len(sig)}") is None
    assert mgr.verify_session_token(f"tampered.{sig}") is None
    assert mgr.verify_session_token("invalid-without-dot") is None

    # 模擬過期 token → 拒絕
    future_ts = time.time() + auth_mod.DEFAULT_SESSION_TTL_SEC + 10
    monkeypatch.setattr(auth_mod.time, "time", lambda: future_ts)
    assert mgr.verify_session_token(tok) is None

    # 反向代理來源 IP 解析：未設定受信任代理時忽略 X-Forwarded-For
    assert auth_mod.AuthManager.resolve_client_ip("172.17.0.1", "203.0.113.5", []) == "172.17.0.1"
    # 設定 CIDR 受信任代理時，由右往左略過代理取真實用戶端 IP（抗偽造前綴）
    trusted = ["127.0.0.1", "172.16.0.0/12"]
    assert (
        auth_mod.AuthManager.resolve_client_ip("172.17.0.2", "1.2.3.4, 203.0.113.9, 172.17.0.1", trusted)
        == "203.0.113.9"
    )
    # 非受信任直連端偽造 XFF → 仍回傳直連 IP
    assert auth_mod.AuthManager.resolve_client_ip("198.51.100.7", "203.0.113.9", trusted) == "198.51.100.7"
    # 設定為 "*"（信任最後一跳反向代理）時取最右側 IP，防客戶端偽造左側前綴繞過限流
    assert auth_mod.AuthManager.resolve_client_ip("172.17.0.1", "1.1.1.1, 203.0.113.55", ["*"]) == "203.0.113.55"

    # 整合驗證：受信任反代後方，單一外部 IP 觸發 429 不會鎖死另一外部 IP
    monkeypatch.undo()
    monkeypatch.setenv("SCVIEWER_CONFIG_DIR", str(tmp_path / "cfg2"))
    monkeypatch.setenv("SCVIEWER_AUTH_USER", "admin")
    monkeypatch.setenv("SCVIEWER_AUTH_PASS", "pw-123")
    monkeypatch.setenv("SCVIEWER_TRUSTED_PROXIES", "*")
    monkeypatch.setattr(main_mod, "auth_mgr", auth_mod.AuthManager())
    client = TestClient(main_mod.app)
    for _ in range(auth_mod.RATE_LIMIT_MAX_ATTEMPTS):
        assert client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "wrong"},
            headers={"X-Forwarded-For": "203.0.113.10"},
        ).status_code == 401
    assert client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "wrong"},
        headers={"X-Forwarded-For": "203.0.113.10"},
    ).status_code == 429
    # 不同真實來源 IP 仍可正常登入
    assert client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "pw-123"},
        headers={"X-Forwarded-For": "198.51.100.22"},
    ).status_code == 200


def test_cors_origins_policy_across_modes(monkeypatch):
    monkeypatch.delenv("SCVIEWER_CORS_ORIGINS", raising=False)
    monkeypatch.delenv("SCVIEWER_AUTH_PASS", raising=False)
    monkeypatch.setenv("SCVIEWER_HEADLESS", "0")
    assert paths_mod.get_cors_origins() == ["*"]

    monkeypatch.setenv("SCVIEWER_HEADLESS", "1")
    assert paths_mod.get_cors_origins() == []

    monkeypatch.setenv("SCVIEWER_HEADLESS", "0")
    monkeypatch.setenv("SCVIEWER_AUTH_PASS", "secret")
    assert paths_mod.get_cors_origins() == []

    monkeypatch.setenv("SCVIEWER_CORS_ORIGINS", "https://nas.example.com, https://reader.local")
    assert paths_mod.get_cors_origins() == ["https://nas.example.com", "https://reader.local"]


# ----------------------------------------------------------------------
# 2. 唯讀模式與檔案操作安全檢查
# ----------------------------------------------------------------------
def test_read_only_mode_blocks_delete_and_rename(monkeypatch, tmp_path):
    root = tmp_path / "manga"
    book = root / "作品A"
    book.mkdir(parents=True)
    (book / "001.jpg").write_bytes(b"\xff\xd8\xff\xd9")

    monkeypatch.setenv("SCVIEWER_READ_ONLY", "1")
    monkeypatch.setattr(main_mod, "_current_root", str(root))
    monkeypatch.setattr(
        main_mod,
        "_manga_list",
        [{"id": "book_a", "name": "作品A", "type": "folder", "full_path": str(book)}],
    )

    client = TestClient(main_mod.app)
    status = client.get("/api/status").json()
    assert status["read_only"] is True
    assert status["can_modify_files"] is False

    assert client.delete("/api/manga/book_a").status_code == 403
    assert client.put("/api/manga/book_a/rename", json={"new_name": "作品B"}).status_code == 403
    assert book.is_dir() and (book / "001.jpg").is_file()


def test_apply_cover_whitelist_and_rename_validation(monkeypatch, tmp_path):
    root = tmp_path / "manga"
    book = root / "作品A"
    book.mkdir(parents=True)
    img = tmp_path / "cover.png"
    img.write_bytes(b"\x89PNG\r\n\x1a\n")

    cfg = tmp_path / "cfg"
    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", cfg / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", cfg / "custom_covers")
    monkeypatch.setattr(main_mod, "cover_mgr", CoverManager())
    monkeypatch.setattr(main_mod, "thumbnail_mgr", ThumbnailManager(cache_dir=tmp_path / "cache"))
    monkeypatch.setattr(main_mod, "_current_root", str(root))
    monkeypatch.setattr(
        main_mod,
        "_manga_list",
        [{"id": "book_a", "name": "作品A", "type": "folder", "full_path": str(book)}],
    )
    monkeypatch.delenv("SCVIEWER_READ_ONLY", raising=False)
    monkeypatch.setenv("SCVIEWER_HEADLESS", "0")

    client = TestClient(main_mod.app)

    # 未經 pick-cover-file 核發的任意路徑 → 403
    assert client.post("/api/apply-cover/book_a", json={"path": str(img)}).status_code == 403

    # 核發後允許單次消費，第二次重放應拒絕 → 403
    main_mod._picked_covers.register("book_a", img)
    assert client.post("/api/apply-cover/book_a", json={"path": str(img)}).status_code == 200
    assert client.post("/api/apply-cover/book_a", json={"path": str(img)}).status_code == 403

    # 無頭模式一律拒絕 apply-cover → 400
    monkeypatch.setenv("SCVIEWER_HEADLESS", "1")
    assert client.post("/api/apply-cover/book_a", json={"path": str(img)}).status_code == 400

    # rename 阻擋所有非法路徑字元、非字串與系統隱藏名稱
    for bad_name in ("", "..", ".", "../evil", "a/b", "a\\b", "bad\x00name", "bad\x7fname", ".hidden", "@eaDir", "#recycle", 123):
        resp = client.put("/api/manga/book_a/rename", json={"new_name": bad_name})
        assert resp.status_code == 400, f"expected 400 for {bad_name!r}, got {resp.status_code}"


def test_erofs_and_permission_error_mapped_to_403(monkeypatch, tmp_path):
    root = tmp_path / "manga"
    book = root / "作品A"
    book.mkdir(parents=True)

    monkeypatch.delenv("SCVIEWER_READ_ONLY", raising=False)
    monkeypatch.delenv("SCVIEWER_AUTH_PASS", raising=False)
    monkeypatch.setattr(main_mod, "_current_root", str(root))
    monkeypatch.setattr(
        main_mod,
        "_manga_list",
        [{"id": "book_a", "name": "作品A", "type": "folder", "full_path": str(book)}],
    )

    def raise_erofs(*args, **kwargs):
        raise OSError(errno.EROFS, "Read-only file system")

    monkeypatch.setattr(main_mod.shutil, "rmtree", raise_erofs)
    monkeypatch.setattr(Path, "rename", raise_erofs)

    client = TestClient(main_mod.app)
    assert client.delete("/api/manga/book_a").status_code == 403
    assert client.put("/api/manga/book_a/rename", json={"new_name": "作品B"}).status_code == 403


def test_app_reset_preserves_locked_manga_dir(monkeypatch, tmp_path):
    root = tmp_path / "locked_manga"
    book = root / "書本1"
    book.mkdir(parents=True)
    (book / "001.jpg").write_bytes(b"\xff\xd8\xff\xd9")

    cfg = tmp_path / "cfg"
    cache = tmp_path / "cache"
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
    monkeypatch.setattr(scan_cache_mod, "SCAN_CACHE_FILE", cfg / "scan_cache.json")

    monkeypatch.setattr(main_mod, "settings_mgr", SettingsManager())
    monkeypatch.setattr(main_mod, "bookmark_mgr", BookmarkManager())
    monkeypatch.setattr(main_mod, "cover_mgr", CoverManager())
    monkeypatch.setattr(main_mod, "tag_mgr", TagManager())
    monkeypatch.setattr(main_mod, "scan_cache_mgr", ScanCacheManager(cache_file=cfg / "scan_cache.json"))
    monkeypatch.setattr(main_mod, "thumbnail_mgr", ThumbnailManager(cache_dir=cache))
    monkeypatch.setattr(main_mod, "_current_root", str(root.resolve()))
    monkeypatch.setattr(main_mod, "_manga_list", [])
    main_mod._scan_state.value = main_mod._ScanState.IDLE

    monkeypatch.setenv("SCVIEWER_MANGA_DIR", str(root))
    monkeypatch.setenv("SCVIEWER_LOCK_MANGA_DIR", "1")
    monkeypatch.delenv("SCVIEWER_AUTH_PASS", raising=False)

    client = TestClient(main_mod.app)
    r = client.post("/api/app/reset")
    assert r.status_code == 200
    payload = r.json()
    assert payload["success"] is True
    assert payload["root_folder"] == str(root.resolve())
    assert payload["rescan_started"] is True
    assert main_mod._current_root == str(root.resolve())


def test_cover_manager_concurrent_same_id_and_replace_rollback(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg"
    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", cfg / "custom_covers.json")
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", cfg / "custom_covers")
    cm = CoverManager()

    # 多執行緒同時更換同一部漫畫封面，不應互相覆寫或遺留 .tmp 暫存檔
    def write_same_id(idx: int) -> None:
        res = cm.set_cover_bytes("same_book", b"\xff\xd8\xff\xd9" + bytes([idx % 256]), ".jpg")
        assert res is not None

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(write_same_id, range(24)))

    assert cm.has_custom_cover("same_book") is True
    assert list((cfg / "custom_covers").glob("*.tmp")) == []

    # os.replace 失敗時必須回滾記憶體、JSON 與暫存檔
    real_replace = os.replace

    def fail_cover_replace(src, dst):
        if Path(dst).parent == cfg / "custom_covers":
            raise OSError("simulated replace failure")
        return real_replace(src, dst)

    monkeypatch.setattr(covers_mod.os, "replace", fail_cover_replace)
    assert cm.set_cover_bytes("rollback_book", b"\xff\xd8\xff\xd9", ".jpg") is None
    assert cm.has_custom_cover("rollback_book") is False
    saved_map = json.loads((cfg / "custom_covers.json").read_text(encoding="utf-8"))["covers"]
    assert "rollback_book" not in saved_map
    assert list((cfg / "custom_covers").glob("*.tmp")) == []


def test_settings_and_tags_rollback_on_save_failure(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg"
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", cfg / "settings.json")
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", cfg / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", cfg / "manga_tags.json")

    sm = SettingsManager()
    orig_theme = sm.get("theme")
    monkeypatch.setattr(sm, "save", lambda: False)
    assert sm.set("theme", "prism") is False
    assert sm.get("theme") == orig_theme
    assert sm.set_bulk({"theme": "light", "per_page": 50}) is False
    assert sm.get("theme") == orig_theme

    tm = TagManager()
    tag = tm.add_definition("原標籤", "#6366f1")
    assert tag is not None
    assert tm.set_manga_tags("m1", [tag["id"]]) is True

    monkeypatch.setattr(tm, "_save_definitions", lambda: False)
    assert tm.update_definition(tag["id"], name="新標籤") is False
    assert tm.get_all_definitions()[0]["name"] == "原標籤"
    assert tm.delete_definition(tag["id"]) is False
    assert len(tm.get_all_definitions()) == 1
    assert tm.get_manga_tags("m1") == [tag["id"]]

    monkeypatch.setattr(tm, "_save_mappings", lambda: False)
    assert tm.set_manga_tags("m1", []) is False
    assert tm.get_manga_tags("m1") == [tag["id"]]
    assert tm.remove_manga_tag("m1", tag["id"]) is False
    assert tm.get_manga_tags("m1") == [tag["id"]]


def test_folder_browser_rejects_internal_dirs_and_outside_symlink(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg"
    cache = tmp_path / "cache"
    manga = tmp_path / "manga"
    outside = tmp_path / "outside"
    cfg.mkdir()
    cache.mkdir()
    manga.mkdir()
    outside.mkdir()
    (manga / "正常庫").mkdir()

    monkeypatch.setenv("SCVIEWER_HEADLESS", "1")
    monkeypatch.setenv("SCVIEWER_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("SCVIEWER_CACHE_DIR", str(cache))
    monkeypatch.delenv("SCVIEWER_MANGA_DIR", raising=False)
    monkeypatch.delenv("SCVIEWER_LOCK_MANGA_DIR", raising=False)
    monkeypatch.delenv("SCVIEWER_AUTH_PASS", raising=False)

    client = TestClient(main_mod.app)
    # 無頭模式禁止將設定目錄或快取目錄選為漫畫根目錄
    assert client.post("/api/select-folder-path", json={"path": str(cfg)}).status_code == 403
    assert client.post("/api/select-folder-path", json={"path": str(cache)}).status_code == 403

    # 若環境允許建立符號連結，驗證指向沙盒外的 symlink 不會出現在清單中
    monkeypatch.setenv("SCVIEWER_MANGA_DIR", str(manga))
    link_path = manga / "escape_link"
    try:
        link_path.symlink_to(outside, target_is_directory=True)
    except OSError:
        return  # Windows 非管理員無符號連結權限時略過該段驗證

    r = client.get("/api/folders")
    assert r.status_code == 200
    names = [item["name"] for item in r.json()["folders"]]
    assert names == ["正常庫"]


def test_lifespan_starts_and_cancels_periodic_prune(monkeypatch, tmp_path):
    called = threading.Event()

    def fake_clean():
        called.set()

    monkeypatch.setattr(main_mod, "_clean_page_thumbs_cache", fake_clean)
    monkeypatch.setattr(main_mod, "_do_startup_scan_sync", lambda: None)
    monkeypatch.setenv("SCVIEWER_CACHE_PRUNE_INTERVAL_SEC", "1")
    monkeypatch.delenv("SCVIEWER_AUTH_PASS", raising=False)

    with TestClient(main_mod.app) as client:
        assert client.get("/api/status").status_code == 200
        assert called.wait(timeout=3.0) is True


# ----------------------------------------------------------------------
# 3. 執行緒安全與原子寫入壓力測試
# ----------------------------------------------------------------------
def test_concurrent_json_managers_remain_valid_and_clean(monkeypatch, tmp_path):
    cfg = tmp_path / "cfg"
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", cfg / "settings.json")
    monkeypatch.setattr(bookmarks_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(bookmarks_mod, "BOOKMARKS_FILE", cfg / "bookmarks.json")
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", cfg)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", cfg / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", cfg / "manga_tags.json")
    monkeypatch.setattr(scan_cache_mod, "SCAN_CACHE_FILE", cfg / "scan_cache.json")

    sm = SettingsManager()
    bm = BookmarkManager()
    tm = TagManager()
    scm = ScanCacheManager(cache_file=cfg / "scan_cache.json")
    tag = tm.add_definition("併發標籤", "#6366f1")
    assert tag is not None

    def worker(idx: int) -> None:
        assert sm.set("last_page", idx) is True
        assert bm.add(f"m_{idx}") is True
        assert tm.set_manga_tags(f"m_{idx}", [tag["id"]]) is True
        assert scm.store(f"/root/{idx % 3}", [f"book_{idx}"], [{"id": str(idx)}]) is True

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(worker, range(40)))

    # 所有 JSON 檔案皆可正常解析且無 .tmp 暫存檔殘留
    for name in ("settings.json", "bookmarks.json", "tag_definitions.json", "manga_tags.json", "scan_cache.json"):
        data = json.loads((cfg / name).read_text(encoding="utf-8"))
        assert isinstance(data, dict)
    assert list(cfg.glob("*.tmp")) == []
    assert len(bm.get_all()) == 40


# ----------------------------------------------------------------------
# 4. NAS 系統隱藏目錄過濾與快取上限設定
# ----------------------------------------------------------------------
def test_nas_system_dirs_filtered_in_scanner_and_folder_browser(monkeypatch, tmp_path):
    root = tmp_path / "nas_share"
    valid = root / "正常漫畫"
    noise_dirs = [
        ".hidden",
        "__MACOSX",
        "@eaDir",
        "#recycle",
        "@Recycle",
        ".@__thumb",
        "lost+found",
        "$RECYCLE.BIN",
        "System Volume Information",
    ]
    valid.mkdir(parents=True)
    for name in noise_dirs:
        (root / name).mkdir(parents=True)

    subdirs, archives, pdfs = MangaScanner.collect_root_entries(root)
    assert [p.name for p in subdirs] == ["正常漫畫"]
    assert archives == [] and pdfs == []

    monkeypatch.setenv("SCVIEWER_HEADLESS", "1")
    monkeypatch.setenv("SCVIEWER_MANGA_DIR", str(root))
    monkeypatch.delenv("SCVIEWER_LOCK_MANGA_DIR", raising=False)
    monkeypatch.delenv("SCVIEWER_AUTH_PASS", raising=False)

    client = TestClient(main_mod.app)
    r = client.get("/api/folders")
    assert r.status_code == 200
    assert [f["name"] for f in r.json()["folders"]] == ["正常漫畫"]


def test_cache_prune_env_and_watermarks(monkeypatch, tmp_path):
    monkeypatch.setenv("SCVIEWER_PAGE_THUMB_MAX_MB", "5")
    assert paths_mod.get_page_thumb_max_mb() == 10  # 強制下限保護

    monkeypatch.setenv("SCVIEWER_PAGE_THUMB_MAX_MB", "100")
    monkeypatch.setenv("SCVIEWER_CACHE_PRUNE_INTERVAL_SEC", "600")
    assert paths_mod.get_page_thumb_max_mb() == 100
    assert paths_mod.get_cache_prune_interval_sec() == 600

    monkeypatch.setenv("SCVIEWER_CACHE_PRUNE_INTERVAL_SEC", "0")
    assert paths_mod.get_cache_prune_interval_sec() == 0

    # 驗證 _clean_page_thumbs_cache() 會依照環境變數呼叫 prune_page_thumbs
    tm = ThumbnailManager(cache_dir=tmp_path / "cache")
    captured = {}

    def fake_prune(max_bytes, target_bytes):
        captured["max_bytes"] = max_bytes
        captured["target_bytes"] = target_bytes
        return (0, 0)

    monkeypatch.setattr(tm, "prune_page_thumbs", fake_prune)
    monkeypatch.setattr(main_mod, "thumbnail_mgr", tm)
    monkeypatch.setenv("SCVIEWER_PAGE_THUMB_MAX_MB", "50")
    main_mod._clean_page_thumbs_cache()
    assert captured["max_bytes"] == 50 * 1024 * 1024
    assert captured["target_bytes"] == int(50 * 1024 * 1024 * 0.75)
