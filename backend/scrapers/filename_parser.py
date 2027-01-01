"""
同人誌檔名清洗與標題相似度模組
==============================
純函式實作，負責從常見同人誌檔名格式中提取：
- DLsite 編號（RJ / BJ / VJ + 6~8 位數字）
- 社團名與作者名
- 清洗後的核心作品標題（相容標準日文格式與「中文譯名 [漢化組] (C103) [社團 (作者)] 原標題 (原作) [中国翻訳]」格式）
- 兩段標題的正規化相似度（雙邊皆經檔名清洗後比對，供批次自動刮削高信心度判定）
"""

import difflib
import re
import unicodedata
from typing import Optional

# DLsite 作品編號（RJ/BJ/VJ 接 6~8 位數字）
_DLSITE_CODE_RE = re.compile(r"(?<![A-Za-z0-9])([RBV]J\d{6,8})(?![A-Za-z0-9])", re.IGNORECASE)

# 副檔名清理（若傳入含副檔名的檔名）
_EXT_RE = re.compile(r"\.(zip|cbz|rar|cbr|pdf|7z)$", re.IGNORECASE)

# 開頭活動括號：(C103)、(サンクリ2024)、(例大祭21)、(こみトレ42) 等
_LEADING_EVENT_RE = re.compile(r"^\s*[\(（][^\)）]{1,40}[\)）]\s*")

# 社團／作者方括號：[社團 (作者)] 或 [作者]
_LEADING_AUTHOR_RE = re.compile(r"^\s*[\[【]([^\]】]{1,80})[\]】]\s*")
_CIRCLE_ARTIST_RE = re.compile(r"^(.+?)\s*[\(（](.+?)[\)）]\s*$")

# 任一方括號區塊（用於偵測中文譯名前置結構中的 [社團 (作者)] 原標題）
_ANY_SQUARE_BRACKET_RE = re.compile(r"[\[【]([^\]】]{1,80})[\]】]")

# 常見雜訊標記（中／日／英漢化組、語言、版本、畫質、無修等）
_NOISE_KEYWORDS_RE = re.compile(
    r"(?:漢化|汉化|翻譯|翻译|中文|中国|中國|簡體|繁體|机翻|機翻|個人|个人|嵌字|掃圖|扫图|"
    r"同人組|同人组|出資|出资|分部|中國語|中国语|漢化組|汉化组|"
    r"無修正|无修正|無修|无修|無碼|无码|去碼|去码|修正|步兵|解碼|解码|"
    r"DL版|デジタル|電子版|電子|Digital|Decensored|Uncensored|Chinese|English|Korean|"
    r"全彩|彩色|カラー|試閱|试阅|樣本|样本|Sample|Preview|特典|完全版|合集|合輯|單行本|単行本|"
    r"RAW|OCR|AI|x\d{3,4}|ページ|\d+P)",
    re.IGNORECASE,
)

_NOISE_BRACKET_RE = re.compile(
    r"[\[\(【（][^\]\)】）]{0,80}?"
    r"(?:漢化|汉化|翻譯|翻译|中文|中国|中國|簡體|繁體|机翻|機翻|個人|个人|嵌字|掃圖|扫图|"
    r"同人組|同人组|出資|出资|分部|中國語|中国语|漢化組|汉化组|"
    r"無修正|无修正|無修|无修|無碼|无码|去碼|去码|修正|步兵|解碼|解码|"
    r"DL版|デジタル|電子版|電子|Digital|Decensored|Uncensored|Chinese|English|Korean|"
    r"全彩|彩色|カラー|試閱|试阅|樣本|样本|Sample|Preview|特典|完全版|合集|合輯|單行本|単行本|"
    r"RAW|OCR|AI|x\d{3,4}|ページ|\d+P)"
    r"[^\]\)】）]{0,40}?[\]\)】）]",
    re.IGNORECASE,
)

# 尾端附加括號（如 (ブルーアーカイブ)、(原神) 等原作或殘留標記）
_TRAILING_BRACKETS_RE = re.compile(r"(?:\s*[\[\(【（][^\]\)】）]{1,60}[\]\)】）])+\s*$")

# 僅保留中／日／英／數字供相似度比對
_NON_ALNUM_CJK_RE = re.compile(r"[^\w\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]+")


def extract_dlsite_code(name: str) -> Optional[str]:
    """從檔名或標題中提取 DLsite 編號（例如 RJ01234567），未找到回傳 None。"""
    if not name:
        return None
    m = _DLSITE_CODE_RE.search(name)
    return m.group(1).upper() if m else None


def _split_circle_artist(inner: str) -> tuple[Optional[str], Optional[str]]:
    """將 '社團 (作者)' 拆為 (circle, artist)；無括號時回傳 (None, inner)。"""
    cleaned = inner.strip()
    ca = _CIRCLE_ARTIST_RE.match(cleaned)
    if ca:
        return ca.group(1).strip(), ca.group(2).strip()
    return None, cleaned


