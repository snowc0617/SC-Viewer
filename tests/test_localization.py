"""
刮削結果中文化與繁簡正規化單元測試
==================================
涵蓋：
- zh_convert：真實 OpenCC（若環境已安裝）繁簡轉換與未安裝時的優雅降級
- EhTagDictionary：內建高頻離線備援字典、線上快取覆寫、ensure_ready() 自動引導下載與失敗冷卻、
  translate_bare_tag() 反查（含命名空間優先序與保留未收錄英文原文）
- TagManager.localize_user_tags()：更名、重複合併遷移漫畫對應（保序去重）、保留 is_auto=True、
  P3 寫盤失敗完整回滾（定義檔與對應檔）
- ScrapeManager：Bangumi／DLsite／E-Hentai 在 zh-TW／zh-CN 下的簡介與標籤正規化、
  E-Hentai 首次刮削自動引導下載字典，以及 localize_existing_tags()
"""

import json

import pytest

import backend.metadata as metadata_mod
import backend.scrapers.ehtag_dict as ehtag_dict_mod
import backend.scrapers.zh_convert as zh_convert_mod
import backend.settings as settings_mod
import backend.tags as tags_mod
from backend.metadata import MetadataManager
from backend.scrapers import ScrapeCandidate, ScraperNetworkError
from backend.scrapers.ehtag_builtin import BUILTIN_EHTAG_COUNT, BUILTIN_EHTAG_ENTRIES
from backend.scrapers.ehtag_dict import EHTAG_DICT_URLS, EhTagDictionary
from backend.scrapers.http_client import ScraperCancelledError
from backend.scrapers.manager import ScrapeManager
from backend.scrapers.zh_convert import convert_for_lang, is_opencc_available
from backend.settings import SettingsManager
from backend.tags import TagManager


class _FakeHttp:
    """離線測試用假 HTTP 客戶端（支援計數與動態切換回應）"""

    def __init__(self, json_map=None, text_map=None, post_map=None):
        self.json_map = json_map or {}
        self.text_map = text_map or {}
        self.post_map = post_map or {}
        self.calls = []

    def get_json(self, url, **kwargs):
        self.calls.append(("GET_JSON", url))
        for key, val in self.json_map.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        raise ScraperNetworkError(f"unmatched url: {url}")

    def get_text(self, url, **kwargs):
        self.calls.append(("GET_TEXT", url))
        for key, val in self.text_map.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        return ""

    def post_json(self, url, payload, **kwargs):
        self.calls.append(("POST_JSON", url, payload))
        for key, val in self.post_map.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        return {}


