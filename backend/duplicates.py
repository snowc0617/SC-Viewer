"""
SC-Viewer 重複漫畫偵測模組
==========================
從漫畫庫清單中找出可能重複的漫畫並依群組歸類，供篩選面板「重複漫畫」功能使用。

偵測管線（三階段，並查集歸組）：
1. 階段一（dlsite）：相同 DLsite 作品編號（RJ / BJ / VJ），除非兩者明確標註不同話數／卷數
2. 階段二（exact_title）：去除漢化組／格式詞／副檔名／活動括號、統一全半形與繁簡體後，
   核心標題（或雙語／前置譯名分段）完全一致，且話數／卷數與特殊標記（番外／總集篇等）一致
3. 階段三（similar_title）：相同話數與特殊標記下，透過 2-gram 倒排索引與同作者分桶找出高相似度標題，
   避開 O(N²) 全量比對並防護不同作者短標題誤報

設計原則：
- 純邏輯模組（無 I/O、無 FastAPI 依賴），方便直接以 pytest 測試
- 不原地修改傳入的漫畫 dict，展開回傳時一律建立淺拷貝附加群組欄位
- 可選依賴 `opencc` 透過 `backend.scrapers.zh_convert` 優雅降級
"""

from collections import defaultdict
from dataclasses import dataclass
import difflib
import random
import re
from typing import Optional, Sequence
import unicodedata

from .scrapers.filename_parser import (
    extract_dlsite_code,
    parse_doujin_filename,
)
from .scrapers.zh_convert import convert_for_lang

# ------------------------------------------------------------------
# 常數設定（命名化，避免魔術數字）
# ------------------------------------------------------------------
# 精確比對最低有效字元長度（中日韓文字 >= 2，純 ASCII 英數 >= 3）
MIN_EXACT_CJK_LEN = 2
MIN_EXACT_ASCII_LEN = 3
# 雙語／前置譯名分段的最低有效長度（比主標題略嚴格，降低短副標誤撞）
MIN_SEGMENT_LEN = 3
# 過短標題保護門檻：長度 <= 此值且雙方有明確不同作者時不合併
SHORT_TITLE_AUTHOR_GUARD_LEN = 3

# 模糊比對門檻
MIN_FUZZY_KEY_LEN = 4
FUZZY_SIMILARITY_DEFAULT = 0.88
FUZZY_SIMILARITY_SAME_AUTHOR = 0.82
FUZZY_LEN_RATIO_DEFAULT = 0.72
FUZZY_LEN_RATIO_SAME_AUTHOR = 0.65
# 單一 2-gram 倒排桶超過此數量視為高頻停用片語，跳過該桶避免退化
NGRAM_MAX_BUCKET_SIZE = 60
# 共享 2-gram 最低覆蓋比例（相對於較短標題的 2-gram 數）
NGRAM_MIN_OVERLAP_RATIO = 0.45

# 命中原因優先級（數值越高代表信心越高）
REASON_PRIORITY: dict[str, int] = {
    "similar_title": 1,
    "exact_title": 2,
    "dlsite": 3,
}

# ------------------------------------------------------------------
# 正則表達式與對照表
# ------------------------------------------------------------------
_EXT_RE = re.compile(r"\.(zip|cbz|rar|cbr|pdf|7z)$", re.IGNORECASE)
_NON_ALNUM_CJK_RE = re.compile(r"[^\w\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]+")
_PURE_ASCII_RE = re.compile(r"^[a-z0-9]+$")
_BILINGUAL_SPLIT_RE = re.compile(r"[｜|]")
_ANY_SQUARE_BRACKET_RE = re.compile(r"[\[【]([^\]】]{1,80})[\]】]")

# 偵測合輯範圍（例如 1-3、1+2、1~4、上+下、前後編）
_RANGE_NUM_RE = re.compile(
    r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*[+~\-]\s*(\d{1,3}(?:\.\d+)?)(?![\d.])"
)
_RANGE_CN_PAIR_RE = re.compile(r"(?:上\s*[+~\-・]\s*下|前\s*[+~\-・]\s*[後后][編篇]?)")

