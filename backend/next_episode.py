"""
SC-Viewer 下一話推薦模組
========================
從漫畫庫清單中找出「最可能為下一話」的項目；若無明確下一話則回傳 None。

處理管線（四階段）：
1. 階段一：標題清洗與特徵解析（parse_title）— 剝離標籤、辨識序號與特殊標記
2. 階段二：精準主標題匹配 — 核心系列名完全一致（大小寫不敏感）
3. 階段三：模糊相似度降級匹配 — 子字串包含或 LCS 相似度 >= 0.85，
   且差異部分帶續作語意詞（続/續/2nd/second/part2/第二季…）
4. 階段四：評分 — Level 1 (100) > Level 2 (85) > Level 3 (70)，低於 60 不推薦

本模組為純邏輯模組（無 I/O、無 FastAPI 依賴），所有輸入輸出皆為標準型別，
可直接以 pytest 單元測試（tests/test_next_episode.py）。
"""

import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

# ------------------------------------------------------------------
# 評分常數（魔術數字命名化）
# ------------------------------------------------------------------
SIMILARITY_THRESHOLD = 0.85  # 模糊匹配最低相似度
SCORE_EXACT_NEXT = 100       # Level 1：同系列且序號 = 當前 + 1
SCORE_EXACT_NEAREST = 85     # Level 2：同系列序號大於當前的最小值（含無序號首卷）
SCORE_FUZZY_SEQUEL = 70      # Level 3：高相似度且帶續作特徵詞
SCORE_REJECT = 60            # 低於此分數不推薦
MAX_EPISODE_DIGITS = 3       # 話數/卷數最大整數位數（超過視為日期或編號）

# ------------------------------------------------------------------
# 清洗正則與映射表
# ------------------------------------------------------------------
_ARCHIVE_SUFFIX_RE = re.compile(r"\.(zip|cbz|rar|cbr|pdf)$", re.IGNORECASE)
_BRACKET_RE = re.compile(r"[\[【]([^\]】]*)[\]】]")
_PAREN_RE = re.compile(r"[（(]([^（）()]*)[）)]")
_COMIC_MARKET_RE = re.compile(r"^c\d{2,4}$", re.IGNORECASE)

# 方括號內為「順序關鍵字」（[前編]/【后編】/第3話…）時保留內容，其餘方括號視為標籤剝離
_SEQUENCE_BRACKET_RE = re.compile(
    r"^[前後上下中后続續][編篇]?$|^第\s*\d{1,3}(?:\.\d+)?\s*[話巻卷期]$"
)

# 圓括號內含以下關鍵字時視為「標籤」而剝離（其餘內容視為實質文字保留）
_PAREN_TAG_KEYWORDS = (
    "漢化", "汉化", "翻訳", "翻譯", "翻译", "中譯", "中译", "中文", "简体",
    "繁體", "簡體", "英文", "機翻", "机翻", "自翻", "個人", "个人", "疏碼",
    "疏码", "無碼", "无码", "無修正", "无修正", "粗碼", "DL版", "特典",
    "掃描", "扫描", "FANBOX", "買動漫", "全彩", "試閱", "預覽", "COMIC",
    "無修", "自修",
)

# 括號外、標題尾端的純格式詞（剝離，避免妨礙系列名比對；長詞優先）
_TRAILING_FORMAT_WORDS = (
    "フルカラー版", "フルカラー", "カラー版", "カラー", "完全版",
    "全彩色", "全彩", "特典",
)

# 尾段「+附加內容」區塊（以 収録/收錄/特典 結尾時剝離，
# 如「＋聖女アフター特別収録」；「魔女＋姫」類合作標題不受影響）
_BONUS_SUFFIX_RE = re.compile(r"[＋+][^＋+]*(?:収録|收錄|特典)[^＋+]*$")

# 全形 → 半形（數字、波狀符號）
_FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")
_WAVE_TRANS = str.maketrans("～〜", "~~")

# 全形羅馬數字 → 半形
_FULLWIDTH_ROMAN = {
    "Ⅰ": "I", "Ⅱ": "II", "Ⅲ": "III", "Ⅳ": "IV", "Ⅴ": "V", "Ⅵ": "VI",
    "Ⅶ": "VII", "Ⅷ": "VIII", "Ⅸ": "IX", "Ⅹ": "X", "Ⅺ": "XI", "Ⅻ": "XII",
}

# 雙語分隔符（｜ | _ 統一為 ｜；匹配時任一分段命中即算）
_SEP_RE = re.compile(r"[｜|_]")

# 成對副標題區塊（~...~，如「〜寝取られ、堕ちて〜」）：
# 每話副標題不同，不參與系列名比對（與括號同為次要成分）
_SUBTITLE_RE = re.compile(r"~[^~]+~")