def _patch_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", tmp_path / "metadata.json")
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", tmp_path / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", tmp_path / "manga_tags.json")
    monkeypatch.setattr(ehtag_dict_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(ehtag_dict_mod, "EHTAG_DICT_FILE", tmp_path / "ehtag_dict.json")


# ----------------------------------------------------------------------
# 1. zh_convert 繁簡轉換與優雅降級
# ----------------------------------------------------------------------
def test_zh_convert_real_and_graceful_fallback(monkeypatch):
    # 空字串與英文語系一律不改動
    assert convert_for_lang("", "zh-TW") == ""
    assert convert_for_lang("glasses", "zh-TW") == "glasses"
    assert convert_for_lang("眼镜与漫画", "en") == "眼镜与漫画"

    if is_opencc_available():
        assert convert_for_lang("眼镜", "zh-TW") == "眼鏡"
        assert convert_for_lang("漫画简介", "zh-TW") == "漫畫簡介"
        assert convert_for_lang("眼鏡", "zh-CN") == "眼镜"
        assert convert_for_lang("漫畫簡介", "zh-CN") == "漫画简介"

    # 模擬環境未安裝 opencc：優雅退回原文不拋錯
    monkeypatch.setattr(zh_convert_mod, "_OPENCC_AVAILABLE", False)
    assert is_opencc_available() is False
    assert convert_for_lang("眼镜", "zh-TW") == "眼镜"
    assert convert_for_lang("眼鏡", "zh-CN") == "眼鏡"


# ----------------------------------------------------------------------
# 2. EhTagDictionary 內建備援、自動下載與冷卻、反查索引
# ----------------------------------------------------------------------
def test_ehtag_dict_builtin_fallback_and_status(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)

    eh_dict = EhTagDictionary()
    status = eh_dict.get_status()
    assert status["installed"] is False
    assert status["entry_count"] == 0
    assert status["builtin_count"] == BUILTIN_EHTAG_COUNT
    assert status["builtin_count"] > 0
    assert isinstance(status["opencc_available"], bool)
    assert "updated_at" in status
    assert "version" in status

    # 無線上快取時仍應命中內建高頻離線字典，未知英文標籤保留原文
    tags = eh_dict.translate_tags(
        ["female:sole female", "female:glasses", "parody:blue archive", "female:nonexistent_tag_xyz"],
        allowed_namespaces=["female", "parody"],
        lang="zh-TW",
    )
    assert len(tags) == 4
    assert tags[0] == convert_for_lang(BUILTIN_EHTAG_ENTRIES["female:sole female"], "zh-TW")
    assert tags[1] == convert_for_lang(BUILTIN_EHTAG_ENTRIES["female:glasses"], "zh-TW")
    assert tags[2] == convert_for_lang(BUILTIN_EHTAG_ENTRIES["parody:blue archive"], "zh-TW")
    assert tags[3] == "nonexistent_tag_xyz"

    # 英文語系一律保留英文原名
    en_tags = eh_dict.translate_tags(
        ["female:sole female", "female:glasses"],
        allowed_namespaces=["female"],
        lang="en",
    )
    assert en_tags == ["sole female", "glasses"]


def test_ehtag_dict_ensure_ready_download_and_cooldown(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)

    raw_db = {
        "head": {"sha": "abcdef1234567890"},
        "data": [
            {
                "namespace": "female",
                "data": {
                    "glasses": {"name": "眼镜自定义"},
                    "rare_online_tag": {"name": "稀有线上标签"},
                },
            }
        ],
    }

    eh_dict = EhTagDictionary()
    now_ref = [1000.0]
    monkeypatch.setattr(ehtag_dict_mod.time, "monotonic", lambda: now_ref[0])

    # 1. 英文語系不觸發網路下載
    failing_http = _FakeHttp(json_map={"db.text.json": ScraperNetworkError("offline")})
    assert eh_dict.ensure_ready(failing_http, lang="en") is False
    assert len(failing_http.calls) == 0

    # 2. 中文語系首次嘗試失敗 → 記錄冷卻並回傳 False（不拋錯）
    assert eh_dict.ensure_ready(failing_http, lang="zh-TW") is False
    calls_after_first_fail = len(failing_http.calls)
    assert calls_after_first_fail > 0

    # 3. 冷卻期內再次呼叫 → 跳過網路請求
    now_ref[0] += 60.0
    assert eh_dict.ensure_ready(failing_http, lang="zh-TW") is False
    assert len(failing_http.calls) == calls_after_first_fail

    # 4. 超過冷卻時間後重試成功 → 線上快取生效並覆蓋內建條目
    now_ref[0] += eh_dict.AUTO_DOWNLOAD_COOLDOWN_SEC + 1.0
    ok_http = _FakeHttp(json_map={"db.text.json": raw_db})
    assert eh_dict.ensure_ready(ok_http, lang="zh-TW") is True
    assert eh_dict.get_status()["installed"] is True
    assert eh_dict.lookup("female", "rare_online_tag", lang="zh-TW") == convert_for_lang("稀有线上标签", "zh-TW")
    assert eh_dict.lookup("female", "glasses", lang="zh-TW") == convert_for_lang("眼镜自定义", "zh-TW")

    # 5. 已安裝後不再重複下載
    calls_before = len(ok_http.calls)
    assert eh_dict.ensure_ready(ok_http, lang="zh-TW") is True
    assert eh_dict.ensure_ready(ok_http, lang="en") is True
    assert len(ok_http.calls) == calls_before


def test_ehtag_dict_translate_bare_tag_priority_and_preservation(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)

    raw_db = {
        "head": {"sha": "1122334455"},
        "data": [
            {"namespace": "male", "data": {"priority_clash": {"name": "男性版本"}}},
            {"namespace": "female", "data": {"priority_clash": {"name": "女性版本"}}},
        ],
    }
    eh_dict = EhTagDictionary()
    eh_dict.update_from_remote(_FakeHttp(json_map={"db.text.json": raw_db}))

    # 命名空間優先序：female > male
    assert eh_dict.translate_bare_tag("priority_clash", lang="zh-TW") == convert_for_lang("女性版本", "zh-TW")
    # 帶冒號 ns:tag 精準查詢
    assert eh_dict.translate_bare_tag("male:priority_clash", lang="zh-TW") == convert_for_lang("男性版本", "zh-TW")
    # 內建離線條目反查
    assert eh_dict.translate_bare_tag("sole female", lang="zh-TW") == convert_for_lang(
        BUILTIN_EHTAG_ENTRIES["female:sole female"], "zh-TW"
    )
    # 未知英文原樣保留
    assert eh_dict.translate_bare_tag("totally_unknown_english", lang="zh-TW") == "totally_unknown_english"
    # 英文語系原樣保留
    assert eh_dict.translate_bare_tag("sole female", lang="en") == "sole female"
    # 既有中文依語系正規化
    assert eh_dict.translate_bare_tag("眼镜", lang="zh-TW") == convert_for_lang("眼镜", "zh-TW")
    assert eh_dict.translate_bare_tag("眼鏡", lang="zh-CN") == convert_for_lang("眼鏡", "zh-CN")


# ----------------------------------------------------------------------
# 3. TagManager.localize_user_tags() 更名、合併、保留自動標籤、P3 回滾
# ----------------------------------------------------------------------
def test_tag_manager_localize_rename_merge_and_preserve_auto(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)

    tag_mgr = TagManager()
    auto_id = tag_mgr.ensure_auto_definition("sole female")
    t_en = tag_mgr.add_definition("glasses", is_auto=False)
    t_sc = tag_mgr.add_definition("眼镜", is_auto=False)
    t_tc = tag_mgr.add_definition("眼鏡", is_auto=False)
    t_solo = tag_mgr.add_definition("swimsuit", is_auto=False)
    t_unknown = tag_mgr.add_definition("rare_en_keep", is_auto=False)

    # m1 同時帶有 glasses 與 眼鏡（合併後應去重且保序）
    tag_mgr.set_manga_tags("m1", [auto_id, t_en["id"], t_tc["id"], t_solo["id"]])
    # m2 僅帶有 眼镜（合併後應指向 眼鏡）
    tag_mgr.set_manga_tags("m2", [t_sc["id"], t_unknown["id"]])

    mapping = {
        "glasses": "眼鏡",
        "眼镜": "眼鏡",
        "眼鏡": "眼鏡",
        "swimsuit": "泳裝",
        "rare_en_keep": "rare_en_keep",
    }
    stats = tag_mgr.localize_user_tags(lambda n: mapping.get(n, n))
    assert stats == {"scanned": 5, "renamed": 1, "merged": 2, "unchanged": 2}

    # is_auto=True 不受影響
    all_defs = tag_mgr.get_all_definitions()
    auto_def = next(t for t in all_defs if t["id"] == auto_id)
    assert auto_def["name"] == "sole female"
    assert auto_def["is_auto"] is True

    # 使用者標籤僅存 眼鏡、泳裝、rare_en_keep
    user_names = [t["name"] for t in tag_mgr.get_all_user_definitions()]
    assert user_names == ["眼鏡", "泳裝", "rare_en_keep"]

    # 漫畫標記對應完整遷移、保序且去重
    assert [t["name"] for t in tag_mgr.get_tags_for_manga_with_names("m1")] == [
        "sole female",
        "眼鏡",
        "泳裝",
    ]
    assert [t["name"] for t in tag_mgr.get_tags_for_manga_with_names("m2")] == [
        "眼鏡",
        "rare_en_keep",
    ]


def test_tag_manager_localize_p3_rollback_on_save_failure(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)

    tag_mgr = TagManager()
    t_en = tag_mgr.add_definition("glasses", is_auto=False)
    t_tc = tag_mgr.add_definition("眼鏡", is_auto=False)
    tag_mgr.set_manga_tags("m1", [t_en["id"]])

    def_file = tmp_path / "tag_definitions.json"
    before_disk = json.loads(def_file.read_text(encoding="utf-8"))

    # 情境 A：_save_definitions 失敗 → 記憶體完整回滾並回傳 None
    monkeypatch.setattr(tag_mgr, "_save_definitions", lambda: False)
    assert tag_mgr.localize_user_tags(lambda n: "眼鏡" if n == "glasses" else n) is None
    assert [t["name"] for t in tag_mgr.get_all_user_definitions()] == ["glasses", "眼鏡"]
    assert tag_mgr.get_manga_tags("m1") == [t_en["id"]]

    # 情境 B：_save_definitions 成功但 _save_mappings 失敗 → 記憶體與磁碟定義檔雙雙回滾
    monkeypatch.undo()
    _patch_dirs(tmp_path, monkeypatch)
    monkeypatch.setattr(tag_mgr, "_save_mappings", lambda: False)
    assert tag_mgr.localize_user_tags(lambda n: "眼鏡" if n == "glasses" else n) is None
    assert [t["name"] for t in tag_mgr.get_all_user_definitions()] == ["glasses", "眼鏡"]
    assert tag_mgr.get_manga_tags("m1") == [t_en["id"]]
    assert json.loads(def_file.read_text(encoding="utf-8")) == before_disk


# ----------------------------------------------------------------------
# 4. ScrapeManager 在地化管線（Bangumi / DLsite / E-Hentai + 既有標籤轉換）
# ----------------------------------------------------------------------
def test_scrape_manager_localizes_all_sources_for_zh_tw_and_zh_cn(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)

    settings_mgr = SettingsManager()
    meta_mgr = MetadataManager()
    tag_mgr = TagManager()
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)

    fake_http = _FakeHttp(
        json_map={
            "db.text.json": {
                "head": {"sha": "9988776655"},
                "data": [
                    {
                        "namespace": "female",
                        "data": {"glasses": {"name": "眼镜"}},
                    }
                ],
            },
            "product.json?workno=RJ01234567": [
                {
                    "workno": "RJ01234567",
                    "work_name": "學園故事",
                    "maker_name": "星光社團",
                    "intro_s": "繁體中文簡介與漫畫劇情",
                    "site_id": "maniax",
                    "genres": [{"name": "純愛"}, {"name": "眼鏡"}, {"name": "眼镜"}],
                }
            ],
        },
        text_map={
            "e-hentai.org/?f_search=": '<a href="https://e-hentai.org/g/555666/aabbccddee/">hit</a>',
        },
        post_map={
            "api.bgm.tv/v0/search/subjects": {
                "data": [
                    {
                        "id": 12345,
                        "type": 1,
                        "name": "测试漫画",
                        "name_cn": "测试漫画",
                        "summary": "这是一段来自 Bangumi 的简体中文漫画简介。",
                        "images": {"common": "https://lain.bgm.tv/r/400/pic/cover/l/01/02/12345.jpg"},
                        "meta_tags": ["漫画", "眼鏡"],
                        "tags": [{"name": "眼镜", "count": 50}],
                    }
                ]
            },
            "api.e-hentai.org/api.php": {
                "gmetadata": [
                    {
                        "gid": 555666,
                        "token": "aabbccddee",
                        "title": "Test Doujin",
                        "title_jpn": "テスト同人",
                        "thumb": "https://ehgt.org/t/55/56/555666.jpg",
                        "tags": ["female:glasses", "female:untranslated_custom"],
                    }
                ]
            },
        },
    )
    monkeypatch.setattr(scrape_mgr, "_build_http_client", lambda timeout=15.0: fake_http)

    # A. zh-TW：Bangumi 簡體簡介與標籤轉繁體並去重（眼鏡／眼镜合併為單一標籤）
    settings_mgr.set("lang", "zh-TW")
    bgm_res = scrape_mgr.search_single(
        {"id": "m_bgm", "name": "测试漫画", "type": "folder", "full_path": str(tmp_path)},
        sources=["bangumi"],
    )
    bgm_cand = bgm_res["candidates"][0]
    assert bgm_cand["summary"] == convert_for_lang("这是一段来自 Bangumi 的简体中文漫画简介。", "zh-TW")
    assert convert_for_lang("漫画", "zh-TW") in bgm_cand["tags"]
    if is_opencc_available():
        assert bgm_cand["tags"].count("眼鏡") == 1
        assert "眼镜" not in bgm_cand["tags"]

    # B. zh-TW：E-Hentai 首次刮削自動引導下載字典，翻譯已知標籤並保留未知英文原文
    assert scrape_mgr.get_ehtag_dict_status()["installed"] is False
    eh_res = scrape_mgr.search_single(
        {"id": "m_eh", "name": "テスト同人", "type": "folder", "full_path": str(tmp_path)},
        sources=["ehentai"],
    )
    assert scrape_mgr.get_ehtag_dict_status()["installed"] is True
    eh_cand = eh_res["candidates"][0]
    assert eh_cand["tags"] == [convert_for_lang("眼镜", "zh-TW"), "untranslated_custom"]

    # C. zh-CN：DLsite 繁體簡介與標籤轉簡體並去重
    settings_mgr.set("lang", "zh-CN")
    dlsite_res = scrape_mgr.search_single(
        {"id": "m_dl", "name": "[RJ01234567] 學園故事", "type": "folder", "full_path": str(tmp_path)},
        sources=["dlsite"],
    )
    dl_cand = dlsite_res["candidates"][0]
    assert dl_cand["summary"] == convert_for_lang("繁體中文簡介與漫畫劇情", "zh-CN")
    if is_opencc_available():
        assert dl_cand["tags"].count("眼镜") == 1
        assert "眼鏡" not in dl_cand["tags"]


