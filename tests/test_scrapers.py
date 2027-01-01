"""
同人誌刮削引擎離線單元測試
==========================
涵蓋：
- LocalMetadataScraper（資料夾與 ZIP 壓縮檔記憶體讀取 ComicInfo.xml / info.json / galleryinfo.txt）
- DLsiteScraper（product.json + 商品頁 HTML 簡介抽取 + 關鍵字搜尋 + 多語系 Accept-Language / locale）
- BangumiScraper（REST API v0 搜尋 + User-Agent + 多語標題偏好 + 標籤合併排序去重 + 縮圖正規化）
- EHentaiScraper（封面 SHA-1 / 標題搜尋 + gdata API + 限流偵測）
- EhTagDictionary（db.text.json 解析、多語翻譯、命名空間白名單、優雅降級）
- ScrapeManager（單本搜尋/套用追加與覆蓋、縮圖代理 Referer、整庫批次高信心過濾/跳過已刮/強制重刮/中途取消/錯誤隔離）
"""

import socket
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.main as main_mod
import backend.metadata as metadata_mod
import backend.scrapers.ehtag_dict as ehtag_dict_mod
import backend.settings as settings_mod
import backend.tags as tags_mod
from backend.metadata import MetadataManager
from backend.scrapers import VALID_SOURCES, ScrapeCandidate, ScraperNetworkError, ScraperRateLimitError
from backend.scrapers.bangumi import BANGUMI_USER_AGENT, BangumiScraper
from backend.scrapers.dlsite import DLsiteScraper, extract_summary_from_work_html
from backend.scrapers.ehentai import EHentaiScraper, compute_sha1_hex
from backend.scrapers.ehtag_dict import EhTagDictionary, parse_ehtag_database
from backend.scrapers.http_client import (
    ScraperCancelledError,
    ScraperHttpClient,
    is_allowed_image_host,
    validate_proxy_url,
)
from backend.scrapers.local_meta import LocalMetadataScraper
from backend.scrapers.manager import ScrapeManager
from backend.settings import SettingsManager
from backend.tags import TagManager


class _FakeHttpClient:
    """可預編程回應的離線假 HTTP 客戶端"""

    def __init__(self, text_map=None, json_map=None, post_map=None, image_map=None):
        self.text_map = text_map or {}
        self.json_map = json_map or {}
        self.post_map = post_map or {}
        self.image_map = image_map or {}
        self.calls = []
        self.request_details = []

    def get_text(self, url, **kwargs):
        self.calls.append(("GET_TEXT", url))
        self.request_details.append(("GET_TEXT", url, kwargs))
        for key, val in self.text_map.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        return ""

    def get_json(self, url, **kwargs):
        self.calls.append(("GET_JSON", url))
        self.request_details.append(("GET_JSON", url, kwargs))
        for key, val in self.json_map.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        return []

    def post_json(self, url, payload, **kwargs):
        self.calls.append(("POST_JSON", url, payload))
        self.request_details.append(("POST_JSON", url, payload, kwargs))
        for key, val in self.post_map.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        return {}

    def get_image_bytes(self, url, **kwargs):
        self.calls.append(("GET_IMAGE", url))
        self.request_details.append(("GET_IMAGE", url, kwargs))
        for key, val in self.image_map.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        return b"\xff\xd8\xff\xd9", "image/jpeg"


# ----------------------------------------------------------------------
# Proxy 驗證與縮圖白名單防 SSRF
# ----------------------------------------------------------------------
def test_proxy_validation_and_image_host_allowlist():
    assert validate_proxy_url("") == ""
    assert validate_proxy_url("http://127.0.0.1:7890") == "http://127.0.0.1:7890"
    assert validate_proxy_url("https://proxy.example.com:8080") == "https://proxy.example.com:8080"

    with pytest.raises(ValueError):
        validate_proxy_url("file:///etc/passwd")
    with pytest.raises(ValueError):
        validate_proxy_url("ftp://127.0.0.1:21")
    with pytest.raises(ValueError):
        validate_proxy_url("not-a-url")

    assert is_allowed_image_host("https://img.dlsite.jp/modpub/images2/work/doujin/RJ01234000/RJ01234567_img_main.jpg") is True
    assert is_allowed_image_host("https://lain.bgm.tv/r/400/pic/cover/l/12/34/12345_abcde.jpg") is True
    assert is_allowed_image_host("https://ehgt.org/t/ab/cd/12345.jpg") is True
    assert is_allowed_image_host("http://img.dlsite.jp/insecure.jpg") is False
    assert is_allowed_image_host("http://lain.bgm.tv/insecure.jpg") is False
    assert is_allowed_image_host("https://127.0.0.1/secret.jpg") is False
    assert is_allowed_image_host("https://evil.example.com/ehgt.org/x.jpg") is False
    assert is_allowed_image_host("https://evil.example.com/lain.bgm.tv/x.jpg") is False
    assert VALID_SOURCES == ("local", "dlsite", "bangumi", "ehentai")


