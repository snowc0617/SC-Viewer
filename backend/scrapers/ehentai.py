"""
E-Hentai 同人誌刮削器
=====================
支援兩種檢索途徑：
1. 封面圖 SHA-1 查詢（f_shash）：直接以封面原始位元組雜湊精準定位畫廊。
2. 標題關鍵字搜尋（f_search）：由搜尋列表擷取 (gid, token)。

取得候選 (gid, token) 後，統一透過官方 JSON API（POST https://api.e-hentai.org/api.php，
method=gdata）單次批次取回全部候選的日/英標題、縮圖與命名空間標籤，大幅降低請求次數並防限流。
"""

import hashlib
import re
import urllib.parse
from typing import Any, Optional

from . import ScrapeCandidate, ScraperNetworkError, ScraperRateLimitError
from .filename_parser import title_similarity
from .http_client import ScraperHttpClient

EH_SEARCH_BASE = "https://e-hentai.org/"
EH_API_URL = "https://api.e-hentai.org/api.php"

# 擷取畫廊連結 /g/{gid}/{token}/
_GALLERY_LINK_RE = re.compile(r"https?://e-hentai\.org/g/(\d+)/([0-9a-f]{10})/?", re.IGNORECASE)

# E-Hentai 封鎖或限流特徵文字
_BAN_MARKERS = (
    "your ip address has been temporarily banned",
    "exceeded your image viewing limits",
    "too many requests",
)

# 批次高信心度標題相似度門檻
EH_HIGH_CONFIDENCE_THRESHOLD = 0.80


def compute_sha1_hex(data: bytes) -> str:
    """計算位元組資料的 SHA-1 十六進位雜湊值（供 E-Hentai f_shash 查詢）。"""
    return hashlib.sha1(data).hexdigest()


def _check_ban_page(page_html: str) -> None:
    low = (page_html or "")[:2000].lower()
    for marker in _BAN_MARKERS:
        if marker in low:
            raise ScraperRateLimitError("E-Hentai 暫時限制連線（請求過快或 IP 暫時封鎖）")


def extract_gallery_ids(page_html: str, limit: int = 8) -> list[tuple[int, str]]:
    """從 E-Hentai 搜尋結果頁擷取去重後的 (gid, token) 清單。"""
    _check_ban_page(page_html)
    pairs: list[tuple[int, str]] = []
    seen: set[int] = set()
    for m in _GALLERY_LINK_RE.finditer(page_html):
        gid = int(m.group(1))
        token = m.group(2).lower()
        if gid not in seen:
            seen.add(gid)
            pairs.append((gid, token))
            if len(pairs) >= max(1, min(limit, 25)):
                break
    return pairs


def _parse_gdata_item(
    meta: dict[str, Any],
    *,
    query_for_sim: str,
    matched_by_hash: bool,
) -> Optional[ScrapeCandidate]:
    """將 E-Hentai gdata 回應中的單筆畫廊資料轉為 ScrapeCandidate。"""
    if not isinstance(meta, dict) or meta.get("error"):
        return None
    gid = meta.get("gid")
    token = str(meta.get("token") or "").strip()
    if not gid or not token:
        return None

    title_jpn = str(meta.get("title_jpn") or "").strip()
    title_en = str(meta.get("title") or "").strip()
    title = title_jpn or title_en
    if not title:
        return None

    raw_tags = [str(t).strip() for t in (meta.get("tags") or []) if isinstance(t, str) and t.strip()]
    thumb = str(meta.get("thumb") or "").strip()
    source_url = f"https://e-hentai.org/g/{gid}/{token}/"

    # 同時比對日文與英文標題取最高相似度
    if matched_by_hash:
        sim = 1.0
        confidence = "exact"
        match_reason = "cover_hash"
    else:
        sim = max(
            title_similarity(query_for_sim, title_jpn) if title_jpn else 0.0,
            title_similarity(query_for_sim, title_en) if title_en else 0.0,
        )
        confidence = "high" if sim >= EH_HIGH_CONFIDENCE_THRESHOLD else "low"
        match_reason = "title_match"

    return ScrapeCandidate(
        source="ehentai",
        source_id=f"{gid}/{token}",
        title=title,
        summary="",  # E-Hentai 本身不提供作品簡介
        tags=[],     # 由 ScrapeManager 透過 EhTagDictionary 依語系翻譯填入
        raw_tags=raw_tags,
        thumb_url=thumb,
        source_url=source_url,
        confidence=confidence,
        match_reason=match_reason,
        similarity=sim,
    )