def test_scrape_manager_dedup_after_zh_conversion_mocked(tmp_path, monkeypatch):
    """即使測試環境未安裝 opencc，也透過模擬轉換器驗證繁簡正規化後的簡介轉換與標籤去重。"""
    import backend.scrapers.manager as manager_mod

    _patch_dirs(tmp_path, monkeypatch)

    def _fake_convert(text: str, lang: str) -> str:
        low = (lang or "").lower()
        if low.startswith("zh-tw"):
            return text.replace("眼镜", "眼鏡").replace("简体简介", "繁體簡介")
        if low.startswith("zh-cn"):
            return text.replace("眼鏡", "眼镜").replace("繁體簡介", "简体简介")
        return text

    monkeypatch.setattr(manager_mod, "convert_for_lang", _fake_convert)
    monkeypatch.setattr(ehtag_dict_mod, "convert_for_lang", _fake_convert)

    settings_mgr = SettingsManager()
    meta_mgr = MetadataManager()
    tag_mgr = TagManager()
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)

    # zh-TW：Bangumi 簡體簡介轉繁體，且「眼鏡」與「眼镜」合併去重
    settings_mgr.set("lang", "zh-TW")
    cand_bgm = ScrapeCandidate(
        source="bangumi",
        source_id="1",
        title="測試",
        summary="這是简体简介",
        tags=["眼鏡", "眼镜", "純愛"],
    )
    scrape_mgr._localize_candidate(cand_bgm)
    assert cand_bgm.summary == "這是繁體簡介"
    assert cand_bgm.tags == ["眼鏡", "純愛"]

    # zh-CN：DLsite 繁體簡介轉簡體，且「眼鏡」與「眼镜」合併去重
    settings_mgr.set("lang", "zh-CN")
    cand_dl = ScrapeCandidate(
        source="dlsite",
        source_id="RJ1",
        title="測試",
        summary="這是繁體簡介",
        tags=["眼鏡", "眼镜"],
    )
    scrape_mgr._localize_candidate(cand_dl)
    assert cand_dl.summary == "這是简体简介"
    assert cand_dl.tags == ["眼镜"]


