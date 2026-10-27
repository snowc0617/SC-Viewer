"""下一話推薦模組單元測試（backend/next_episode.py）"""

import pytest

from backend.next_episode import (
    SCORE_EXACT_NEAREST,
    SCORE_EXACT_NEXT,
    SCORE_FUZZY_SEQUEL,
    find_next_episode,
    parse_title,
)


# ==================================================================
# 階段一：標題清洗與特徵解析（parse_title）
# ==================================================================

class TestParseTitle:
    def test_strip_bracket_and_paren_tags(self):
        """方括號標籤全剝離、圓括號標籤剝離、實質括號內容保留"""
        parsed = parse_title(
            "[ごむはち (ゴム)] Hypnotized Princess (プリンセスコネクト!Re_Dive) "
            "[中国翻訳] [DL版].zip"
        )
        assert parsed is not None
        assert parsed.core_title == "Hypnotized Princess"
        assert parsed.episode_number is None

    def test_paren_keeps_real_text(self):
        """括號內的實質文字（作品名、主題詞）需保留"""
        parsed = parse_title("[Skai_kun] 胡桃、淫霊を浄める! (原神) [颠佬旅者汉化组].zip")
        assert parsed is not None
        assert "原神" in parsed.clean_series_title

    def test_tail_number(self):
        """詞尾數字（續作後綴）識別"""
        parsed = parse_title(
            "[ごむはち (ゴム)] Hypnotized Princess2 (プリンセスコネクト!ReDive) "
            "[中国翻訳] [DL版].zip"
        )
        assert parsed is not None
        assert parsed.episode_number == 2
        assert parsed.core_title == "Hypnotized Princess"

    def test_fullwidth_digits(self):
        """全形數字轉換（サンプル１話）"""
        parsed = parse_title("サンプル１話.zip")
        assert parsed is not None
        assert parsed.episode_number == 1

    def test_roman_range(self):
        """全形羅馬數字範圍（Ⅰ-Ⅲ → 1-3 → 3）"""
        parsed = parse_title(
            "[全彩乱涂机上色][さざれいと (大仲いと)] わたし…変えられちゃいました。"
            "Ⅰ-Ⅲ+総集编 ~アラサーOLがヤリチン大学生達のチ○ポにドハマリするまで~ "
            "[中国翻訳][疏碼].zip"
        )
        assert parsed is not None
        assert parsed.episode_number == 3

    def test_arabic_range(self):
        """阿拉伯數字範圍（1-2 → 2）"""
        parsed = parse_title("[メメ屋 (メメ50)] オカネダイスキ 1-2.zip")
        assert parsed is not None
        assert parsed.episode_number == 2

    def test_combined_range(self):
        """多卷合輯（1+2+辱 Vol.1 → 2），殘留連接符需清除"""
        parsed = parse_title(
            "[もすきーと音。 (ぐれーともす)] 清楚彼女、堕ちる。1+2+辱 Vol.1 "
            "[中文] [無修正].zip"
        )
        assert parsed is not None
        assert parsed.episode_number == 2
        assert "+" not in parsed.clean_series_title

    def test_marked_form(self):
        """標記形式（第3話）"""
        parsed = parse_title("サンプル 第3話.zip")
        assert parsed is not None
        assert parsed.episode_number == 3

    def test_magazine_round_number_ignored(self):
        """第11回 為雜誌回數不視為序號；part2 生效"""
        parsed = parse_title(
            "[満開開花] アンバサダープログラム第11回『人気配信者「こころちゃん」と"
            "「ハラミマート」のコラボキャンペーンが開催決定! 』part2 [無修正].zip"
        )
        assert parsed is not None
        assert parsed.episode_number == 2

    def test_chapter_code_ignored(self):
        """章節碼（t27.）不視為序號"""
        parsed = parse_title("[加瀬大輝] t27.オタ友を連れてきた女末さん.zip")
        assert parsed is not None
        assert parsed.episode_number is None

    def test_date_like_number_ignored(self):
        """純數字檔名（260717）不視為序號"""
        parsed = parse_title("260717.pdf")
        assert parsed is not None
        assert parsed.episode_number is None

    def test_year_ignored_in_marked_form(self):
        """2025年 的年份不視為序號"""
        parsed = parse_title("記録 2025年.zip")
        assert parsed is not None
        assert parsed.episode_number is None

    def test_chinese_numerals(self):
        """中文數字（第三話、十一話）轉換"""
        assert parse_title("サンプル 第三話.zip").episode_number == 3
        assert parse_title("サンプル 第十一話.zip").episode_number == 11

    def test_chinese_upper_numerals(self):
        """大寫中文數字（壹貳參）轉換"""
        parsed = parse_title("サンプル 第参話.zip")
        assert parsed is not None
        assert parsed.episode_number == 3

    def test_japanese_kanji_not_mistaken(self):
        """日文漢字（詞首「一」）不誤判為中文數字"""
        parsed = parse_title("一宮夕羽 コレクション.zip")
        assert parsed is not None
        assert parsed.episode_number is None

    def test_upper_lower_volumes(self):
        """上/中/下、前編/後編 順序關鍵字"""
        assert parse_title("某作品 上").episode_number == 1
        assert parse_title("某作品 中").episode_number == 2
        assert parse_title("某作品 下").episode_number == 3
        assert parse_title("某作品 前編").episode_number == 1
        assert parse_title("某作品 後編").episode_number == 2

    def test_special_tag_and_dual_language(self):
        """総集編 特殊標記 + 雙語標題各段獨立解析（1~2 → 2）"""
        parsed = parse_title(
            "[みくろぺえじ (黒本君)] 性教育シリーズ総集編｜性教育系列總集篇1~2 "
            "[中国翻訳][無修正][DL版].zip"
        )
        assert parsed is not None
        assert parsed.special_tag is not None
        assert parsed.episode_number == 2

    def test_dual_language_each_segment(self):
        """雙語標題：兩側都移除序號後系列一致"""
        parsed = parse_title(
            "[AMAM (雨あられ)] 図書室ノ彼女4 ~清楚ナ君ガ堕チルマデ~｜圖書館的她4～"
            "直至清純的妳墮落為止～[無修正][買動漫][繁體中文]"
        )
        assert parsed is not None
        assert parsed.episode_number == 4
        assert "図書室ノ彼女" in parsed.clean_series_title
        assert "圖書館的她" in parsed.clean_series_title

    def test_clean_removes_trailing_format_word(self):
        """尾段格式詞（フルカラー版）剝離，與無版本標記的同系列可比對"""
        parsed = parse_title(
            "[AMAM (雨あられ)] 図書室ノ彼女～清楚ナ君ガ堕チルマデ～ フルカラー版 "
            "[B_Meow个人汉化].zip"
        )
        assert parsed is not None
        assert "フルカラー" not in parsed.clean_series_title


