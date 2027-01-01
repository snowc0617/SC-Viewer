"""
同人誌檔名清洗與標題相似度單元測試
==================================
驗證 RJ/BJ/VJ 編號偵測、社團/作者/活動/漢化雜訊剝離，以及相似度門檻計算。
"""

from backend.scrapers.filename_parser import (
    extract_dlsite_code,
    normalize_title_for_match,
    parse_doujin_filename,
    title_similarity,
)


def test_extract_dlsite_code_variants():
    assert extract_dlsite_code("[RJ123456] 測試作品") == "RJ123456"
    assert extract_dlsite_code("rj01234567_夏休み") == "RJ01234567"
    assert extract_dlsite_code("(BJ987654) 商業本.cbz") == "BJ987654"
    assert extract_dlsite_code("VJ0123456") == "VJ0123456"
    assert extract_dlsite_code("沒有編號的同人誌") is None
    # 夾在英數中間的誤匹配不可視為獨立編號
    assert extract_dlsite_code("ABCRJ123456XYZ") is None


def test_parse_standard_doujin_filename():
    parsed = parse_doujin_filename(
        "(C103) [黒本君 (くろもと)] 放課後の秘密 (ブルーアーカイブ) [中国翻訳] [無修正] [DL版]"
    )
    assert parsed["dlsite_code"] is None
    assert parsed["circle"] == "黒本君"
    assert parsed["artist"] == "くろもと"
    assert parsed["clean_title"] == "放課後の秘密"
    assert parsed["search_query"] == "放課後の秘密"


def test_parse_dlsite_filename_prefers_code_as_search_query():
    parsed = parse_doujin_filename("[RJ01234567] [某社團] 魔法少女の休日 [中文版].zip")
    assert parsed["dlsite_code"] == "RJ01234567"
    assert parsed["artist"] == "某社團"
    assert parsed["clean_title"] == "魔法少女の休日"
    assert parsed["search_query"] == "RJ01234567"


def test_title_similarity_matching():
    assert normalize_title_for_match("ＡＢＣ　123！") == "abc123"
    assert title_similarity("放課後の秘密", "放課後の秘密") == 1.0
    assert title_similarity("放課後の秘密", "放課後の秘密 [DL版]") == 1.0
    # 主標題包含於附帶簡短副標的標題應為高分
    assert title_similarity("魔法少女の休日", "魔法少女の休日 ～夏編～") >= 0.80
    # 完全無關作品應低分
    assert title_similarity("放課後の秘密", "宇宙戦艦ヤマト") < 0.30


def test_parse_bilingual_chinese_prefixed_doujin_filenames():
    # 中文譯名前置 + 漢化組 + 活動 + [社團 (作者)] + 日文原標題 + (原作) + [中国翻訳]
    p1 = parse_doujin_filename(
        "于色彩中、再度绽放的满天星 [碧蓝档案同人组] (C107) [愛をこめて (イブ)] 色彩にて、再び咲くカスミソウ (ブルーアーカイブ) [中国翻訳]"
    )
    assert p1["circle"] == "愛をこめて"
    assert p1["artist"] == "イブ"
    assert p1["clean_title"] == "色彩にて、再び咲くカスミソウ"

    # 漢化組前置 + 活動 + [社團 (作者)] + 原標題
    p2 = parse_doujin_filename(
        "[禁漫漢化組-檔案啟動分部](C102)[Deadnoodles (ゴミョン)] 先生はどんなムツキが好き？ (ブルーアーカイブ)"
    )
    assert p2["circle"] == "Deadnoodles"
    assert p2["artist"] == "ゴミョン"
    assert p2["clean_title"] == "先生はどんなムツキが好き？"

    # 中文譯名前置 + 單作者方括號
    p3 = parse_doujin_filename("永别了 绘梨 [綠茶漢化] [藤本树] さよなら絵梨")
    assert p3["artist"] == "藤本树"
    assert p3["clean_title"] == "さよなら絵梨"

    # 雙邊清洗後，拿日文原標題比對 E-Hentai 完整日文畫廊標題應為 1.0
    assert (
        title_similarity(
            p1["clean_title"],
            "(C107) [愛をこめて (イブ)] 色彩にて、再び咲くカスミソウ (ブルーアーカイブ) [中国翻訳]",
        )
        == 1.0
    )