def test_scrape_manager_localize_existing_tags_zh_and_en(tmp_path, monkeypatch):
    _patch_dirs(tmp_path, monkeypatch)

    settings_mgr = SettingsManager()
    meta_mgr = MetadataManager()
    tag_mgr = TagManager()
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)

    # 預放英文舊標籤、簡體重複標籤與未知英文標籤
    t_sole = tag_mgr.add_definition("sole female", is_auto=False)
    t_glasses = tag_mgr.add_definition("glasses", is_auto=False)
    t_sc_glasses = tag_mgr.add_definition("眼镜", is_auto=False)
    t_keep = tag_mgr.add_definition("mystery_en_tag", is_auto=False)
    tag_mgr.set_manga_tags("m1", [t_sole["id"], t_glasses["id"], t_sc_glasses["id"], t_keep["id"]])

    # 英文語系：不觸發下載、不改動標籤
    settings_mgr.set("lang", "en")
    offline_http = _FakeHttp(json_map={"db.text.json": ScraperNetworkError("offline")})
    monkeypatch.setattr(scrape_mgr, "_build_http_client", lambda timeout=15.0: offline_http)
    en_res = scrape_mgr.localize_existing_tags()
    assert en_res is not None
    assert en_res["lang"] == "en"
    assert en_res["renamed"] == 0
    assert en_res["merged"] == 0
    assert len(offline_http.calls) == 0

    # 繁中語系（斷網退回內建離線字典）：sole female、glasses 轉中文並與 眼镜 合併，mystery_en_tag 保留
    settings_mgr.set("lang", "zh-TW")
    zh_res = scrape_mgr.localize_existing_tags()
    assert zh_res is not None
    assert zh_res["lang"] == "zh-TW"
    assert zh_res["scanned"] == 4
    assert zh_res["renamed"] + zh_res["merged"] >= 2
    assert "dict_status" in zh_res
    assert zh_res["dict_status"]["builtin_count"] == BUILTIN_EHTAG_COUNT

    final_names = [t["name"] for t in tag_mgr.get_tags_for_manga_with_names("m1")]
    assert convert_for_lang(BUILTIN_EHTAG_ENTRIES["female:sole female"], "zh-TW") in final_names
    assert convert_for_lang(BUILTIN_EHTAG_ENTRIES["female:glasses"], "zh-TW") in final_names
    assert "mystery_en_tag" in final_names
    assert "sole female" not in final_names
    assert "glasses" not in final_names