# ----------------------------------------------------------------------
# LocalMetadataScraper
# ----------------------------------------------------------------------
def test_local_scraper_reads_folder_comicinfo_xml(tmp_path):
    manga_dir = tmp_path / "測試作品"
    manga_dir.mkdir()
    (manga_dir / "ComicInfo.xml").write_text(
        """<?xml version="1.0" encoding="utf-8"?>
        <ComicInfo>
          <Title>異世界咖啡廳</Title>
          <Summary>這是從 ComicInfo 讀取的繁中簡介。</Summary>
          <Tags>奇幻, 日常, 純愛</Tags>
          <Genre>同人誌, 日常</Genre>
        </ComicInfo>""",
        encoding="utf-8",
    )

    cand = LocalMetadataScraper().read_for_manga({
        "type": "folder",
        "full_path": str(manga_dir),
        "name": "測試作品",
    })
    assert cand is not None
    assert cand.source == "local"
    assert cand.confidence == "exact"
    assert cand.summary == "這是從 ComicInfo 讀取的繁中簡介。"
    assert cand.tags == ["奇幻", "日常", "純愛", "同人誌"]


def test_local_scraper_reads_zip_info_json_in_memory(tmp_path):
    cbz = tmp_path / "sample.cbz"
    with zipfile.ZipFile(cbz, "w") as zf:
        zf.writestr(
            "info.json",
            '{"title": "壓縮檔內作品", "description": "壓縮檔簡介", "tags": {"female": ["glasses"], "parody": ["original"]}}',
        )

    cand = LocalMetadataScraper().read_for_manga({
        "type": "archive",
        "full_path": str(cbz),
        "name": "sample",
    })
    assert cand is not None
    assert cand.source_id == "info.json"
    assert cand.summary == "壓縮檔簡介"
    assert "female:glasses" in cand.raw_tags
    assert "glasses" in cand.tags


# ----------------------------------------------------------------------
# DLsiteScraper
# ----------------------------------------------------------------------
def test_dlsite_fetch_by_code_and_html_summary():
    sample_html = """
    <html><body>
      <div itemprop="description" class="work_parts_container">
        <p>第一段繁體中文完整介紹文字，描述主角的日常故事。</p>
        <p>第二段補充說明內容。</p>
      </div>
      <div class="work_parts_area">end</div>
    </body></html>
    """
    assert "第一段繁體中文完整介紹文字" in extract_summary_from_work_html(sample_html)

    fake_http = _FakeHttpClient(
        json_map={
            "product.json?workno=RJ01234567": [
                {
                    "workno": "RJ01234567",
                    "work_name": "夏天的同人誌",
                    "maker_name": "星光社團",
                    "intro_s": "短簡介",
                    "site_id": "maniax",
                    "image_main": {"url": "//img.dlsite.jp/test/main.jpg"},
                    "genres": [{"name": "純愛"}, {"name": "學園"}],
                }
            ]
        },
        text_map={"product_id/RJ01234567.html": sample_html},
    )

    scraper = DLsiteScraper(fake_http, lang="zh-TW")
    cand = scraper.fetch_by_code("RJ01234567", fetch_full_summary=True)
    assert cand is not None
    assert cand.source == "dlsite"
    assert cand.confidence == "exact"
    assert cand.match_reason == "dlsite_code"
    assert "第一段繁體中文完整介紹文字" in cand.summary
    assert cand.tags == ["星光社團", "純愛", "學園"]
    assert cand.thumb_url == "https://img.dlsite.jp/test/main.jpg"


# ----------------------------------------------------------------------
# EHentaiScraper & EhTagDictionary
# ----------------------------------------------------------------------
def test_ehentai_cover_hash_and_rate_limit():
    cover_sha1 = compute_sha1_hex(b"fake-cover-bytes")
    fake_http = _FakeHttpClient(
        text_map={
            f"f_shash={cover_sha1}": '<a href="https://e-hentai.org/g/123456/abcdef1234/">link</a>',
            "f_search=banned": "Your IP address has been temporarily banned due to excessive requests.",
        },
        post_map={
            "api.e-hentai.org/api.php": {
                "gmetadata": [
                    {
                        "gid": 123456,
                        "token": "abcdef1234",
                        "title": "[Circle] English Title",
                        "title_jpn": "[社團] 日文標題",
                        "thumb": "https://ehgt.org/t/12/34/123456.jpg",
                        "tags": ["female:glasses", "language:chinese", "artist:alice"],
                    }
                ]
            }
        },
    )

    eh = EHentaiScraper(fake_http)
    found = eh.search("ignored", cover_sha1=cover_sha1)
    assert len(found) == 1
    assert found[0].confidence == "exact"
    assert found[0].match_reason == "cover_hash"
    assert found[0].title == "[社團] 日文標題"
    assert "female:glasses" in found[0].raw_tags

    with pytest.raises(ScraperRateLimitError):
        eh.search("banned")