# 羅馬數字 token → 整數（需獨立詞邊界，避免誤傷日文/英文單詞）
_ROMAN_TO_INT = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6,
    "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12,
}
_ROMAN_TOKEN_RE = re.compile(r"(?<![A-Za-z])([IVX]{1,4})(?![A-Za-z])")

# 特殊標記（番外/外傳/總集編等）
_SPECIAL_RE = re.compile(
    r"(?:^|[\s｜~\-_])(ex|extra|side story)(?=[\s｜~\-_]|$)"
    r"|(番外|外伝|外傳|番外篇|番外編|総集編|総集篇|總集編|總集篇)",
    re.IGNORECASE,
)

# 合輯範圍（1+2 / 1-3 / 1~4 / I-III）；數字前後不可為數字或小數點，
# 尾隨連接符一併移除（「1+2+辱」→ 只留「辱」）
_RANGE_RE = re.compile(
    r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*[+~\-]\s*"
    r"(\d{1,3}(?:\.\d+)?)\s*[+~\-]?(?![\d.])"
)

# 序號標記形式：第3話 / 第3巻 / Vol.3 / part2 / 第3期 / 1話 / 第X話（中文）
# 排除：第11回（雜誌回數）、第2025年（年份）、第2025月（日期）
_MARKED_RE = re.compile(
    r"(?:第\s*(\d{1,3}(?:\.\d+)?)(?![\d.])(?!回|年|月|日)(?:話|巻|卷|期)?"
    r"|(?:Vol|vol|part|Part)\.?\s*(\d{1,3}(?:\.\d+)?)"
    r"|第\s*([一二三四五六七八九十上中下前後后续続壹貳參叁参肆伍陸柒捌玖]{1,3})(?![\d.])(?:話|巻|卷|期)"
    r"|(\d{1,3}(?:\.\d+)?)(?:話|巻|卷|期)(?![\d.]))"
)

# 詞尾數字（段尾，或接副標題符 ~ / 保留括號）
_TAIL_DIGIT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)(?=\s*(?:[（(]|~|｜|$))")

# 中文數字與順序關鍵字（僅詞尾或帶 第/話/卷 標記時轉換，避免誤判日文漢字）
_CN_DIGITS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
    "壹": 1, "貳": 2, "參": 3, "叁": 3, "参": 3, "肆": 4, "伍": 5, "陸": 6, "柒": 7, "捌": 8, "玖": 9,
    "上": 1, "中": 2, "下": 3, "前": 1, "後": 2, "后": 2, "续": 2, "続": 2,
}
_TAIL_CN_RE = re.compile(
    r"([一二三四五六七八九十上中下前後后续続壹貳參叁参肆伍陸柒捌玖]{1,3})"
    r"(?:[編篇])?(?=\s*(?:[（(]|~|｜|$))"
)

# 續作語意詞（模糊降級匹配用：出現在較長標題且不在較短標題中）
_SEQUEL_HINTS = (
    "続", "續", "续", "2nd", "second", "part 2", "part2", "season 2",
    "season2", "第二季", "第2季", "第2期", "後編", "後篇", "after", "sequel",
)


@dataclass
class ParsedTitle:
    """階段一輸出：解析後的標題結構"""

    raw_title: str
    clean_series_title: str          # 剝離標籤、序號後的完整標題（含保留括號與｜分隔）
    core_title: str                  # 去括號後的系列名（精確匹配用）
    episode_number: Optional[float]  # 序號（合輯取範圍最大值；無序號為 None）
    special_tag: Optional[str]       # ex / extra / 番外 / 外伝 / 総集編 等


@dataclass
class MatchResult:
    """階段四輸出：推薦候選"""

    candidate_title: str
    score: int
    level: int  # 1 = 精確 N+1；2 = 精確最近大於；3 = 模糊續作


# ------------------------------------------------------------------
# 階段一：標題清洗與特徵解析
# ------------------------------------------------------------------

def _is_paren_tag(inner: str) -> bool:
    """判斷圓括號內容是否為「標籤」（剝離）而非實質文字（保留）"""
    if not inner:
        return True
    if _COMIC_MARKET_RE.match(inner):
        return True
    lowered = inner.lower()
    return any(k.lower() in lowered for k in _PAREN_TAG_KEYWORDS)


def _convert_roman_tokens(text: str) -> str:
    """將獨立羅馬數字 token（I-XII）轉換為阿拉伯數字"""

    def _rep(match: "re.Match[str]") -> str:
        token = match.group(1)
        return str(_ROMAN_TO_INT[token]) if token in _ROMAN_TO_INT else token

    return _ROMAN_TOKEN_RE.sub(_rep, text)