def test_ehtag_dict_url_priority_and_cancel_skips_cooldown(tmp_path, monkeypatch):
    """驗證 EhTag 鏡像優先使用 master 分支（避免 releases/latest 404），且取消下載不寫入冷卻期。"""
    _patch_dirs(tmp_path, monkeypatch)

    # 1. master 分支鏡像（jsDelivr / raw.githubusercontent）必須排在 releases/latest 之前
    assert len(EHTAG_DICT_URLS) >= 2
    assert "cdn.jsdelivr.net/gh/EhTagTranslation/DatabaseReleases@master/db.text.json" in EHTAG_DICT_URLS[0]
    assert "raw.githubusercontent.com/EhTagTranslation/DatabaseReleases/master/db.text.json" in EHTAG_DICT_URLS[1]
    assert "releases/latest" not in EHTAG_DICT_URLS[0]

    # 2. 遭使用者取消時：立即停止嘗試其餘鏡像、回傳 False、且不記錄冷卻期
    eh_dict = EhTagDictionary()
    cancel_http = _FakeHttp(json_map={"db.text.json": ScraperCancelledError("使用者已取消")})
    assert eh_dict.ensure_ready(cancel_http, lang="zh-TW") is False
    assert len(cancel_http.calls) == 1

    # 立刻換上正常連線重試，不應被冷卻期阻擋
    raw_db = {
        "head": {"sha": "abc1234567"},
        "data": [{"namespace": "female", "data": {"glasses": {"name": "眼镜"}}}],
    }
    ok_http = _FakeHttp(json_map={"db.text.json": raw_db})
    assert eh_dict.ensure_ready(ok_http, lang="zh-TW") is True
    assert eh_dict.get_status()["installed"] is True