def test_ehtag_dictionary_update_and_translate(tmp_path, monkeypatch):
    monkeypatch.setattr(ehtag_dict_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(ehtag_dict_mod, "EHTAG_DICT_FILE", tmp_path / "ehtag_dict.json")

    raw_db = {
        "head": {"sha": "1234567890abcdef"},
        "data": [
            {
                "namespace": "female",
                "data": {
                    "glasses": {"name": "眼镜"},
                    "ponytail": {"name": "马尾"},
                },
            },
            {
                "namespace": "language",
                "data": {"chinese": {"name": "中文"}},
            },
        ],
    }
    parsed = parse_ehtag_database(raw_db)
    assert parsed["female:glasses"] == "眼镜"

    fake_http = _FakeHttpClient(json_map={"db.text.json": raw_db})
    eh_dict = EhTagDictionary()
    assert eh_dict.get_status()["installed"] is False

    status = eh_dict.update_from_remote(fake_http)
    assert status["installed"] is True
    assert status["entry_count"] == 3

    # 中文翻譯 + 過濾 language 命名空間 + 未收錄標籤退回英文
    from backend.scrapers.zh_convert import convert_for_lang

    zh_tags = eh_dict.translate_tags(
        ["female:glasses", "female:unknown_tag", "language:chinese", "artist:bob"],
        allowed_namespaces=["female", "artist"],
        lang="zh-TW",
    )
    assert zh_tags == [convert_for_lang("眼镜", "zh-TW"), "unknown_tag", "bob"]

    # 英文語系保留英文
    en_tags = eh_dict.translate_tags(
        ["female:glasses", "artist:bob"],
        allowed_namespaces=["female", "artist"],
        lang="en",
    )
    assert en_tags == ["glasses", "bob"]


# ----------------------------------------------------------------------
# ScrapeManager：單本套用 + 整庫批次刮削
# ----------------------------------------------------------------------
def test_scrape_manager_apply_append_vs_replace_and_batch(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", tmp_path / "metadata.json")
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", tmp_path / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", tmp_path / "manga_tags.json")
    monkeypatch.setattr(ehtag_dict_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(ehtag_dict_mod, "EHTAG_DICT_FILE", tmp_path / "ehtag_dict.json")

    settings_mgr = SettingsManager()
    meta_mgr = MetadataManager()
    tag_mgr = TagManager()
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)

    # 預先放一個自動標籤 + 一個既有自訂標籤
    auto_tid = tag_mgr.ensure_auto_definition("作者A")
    manual_tag = tag_mgr.add_definition("原本標籤", is_auto=False)
    tag_mgr.set_manga_tags("m1", [auto_tid, manual_tag["id"]])

    # 1. append 模式：保留原標籤並新增刮削標籤（皆為 is_auto=False）
    res1 = scrape_mgr.apply_result(
        "m1",
        summary="新簡介",
        tags=["純愛", "眼鏡"],
        apply_summary=True,
        apply_tags=True,
        tag_mode="append",
        source="dlsite",
        source_id="RJ111111",
    )
    assert res1 is not None
    names1 = [t["name"] for t in res1["tags"]]
    assert names1 == ["作者A", "原本標籤", "純愛", "眼鏡"]
    # 確認刮回來的標籤是標準自訂標籤（is_auto=False）
    pure_love_def = next(t for t in tag_mgr.get_all_definitions() if t["name"] == "純愛")
    assert pure_love_def["is_auto"] is False

    # 2. replace 模式：保留 is_auto=True 自動標籤，替換手動自訂標籤
    res2 = scrape_mgr.apply_result(
        "m1",
        summary="覆寫簡介",
        tags=["奇幻"],
        apply_summary=True,
        apply_tags=True,
        tag_mode="replace",
        source="dlsite",
        source_id="RJ111111",
    )
    assert res2 is not None
    names2 = [t["name"] for t in res2["tags"]]
    assert names2 == ["作者A", "奇幻"]
    assert meta_mgr.get_summary("m1") == "覆寫簡介"

    # 3. 整庫批次刮削（使用本地 ComicInfo.xml，零網路延遲）
    dir_ok = tmp_path / "m_ok"
    dir_ok.mkdir()
    (dir_ok / "ComicInfo.xml").write_text(
        "<ComicInfo><Summary>批次命中簡介</Summary><Tags>批次標籤1, 批次標籤2</Tags></ComicInfo>",
        encoding="utf-8",
    )
    dir_empty = tmp_path / "m_empty"
    dir_empty.mkdir()

    manga_list = [
        {"id": "m1", "name": "已刮過漫畫", "type": "folder", "full_path": str(dir_empty)},
        {"id": "m_ok", "name": "有本地檔漫畫", "type": "folder", "full_path": str(dir_ok)},
        {"id": "m_none", "name": "無匹配漫畫", "type": "folder", "full_path": str(dir_empty)},
    ]

    scrape_mgr.start_batch(manga_list, sources=["local"], force=False, delay_sec=1.0)
    # 等待背景批次執行完畢
    deadline = time.monotonic() + 5.0
    while scrape_mgr.is_batch_running() and time.monotonic() < deadline:
        time.sleep(0.05)

    st = scrape_mgr.get_batch_status()
    assert st["status"] == "completed"
    assert st["succeeded"] == 1
    assert st["skipped"] == 2  # m1（已刮過） + m_none（無匹配）
    assert st["failed"] == 0
    assert meta_mgr.get_summary("m_ok") == "批次命中簡介"
    ok_tag_names = [t["name"] for t in tag_mgr.get_tags_for_manga_with_names("m_ok")]
    assert ok_tag_names == ["批次標籤1", "批次標籤2"]


def test_dlsite_suggest_json_and_batch_fallback_to_ehentai(tmp_path, monkeypatch):
    """驗證 DLsite /suggest/ 優先查詢，以及 DLsite 403 時批次自動降級至 E-Hentai 不中斷。"""
    from backend.scrapers import ScraperNetworkError

    # 1. DLsite /suggest/ 回空且 HTML 搜尋回 403 → 優雅回傳空清單不拋錯
    fake_suggest_empty = _FakeHttpClient(
        json_map={"dlsite.com/suggest/": {"work": []}},
        text_map={"dlsite.com/maniax/fsr/": ScraperNetworkError("HTTP 請求失敗（403）：Forbidden")},
    )
    assert DLsiteScraper(fake_suggest_empty, lang="zh-TW").search("不存在的場販本") == []

    # 2. 批次刮削時 DLsite 全線 403，仍能順利切到 E-Hentai 命中並計為成功
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", tmp_path / "metadata.json")
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", tmp_path / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", tmp_path / "manga_tags.json")
    monkeypatch.setattr(ehtag_dict_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(ehtag_dict_mod, "EHTAG_DICT_FILE", tmp_path / "ehtag_dict.json")

    settings_mgr = SettingsManager()
    meta_mgr = MetadataManager()
    tag_mgr = TagManager()
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)

    fake_http = _FakeHttpClient(
        json_map={"dlsite.com/": ScraperNetworkError("HTTP 請求失敗（403）：Forbidden")},
        text_map={
            "dlsite.com/": ScraperNetworkError("HTTP 請求失敗（403）：Forbidden"),
            "e-hentai.org/?f_search=": '<a href="https://e-hentai.org/g/777888/aabbccddee/">hit</a>',
        },
        post_map={
            "api.e-hentai.org/api.php": {
                "gmetadata": [
                    {
                        "gid": 777888,
                        "token": "aabbccddee",
                        "title": "(C107) [Ai] Kasumisou",
                        "title_jpn": "(C107) [愛をこめて (イブ)] 色彩にて、再び咲くカスミソウ (ブルーアーカイブ)",
                        "thumb": "https://ehgt.org/t/77/88/777888.jpg",
                        "tags": ["female:sole female", "parody:blue archive"],
                    }
                ]
            }
        },
    )
    monkeypatch.setattr(scrape_mgr, "_build_http_client", lambda timeout=15.0: fake_http)

    manga_list = [
        {
            "id": "ba01",
            "name": "于色彩中、再度绽放的满天星 [碧蓝档案同人组] (C107) [愛をこめて (イブ)] 色彩にて、再び咲くカスミソウ (ブルーアーカイブ) [中国翻訳]",
            "type": "folder",
            "full_path": str(tmp_path),
        }
    ]
    scrape_mgr.start_batch(manga_list, sources=["dlsite", "ehentai"], force=True, delay_sec=0.0)
    deadline = time.monotonic() + 5.0
    while scrape_mgr.is_batch_running() and time.monotonic() < deadline:
        time.sleep(0.05)

    st = scrape_mgr.get_batch_status()
    assert st["status"] == "completed"
    assert st["succeeded"] == 1
    assert st["failed"] == 0
    from backend.scrapers.ehtag_builtin import BUILTIN_EHTAG_ENTRIES
    from backend.scrapers.zh_convert import convert_for_lang

    tag_names = [t["name"] for t in tag_mgr.get_tags_for_manga_with_names("ba01")]
    assert convert_for_lang(BUILTIN_EHTAG_ENTRIES["female:sole female"], "zh-TW") in tag_names
    assert convert_for_lang(BUILTIN_EHTAG_ENTRIES["parody:blue archive"], "zh-TW") in tag_names


