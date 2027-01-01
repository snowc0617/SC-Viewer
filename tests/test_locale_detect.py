"""
作業系統語言自動偵測與設定重設測試（backend/settings.py）
========================================================
驗證：
1. POSIX 標準環境變數（LC_ALL > LC_MESSAGES > LANG）優先權與語系解析。
2. Windows 平台 Win32 API GetUserDefaultUILanguage() 各 LCID 對應與失敗回退。
3. Windows Python 3.13+ locale.getlocale() 長名稱字串（繁體／簡體／其他）解析。
4. DEFAULT_SETTINGS 包含 bangumi 刮削來源且順序正確。
5. SettingsManager.reset() 會重新呼叫 _detect_os_lang() 並正確恢復 OS 語言，
   不因模組載入時快取的舊語言而卡在 en。
"""

import ctypes
import locale
import sys
from types import SimpleNamespace

import pytest

import backend.settings as settings_mod
from backend.settings import DEFAULT_SETTINGS, SettingsManager, _detect_os_lang


def _clear_locale_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """清除所有 POSIX 語言環境變數，確保測試彼此隔離"""
    for key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(key, raising=False)


def _mock_win32_lcid(monkeypatch: pytest.MonkeyPatch, lcid_or_exc) -> None:
    """模擬 Windows 平台與 ctypes.windll.kernel32.GetUserDefaultUILanguage()"""
    monkeypatch.setattr(sys, "platform", "win32")

    def _get_ui_lang():
        if isinstance(lcid_or_exc, BaseException):
            raise lcid_or_exc
        if isinstance(lcid_or_exc, type) and issubclass(lcid_or_exc, BaseException):
            raise lcid_or_exc("simulated win32 failure")
        return lcid_or_exc

    fake_windll = SimpleNamespace(
        kernel32=SimpleNamespace(GetUserDefaultUILanguage=_get_ui_lang)
    )
    monkeypatch.setattr(ctypes, "windll", fake_windll, raising=False)


# ----------------------------------------------------------------------
# 1. POSIX 環境變數優先權與短代碼解析
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("env_val", "expected"),
    [
        ("zh_TW.UTF-8", "zh-TW"),
        ("zh-TW", "zh-TW"),
        ("zh_HK.UTF-8", "zh-TW"),
        ("zh_MO.UTF-8", "zh-TW"),
        ("zh_Hant_TW.UTF-8", "zh-TW"),
        ("zh_CN.UTF-8", "zh-CN"),
        ("zh-CN", "zh-CN"),
        ("zh_SG.UTF-8", "zh-CN"),
        ("zh_Hans_CN.UTF-8", "zh-CN"),
        ("zh", "zh-TW"),
        ("en_US.UTF-8", "en"),
        ("ja_JP.UTF-8", "en"),
        ("C.UTF-8", "en"),
        ("POSIX", "en"),
    ],
)
def test_detect_os_lang_env_vars(monkeypatch, env_val, expected):
    _clear_locale_env(monkeypatch)
    # 即使底層 Windows LCID 與 locale 回傳不同語系，環境變數仍須優先
    _mock_win32_lcid(monkeypatch, 0x0404)
    monkeypatch.setattr(locale, "getlocale", lambda: ("Chinese (Traditional)_Taiwan", "950"))
    monkeypatch.setenv("LANG", env_val)

    assert _detect_os_lang() == expected


def test_detect_os_lang_env_precedence(monkeypatch):
    """LC_ALL 優先於 LC_MESSAGES，LC_MESSAGES 優先於 LANG"""
    _clear_locale_env(monkeypatch)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("LANG", "zh_TW.UTF-8")
    monkeypatch.setenv("LC_MESSAGES", "zh_CN.UTF-8")
    assert _detect_os_lang() == "zh-CN"

    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    assert _detect_os_lang() == "en"


# ----------------------------------------------------------------------
# 2. Windows Win32 GetUserDefaultUILanguage() LCID 偵測
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("lcid", "expected"),
    [
        (0x0404, "zh-TW"),  # zh-TW（台灣）
        (0x0C04, "zh-TW"),  # zh-HK（香港）
        (0x1404, "zh-TW"),  # zh-MO（澳門）
        (0x7C04, "zh-TW"),  # zh-Hant（繁體中文中性）
        (0x0804, "zh-CN"),  # zh-CN（中國大陸）
        (0x1004, "zh-CN"),  # zh-SG（新加坡）
        (0x7804, "zh-CN"),  # zh-Hans（簡體中文中性）
        (0x0409, "en"),     # en-US
        (0x0809, "en"),     # en-GB
        (0x0411, "en"),     # ja-JP
        (0x0412, "en"),     # ko-KR
    ],
)
def test_detect_os_lang_win32_lcid(monkeypatch, lcid, expected):
    _clear_locale_env(monkeypatch)
    _mock_win32_lcid(monkeypatch, lcid)
    # 故意讓 locale.getlocale() 回傳英文，確認確實採用 Win32 LCID
    monkeypatch.setattr(locale, "getlocale", lambda: ("English_United States", "1252"))

    assert _detect_os_lang() == expected