def _cn_to_int(token: str) -> Optional[int]:
    """中文數字/順序字轉整數（支援 一~九、十、十一~九十九）"""
    if token in _CN_DIGITS:
        return _CN_DIGITS[token]
    if "十" in token or "拾" in token:
        parts = re.split(r"[十拾]", token)
        tens = _CN_DIGITS.get(parts[0], 1) if parts[0] else 1
        ones = _CN_DIGITS.get(parts[1], 0) if len(parts) > 1 and parts[1] else 0
        return tens * 10 + ones
    return None


def _extract_special(text: str) -> Tuple[Optional[str], str]:
    """提取特殊標記（番外/外傳/總集編等），回傳 (標記, 移除後的文字)"""
    match = _SPECIAL_RE.search(text)
    if not match:
        return None, text
    value = match.group(1) or match.group(2)
    return value.strip().lower(), text[: match.start()] + text[match.end() :]


def _extract_episode(segment: str) -> Tuple[Optional[float], str]:
    """
    從單一語言段提取序號，回傳 (序號, 移除序號後的段)。

    優先順序：合輯範圍 → 標記形式（第N話/Vol N/partN）→ 詞尾數字 → 詞尾中文。
    """
    episode: Optional[float] = None

    # 1) 合輯範圍（1+2 / 1-3 / 1~4）：取範圍最大值
    while True:
        match = _RANGE_RE.search(segment)
        if not match:
            break
        if episode is None:
            episode = float(match.group(2))
        segment = segment[: match.start()] + segment[match.end() :]

    # 2) 標記形式（第3話 / Vol.3 / part2 / 1話 / 第X話…）
    while True:
        match = _MARKED_RE.search(segment)
        if not match:
            break
        number = match.group(1) or match.group(2) or match.group(4)
        if number is None and match.group(3):
            number = _cn_to_int(match.group(3))
        if number is None:
            break
        if episode is None:
            episode = float(number)
        segment = segment[: match.start()] + segment[match.end() :]

    if episode is not None:
        return episode, segment.strip()

    # 3) 詞尾阿拉伯數字（防 260717 類長數字誤判）
    match = _TAIL_DIGIT_RE.search(segment)
    if match:
        start = match.start()
        while start > 0 and segment[start - 1].isdigit():
            start -= 1
        full_number = segment[start : match.end()]
        if len(full_number.replace(".", "")) <= MAX_EPISODE_DIGITS + 1:
            return float(match.group(1)), (
                segment[: match.start()] + segment[match.end() :]
            ).strip()

    # 4) 詞尾中文數字/順序字（上=1、前編=1、續=2 …）
    match = _TAIL_CN_RE.search(segment)
    if match:
        value = _cn_to_int(match.group(1))
        if value is not None:
            return float(value), (
                segment[: match.start()] + segment[match.end() :]
            ).strip()

    return None, segment.strip()


def parse_title(raw_title: str) -> Optional[ParsedTitle]:
    """階段一：解析檔名 → ParsedTitle（清洗失敗回傳 None）"""
    if not raw_title:
        return None

    text = raw_title.strip()
    text = _ARCHIVE_SUFFIX_RE.sub("", text)

    # 方括號：順序關鍵字（[前編] 等）保留內容，其餘視為標籤剝離
    def _replace_bracket(match: "re.Match[str]") -> str:
        inner = match.group(1).strip()
        return inner if _SEQUENCE_BRACKET_RE.match(inner) else ""

    text = _BRACKET_RE.sub(_replace_bracket, text)

    # 圓括號：標籤剝離、實質內容保留
    def _replace_paren(match: "re.Match[str]") -> str:
        return "" if _is_paren_tag(match.group(1)) else match.group(0)

    text = _PAREN_RE.sub(_replace_paren, text)

    # 全形 → 半形
    text = text.translate(_FULLWIDTH_DIGITS).translate(_WAVE_TRANS)
    for full, half in _FULLWIDTH_ROMAN.items():
        text = text.replace(full, half)

    # 雙語分隔符統一
    text = _SEP_RE.sub("｜", text)

    # 括號外的尾段格式詞剝離（フルカラー版、全彩 等）
    for word in _TRAILING_FORMAT_WORDS:
        text = re.sub(re.escape(word) + r"\s*$", "", text)

    # 尾段「+附加內容」剝離（＋聖女アフター特別収録 等）
    text = _BONUS_SUFFIX_RE.sub("", text)

    if not text.strip():
        return None

    # 特殊標記提取
    special, text = _extract_special(text)

    # 羅馬 token 轉數字（需在序號提取前）
    text = _convert_roman_tokens(text)

    # 序號提取：雙語各段獨立解析，取第一段有結果者
    episode: Optional[float] = None
    clean_parts: List[str] = []
    for seg in text.split("｜"):
        seg_episode, seg_clean = _extract_episode(seg)
        if episode is None and seg_episode is not None:
            episode = seg_episode
        clean_parts.append(seg_clean)
    clean = "｜".join(clean_parts).strip()
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return None

    # 核心系列名 = 移除括號與副標題區塊（次要成分，不參與系列比對）
    core = re.sub(r"[（(][^（）()]*[）)]", "", clean)
    core = _SUBTITLE_RE.sub("", core).strip()

    return ParsedTitle(
        raw_title=raw_title,
        clean_series_title=clean,
        core_title=core,
        episode_number=episode,
        special_tag=special,
    )