# ----------------------------------------------------------------------
# DLsite 多語系 Accept-Language 與 locale 適配
# ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "lang,expected_locale,expected_accept_lang",
    [
        ("zh-TW", "zh_TW", "zh-TW,zh;q=0.9,ja;q=0.8,en;q=0.7"),
        ("zh-CN", "zh_CN", "zh-CN,zh;q=0.9,ja;q=0.8,en;q=0.7"),
        ("en", "en_US", "en-US,en;q=0.9,ja;q=0.8"),
    ],
)
def test_dlsite_dynamic_accept_language_and_locale(lang, expected_locale, expected_accept_lang):
    fake_http = _FakeHttpClient(
        json_map={
            "product.json?workno=RJ01234567": [
                {
                    "workno": "RJ01234567",
                    "work_name": "Sample Title",
                    "intro_s": "short",
                    "site_id": "maniax",
                }
            ]
        },
        text_map={
            "product_id/RJ01234567.html": (
                '<div itemprop="description" class="work_parts_container">'
                "<p>This is a detailed product description longer than sixty characters for test.</p>"
                '</div><div class="work_parts_area">end</div>'
            )
        },
    )
    scraper = DLsiteScraper(fake_http, lang=lang)
    assert scraper.locale == expected_locale
    assert scraper._api_headers()["Accept-Language"] == expected_accept_lang
    assert scraper._html_headers()["Accept-Language"] == expected_accept_lang
    assert f"locale={expected_locale}" in scraper._api_headers()["Cookie"]
    assert f"locale={expected_locale}" in scraper._html_headers()["Cookie"]

    cand = scraper.fetch_by_code("RJ01234567", fetch_full_summary=True)
    assert cand is not None
    get_json_req = next(d for d in fake_http.request_details if d[0] == "GET_JSON")
    get_text_req = next(d for d in fake_http.request_details if d[0] == "GET_TEXT")
    assert f"locale={expected_locale}" in get_json_req[1]
    assert get_json_req[2]["headers"]["Accept-Language"] == expected_accept_lang
    assert f"locale={expected_locale}" in get_text_req[1]
    assert get_text_req[2]["headers"]["Accept-Language"] == expected_accept_lang


