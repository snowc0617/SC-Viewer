"""
Bangumi（番組計畫 / bgm.tv）書籍與漫畫中繼資料刮削器
====================================================
透過 Bangumi 官方公開 REST API v0（POST https://api.bgm.tv/v0/search/subjects）
以關鍵字檢索書籍／漫畫條目（type=1），取得多語標題、作品簡介、精選標籤與封面縮圖。
全程僅使用 Python 標準庫（經由 ScraperHttpClient 發送請求），並遵循官方規範附帶
友善的 User-Agent 標頭。
"""

from typing import Any, Optional

from . import ScrapeCandidate, ScraperNetworkError
from .filename_parser import title_similarity
from .http_client import ScraperHttpClient

BANGUMI_SEARCH_URL = "https://api.bgm.tv/v0/search/subjects"
BANGUMI_SUBJECT_BASE = "https://bgm.tv/subject/"
BANGUMI_USER_AGENT = "SC-Viewer/0.9.1-alpha (https://github.com/snowc0617/SC-viewer)"

# Bangumi 條目類型：1 = 書籍（漫畫／輕小說／畫集等）
BANGUMI_SUBJECT_TYPE_BOOK = 1

# 批次高信心度標題相似度門檻
BANGUMI_HIGH_CONFIDENCE_THRESHOLD = 0.78

# 單筆候選最多收錄的有效標籤數量與單標籤長度上限
BANGUMI_MAX_TAGS = 12
BANGUMI_MAX_TAG_LEN = 40

# 封面圖解析度偏好順序（由中等到大圖降級）
_IMAGE_SIZE_PREFERENCE: tuple[str, ...] = ("common", "medium", "large", "small", "grid")


def _normalize_thumb_url(images: Any) -> str:
    """從 Bangumi images 物件依偏好順序提取縮圖並正規化為 https:// URL。"""
    if not isinstance(images, dict):
        return ""
    raw = ""
    for key in _IMAGE_SIZE_PREFERENCE:
        val = images.get(key)
        if isinstance(val, str) and val.strip():
            raw = val.strip()
            break
    if not raw:
        return ""
    if raw.startswith("//"):
        return "https:" + raw
    if raw.startswith("http://"):
        return "https://" + raw[7:]
    return raw


def _is_meaningful_tag(name: str) -> bool:
    """過濾空白、過長或純符號的無意義標籤。"""
    if not name or len(name) > BANGUMI_MAX_TAG_LEN:
        return False
    return any(ch.isalnum() for ch in name)


def _extract_tags(item: dict[str, Any], max_tags: int = BANGUMI_MAX_TAGS) -> list[str]:
    """
    合併 Bangumi 的 meta_tags 與使用者 tags（依 count 遞減排序），
    去重後保留前 max_tags 個有效標籤。
    """
    result: list[str] = []
    seen: set[str] = set()

    def _add(raw_name: Any) -> bool:
        if not isinstance(raw_name, str):
            return False
        cleaned = raw_name.strip()
        if not _is_meaningful_tag(cleaned):
            return False
        key = cleaned.lower()
        if key in seen:
            return False
        seen.add(key)
        result.append(cleaned)
        return len(result) >= max_tags

    # 1. 先納入官方精選 meta_tags
    meta_tags = item.get("meta_tags")
    if isinstance(meta_tags, list):
        for mt in meta_tags:
            name = mt.get("name") if isinstance(mt, dict) else mt
            if _add(name):
                return result

    # 2. 再將社群標籤依 count 遞減排序後補齊
    raw_tags = item.get("tags")
    if isinstance(raw_tags, list):
        scored: list[tuple[int, int, str]] = []
        for idx, tag_entry in enumerate(raw_tags):
            if isinstance(tag_entry, dict):
                tname = tag_entry.get("name")
                raw_count = tag_entry.get("count", 0)
                try:
                    count = int(raw_count)
                except (TypeError, ValueError):
                    count = 0
                if isinstance(tname, str):
                    scored.append((count, -idx, tname))
            elif isinstance(tag_entry, str):
                scored.append((0, -idx, tag_entry))
        scored.sort(reverse=True)
        for _, _, tname in scored:
            if _add(tname):
                return result

    return result