def test_local_info_json_namespaced_tags_translated_in_chinese_locale(tmp_path, monkeypatch):
    """驗證本地 info.json 同時含 raw_tags 與 tags 時，在中文語系仍會正確透過字典翻譯並保留額外標籤。"""
    _patch_dirs(tmp_path, monkeypatch)

    manga_dir = tmp_path / "local_doujin"
    manga_dir.mkdir()
    (manga_dir / "info.json").write_text(
        json.dumps(
            {
                "title": "本地範例",
                "description": "本地簡介",
                "tags": ["female:sole female", "female:glasses", "自訂本地標籤"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    settings_mgr = SettingsManager()
    settings_mgr.set("lang", "zh-TW")
    meta_mgr = MetadataManager()
    tag_mgr = TagManager()
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)
    # 阻斷外網以驗證離線內建備援字典
    monkeypatch.setattr(scrape_mgr.ehtag_dict, "ensure_ready", lambda *a, **kw: False)

    res = scrape_mgr.search_single(
        {"id": "loc1", "name": "local_doujin", "type": "folder", "full_path": str(manga_dir)},
        sources=["local"],
    )
    assert len(res["candidates"]) == 1
    tags = res["candidates"][0]["tags"]
    assert "sole female" not in tags
    assert "glasses" not in tags
    assert convert_for_lang(BUILTIN_EHTAG_ENTRIES["female:glasses"], "zh-TW") in tags
    assert "自訂本地標籤" in tags