def test_detect_os_lang_win32_failure_falls_back_to_locale(monkeypatch):
    """Win32 API 拋出例外或回傳 0 時，應安全回退至 locale.getlocale()"""
    _clear_locale_env(monkeypatch)
    _mock_win32_lcid(monkeypatch, OSError("kernel32 unavailable"))
    monkeypatch.setattr(locale, "getlocale", lambda: ("Chinese (Traditional)_Taiwan", "950"))
    assert _detect_os_lang() == "zh-TW"

    _mock_win32_lcid(monkeypatch, 0)
    monkeypatch.setattr(locale, "getlocale", lambda: ("Chinese (Simplified)_China", "936"))
    assert _detect_os_lang() == "zh-CN"


# ----------------------------------------------------------------------
# 3. Windows 長名稱與標準 locale.getlocale() 回退解析
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("loc_name", "expected"),
    [
        ("Chinese (Traditional)_Taiwan", "zh-TW"),
        ("Chinese (Traditional)_Taiwan.950", "zh-TW"),
        ("Chinese (Traditional)_Hong Kong SAR", "zh-TW"),
        ("Chinese (Traditional)_Macao SAR", "zh-TW"),
        ("Chinese_Taiwan", "zh-TW"),
        ("Chinese_Hong Kong", "zh-TW"),
        ("Chinese_Hong Kong SAR", "zh-TW"),
        ("Chinese_Macao", "zh-TW"),
        ("Chinese (Simplified)_China", "zh-CN"),
        ("Chinese (Simplified)_China.936", "zh-CN"),
        ("Chinese (Simplified)_People's Republic of China", "zh-CN"),
        ("Chinese (Simplified)_Singapore", "zh-CN"),
        ("Chinese_China", "zh-CN"),
        ("Chinese_People's Republic of China", "zh-CN"),
        ("Chinese_Singapore", "zh-CN"),
        ("Chinese", "zh-TW"),
        ("zh_TW", "zh-TW"),
        ("zh_CN", "zh-CN"),
        ("English_United States", "en"),
        ("Japanese_Japan", "en"),
        (None, "en"),
    ],
)
def test_detect_os_lang_locale_fallback_strings(monkeypatch, loc_name, expected):
    _clear_locale_env(monkeypatch)
    # 模擬非 Windows（或 Win32 呼叫失敗）以走入 locale.getlocale() 回退分支
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(locale, "getlocale", lambda: (loc_name, None))

    assert _detect_os_lang() == expected


def test_detect_os_lang_locale_exception_returns_en(monkeypatch):
    """locale.getlocale() 拋錯時應安全回傳 en"""
    _clear_locale_env(monkeypatch)
    monkeypatch.setattr(sys, "platform", "linux")

    def _raise():
        raise ValueError("unknown locale")

    monkeypatch.setattr(locale, "getlocale", _raise)
    assert _detect_os_lang() == "en"


# ----------------------------------------------------------------------
# 4. DEFAULT_SETTINGS 與 SettingsManager.reset() 驗證
# ----------------------------------------------------------------------
def test_default_scraper_sources_includes_bangumi_in_order():
    assert DEFAULT_SETTINGS["scraper_sources"] == ["local", "dlsite", "bangumi", "ehentai"]


def test_settings_manager_reset_reevaluates_os_lang(tmp_path, monkeypatch):
    """重設所有本地資料時，SettingsManager.reset() 必須重新偵測 OS 語言"""
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")
    _clear_locale_env(monkeypatch)

    # 初次建立設定為英文
    _mock_win32_lcid(monkeypatch, 0x0409)
    mgr = SettingsManager()
    assert mgr.get("lang") == "en"

    # 使用者手動切換過其他設定後，模擬在繁中 Windows 環境執行 reset()
    assert mgr.set_bulk({"lang": "en", "theme": "obsidian", "scraper_sources": ["local"]}) is True
    _mock_win32_lcid(monkeypatch, 0x0404)
    assert mgr.reset() is True
    assert mgr.get("lang") == "zh-TW"
    assert mgr.get("theme") == "dark"
    assert mgr.get("scraper_sources") == ["local", "dlsite", "bangumi", "ehentai"]

    # 模擬在簡中 Windows（Win32 失敗回退至長名稱 locale）執行 reset()
    _mock_win32_lcid(monkeypatch, OSError("fail"))
    monkeypatch.setattr(
        locale, "getlocale", lambda: ("Chinese (Simplified)_People's Republic of China", "936")
    )
    assert mgr.reset() is True
    assert mgr.get("lang") == "zh-CN"

    # 確認 get_all() 回傳深拷貝，修改回傳清單不會污染 DEFAULT_SETTINGS
    snapshot = mgr.get_all()
    snapshot["scraper_sources"].append("invalid")
    assert DEFAULT_SETTINGS["scraper_sources"] == ["local", "dlsite", "bangumi", "ehentai"]
    assert mgr.get("scraper_sources") == ["local", "dlsite", "bangumi", "ehentai"]