# ----------------------------------------------------------------------
# BangumiScraper 離線測試
# ----------------------------------------------------------------------
def test_bangumi_search_parsing_lang_tags_and_headers():
    bgm_response = {
        "data": [
            {
                "id": 384920,
                "type": 1,
                "name": "葬送のフリーレン",
                "name_cn": "葬送的芙莉蓮",
                "summary": "  打倒魔王後的勇者一行人，精靈魔法使芙莉蓮展開探索人心的旅程。  ",
                "images": {
                    "common": "http://lain.bgm.tv/r/400/pic/cover/l/aa/bb/384920.jpg",
                    "medium": "https://lain.bgm.tv/r/800/pic/cover/l/aa/bb/384920.jpg",
                    "large": "https://lain.bgm.tv/pic/cover/l/aa/bb/384920.jpg",
                },
                "meta_tags": ["漫畫", "奇幻", "  "],
                "tags": [
                    {"name": "治癒", "count": 50},
                    {"name": "冒險", "count": 120},
                    {"name": "奇幻", "count": 300},  # 與 meta_tags 重複應去重
                    {"name": "---", "count": 999},   # 純符號應過濾
                    {"name": "精靈", "count": 80},
                    {"name": "T5", "count": 40},
                    {"name": "T6", "count": 39},
                    {"name": "T7", "count": 38},
                    {"name": "T8", "count": 37},
                    {"name": "T9", "count": 36},
                    {"name": "T10", "count": 35},
                    {"name": "T11", "count": 34},
                    {"name": "T12", "count": 33},
                    {"name": "T13", "count": 32},
                    {"name": "T14", "count": 31},
                ],
            },
            {
                "id": 999001,
                "type": 1,
                "name": "まったく別の本",
                "name_cn": "",
                "summary": "",
                "images": {
                    "medium": "//lain.bgm.tv/r/800/pic/cover/l/cc/dd/999001.jpg",
                },
                "meta_tags": [],
                "tags": [],
            },
        ]
    }
    fake_http = _FakeHttpClient(post_map={"api.bgm.tv/v0/search/subjects": bgm_response})

    # 中文語系：優先 name_cn
    scraper_zh = BangumiScraper(fake_http, lang="zh-TW")
    results = scraper_zh.search("葬送的芙莉蓮", limit=6)
    assert len(results) == 2

    # 驗證請求端點、payload 與友善 User-Agent
    post_req = fake_http.request_details[0]
    assert post_req[0] == "POST_JSON"
    assert post_req[1] == "https://api.bgm.tv/v0/search/subjects?limit=6"
    assert post_req[2] == {
        "keyword": "葬送的芙莉蓮",
        "sort": "match",
        "filter": {"type": [1]},
    }
    assert post_req[3]["headers"]["User-Agent"] == BANGUMI_USER_AGENT

    top = results[0]
    assert top.source == "bangumi"
    assert top.source_id == "384920"
    assert top.source_url == "https://bgm.tv/subject/384920"
    assert top.title == "葬送的芙莉蓮"
    assert top.summary == "打倒魔王後的勇者一行人，精靈魔法使芙莉蓮展開探索人心的旅程。"
    assert top.thumb_url == "https://lain.bgm.tv/r/400/pic/cover/l/aa/bb/384920.jpg"
    assert top.confidence == "high"
    assert top.match_reason == "title_match"
    assert top.similarity == 1.0
    # meta_tags + 按 count 遞減排序之 tags，去重、過濾無意義符號，上限 12 個
    assert len(top.tags) == 12
    assert top.tags[:5] == ["漫畫", "奇幻", "冒險", "精靈", "治癒"]
    assert "---" not in top.tags

    # 第二筆 name_cn 為空應退回 name，且 // 縮圖轉 https://，低相似度為 low
    second = results[1]
    assert second.title == "まったく別の本"
    assert second.thumb_url == "https://lain.bgm.tv/r/800/pic/cover/l/cc/dd/999001.jpg"
    assert second.confidence == "low"

    # 英文語系：優先 name，且以日文標題搜尋同樣命中 high
    scraper_en = BangumiScraper(fake_http, lang="en")
    results_en = scraper_en.search("葬送のフリーレン", limit=5)
    assert results_en[0].title == "葬送のフリーレン"
    assert results_en[0].confidence == "high"

    # 空查詢不發出網路請求
    before_calls = len(fake_http.calls)
    assert scraper_zh.search("   ") == []
    assert len(fake_http.calls) == before_calls

    # 非 dict 回應拋出 ScraperNetworkError
    bad_http = _FakeHttpClient(post_map={"api.bgm.tv/v0/search/subjects": ["invalid"]})
    with pytest.raises(ScraperNetworkError):
        BangumiScraper(bad_http).search("測試")