class EHentaiScraper:
    """E-Hentai 同人誌標籤刮削器"""

    def __init__(self, http_client: ScraperHttpClient) -> None:
        self.http = http_client

    def _fetch_gdata(
        self,
        gidlist: list[tuple[int, str]],
        *,
        query_for_sim: str,
        matched_by_hash: bool,
    ) -> list[ScrapeCandidate]:
        if not gidlist:
            return []
        payload = {
            "method": "gdata",
            "gidlist": [[gid, token] for gid, token in gidlist[:25]],
            "namespace": 1,
        }
        resp = self.http.post_json(EH_API_URL, payload)
        if not isinstance(resp, dict):
            raise ScraperNetworkError("E-Hentai API 回應格式無效")
        if resp.get("error"):
            err_msg = str(resp.get("error"))
            if "limit" in err_msg.lower() or "ban" in err_msg.lower():
                raise ScraperRateLimitError(f"E-Hentai API 限流：{err_msg}")
            raise ScraperNetworkError(f"E-Hentai API 錯誤：{err_msg}")

        gmetadata = resp.get("gmetadata")
        if not isinstance(gmetadata, list):
            return []

        candidates: list[ScrapeCandidate] = []
        for item in gmetadata:
            cand = _parse_gdata_item(
                item,
                query_for_sim=query_for_sim,
                matched_by_hash=matched_by_hash,
            )
            if cand is not None:
                candidates.append(cand)

        if not matched_by_hash:
            candidates.sort(key=lambda c: c.similarity, reverse=True)
        return candidates

    def search_by_cover_hash(self, cover_sha1: str, limit: int = 6) -> list[ScrapeCandidate]:
        """以封面圖 SHA-1 雜湊精準檢索 E-Hentai 畫廊。"""
        sha = (cover_sha1 or "").strip().lower()
        if not sha or len(sha) != 40:
            return []
        url = (
            f"{EH_SEARCH_BASE}?f_shash={urllib.parse.quote(sha)}"
            "&fs_similar=1&fs_covers=1&f_cats=0"
        )
        page_html = self.http.get_text(url)
        gidlist = extract_gallery_ids(page_html, limit=limit)
        if not gidlist:
            return []
        return self._fetch_gdata(gidlist, query_for_sim="", matched_by_hash=True)

    def search(
        self,
        query: str,
        *,
        cover_sha1: Optional[str] = None,
        limit: int = 8,
    ) -> list[ScrapeCandidate]:
        """
        搜尋 E-Hentai 候選畫廊：
        - 若指定 cover_sha1，先嘗試封面雜湊匹配。
        - 若無雜湊或雜湊無命中，改以標題關鍵字搜尋。
        """
        if cover_sha1:
            by_hash = self.search_by_cover_hash(cover_sha1, limit=limit)
            if by_hash:
                return by_hash

        cleaned_q = (query or "").strip()
        if not cleaned_q:
            return []

        url = f"{EH_SEARCH_BASE}?f_search={urllib.parse.quote_plus(cleaned_q)}&f_cats=0"
        page_html = self.http.get_text(url)
        gidlist = extract_gallery_ids(page_html, limit=limit)
        if not gidlist:
            return []
        return self._fetch_gdata(gidlist, query_for_sim=cleaned_q, matched_by_hash=False)