# ==================================================================
# 階段二～四：匹配與評分（find_next_episode）
# ==================================================================

class TestFindNextEpisode:
    def test_unnumbered_first_volume_to_sequel(self):
        """無序號首卷 → 同系列有序號續集（Level 2）"""
        current = (
            "[ごむはち (ゴム)] Hypnotized Princess (プリンセスコネクト!Re_Dive) "
            "[中国翻訳] [DL版].zip"
        )
        candidates = [
            "[ごむはち (ゴム)] Hypnotized Princess2 (プリンセスコネクト!ReDive) "
            "[中国翻訳] [DL版].zip",
            "[ごむはち (ゴム)] クール系ギャルはおじさん達のオナホ [中国翻訳] [DL版].zip",
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEAREST
        assert result.level == 2
        assert "Princess2" in result.candidate_title

    def test_exact_next_number(self):
        """序號 N → 精確 N+1（Level 1，多候選取最高分）"""
        current = "[ごむはち (ゴム)] Hypnotized Princess2.zip"
        candidates = [
            "[ごむはち (ゴム)] Hypnotized Princess3.zip",
            "[ごむはち (ゴム)] Hypnotized Princess4.zip",
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEXT
        assert result.level == 1
        assert "Princess3" in result.candidate_title

    def test_nearest_greater_when_no_next(self):
        """無 N+1 → 取大於 N 的最小序號（含番外 1.5）"""
        current = "図書室ノ彼女1"
        candidates = ["図書室ノ彼女3", "図書室ノ彼女1.5"]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEAREST
        assert "1.5" in result.candidate_title

    def test_combined_volume_next(self):
        """合輯（1-2 → 2）之後續集（3）為 N+1"""
        current = "[メメ屋 (メメ50)] オカネダイスキ 1-2.zip"
        candidates = ["[メメ屋 (メメ50)] オカネダイスキ 3.zip"]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEXT
        assert result.level == 1

    def test_upper_lower_volume(self):
        """前編(1) → 後編(2)（Level 1）"""
        current = (
            "[どじろー] 義姉ちゃん、オナホになってよ。前編 (COMIC 快楽天 2025年12月号) "
            "[暴碧汉化组] [無修正].zip"
        )
        candidates = [
            "[どじろー] 義姉ちゃん、オナホになってよ。後編 (COMIC 快楽天 2026年1月号) "
            "[暴碧汉化组] [無修正].zip"
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEXT
        assert result.level == 1

    def test_subtitle_series_next(self):
        """副標題每話不同（〜寝取られ、堕ちて〜 → 〜孕ませられて〜）仍以序號匹配"""
        current = (
            "[白ネギ屋 (miya9)] ボクの彼女はカフェ店員2〜寝取られ、堕ちて〜｜"
            "我的女友是咖啡店店员~被人睡走、逐渐沉沦~ [白杨汉化组] [DL版]"
        )
        candidates = [
            "[白ネギ屋 (miya9)] ボクの彼女はカフェ店員3〜孕ませられて〜 [中国翻訳] [DL版]"
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEXT
        assert result.level == 1
        assert "カフェ店員3" in result.candidate_title

    def test_full_color_suffix(self):
        """尾段「全彩」剝離後序號可正常提取（件1 全彩 → 件2）"""
        current = "[Try] 新しい風紀委員長が巨乳すぎる件1 全彩"
        candidates = ["[TRY] 新しい風紀委員長が巨乳すぎる件2 [中国翻訳]"]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEXT
        assert result.level == 1
        assert "件2" in result.candidate_title

    def test_roman_ii_dual_language(self):
        """羅馬數字 II + 雙語標題（異世界輪姦II → 2）"""
        parsed = parse_title(
            "[NANACAN (ななかまい)] 異世界輪姦II〜高貴なる姫騎士が蛮族ちんぽに屈するわけが!〜｜"
            "异世界轮奸2 高贵的公主骑士可不会屈服于夷蛮人的肉棒！[白杨汉化组] [DL版]"
        )
        assert parsed is not None
        assert parsed.episode_number == 2

    def test_bonus_collection_suffix(self):
        """尾段「＋聖女アフター特別収録」不影響系列匹配（II → 3）"""
        current = (
            "[NANACAN (ななかまい)] 異世界輪姦II〜高貴なる姫騎士が蛮族ちんぽに屈するわけが!〜｜"
            "异世界轮奸2 高贵的公主骑士可不会屈服于夷蛮人的肉棒！[白杨汉化组] [DL版]"
        )
        candidates = [
            "[NANACAN (ななかまい)] 異世界輪姦3 ~人生舐めプしてたPJがスキル： "
            "極上まんこで便所待ったなしだった件~＋聖女アフター特別収録 [焚心绚华绘赞助]"
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEXT
        assert result.level == 1
        assert "異世界輪姦3" in result.candidate_title

    def test_sequel_chain_three_volumes(self):
        """三連跳轉鏈：無序號首卷 → II（85）→ 3（100）"""
        vol1 = (
            "[NANACAN (ななかまい)] 異世界輪姦～洗脳された聖女は肉便器に"
            "ジョブチェンジして幸せです～ [基德漢化組] [DL版]"
        )
        vol2 = (
            "[NANACAN (ななかまい)] 異世界輪姦II〜高貴なる姫騎士が蛮族ちんぽに屈するわけが!〜｜"
            "异世界轮奸2 高贵的公主骑士可不会屈服于夷蛮人的肉棒！[白杨汉化组] [DL版]"
        )
        vol3 = (
            "[NANACAN (ななかまい)] 異世界輪姦3 ~人生舐めプしてたPJがスキル： "
            "極上まんこで便所待ったなしだった件~＋聖女アフター特別収録 [焚心绚华绘赞助]"
        )
        r1 = find_next_episode(vol1, [vol2, vol3])
        assert r1 is not None and r1.score == SCORE_EXACT_NEAREST
        assert "II" in r1.candidate_title
        r2 = find_next_episode(vol2, [vol1, vol3])
        assert r2 is not None and r2.score == SCORE_EXACT_NEXT
        assert "異世界輪姦3" in r2.candidate_title

    def test_fuzzy_no_backward_sequence(self):
        """模糊路徑不允許序號倒退（1~2 After → 已包含的 2 應拒絕）"""
        current = (
            "[灯色の研究室 (灯問)] 援交彼女と見学会 1~2 After[中国翻訳] "
            "[無邪気漢化組] [DL版]"
        )
        candidates = ["(C104) [灯色の研究室 (灯問)] 援交彼女と見学会2 (オリジナル) [中文]"]
        assert find_next_episode(current, candidates) is None

    def test_fuzzy_current_covers_candidate(self):
        """當前標題涵蓋候選（後日談本 → 已包含的舊本）→ 拒絕"""
        current = (
            "[灯色の研究室 (灯問)] 援交彼女と見学会 1~2 After[中国翻訳] "
            "[無邪気漢化組] [DL版]"
        )
        candidates = [
            "[灯色の研究室 (灯問)] 援交彼女と見学会 (オリジナル) [無邪気漢化組] [DL版]"
        ]
        assert find_next_episode(current, candidates) is None

    def test_fuzzy_sequel_still_works(self):
        """涵蓋規則不誤傷正向續作（友達 → 友達-2nd period-）"""
        current = "[和田マウンテン (「タカシ」)] 友達 [Bismuth个人汉化].zip"
        candidates = [
            "[和田マウンテン (「タカシ」)] 友達-2nd period- [Bismuth个人汉化].zip"
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_FUZZY_SEQUEL

    def test_upper_middle_lower_chain(self):
        """上/中/下鏈：中(2) → 下(3)（Level 1）"""
        current = (
            "[ゐちぼっち (一宮夕羽)] ずっと好きだった巨乳幼馴染が不良達に"
            "弄ばれた七日間 中 [無修正][英訳][DL版]"
        )
        candidates = [
            "[ゐちぼっち (一宮夕羽)] ずっと好きだった巨乳幼馴染が不良達に"
            "弄ばれた七日間 下 (オリジナル) [精英牛頭人漢化] [DL版]"
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEXT
        assert result.level == 1

    def test_fullwidth_digit_sequel(self):
        """全形數字續集（話 → 話２）"""
        current = (
            "[青水庵 (準社員井上 、にやすけ)] 露出狂してたら運命の出会いをした話 [wxh个人漢化]"
        )
        candidates = [
            "[青水庵 (準社員井上 、にやすけ)] 露出狂してたら運命の出会いをした話２ [機翻]"
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEAREST
        assert result.level == 2

    def test_dual_language_number_sequel_chain(self):
        """雙語各自帶序號（実験記録1｜實驗記錄1 → 2）"""
        current = (
            "[太ったおばさん] 催眠アプリケーション実験記録1｜催眠APP實驗記錄1 "
            "[中文] [沙茶醬]"
        )
        cand2 = (
            "[太ったおばさん] 催眠アプリケーション実験記録2｜催眠APP實驗記錄2 "
            "[中文] [沙茶醬]"
        )
        cand3 = "[太ったおばさん] 催眠アプリケーション実験記録3 [沙茶醬]"
        r1 = find_next_episode(current, [cand2, cand3])
        assert r1 is not None and r1.score == SCORE_EXACT_NEXT
        assert "実験記録2" in r1.candidate_title
        r2 = find_next_episode(cand2, [current, cand3])
        assert r2 is not None and r2.score == SCORE_EXACT_NEXT
        assert "実験記録3" in r2.candidate_title

    def test_bracket_sequence_word(self):
        """方括號內順序詞保留（話[前編] → 話[後編]；僅日文單語也適用）"""
        current = "[毒猫ノイル] 風野灯織に悪いことをする話[前編] (THE iDOLM@STER) [个人汉化]"
        candidates = [
            "[毒猫ノイル] 風野灯織に悪いことをする話[後編] (THE IDOLM@STER) [个人汉化]"
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEXT
        assert result.level == 1

    def test_fullwidth_bracket_sequence_word(self):
        """全形方括號內順序詞保留（【前編】→【后編】簡體）"""
        current = (
            "[毒猫ノイル] 会社の忘年会【前編】｜公司的忘年会 前篇 [Akiseherol个人汉化]"
        )
        candidates = ["[毒猫ノイル] 会社の忘年会【后編】[Akiseherol个人汉化]"]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_EXACT_NEXT
        assert result.level == 1

    def test_fuzzy_sequel(self):
        """模糊續作（友達 → 友達-2nd period-，Level 3）"""
        current = "[和田マウンテン (「タカシ」)] 友達 [Bismuth个人汉化].zip"
        candidates = [
            "[和田マウンテン (「タカシ」)] 友達-2nd period- [Bismuth个人汉化].zip",
            "全然関係ないタイトル.zip",
        ]
        result = find_next_episode(current, candidates)
        assert result is not None
        assert result.score == SCORE_FUZZY_SEQUEL
        assert result.level == 3
        assert "2nd" in result.candidate_title

    def test_no_number_single_volume_returns_null(self):
        """無序號單行本：同標題重複或無關項目都不推薦"""
        current = "単行本短編"
        candidates = ["単行本短編", "別の作品"]
        assert find_next_episode(current, candidates) is None

    def test_noise_numbers_not_mistaken(self):
        """年份/章節碼不影響系列判定（不誤推無關項目）"""
        current = "あるシリーズ"
        candidates = ["あるシリーズ2025", "あるシリーズの別巻"]
        result = find_next_episode(current, candidates)
        # 「あるシリーズ」同系列但候選皆無有效序號 → 不推薦
        assert result is None

    def test_low_similarity_returns_null(self):
        """低相似度（非續作）不推薦"""
        current = "催眠おじさん ～催眠アプリで女をデカチンオナホにする話～"
        candidates = ["催眠アプリで女をデカチンオナホにする話は別の作品"]
        assert find_next_episode(current, candidates) is None

    def test_exact_series_without_ordering_returns_null(self):
        """同系列但無序號可循（如第一話無序號 + 其它無序號）→ null"""
        current = "図書室ノ彼女 フルカラー版"
        candidates = ["図書室ノ彼女 ~清楚ナ君ガ堕チルマデ~ フルカラー版"]
        assert find_next_episode(current, candidates) is None

    def test_latest_volume_returns_null(self):
        """已是最新一話 → null（不會倒退推薦）"""
        current = "図書室ノ彼女4"
        candidates = ["図書室ノ彼女1", "図書室ノ彼女2", "図書室ノ彼女3"]
        assert find_next_episode(current, candidates) is None