# ----------------------------------------------------------------------
# ScrapeManager 整合 Bangumi：單本、批次與縮圖代理 Referer
# ----------------------------------------------------------------------
def test_scrape_manager_bangumi_single_batch_and_proxy_referer(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", tmp_path / "metadata.json")
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", tmp_path / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", tmp_path / "manga_tags.json")
    monkeypatch.setattr(ehtag_dict_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(ehtag_dict_mod, "EHTAG_DICT_FILE", tmp_path / "ehtag_dict.json")

    settings_mgr = SettingsManager()
    meta_mgr = MetadataManager()
    tag_mgr = TagManager()
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)

    fake_http = _FakeHttpClient(
        json_map={"dlsite.com/": ScraperNetworkError("HTTP 請求失敗（403）：Forbidden")},
        text_map={
            "dlsite.com/": ScraperNetworkError("HTTP 請求失敗（403）：Forbidden"),
            "e-hentai.org/?f_search=": '<a href="https://e-hentai.org/g/112233/aabbccddee/">hit</a>',
        },
        post_map={
            "api.bgm.tv/v0/search/subjects": {
                "data": [
                    {
                        "id": 456789,
                        "type": 1,
                        "name": "孤獨搖滾！",
                        "name_cn": "孤獨搖滾！",
                        "summary": "這是來自 Bangumi 的完整作品簡介，描述後藤一里加入團結樂團的青春故事。",
                        "images": {"common": "https://lain.bgm.tv/r/400/pic/cover/l/11/22/456789.jpg"},
                        "meta_tags": ["漫畫", "音樂"],
                        "tags": [{"name": "日常", "count": 90}],
                    }
                ]
            },
            "api.e-hentai.org/api.php": {
                "gmetadata": [
                    {
                        "gid": 112233,
                        "token": "aabbccddee",
                        "title": "Bocchi the Rock",
                        "title_jpn": "孤獨搖滾！",
                        "thumb": "https://ehgt.org/t/11/22/112233.jpg",
                        "tags": ["female:guitarist"],
                    }
                ]
            },
        },
    )
    monkeypatch.setattr(scrape_mgr, "_build_http_client", lambda timeout=15.0: fake_http)

    # 1. fetch_proxy_image 針對 bgm.tv 網域應送出 https://bgm.tv/ Referer
    scrape_mgr.fetch_proxy_image("https://lain.bgm.tv/r/400/pic/cover/l/11/22/456789.jpg")
    img_req = next(d for d in fake_http.request_details if d[0] == "GET_IMAGE")
    assert img_req[2]["referer"] == "https://bgm.tv/"

    # 2. search_single 使用 bangumi（帶 RJ 編號與社團前綴時應以清洗標題查詢）
    single = scrape_mgr.search_single(
        {"id": "bg01", "name": "[RJ01999999] [社團] 孤獨搖滾！ [漢化]", "type": "folder", "full_path": str(tmp_path)},
        sources=["bangumi"],
    )
    assert single["errors"] == []
    assert len(single["candidates"]) == 1
    assert single["candidates"][0]["source"] == "bangumi"
    assert single["candidates"][0]["source_id"] == "456789"

    # 3. 批次刮削：DLsite 403 被隔離 -> Bangumi 提供豐富簡介與標籤 -> E-Hentai 補充標籤但不覆蓋簡介
    manga_list = [
        {"id": "bg02", "name": "[作者] 孤獨搖滾！", "type": "folder", "full_path": str(tmp_path)},
    ]
    scrape_mgr.start_batch(manga_list, sources=["dlsite", "bangumi", "ehentai"], force=True, delay_sec=0.0)
    deadline = time.monotonic() + 5.0
    while scrape_mgr.is_batch_running() and time.monotonic() < deadline:
        time.sleep(0.05)

    st = scrape_mgr.get_batch_status()
    assert st["status"] == "completed"
    assert st["succeeded"] == 1
    assert st["failed"] == 0
    meta = meta_mgr.get("bg02")
    assert meta["source"] == "bangumi"
    assert meta["source_id"] == "456789"
    assert "後藤一里" in meta["summary"]
    tag_names = [t["name"] for t in tag_mgr.get_tags_for_manga_with_names("bg02")]
    assert "漫畫" in tag_names
    assert "日常" in tag_names
    assert "guitarist" in tag_names


