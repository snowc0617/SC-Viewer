"""
雙頁顯示與翻頁動畫設定 API 及語系包同步測試
============================================
驗證：
1. SettingsManager 預設值、舊設定檔合併相容性與 reset() 還原
2. PUT /api/settings 對 reader_double_first_single / reader_double_direction /
   reader_page_turn_anim 的型別與值域驗證（合法寫入 + 非法回 400）
3. 三語語言包（zh-TW / zh-CN / en）鍵值 100% 對齊且均包含新功能鍵
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.main as main_mod
import backend.settings as settings_mod
from backend.settings import SettingsManager

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def isolated_settings_client(tmp_path, monkeypatch):
    """以獨立暫存設定檔建立隔離的 SettingsManager 與 TestClient"""
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")
    mgr = SettingsManager()
    monkeypatch.setattr(main_mod, "settings_mgr", mgr)
    return mgr, TestClient(main_mod.app)


def test_default_reader_double_settings(isolated_settings_client):
    """全新設定檔應包含雙頁與翻頁動畫預設鍵"""
    mgr, client = isolated_settings_client

    data = client.get("/api/settings").json()
    assert data["reader_double_first_single"] is True
    assert data["reader_double_direction"] == "rtl"
    assert data["reader_page_turn_anim"] is True
    assert data["reader_spine_shadow"] is True
    assert mgr.get("reader_double_first_single") is True
    assert mgr.get("reader_spine_shadow") is True


def test_legacy_settings_file_inherits_reader_defaults(tmp_path, monkeypatch):
    """舊版 settings.json 缺少新鍵時，載入後應自動補齊預設值"""
    cfg_file = tmp_path / "settings.json"
    cfg_file.write_text(json.dumps({"theme": "light", "per_page": 28}), encoding="utf-8")
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", cfg_file)

    mgr = SettingsManager()
    assert mgr.get("theme") == "light"
    assert mgr.get("reader_double_first_single") is True
    assert mgr.get("reader_double_direction") == "rtl"
    assert mgr.get("reader_page_turn_anim") is True
    assert mgr.get("reader_spine_shadow") is True


def test_put_settings_updates_and_persists_reader_prefs(isolated_settings_client):
    """PUT /api/settings 可更新雙頁首頁、方向（含大小寫正規化）與翻頁動畫開關並持久化"""
    mgr, client = isolated_settings_client

    resp = client.put(
        "/api/settings",
        json={
            "reader_double_first_single": False,
            "reader_double_direction": "LTR",
            "reader_page_turn_anim": False,
            "reader_spine_shadow": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["reader_double_first_single"] is False
    assert body["reader_double_direction"] == "ltr"
    assert body["reader_page_turn_anim"] is False
    assert body["reader_spine_shadow"] is False

    # 重新從磁碟載入確認已持久化
    mgr.load()
    assert mgr.get("reader_double_first_single") is False
    assert mgr.get("reader_double_direction") == "ltr"
    assert mgr.get("reader_page_turn_anim") is False
    assert mgr.get("reader_spine_shadow") is False

    # reset() 應還原預設值
    assert mgr.reset() is True
    assert mgr.get("reader_double_first_single") is True
    assert mgr.get("reader_double_direction") == "rtl"
    assert mgr.get("reader_page_turn_anim") is True
    assert mgr.get("reader_spine_shadow") is True


@pytest.mark.parametrize(
    "payload",
    [
        {"reader_double_first_single": "true"},
        {"reader_double_first_single": 1},
        {"reader_page_turn_anim": "false"},
        {"reader_page_turn_anim": 0},
        {"reader_spine_shadow": "no"},
        {"reader_spine_shadow": 0},
        {"reader_double_direction": "vertical"},
        {"reader_double_direction": 123},
    ],
)
def test_put_settings_rejects_invalid_reader_prefs(isolated_settings_client, payload):
    """非法型別或值域應回傳 HTTP 400 且不汙染既有設定"""
    mgr, client = isolated_settings_client

    resp = client.put("/api/settings", json=payload)
    assert resp.status_code == 400
    assert mgr.get("reader_double_first_single") is True
    assert mgr.get("reader_double_direction") == "rtl"
    assert mgr.get("reader_page_turn_anim") is True


def test_i18n_lang_files_aligned_with_reader_double_keys():
    """三語語言包鍵集合必須完全對齊，並包含雙頁顯示與翻頁動畫必要鍵"""
    lang_dir = PROJECT_ROOT / "frontend" / "lang"
    langs = {}
    for code in ("zh-TW", "zh-CN", "en"):
        langs[code] = json.loads((lang_dir / f"{code}.json").read_text(encoding="utf-8"))

    tw_keys = set(langs["zh-TW"].keys())
    assert set(langs["zh-CN"].keys()) == tw_keys
    assert set(langs["en"].keys()) == tw_keys

    required = {
        "preview.double_mode",
        "reader.single",
        "reader.double",
        "reader.double_mode",
        "reader.first_page_single",
        "reader.first_page_double",
        "reader.dir_rtl_short",
        "reader.dir_ltr_short",
        "settings.reader",
        "settings.reader_first_page",
        "settings.reader_direction",
        "settings.reader_page_turn_anim",
        "settings.reader_spine_shadow",
        "reader.tools_btn",
        "reader.panel_spine",
    }
    assert required.issubset(tw_keys)
