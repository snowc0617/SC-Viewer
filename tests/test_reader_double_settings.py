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
    assert data["reader_single_page_anim"] is True
    assert data["reader_spine_shadow"] is True
    assert mgr.get("reader_double_first_single") is True
    assert mgr.get("reader_single_page_anim") is True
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
    assert mgr.get("reader_single_page_anim") is True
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
            "reader_single_page_anim": False,
            "reader_spine_shadow": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["reader_double_first_single"] is False
    assert body["reader_double_direction"] == "ltr"
    assert body["reader_page_turn_anim"] is False
    assert body["reader_single_page_anim"] is False
    assert body["reader_spine_shadow"] is False

    # 重新從磁碟載入確認已持久化
    mgr.load()
    assert mgr.get("reader_double_first_single") is False
    assert mgr.get("reader_double_direction") == "ltr"
    assert mgr.get("reader_page_turn_anim") is False
    assert mgr.get("reader_single_page_anim") is False
    assert mgr.get("reader_spine_shadow") is False

    # reset() 應還原預設值
    assert mgr.reset() is True
    assert mgr.get("reader_double_first_single") is True
    assert mgr.get("reader_double_direction") == "rtl"
    assert mgr.get("reader_page_turn_anim") is True
    assert mgr.get("reader_single_page_anim") is True
    assert mgr.get("reader_spine_shadow") is True


@pytest.mark.parametrize(
    "payload",
    [
        {"reader_double_first_single": "true"},
        {"reader_double_first_single": 1},
        {"reader_page_turn_anim": "false"},
        {"reader_page_turn_anim": 0},
        {"reader_single_page_anim": "false"},
        {"reader_single_page_anim": 0},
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
        "settings.reader_single_page_anim",
        "settings.reader_single_page_anim_desc",
        "settings.reader_spine_shadow",
        "reader.tools_btn",
        "reader.panel_spine",
    }
    assert required.issubset(tw_keys)

    # 單頁閱讀模式三語標籤一致性驗證
    assert langs["zh-TW"]["preview.page_mode"] == "單頁閱讀"
    assert langs["zh-TW"]["reader.page_mode"] == "單頁"
    assert langs["zh-CN"]["preview.page_mode"] == "单页阅读"
    assert langs["zh-CN"]["reader.page_mode"] == "单页"
    assert langs["en"]["preview.page_mode"] == "Single Page"
    assert langs["en"]["reader.page_mode"] == "Single Page"


def test_preview_default_highlight_is_double_mode():
    """詳情預覽頁預設高亮主按鈕應為雙頁閱讀且位於第一位，單頁閱讀為次要按鈕"""
    html = (PROJECT_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    double_marker = 'id="preview-read-double" class="btn-primary"'
    page_marker = 'id="preview-read-page" class="btn-secondary"'
    assert double_marker in html
    assert page_marker in html
    assert html.index(double_marker) < html.index(page_marker)
    assert 'data-i18n="preview.page_mode">單頁閱讀</span>' in html


def test_reader_tools_full_segmented_group_adapts_column_count():
    """閱讀器工具面板的滿版分段控制列應依子項數自適應等寬單列（支援 3 檔模式與 4 檔畫質）"""
    css = (PROJECT_ROOT / "frontend" / "css" / "style.css").read_text(encoding="utf-8")
    assert "grid-auto-flow: column;" in css
    assert "grid-auto-columns: minmax(0, 1fr);" in css


@pytest.mark.parametrize("valid_per_page", [10, 35, 77, 100])
def test_put_settings_accepts_custom_per_page_in_range(isolated_settings_client, valid_per_page):
    """PUT /api/settings 應接受 10 ~ 100 之間任意整數自訂每頁數量並持久化"""
    mgr, client = isolated_settings_client
    resp = client.put("/api/settings", json={"per_page": valid_per_page})
    assert resp.status_code == 200
    assert resp.json()["per_page"] == valid_per_page
    mgr.load()
    assert mgr.get("per_page") == valid_per_page


@pytest.mark.parametrize("invalid_per_page", [9, 0, -5, 101, 200, "28", True, 28.5])
def test_put_settings_rejects_out_of_range_or_invalid_per_page(isolated_settings_client, invalid_per_page):
    """per_page 超出 10 ~ 100 或型別錯誤時應回傳 HTTP 400 且維持原設定"""
    mgr, client = isolated_settings_client
    resp = client.put("/api/settings", json={"per_page": invalid_per_page})
    assert resp.status_code == 400
    assert mgr.get("per_page") == 28