# ----------------------------------------------------------------------
# 回歸測試：取消批次刮削絕不死鎖、即時中斷飛行中請求與 API 端點回應
# ----------------------------------------------------------------------
def test_cancel_batch_no_deadlock_and_flushes_completed(tmp_path, monkeypatch):
    """
    回歸測試：
    1. 批次狀態為 running 且卡在網路請求中時呼叫 cancel_batch() 必須於極短時間內返回（零死鎖）。
    2. get_batch_status() 可與 cancel_batch() 並發查詢而不阻塞。
    3. 取消後迅速轉為 cancelled，並將取消前已完成的項目落盤保存。
    """
    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", tmp_path / "metadata.json")
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", tmp_path / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", tmp_path / "manga_tags.json")
    monkeypatch.setattr(ehtag_dict_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(ehtag_dict_mod, "EHTAG_DICT_FILE", tmp_path / "ehtag_dict.json")

    settings_mgr = SettingsManager()
    meta_mgr = MetadataManager()
    tag_mgr = TagManager()
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)

    entered_second = threading.Event()
    aborted_event = threading.Event()

    class _BlockingHttp:
        def __init__(self):
            self.call_count = 0

        def set_cancel_event(self, ev):
            self._cancel_ev = ev

        def abort(self):
            aborted_event.set()

        def post_json(self, url, payload, **kwargs):
            self.call_count += 1
            if self.call_count == 1:
                return {
                    "data": [
                        {
                            "id": 1001,
                            "type": 1,
                            "name": "第一本測試漫畫",
                            "name_cn": "第一本測試漫畫",
                            "summary": "第一本已完成並應於取消時落盤的簡介。",
                            "images": {},
                            "meta_tags": ["漫畫"],
                            "tags": [],
                        }
                    ]
                }
            # 第二本模擬長時間阻塞的遠端連線，直到 abort() 觸發
            entered_second.set()
            aborted_event.wait(timeout=10.0)
            raise ScraperCancelledError("刮削請求已取消")

    monkeypatch.setattr(scrape_mgr, "_build_http_client", lambda timeout=15.0: _BlockingHttp())

    manga_list = [
        {"id": "c1", "name": "第一本測試漫畫", "type": "folder", "full_path": str(tmp_path)},
        {"id": "c2", "name": "第二本卡住漫畫", "type": "folder", "full_path": str(tmp_path)},
    ]
    scrape_mgr.start_batch(manga_list, sources=["bangumi"], force=True, delay_sec=1.0)

    # 等待進入第二本的網路請求（此時批次處於 running）
    assert entered_second.wait(timeout=4.0), "批次未進入第二本請求"
    assert scrape_mgr.get_batch_status()["status"] == "running"

    # 在含逾時保護的子執行緒中呼叫 cancel_batch()，證明絕不會死鎖
    cancel_result: dict = {}

    def _do_cancel():
        cancel_result["snapshot"] = scrape_mgr.cancel_batch()

    t_cancel = threading.Thread(target=_do_cancel, daemon=True)
    t_cancel.start()
    t_cancel.join(timeout=2.0)
    assert not t_cancel.is_alive(), "cancel_batch() 發生死鎖，未在 2 秒內返回！"
    assert cancel_result["snapshot"]["status"] in ("stopping", "cancelled")

    # 並發查詢 get_batch_status() 必須即時回應
    for _ in range(5):
        snap = scrape_mgr.get_batch_status()
        assert snap["status"] in ("stopping", "cancelled")

    # 等待背景批次執行緒乾淨收尾並落盤
    assert scrape_mgr.wait_for_batch(timeout=3.0) is True
    final_st = scrape_mgr.get_batch_status()
    assert final_st["status"] == "cancelled"
    assert final_st["succeeded"] == 1
    assert final_st["failed"] == 0
    assert final_st["finished_at"] != ""

    # 驗證第一本已落盤至 metadata.json（重新載入仍存在）
    reloaded_meta = MetadataManager()
    assert "第一本已完成" in reloaded_meta.get_summary("c1")