# 全形數字／羅馬數字轉換表
_FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")
_FULLWIDTH_ROMAN = {
    "Ⅰ": "I", "Ⅱ": "II", "Ⅲ": "III", "Ⅳ": "IV", "Ⅴ": "V", "Ⅵ": "VI",
    "Ⅶ": "VII", "Ⅷ": "VIII", "Ⅸ": "IX", "Ⅹ": "X", "Ⅺ": "XI", "Ⅻ": "XII",
}
_ROMAN_TO_INT = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6,
    "VII": 7, "VIII": 8, "IX": 9, "X": 10, "XI": 11, "XII": 12,
}
_CN_DIGITS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
    "壹": 1, "貳": 2, "參": 3, "叁": 3, "参": 3, "肆": 4, "伍": 5, "陸": 6, "柒": 7, "捌": 8, "玖": 9,
    "上": 1, "中": 2, "下": 3, "前": 1, "後": 2, "后": 2, "续": 2, "続": 2,
}

# 明確標記序號（不需空白即可安全辨識）
_MARKED_EP_RE = re.compile(
    r"(?:第\s*(\d{1,3}(?:\.\d+)?)(?![\d.])(?!回|年|月|日)(?:話|话|巻|卷|期|部|章)?"
    r"|(?:Vol|vol|Part|part|Ep|ep|Episode|episode|Ch|ch)\.?\s*(\d{1,3}(?:\.\d+)?)(?![\d.])"
    r"|第\s*([一二三四五六七八九十上中下前後后续続壹貳參叁参肆伍陸柒捌玖]{1,3})(?:話|话|巻|卷|期|部|章)"
    r"|(\d{1,3}(?:\.\d+)?)(?:話|话|巻|卷|期)(?![\d.])"
    r"|([上中下前後后续続])[編篇巻卷])",
    re.IGNORECASE,
)

# 詞尾阿拉伯數字（最多 3 位整數，排除年份／長編號）
_TAIL_ARABIC_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*$")
# 詞尾獨立羅馬數字（前須有空白或符號分隔）
_TAIL_ROMAN_RE = re.compile(r"(?:^|[\s\-_・~～])([IVX]{1,4})\s*$")
# 詞尾獨立中文順序字（前須有空白、括號或符號分隔，避免誤切「放課後」「途中」「世界一」）
_TAIL_SPACED_CN_RE = re.compile(r"(?:[\s\-_・~～(（\[【])([上中下前後后续続])(?:[\)）\]】])?\s*$")

# 特殊標記（番外／外傳／總集篇等）
_SPECIAL_RE = re.compile(
    r"(?:^|[\s｜|~\-_])(ex|extra|side story)(?=[\s｜|~\-_]|$)"
    r"|(番外編|番外篇|番外|外伝|外傳|外传|総集編|総集篇|總集編|總集篇|总集编|总集篇)",
    re.IGNORECASE,
)

# 特殊標記歸一對照表（繁簡／日英統一，避免同類番外因寫法不同漏檢，同時與本篇區分）
_SPECIAL_TAG_CANONICAL: dict[str, str] = {
    "ex": "extra",
    "extra": "extra",
    "side story": "extra",
    "番外": "extra",
    "番外篇": "extra",
    "番外編": "extra",
    "外伝": "extra",
    "外傳": "extra",
    "外传": "extra",
    "総集編": "compilation",
    "総集篇": "compilation",
    "總集編": "compilation",
    "總集篇": "compilation",
    "总集编": "compilation",
    "总集篇": "compilation",
}


@dataclass(frozen=True)
class DuplicateFeatures:
    """單部漫畫供重複比對使用的純特徵結構"""

    raw_name: str
    dlsite_code: Optional[str]
    core_norm: str
    segment_norms: tuple[str, ...]
    episode_key: str
    special_tag: str
    author_tokens: frozenset[str]


@dataclass
class DuplicateGroup:
    """一組疑似重複的漫畫及其最高信心命中原因"""

    items: list[dict]
    reason: str


# ------------------------------------------------------------------
# 文字正規化與特徵提取
# ------------------------------------------------------------------
def _normalize_text_key(text: str) -> str:
    """
    將文字正規化為比對鍵：
    NFKC 全半形統一 →（若可用）轉簡體統一繁簡 → 小寫 → 僅留中／日／韓／英／數字。
    """
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", text)
    # 統一轉簡體以便繁簡異名歸為同鍵（未安裝 opencc 時自動退回原文）
    s = convert_for_lang(s, "zh-CN")
    s = s.lower()
    return _NON_ALNUM_CJK_RE.sub("", s)


