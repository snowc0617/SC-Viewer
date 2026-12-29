"""
Linux NAS / Docker P0 基礎抽離測試
===================================
驗證：
1. backend/paths.py 的環境變數解析與執行模式判斷（Windows 預設行為不變）。
2. CoverManager 改存 user_config/custom_covers 與相對檔名，並可自動遷移舊版絕對路徑紀錄。
3. backend.main.app 直接提供 GET / 與靜態資源（不需依賴 run.py）。
4. 無頭模式下的 /api/status 能力旗標與桌面專屬端點防護（400 / 403）。
5. GET /api/folders 與 POST /api/select-folder-path（含沙盒越界 403 與鎖定目錄 403）。
6. SCVIEWER_MANGA_DIR 啟動根目錄解析邏輯。
7. server.py 不匯入 pywebview / win32_window。
"""

import ast
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import covers as covers_mod
from backend import main as main_mod
from backend import paths as paths_mod
from backend import settings as settings_mod
from backend.covers import CoverManager
from backend.settings import SettingsManager
from backend.thumbnail import ThumbnailManager


# ----------------------------------------------------------------------
# 1. paths.py 環境變數與模式判斷
# ----------------------------------------------------------------------
def test_paths_env_overrides_and_modes(tmp_path, monkeypatch):
    cfg = tmp_path / "cfg"
    cache = tmp_path / "cache"
    manga = tmp_path / "manga"

    monkeypatch.setenv("SCVIEWER_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("SCVIEWER_CACHE_DIR", str(cache))
    monkeypatch.setenv("SCVIEWER_MANGA_DIR", str(manga))
    monkeypatch.setenv("SCVIEWER_HEADLESS", "1")
    monkeypatch.setenv("SCVIEWER_LOCK_MANGA_DIR", "true")

    assert paths_mod.get_config_dir() == cfg.resolve()
    assert paths_mod.get_cache_dir() == cache.resolve()
    assert paths_mod.get_custom_covers_dir() == (cfg / "custom_covers").resolve()
    assert paths_mod.get_manga_dir() == manga.resolve()
    assert paths_mod.is_headless() is True
    assert paths_mod.is_manga_dir_locked() is True

    monkeypatch.setenv("SCVIEWER_HEADLESS", "0")
    monkeypatch.delenv("SCVIEWER_MANGA_DIR", raising=False)
    assert paths_mod.is_headless() is False
    assert paths_mod.is_manga_dir_locked() is False

    # 埠號與受信任代理環境變數解析（含空字串與無效值防呆）
    monkeypatch.setenv("SCVIEWER_PORT", "")
    assert paths_mod.get_port(8765) == 8765
    monkeypatch.setenv("SCVIEWER_PORT", "not-a-number")
    assert paths_mod.get_port(8765) == 8765
    monkeypatch.setenv("SCVIEWER_PORT", "9090")
    assert paths_mod.get_port(8765) == 9090

    monkeypatch.setenv("SCVIEWER_TRUSTED_PROXIES", "127.0.0.1, 172.16.0.0/12")
    assert paths_mod.get_trusted_proxies() == ["127.0.0.1", "172.16.0.0/12"]


def test_paths_defaults_without_env(monkeypatch):
    for key in (
        "SCVIEWER_CONFIG_DIR",
        "SCVIEWER_CACHE_DIR",
        "SCVIEWER_MANGA_DIR",
        "SCVIEWER_HEADLESS",
        "SCVIEWER_LOCK_MANGA_DIR",
    ):
        monkeypatch.delenv(key, raising=False)

    assert paths_mod.get_config_dir() == paths_mod.get_base_dir() / "user_config"
    assert paths_mod.get_cache_dir() == paths_mod.get_base_dir() / ".thumb_cache"
    assert paths_mod.get_manga_dir() is None
    assert paths_mod.is_manga_dir_locked() is False


# ----------------------------------------------------------------------
# 2. CoverManager 相對檔名與舊版絕對路徑遷移
# ----------------------------------------------------------------------
def test_cover_manager_stores_relative_name_and_migrates_legacy(tmp_path, monkeypatch):
    cfg_dir = tmp_path / "user_config"
    new_covers_dir = cfg_dir / "custom_covers"
    legacy_dir = tmp_path / ".thumb_cache" / "custom_covers"
    legacy_dir.mkdir(parents=True)
    cfg_dir.mkdir(parents=True)

    legacy_file = legacy_dir / "legacy123456.jpg"
    legacy_file.write_bytes(b"\xff\xd8\xff\xd9")
    covers_file = cfg_dir / "custom_covers.json"
    covers_file.write_text(
        json.dumps({"covers": {"legacy123456": str(legacy_file)}}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(covers_mod, "USER_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(covers_mod, "COVERS_FILE", covers_file)
    monkeypatch.setattr(covers_mod, "CUSTOM_COVERS_DIR", new_covers_dir)

    mgr = CoverManager()

    # 舊檔應已複製到新目錄並改存純相對檔名
    saved_json = json.loads(covers_file.read_text(encoding="utf-8"))
    assert saved_json["covers"]["legacy123456"] == "legacy123456.jpg"
    assert (new_covers_dir / "legacy123456.jpg").is_file()
    assert not legacy_file.exists()
    assert mgr.has_custom_cover("legacy123456") is True
    assert mgr.get_cover_path("legacy123456") == new_covers_dir / "legacy123456.jpg"

    # 新寫入的自訂封面也應存為相對檔名
    src_img = tmp_path / "new.png"
    src_img.write_bytes(b"\x89PNG\r\n\x1a\n")
    new_saved = mgr.set_cover("fresh0000001", src_img)
    assert new_saved == new_covers_dir / "fresh0000001.png"
    saved_json = json.loads(covers_file.read_text(encoding="utf-8"))
    assert saved_json["covers"]["fresh0000001"] == "fresh0000001.png"


# ----------------------------------------------------------------------
# 3. backend.main.app 直接掛載靜態資源
# ----------------------------------------------------------------------
def test_main_app_serves_index_and_static_assets():
    client = TestClient(main_mod.app)
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "text/html" in r_index.headers.get("content-type", "")
    assert "SC-Viewer" in r_index.text

    r_js = client.get("/js/folder-browser.js")
    assert r_js.status_code == 200

    r_css = client.get("/css/style.css")
    assert r_css.status_code == 200


# ----------------------------------------------------------------------
# 4. 無頭模式能力旗標、桌面端點防護與網頁版目錄選擇器
# ----------------------------------------------------------------------
def test_headless_status_and_desktop_endpoint_guards(tmp_path, monkeypatch):
    manga_dir = tmp_path / "manga"
    manga_dir.mkdir()
    monkeypatch.setenv("SCVIEWER_HEADLESS", "1")
    monkeypatch.setenv("SCVIEWER_MANGA_DIR", str(manga_dir))
    monkeypatch.delenv("SCVIEWER_LOCK_MANGA_DIR", raising=False)
    monkeypatch.setattr(
        main_mod,
        "_manga_list",
        [{"id": "m1", "name": "作品1", "type": "folder", "full_path": str(manga_dir)}],
    )

    client = TestClient(main_mod.app)

    status = client.get("/api/status").json()
    assert status["headless"] is True
    assert status["can_open_folder"] is False
    assert status["can_change_folder"] is True
    assert status["use_web_folder_picker"] is True
    assert status["manga_base_dir"] == str(manga_dir.resolve())

    assert client.post("/api/select-folder").status_code == 400
    assert client.post("/api/pick-cover-file/m1").status_code == 400
    assert client.post("/api/open/m1").status_code == 400


def test_folder_browser_sandbox_and_lock(tmp_path, monkeypatch):
    base = tmp_path / "library"
    sub_a = base / "一般向"
    sub_b = base / "同人誌"
    hidden = base / ".hidden"
    outside = tmp_path / "secret"
    sub_a.mkdir(parents=True)
    sub_b.mkdir(parents=True)
    hidden.mkdir(parents=True)
    outside.mkdir(parents=True)

    cfg_dir = tmp_path / "cfg"
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", cfg_dir / "settings.json")
    monkeypatch.setattr(main_mod, "settings_mgr", SettingsManager())
    monkeypatch.setattr(main_mod, "thumbnail_mgr", ThumbnailManager(cache_dir=tmp_path / "cache"))
    monkeypatch.setenv("SCVIEWER_HEADLESS", "1")
    monkeypatch.setenv("SCVIEWER_MANGA_DIR", str(base))
    monkeypatch.delenv("SCVIEWER_LOCK_MANGA_DIR", raising=False)

    client = TestClient(main_mod.app)

    # 正常列出子資料夾（排除隱藏資料夾）
    r_list = client.get("/api/folders")
    assert r_list.status_code == 200
    payload = r_list.json()
    assert payload["current"] == str(base.resolve())
    assert payload["parent"] is None
    assert [f["name"] for f in payload["folders"]] == ["一般向", "同人誌"]

    # 進入子目錄後 parent 應回到根目錄
    r_sub = client.get("/api/folders", params={"path": str(sub_a)})
    assert r_sub.status_code == 200
    assert r_sub.json()["parent"] == str(base.resolve())

    # 沙盒越界必須拒絕（403）
    assert client.get("/api/folders", params={"path": str(outside)}).status_code == 403
    assert client.post("/api/select-folder-path", json={"path": str(outside)}).status_code == 403

    # 合法路徑可選擇並掃描
    r_sel = client.post("/api/select-folder-path", json={"path": str(sub_a)})
    assert r_sel.status_code == 200
    assert r_sel.json()["root_folder"] == str(sub_a.resolve())

    # 鎖定漫畫目錄後，切換與瀏覽端點皆回 403
    monkeypatch.setenv("SCVIEWER_LOCK_MANGA_DIR", "1")
    status = client.get("/api/status").json()
    assert status["can_change_folder"] is False
    assert status["use_web_folder_picker"] is False
    assert client.get("/api/folders").status_code == 403
    assert client.post("/api/select-folder").status_code == 403
    assert client.post("/api/select-folder-path", json={"path": str(sub_a)}).status_code == 403


def test_resolve_startup_root_respects_manga_dir(tmp_path, monkeypatch):
    base = tmp_path / "nas_manga"
    sub = base / "sub"
    outside = tmp_path / "other"
    sub.mkdir(parents=True)
    outside.mkdir(parents=True)

    cfg_dir = tmp_path / "cfg"
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", cfg_dir / "settings.json")
    sm = SettingsManager()
    monkeypatch.setattr(main_mod, "settings_mgr", sm)

    # 未鎖定且舊設定在沙盒外 → 回退到 SCVIEWER_MANGA_DIR
    monkeypatch.setenv("SCVIEWER_MANGA_DIR", str(base))
    monkeypatch.delenv("SCVIEWER_LOCK_MANGA_DIR", raising=False)
    sm.set("root_folder", str(outside))
    assert main_mod._resolve_startup_root() == base.resolve()

    # 未鎖定且舊設定在沙盒內 → 沿用
    sm.set("root_folder", str(sub))
    assert main_mod._resolve_startup_root() == sub.resolve()

    # 鎖定 → 一律使用 SCVIEWER_MANGA_DIR
    monkeypatch.setenv("SCVIEWER_LOCK_MANGA_DIR", "1")
    assert main_mod._resolve_startup_root() == base.resolve()


# ----------------------------------------------------------------------
# 5. server.py 靜態匯入檢查（不可相依桌面套件）
# ----------------------------------------------------------------------
def test_server_entry_has_no_desktop_imports():
    server_path = Path(__file__).resolve().parent.parent / "server.py"
    tree = ast.parse(server_path.read_text(encoding="utf-8"))
    imported_modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_modules.add(alias.name)
                imported_modules.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_modules.add(node.module)
            imported_modules.add(node.module.split(".")[0])

    assert "webview" not in imported_modules
    assert "tkinter" not in imported_modules
    assert "ctypes" not in imported_modules
    assert not any("win32_window" in mod for mod in imported_modules)