def test_http_client_abort_cancels_inflight_request_promptly(monkeypatch):
    """驗證 ScraperHttpClient.abort() 能於 1.5 秒內中斷卡在 15 秒逾時的真實 TCP 連線。"""
    import urllib.request

    # 隔離測試環境系統代理設定，確保連線直連本機 loopback 測試伺服器
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})

    accepted = threading.Event()
    release_server = threading.Event()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def _stall_server():
        srv.settimeout(5.0)
        try:
            conn, _addr = srv.accept()
            accepted.set()
            # 故意不回傳任何資料，模擬遠端伺服器卡死
            release_server.wait(timeout=5.0)
            conn.close()
        except OSError:
            pass
        finally:
            srv.close()

    t_srv = threading.Thread(target=_stall_server, daemon=True)
    t_srv.start()

    client = ScraperHttpClient(timeout=15.0)
    caught: list[BaseException] = []

    def _do_request():
        try:
            client.get_text(f"http://127.0.0.1:{port}/hang")
        except BaseException as exc:  # noqa: BLE001
            caught.append(exc)

    t_req = threading.Thread(target=_do_request, daemon=True)
    t_req.start()

    try:
        assert accepted.wait(timeout=3.0), "本機測試伺服器未收到連線"
        started_abort = time.monotonic()
        client.abort()
        t_req.join(timeout=2.0)
        elapsed = time.monotonic() - started_abort

        assert not t_req.is_alive(), "ScraperHttpClient.abort() 未能中斷飛行中的 HTTP 請求"
        assert elapsed < 1.5, f"中止耗時過長：{elapsed:.2f}s"
        assert len(caught) == 1
        assert isinstance(caught[0], ScraperCancelledError)
    finally:
        release_server.set()
        t_srv.join(timeout=2.0)


def test_api_batch_cancel_endpoint_returns_200_immediately(tmp_path, monkeypatch):
    """回歸測試：透過 FastAPI TestClient 呼叫 POST /api/scraper/batch/cancel 必須立即回傳 200 且不阻塞事件迴圈。"""
    config_dir = tmp_path / "user_config"
    manga_dir = tmp_path / "lib" / "測試漫畫"
    manga_dir.mkdir(parents=True)

    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", config_dir / "settings.json")
    monkeypatch.setattr(metadata_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(metadata_mod, "METADATA_FILE", config_dir / "metadata.json")
    monkeypatch.setattr(tags_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(tags_mod, "TAG_DEFINITIONS_FILE", config_dir / "tag_definitions.json")
    monkeypatch.setattr(tags_mod, "MANGA_TAGS_FILE", config_dir / "manga_tags.json")
    monkeypatch.setattr(ehtag_dict_mod, "USER_CONFIG_DIR", config_dir)
    monkeypatch.setattr(ehtag_dict_mod, "EHTAG_DICT_FILE", config_dir / "ehtag_dict.json")

    settings_mgr = SettingsManager()
    meta_mgr = MetadataManager()
    tag_mgr = TagManager()
    scrape_mgr = ScrapeManager(settings_mgr, meta_mgr, tag_mgr)

    in_flight = threading.Event()
    aborted = threading.Event()

    class _SlowHttp:
        def set_cancel_event(self, ev):
            self._ev = ev

        def abort(self):
            aborted.set()

        def post_json(self, url, payload, **kwargs):
            in_flight.set()
            aborted.wait(timeout=10.0)
            raise ScraperCancelledError("已取消")

    monkeypatch.setattr(scrape_mgr, "_build_http_client", lambda timeout=15.0: _SlowHttp())
    monkeypatch.setattr(main_mod, "settings_mgr", settings_mgr)
    monkeypatch.setattr(main_mod, "metadata_mgr", meta_mgr)
    monkeypatch.setattr(main_mod, "tag_mgr", tag_mgr)
    monkeypatch.setattr(main_mod, "scrape_mgr", scrape_mgr)
    monkeypatch.setattr(main_mod, "_current_root", str(tmp_path / "lib"))
    monkeypatch.setattr(
        main_mod,
        "_manga_list",
        [
            {
                "id": "api_cancel_1",
                "name": "測試漫畫",
                "relative_path": "測試漫畫",
                "full_path": str(manga_dir),
                "cover_path": "",
                "has_cover": False,
                "is_custom_cover": False,
                "file_count": 0,
                "date_modified": "2026-12-30T00:00:00",
                "type": "folder",
                "auto_tags": [],
            }
        ],
    )
    main_mod._scan_state.value = main_mod._ScanState.IDLE

    client = TestClient(main_mod.app)
    start_resp = client.post("/api/scraper/batch/start", json={"sources": ["bangumi"], "force": True})
    assert start_resp.status_code == 200
    assert in_flight.wait(timeout=3.0), "批次任務未啟動到網路請求階段"

    # 以逾時保護呼叫 POST /api/scraper/batch/cancel，驗證不死鎖事件迴圈
    resp_box: dict = {}

    def _call_cancel():
        resp_box["resp"] = client.post("/api/scraper/batch/cancel")

    t = threading.Thread(target=_call_cancel, daemon=True)
    t.start()
    t.join(timeout=2.0)
    assert not t.is_alive(), "POST /api/scraper/batch/cancel 發生事件迴圈死鎖！"

    cancel_resp = resp_box["resp"]
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] in ("stopping", "cancelled")

    # 後續請求必須保持暢通且快速轉為 cancelled
    status_resp = client.get("/api/status")
    assert status_resp.status_code == 200

    assert scrape_mgr.wait_for_batch(timeout=3.0) is True
    final_resp = client.get("/api/scraper/batch/status")
    assert final_resp.status_code == 200
    assert final_resp.json()["status"] == "cancelled"