def _strip_trailing_and_noise(text: str) -> str:
    """移除雜訊括號與尾端附加括號，整理空白。"""
    s = _NOISE_BRACKET_RE.sub(" ", text)
    s = _TRAILING_BRACKETS_RE.sub("", s)
    return re.sub(r"\s+", " ", s).strip(" -_・|/")


def parse_doujin_filename(name: str) -> dict[str, Optional[str]]:
    """
    解析同人誌資料夾／檔案名稱，拆出 DLsite 編號、社團、作者與清洗後搜尋關鍵字。
    同時支援：
    - 標準格式：(C103) [社團 (作者)] 原標題 (原作) [中国翻訳]
    - 漢化組前置：[漢化組] (C102) [社團 (作者)] 原標題 (原作)
    - 中文譯名前置：中文譯名 [漢化組] (C107) [社團 (作者)] 原標題 (原作) [中国翻訳]
    """
    raw = (name or "").strip()
    work = _EXT_RE.sub("", raw).strip()
    dlsite_code = extract_dlsite_code(work)

    # 移除 DLsite 編號標記（如 "[RJ123456] 標題" 或 "RJ123456_標題"）
    if dlsite_code:
        work = re.sub(
            rf"[\[\(【（]?\s*{re.escape(dlsite_code)}\s*[\]\)】）]?[\s_\-・]*",
            " ",
            work,
            flags=re.IGNORECASE,
        ).strip()

    # 先剝除所有明確雜訊括號（漢化組、語言、無修、DL版等），簡化結構
    denoise = _NOISE_BRACKET_RE.sub(" ", work)
    denoise = re.sub(r"\s+", " ", denoise).strip()

    circle: Optional[str] = None
    artist: Optional[str] = None
    cleaned = ""

    # 策略 1：偵測內嵌或前置的 [社團 (作者)]／[作者] 結構（涵蓋中文譯名前置格式）
    # 找出最後一個「後方仍接有實質原標題」的方括號
    bracket_matches = list(_ANY_SQUARE_BRACKET_RE.finditer(denoise))
    for bm in reversed(bracket_matches):
        inner = bm.group(1).strip()
        if not inner or _NOISE_KEYWORDS_RE.search(inner):
            continue
        after = denoise[bm.end():].strip()
        # 移除緊接在方括號後的活動括號（若有）及尾端 (原作)
        after_clean = _strip_trailing_and_noise(after)
        # 確保後方確實是實質標題（至少 2 個有效字元）
        if len(_NON_ALNUM_CJK_RE.sub("", after_clean)) >= 2:
            circle, artist = _split_circle_artist(inner)
            cleaned = after_clean
            break

    # 策略 2：若無中置方括號（例如純標題或僅有開頭活動括號），依序剝除開頭活動／作者與尾端括號
    if not cleaned:
        tmp = denoise
        for _ in range(3):
            updated = _LEADING_EVENT_RE.sub("", tmp)
            if updated == tmp:
                break
            tmp = updated
        author_match = _LEADING_AUTHOR_RE.match(tmp)
        if author_match:
            circle, artist = _split_circle_artist(author_match.group(1))
            tmp = tmp[author_match.end():].strip()
        cleaned = _strip_trailing_and_noise(tmp)

    # 若過度清洗導致為空，退回未去尾括號版本或原名
    if not cleaned:
        cleaned = re.sub(r"\s+", " ", denoise).strip() or raw

    search_query = dlsite_code if dlsite_code else cleaned

    return {
        "raw": raw,
        "dlsite_code": dlsite_code,
        "circle": circle,
        "artist": artist,
        "clean_title": cleaned,
        "search_query": search_query,
    }


def normalize_title_for_match(text: str) -> str:
    """將標題先清洗同人誌前後綴再正規化為小寫字母／數字／中日韓文字，供相似度比對。"""
    if not text:
        return ""
    parsed = parse_doujin_filename(text)
    core = parsed["clean_title"] or text
    nfkc = unicodedata.normalize("NFKC", core).lower()
    nfkc = _NON_ALNUM_CJK_RE.sub("", nfkc)
    return nfkc


def title_similarity(a: str, b: str) -> float:
    """
    計算兩段漫畫標題的相似度（0.0 ~ 1.0）。
    雙邊皆先抽出核心標題再比對，並對「主標題包含於附副標標題」給予合理加成。
    """
    na = normalize_title_for_match(a)
    nb = normalize_title_for_match(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0

    shorter, longer = (na, nb) if len(na) <= len(nb) else (nb, na)
    ratio = difflib.SequenceMatcher(None, na, nb).ratio()
    if len(shorter) >= 4 and shorter in longer:
        containment = len(shorter) / len(longer)
        if containment >= 0.55:
            return max(ratio, 0.85)
    return round(ratio, 4)