def _is_valid_exact_key(key: str, min_cjk: int = MIN_EXACT_CJK_LEN) -> bool:
    """判斷正規化鍵是否具足夠辨識度，避免過短字串造成誤合併"""
    if not key:
        return False
    if _PURE_ASCII_RE.match(key):
        return len(key) >= max(MIN_EXACT_ASCII_LEN, min_cjk)
    return len(key) >= min_cjk


def _format_num(val: float) -> str:
    """將浮點序號格式化為簡潔字串（2.0 → '2'、2.5 → '2.5'）"""
    if val == int(val):
        return str(int(val))
    return f"{val:g}"


def _cn_to_int(token: str) -> Optional[int]:
    """中文數字／順序字轉整數"""
    if token in _CN_DIGITS:
        return _CN_DIGITS[token]
    if "十" in token or "拾" in token:
        parts = re.split(r"[十拾]", token)
        tens = _CN_DIGITS.get(parts[0], 1) if parts[0] else 1
        ones = _CN_DIGITS.get(parts[1], 0) if len(parts) > 1 and parts[1] else 0
        return tens * 10 + ones
    return None


def _strip_episode_from_segment(text: str) -> tuple[str, str, str]:
    """
    從單一標題段精準抽出 `(episode_key, special_tag, stripped_core)`。
    僅辨識明確標記或有分隔邊界的詞尾序號，絕不誤切「放課後」「途中」等正常詞尾漢字。
    """
    s = _EXT_RE.sub("", (text or "").strip()).strip()
    if not s:
        return "", "", ""

    s = s.translate(_FULLWIDTH_DIGITS)
    for full, half in _FULLWIDTH_ROMAN.items():
        s = s.replace(full, half)

    # 1. 特殊標記（番外／總集篇／EX）
    special_tag = ""
    sp_match = _SPECIAL_RE.search(s)
    if sp_match:
        raw_sp = (sp_match.group(1) or sp_match.group(2) or "").strip().lower()
        special_tag = _SPECIAL_TAG_CANONICAL.get(raw_sp, raw_sp)
        s = (s[: sp_match.start()] + " " + s[sp_match.end() :]).strip()

    # 2. 合輯範圍（1-3 / 1+2 / 上+下）
    episode_key = ""
    range_match = _RANGE_NUM_RE.search(s)
    if range_match:
        lo = _format_num(float(range_match.group(1)))
        hi = _format_num(float(range_match.group(2)))
        episode_key = f"range:{lo}-{hi}"
        s = (s[: range_match.start()] + " " + s[range_match.end() :]).strip()
    else:
        cn_range = _RANGE_CN_PAIR_RE.search(s)
        if cn_range:
            episode_key = "range:pair"
            s = (s[: cn_range.start()] + " " + s[cn_range.end() :]).strip()

    # 3. 明確標記序號（第2話 / Vol.2 / 前編 / 2話）
    if not episode_key:
        m = _MARKED_EP_RE.search(s)
        if m:
            num_val: Optional[float] = None
            raw_num = m.group(1) or m.group(2) or m.group(4)
            if raw_num is not None:
                num_val = float(raw_num)
            elif m.group(3):
                iv = _cn_to_int(m.group(3))
                num_val = float(iv) if iv is not None else None
            elif m.group(5):
                iv = _cn_to_int(m.group(5))
                num_val = float(iv) if iv is not None else None
            if num_val is not None:
                episode_key = f"ep:{_format_num(num_val)}"
                s = (s[: m.start()] + " " + s[m.end() :]).strip()

    # 4. 詞尾阿拉伯數字（最多 3 位整數，避免 2025 年份）
    if not episode_key:
        m = _TAIL_ARABIC_RE.search(s)
        if m:
            start = m.start(1)
            if start == 0 or not s[start - 1].isdigit():
                episode_key = f"ep:{_format_num(float(m.group(1)))}"
                s = s[: m.start()].strip()

    # 5. 詞尾獨立羅馬數字（須有空白或符號前導）
    if not episode_key:
        m = _TAIL_ROMAN_RE.search(s)
        if m and m.group(1) in _ROMAN_TO_INT:
            episode_key = f"ep:{_ROMAN_TO_INT[m.group(1)]}"
            s = s[: m.start()].strip()

    # 6. 詞尾獨立中文順序字（須有空白或括號前導，避免誤切「放課後」「途中」）
    if not episode_key:
        m = _TAIL_SPACED_CN_RE.search(s)
        if m:
            iv = _cn_to_int(m.group(1))
            if iv is not None:
                episode_key = f"ep:{iv}"
                s = s[: m.start()].strip()

    s = re.sub(r"\s+", " ", s).strip(" -_・|/()（）[]【】")
    return episode_key, special_tag, s