# ------------------------------------------------------------------
# 階段二／三／四：匹配與評分
# ------------------------------------------------------------------

def _core_equal(a: ParsedTitle, b: ParsedTitle) -> bool:
    """核心系列名精確相等（大小寫不敏感；雙語標題任一分段命中即算）"""
    seg_a = [s.lower() for s in a.core_title.split("｜") if s.strip()]
    seg_b = [s.lower() for s in b.core_title.split("｜") if s.strip()]
    if not seg_a or not seg_b:
        return False
    return any(s in seg_a for s in seg_b)


def _score_exact_group(
    current: ParsedTitle, group: Sequence[Tuple[ParsedTitle, str]]
) -> Optional[MatchResult]:
    """階段二：同系列候選評分（Level 1 / Level 2）"""
    cn = current.episode_number
    scored: List[Tuple[int, str, int, float]] = []
    for cand, name in group:
        dn = cand.episode_number
        if dn is None:
            continue
        if cn is not None and dn == cn + 1:
            scored.append((SCORE_EXACT_NEXT, name, 1, dn))
        elif cn is None or dn > cn:
            scored.append((SCORE_EXACT_NEAREST, name, 2, dn))
    if not scored:
        return None
    # 最高分優先；同分取序號最小；再同取先出現者
    best = min(scored, key=lambda s: (-s[0], s[3]))
    return MatchResult(candidate_title=best[1], score=best[0], level=best[2])


def _lcs(a: str, b: str) -> int:
    """最長公共子序列長度（DP）"""
    prev = [0] * (len(b) + 1)
    for i in range(1, len(a) + 1):
        cur = [0] * (len(b) + 1)
        for j in range(1, len(b) + 1):
            if a[i - 1] == b[j - 1]:
                cur[j] = prev[j - 1] + 1
            else:
                cur[j] = max(prev[j], cur[j - 1])
        prev = cur
    return prev[-1]


def _has_sequel_hint(longer: str, shorter: str) -> bool:
    """較長標題是否含有較短標題沒有的續作語意詞"""
    for hint in _SEQUEL_HINTS:
        if hint in longer and hint not in shorter:
            return True
    return False


def _score_fuzzy(current: ParsedTitle, cand: ParsedTitle) -> Optional[int]:
    """階段三：模糊相似度降級匹配（Level 3）"""
    # 候選序號未超前於當前（含相等）→ 不是「下一話」（防 1~2 After → 2 類倒退）
    cn = current.episode_number
    dn = cand.episode_number
    if cn is not None and dn is not None and dn <= cn:
        return None

    a = current.core_title.lower()
    b = cand.core_title.lower()
    if not a or not b:
        return None
    longer, shorter = (a, b) if len(a) >= len(b) else (b, a)

    # 當前標題較長且涵蓋候選（候選是當前標題的子串）→ 候選已被當前包含，拒絕
    # （如「見学会 After」→「見学会」；「友達」→「友達-2nd period-」則相反方向，不受影響）
    if longer == a and shorter in longer:
        return None

    if shorter not in longer:
        lcs_len = _lcs(a, b)
        if lcs_len / max(len(a), len(b)) < SIMILARITY_THRESHOLD:
            return None

    if not _has_sequel_hint(longer, shorter):
        return None
    return SCORE_FUZZY_SEQUEL


def find_next_episode(
    current_name: str, candidates: Sequence[str]
) -> Optional[MatchResult]:
    """階段二～四：找出 current_name 的「下一話」候選；無則回傳 None"""
    current = parse_title(current_name)
    if current is None or not current.core_title:
        return None

    # 先收集精確同系列候選（階段二）；單一候選解析失敗不影響整體（錯誤隔離）
    exact_group: List[Tuple[ParsedTitle, str]] = []
    for name in candidates:
        try:
            cand = parse_title(name)
        except Exception:
            continue
        if cand is None or not cand.core_title:
            continue
        if _core_equal(current, cand):
            exact_group.append((cand, name))

    if exact_group:
        return _score_exact_group(current, exact_group)

    # 無精確系列 → 模糊降級匹配（階段三）
    best: Optional[MatchResult] = None
    for name in candidates:
        try:
            cand = parse_title(name)
        except Exception:
            continue
        if cand is None or not cand.core_title:
            continue
        score = _score_fuzzy(current, cand)
        if score is not None and score >= SCORE_REJECT:
            if best is None or score > best.score:
                best = MatchResult(candidate_title=name, score=score, level=3)
    return best