def _pick_title(name: str, name_cn: str, lang: str) -> str:
    """依介面語系選擇標題：中文語系優先 name_cn，英文等其他語系優先 name，另一欄為空時退回。"""
    norm_lang = (lang or "zh-TW").strip().lower()
    if norm_lang.startswith("zh"):
        return name_cn or name
    return name or name_cn


def _parse_subject_item(
    item: Any,
    *,
    query_for_sim: str,
    lang: str,
) -> Optional[ScrapeCandidate]:
    """將 Bangumi API v0 單筆條目轉換為統一的 ScrapeCandidate。"""
    if not isinstance(item, dict):
        return None
    raw_id = item.get("id")
    if raw_id is None or isinstance(raw_id, bool):
        return None
    source_id = str(raw_id).strip()
    if not source_id:
        return None

    name = str(item.get("name") or "").strip()
    name_cn = str(item.get("name_cn") or "").strip()
    title = _pick_title(name, name_cn, lang)
    if not title:
        return None

    summary = str(item.get("summary") or "").strip()
    tags = _extract_tags(item)
    thumb_url = _normalize_thumb_url(item.get("images"))
    source_url = f"{BANGUMI_SUBJECT_BASE}{source_id}"

    sim = max(
        title_similarity(query_for_sim, name_cn) if name_cn else 0.0,
        title_similarity(query_for_sim, name) if name else 0.0,
    )
    confidence = "high" if sim >= BANGUMI_HIGH_CONFIDENCE_THRESHOLD else "low"

    return ScrapeCandidate(
        source="bangumi",
        source_id=source_id,
        title=title,
        summary=summary,
        tags=tags,
        thumb_url=thumb_url,
        source_url=source_url,
        confidence=confidence,
        match_reason="title_match",
        similarity=sim,
    )


class BangumiScraper:
    """Bangumi（bgm.tv）官方 REST API v0 漫畫／書籍中繼資料刮削器"""

    def __init__(self, http_client: ScraperHttpClient, lang: str = "zh-TW") -> None:
        self.http = http_client
        self.lang = (lang or "zh-TW").strip() or "zh-TW"

    def _api_headers(self) -> dict[str, str]:
        """建立符合 Bangumi API 規範的請求標頭（附帶專案識別 User-Agent）。"""
        return {
            "User-Agent": BANGUMI_USER_AGENT,
            "Accept": "application/json",
        }

    def search(self, query: str, *, limit: int = 8) -> list[ScrapeCandidate]:
        """
        以關鍵字搜尋 Bangumi 書籍／漫畫條目（type=1），
        回傳依標題相似度遞減排序的 ScrapeCandidate 清單。
        """
        cleaned_q = (query or "").strip()
        if not cleaned_q:
            return []

        capped = max(1, min(int(limit), 20))
        url = f"{BANGUMI_SEARCH_URL}?limit={capped}"
        payload = {
            "keyword": cleaned_q,
            "sort": "match",
            "filter": {"type": [BANGUMI_SUBJECT_TYPE_BOOK]},
        }

        resp = self.http.post_json(url, payload, headers=self._api_headers())
        if not isinstance(resp, dict):
            raise ScraperNetworkError("Bangumi API 回應格式無效")

        items = resp.get("data")
        if not isinstance(items, list):
            return []

        candidates: list[ScrapeCandidate] = []
        for item in items:
            cand = _parse_subject_item(item, query_for_sim=cleaned_q, lang=self.lang)
            if cand is not None:
                candidates.append(cand)

        candidates.sort(key=lambda c: c.similarity, reverse=True)
        return candidates[:capped]