def _extract_episode_and_special(clean_title: str, raw_name: str) -> tuple[str, str, str]:
    """
    從清洗後標題提取 `(episode_key, special_tag, stripped_core_title)`。
    若含雙語分隔符，各段獨立剝除序號並採用首個偵測到的序號與特殊標記。
    """
    target = _EXT_RE.sub("", clean_title or raw_name or "").strip()
    if not target:
        return "", "", ""

    if _BILINGUAL_SPLIT_RE.search(target):
        episode_key = ""
        special_tag = ""
        stripped_parts: list[str] = []
        for part in _BILINGUAL_SPLIT_RE.split(target):
            ep, sp, core = _strip_episode_from_segment(part)
            if not episode_key and ep:
                episode_key = ep
            if not special_tag and sp:
                special_tag = sp
            if core:
                stripped_parts.append(core)
        return episode_key, special_tag, "｜".join(stripped_parts)

    return _strip_episode_from_segment(target)


def _extract_leading_prefix_title(raw_name: str) -> Optional[str]:
    """
    若檔名屬於「中文譯名前置 + [社團 (作者)] 原標題」結構，
    擷取第一個方括號／圓括號前的前置譯名供跨語系配對。
    """
    s = _EXT_RE.sub("", (raw_name or "").strip()).strip()
    if not s or s[0] in "[【(（":
        return None
    m = _ANY_SQUARE_BRACKET_RE.search(s)
    if not m or m.start() < 2:
        return None
    prefix = s[: m.start()].strip(" -_・|/()（）")
    # 去除尾端可能夾帶的活動括號如 (C103)
    prefix = re.sub(r"\s*[\(（][^\)）]{1,30}[\)）]\s*$", "", prefix).strip()
    return prefix if len(prefix) >= 2 else None


def _build_author_tokens(circle: Optional[str], artist: Optional[str]) -> frozenset[str]:
    """將社團與作者拆為正規化 token 集合，用於同作者加權與異作者誤報防護"""
    tokens: set[str] = set()
    for raw in (circle, artist):
        if not raw:
            continue
        norm = _normalize_text_key(raw)
        if len(norm) >= 2:
            tokens.add(norm)
        # 若作者欄含分隔符（如「作者A、作者B」或「A / B」），也拆出個別 token
        for part in re.split(r"[,、/／&＆+＋\s]+", raw):
            p_norm = _normalize_text_key(part)
            if len(p_norm) >= 2:
                tokens.add(p_norm)
    return frozenset(tokens)


def extract_duplicate_features(name: str) -> DuplicateFeatures:
    """從單部漫畫名稱提取重複偵測所需的所有特徵（純函式）"""
    raw = (name or "").strip()
    parsed_dj = parse_doujin_filename(raw)
    dlsite_code = parsed_dj["dlsite_code"] or extract_dlsite_code(raw)
    clean_title = parsed_dj["clean_title"] or raw

    episode_key, special_tag, stripped_core = _extract_episode_and_special(clean_title, raw)

    # 主核心鍵（去除話數與雜訊後）
    core_norm = _normalize_text_key(stripped_core)
    if not core_norm:
        core_norm = _normalize_text_key(clean_title)

    # 收集雙語分段與前置中文譯名作為補充精確比對鍵
    segments: list[str] = []
    seen_segs: set[str] = set()

    def _add_segment(candidate_text: str, min_len: int) -> None:
        if not candidate_text:
            return
        # 每個候選分段都剝除話數後再正規化，使「中文名 2｜日文名 2」的兩段都能與單語版對齊
        _, _, seg_core = _strip_episode_from_segment(candidate_text)
        key = _normalize_text_key(seg_core or candidate_text)
        if key and key not in seen_segs and _is_valid_exact_key(key, min_cjk=min_len):
            seen_segs.add(key)
            segments.append(key)

    if core_norm and _is_valid_exact_key(core_norm):
        seen_segs.add(core_norm)
        segments.append(core_norm)

    # 雙語分隔符分段（例如「中文標題｜日文原名」）
    if _BILINGUAL_SPLIT_RE.search(stripped_core):
        for part in _BILINGUAL_SPLIT_RE.split(stripped_core):
            _add_segment(part.strip(), MIN_SEGMENT_LEN)

    # 前置中文譯名（例如「中文譯名 [漢化組] [社團] 日文原名」）
    leading_prefix = _extract_leading_prefix_title(raw)
    if leading_prefix:
        _add_segment(leading_prefix, MIN_SEGMENT_LEN)

    author_tokens = _build_author_tokens(parsed_dj["circle"], parsed_dj["artist"])

    return DuplicateFeatures(
        raw_name=raw,
        dlsite_code=dlsite_code,
        core_norm=core_norm,
        segment_norms=tuple(segments),
        episode_key=episode_key,
        special_tag=special_tag,
        author_tokens=author_tokens,
    )


# ------------------------------------------------------------------
# 並查集（Union-Find）與相似度比對輔助
# ------------------------------------------------------------------
class _UnionFind:
    """輕量並查集，同時維護每個連通分量的最高信心命中原因"""

    def __init__(self, n: int) -> None:
        self.parent = list(range(n))
        self.rank = [0] * n
        self.reason: dict[int, str] = {}

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int, reason: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            self._upgrade_reason(ra, reason)
            return
        if self.rank[ra] < self.rank[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        if self.rank[ra] == self.rank[rb]:
            self.rank[ra] += 1
        # 合併既有原因並取最高優先級
        prev_b = self.reason.pop(rb, None)
        if prev_b:
            self._upgrade_reason(ra, prev_b)
        self._upgrade_reason(ra, reason)

    def _upgrade_reason(self, root: int, reason: str) -> None:
        cur = self.reason.get(root)
        if cur is None or REASON_PRIORITY.get(reason, 0) > REASON_PRIORITY.get(cur, 0):
            self.reason[root] = reason


def _authors_conflict(a: DuplicateFeatures, b: DuplicateFeatures) -> bool:
    """
    兩部漫畫是否皆有明確解析出作者／社團，且彼此完全沒有任何交集。
    任一方作者資訊為空時回傳 False（保守允許比對）。
    """
    if not a.author_tokens or not b.author_tokens:
        return False
    if a.author_tokens & b.author_tokens:
        return False
    # 子字串相容檢查（例如 "circle" vs "circleartist"）
    for ta in a.author_tokens:
        for tb in b.author_tokens:
            if len(ta) >= 3 and len(tb) >= 3 and (ta in tb or tb in ta):
                return False
    return True


def _authors_overlap(a: DuplicateFeatures, b: DuplicateFeatures) -> bool:
    """兩部漫畫是否共享相同作者／社團"""
    if not a.author_tokens or not b.author_tokens:
        return False
    return bool(a.author_tokens & b.author_tokens)


def _char_bigrams(text: str) -> set[str]:
    """產生字串的 2-gram 集合供倒排索引過濾候選對"""
    if len(text) < 2:
        return set()
    return {text[i : i + 2] for i in range(len(text) - 1)}


def _is_fuzzy_duplicate(a: DuplicateFeatures, b: DuplicateFeatures) -> bool:
    """判斷兩部（已確認同話數／同特殊標記的）漫畫是否為高相似度重複"""
    ka, kb = a.core_norm, b.core_norm
    if len(ka) < MIN_FUZZY_KEY_LEN or len(kb) < MIN_FUZZY_KEY_LEN:
        return False
    if _authors_conflict(a, b):
        return False

    same_author = _authors_overlap(a, b)
    shorter_len = min(len(ka), len(kb))
    longer_len = max(len(ka), len(kb))
    len_ratio = shorter_len / longer_len

    min_len_ratio = FUZZY_LEN_RATIO_SAME_AUTHOR if same_author else FUZZY_LEN_RATIO_DEFAULT
    if len_ratio < min_len_ratio:
        return False

    threshold = FUZZY_SIMILARITY_SAME_AUTHOR if same_author else FUZZY_SIMILARITY_DEFAULT
    # SequenceMatcher.quick_ratio() 可先極速篩除不可能達標的組合
    matcher = difflib.SequenceMatcher(None, ka, kb)
    if matcher.quick_ratio() < threshold:
        return False
    return matcher.ratio() >= threshold


# ------------------------------------------------------------------
# 主要偵測與排序介面
# ------------------------------------------------------------------
def find_duplicate_groups(manga_list: Sequence[dict]) -> list[DuplicateGroup]:
    """
    對漫畫清單執行三階段重複偵測，回傳所有含 2 部以上的重複群組。
    單筆名稱解析失敗會被隔離忽略，不中斷整體流程（遵守 P7）。
    """
    n = len(manga_list)
    if n < 2:
        return []

    features: list[Optional[DuplicateFeatures]] = []
    for item in manga_list:
        try:
            name = item.get("name", "") if isinstance(item, dict) else ""
            features.append(extract_duplicate_features(name))
        except Exception:
            features.append(None)

    uf = _UnionFind(n)

    # --- 階段一：DLsite 作品編號精確配對 ---
    dlsite_buckets: dict[str, list[int]] = defaultdict(list)
    for idx, feat in enumerate(features):
        if feat and feat.dlsite_code:
            dlsite_buckets[feat.dlsite_code].append(idx)

    for indices in dlsite_buckets.values():
        if len(indices) < 2:
            continue
        # 同編號內兩兩檢查：若雙方皆明確標註了不同的話數（例如自拆 Vol.1 / Vol.2）則不合併
        for i in range(len(indices)):
            idx_a = indices[i]
            fa = features[idx_a]
            if fa is None:
                continue
            for j in range(i + 1, len(indices)):
                idx_b = indices[j]
                fb = features[idx_b]
                if fb is None:
                    continue
                if fa.episode_key and fb.episode_key and fa.episode_key != fb.episode_key:
                    continue
                uf.union(idx_a, idx_b, "dlsite")

    # --- 階段二：核心標題／雙語／前置譯名精確配對 ---
    exact_buckets: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for idx, feat in enumerate(features):
        if not feat:
            continue
        for seg in feat.segment_norms:
            exact_buckets[(seg, feat.episode_key, feat.special_tag)].append(idx)

    for (seg_key, _, _), indices in exact_buckets.items():
        if len(indices) < 2:
            continue
        is_short = len(seg_key) <= SHORT_TITLE_AUTHOR_GUARD_LEN
        if not is_short:
            anchor = indices[0]
            for other in indices[1:]:
                uf.union(anchor, other, "exact_title")
        else:
            # 過短標題（<= 3 字）：雙方明確有不同作者時不誤合併
            for i in range(len(indices)):
                fa = features[indices[i]]
                if fa is None:
                    continue
                for j in range(i + 1, len(indices)):
                    fb = features[indices[j]]
                    if fb is None or _authors_conflict(fa, fb):
                        continue
                    uf.union(indices[i], indices[j], "exact_title")

    # --- 階段三：同 (episode_key, special_tag) 桶內高相似度標題配對 ---
    ep_buckets: dict[tuple[str, str], list[int]] = defaultdict(list)
    for idx, feat in enumerate(features):
        if feat and len(feat.core_norm) >= MIN_FUZZY_KEY_LEN:
            ep_buckets[(feat.episode_key, feat.special_tag)].append(idx)

    for indices in ep_buckets.values():
        if len(indices) < 2:
            continue

        # 3a. 2-gram 倒排索引快速召回候選對
        ngram_index: dict[str, list[int]] = defaultdict(list)
        bigrams_map: dict[int, set[str]] = {}
        author_buckets: dict[str, list[int]] = defaultdict(list)

        for idx in indices:
            feat = features[idx]
            if feat is None:
                continue
            bgs = _char_bigrams(feat.core_norm)
            bigrams_map[idx] = bgs
            for bg in bgs:
                ngram_index[bg].append(idx)
            for token in feat.author_tokens:
                author_buckets[token].append(idx)

        candidate_pairs: set[tuple[int, int]] = set()

        # 從 2-gram 倒排統計共享次數
        pair_hits: dict[tuple[int, int], int] = defaultdict(int)
        for bucket in ngram_index.values():
            if len(bucket) < 2 or len(bucket) > NGRAM_MAX_BUCKET_SIZE:
                continue
            for i in range(len(bucket)):
                ia = bucket[i]
                for j in range(i + 1, len(bucket)):
                    ib = bucket[j]
                    pair = (ia, ib) if ia < ib else (ib, ia)
                    pair_hits[pair] += 1

        for (ia, ib), hits in pair_hits.items():
            min_bg = min(len(bigrams_map[ia]), len(bigrams_map[ib]))
            if min_bg > 0 and (hits / min_bg) >= NGRAM_MIN_OVERLAP_RATIO:
                candidate_pairs.add((ia, ib))

        # 3b. 同作者桶直接加入候選（同一作者作品數通常不多，可捕捉較短修改差異）
        for bucket in author_buckets.values():
            if len(bucket) < 2 or len(bucket) > NGRAM_MAX_BUCKET_SIZE:
                continue
            for i in range(len(bucket)):
                ia = bucket[i]
                for j in range(i + 1, len(bucket)):
                    ib = bucket[j]
                    candidate_pairs.add((ia, ib) if ia < ib else (ib, ia))

        for ia, ib in candidate_pairs:
            if uf.find(ia) == uf.find(ib):
                continue
            fa, fb = features[ia], features[ib]
            if fa is None or fb is None:
                continue
            if _is_fuzzy_duplicate(fa, fb):
                uf.union(ia, ib, "similar_title")

    # 彙整所有 >= 2 部的連通分量
    grouped_indices: dict[int, list[int]] = defaultdict(list)
    for idx in range(n):
        grouped_indices[uf.find(idx)].append(idx)

    groups: list[DuplicateGroup] = []
    for root, member_indices in grouped_indices.items():
        if len(member_indices) < 2:
            continue
        groups.append(
            DuplicateGroup(
                items=[manga_list[i] for i in member_indices],
                reason=uf.reason.get(root, "exact_title"),
            )
        )
    return groups


def _item_sort_key(item: dict, sort: str):
    """取得單部漫畫的排序鍵，與 main.py list_manga 保持一致"""
    if sort == "date_modified":
        return item.get("date_modified", "")
    if sort == "file_count":
        return item.get("file_count", 0)
    return str(item.get("name", "")).lower()


def find_and_sort_duplicates(
    manga_list: Sequence[dict],
    *,
    sort: str = "name",
    order: str = "asc",
    random_seed: Optional[int] = None,
) -> tuple[list[dict], int]:
    """
    找出重複漫畫群組並保持「同組相鄰」排序，回傳 `(平鋪漫畫清單, 群組總數)`。

    每筆輸出皆為原物件的淺拷貝，並附加：
    - `duplicate_group`: 1-based 群組編號
    - `duplicate_group_size`: 該群組的漫畫數量
    - `duplicate_reason`: "dlsite" | "exact_title" | "similar_title"
    """
    groups = find_duplicate_groups(manga_list)
    if not groups:
        return [], 0

    reverse = order.lower() == "desc"

    # 先將每個群組內部依指定欄位排序（隨機模式下群組內仍依名稱穩定排列）
    inner_sort = "name" if sort == "random" else sort
    for grp in groups:
        grp.items.sort(key=lambda m: _item_sort_key(m, inner_sort), reverse=reverse)

    # 再對群組本身排序（確保同組卡片永遠緊鄰呈現）
    if sort == "random":
        seed = random_seed if random_seed is not None else random.randrange(1 << 32)
        rng = random.Random(seed)
        rng.shuffle(groups)
    elif sort == "date_modified":
        groups.sort(
            key=lambda g: (
                max(m.get("date_modified", "") for m in g.items)
                if reverse
                else min(m.get("date_modified", "") for m in g.items)
            ),
            reverse=reverse,
        )
    elif sort == "file_count":
        groups.sort(
            key=lambda g: (
                max(m.get("file_count", 0) for m in g.items)
                if reverse
                else min(m.get("file_count", 0) for m in g.items)
            ),
            reverse=reverse,
        )
    else:
        groups.sort(
            key=lambda g: str(g.items[0].get("name", "")).lower(),
            reverse=reverse,
        )

    flat_items: list[dict] = []
    for group_idx, grp in enumerate(groups, start=1):
        group_size = len(grp.items)
        for item in grp.items:
            copied = dict(item)
            copied["duplicate_group"] = group_idx
            copied["duplicate_group_size"] = group_size
            copied["duplicate_reason"] = grp.reason
            flat_items.append(copied)

    return flat_items, len(groups)
