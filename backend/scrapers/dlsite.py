"""
DLsite 同人誌刮削器
===================
支援兩種查詢途徑：
1. 編號精準查詢（RJ / BJ / VJ）：呼叫 DLsite 公開 product.json API 取得繁/簡/英標題、
   社團、分類標籤與縮圖，並補充解析商品頁完整作品簡介。
2. 關鍵字搜尋：優先呼叫 DLsite 輕量 JSON 自動完成建議 API（/suggest/?term=...，較不易觸發 WAF 403）
   抽取候選編號，再以單次批次 product.json 請求取回候選資訊；無建議時才降級嘗試 HTML 搜尋頁。
"""

import html
import re
import time
import urllib.parse
from html.parser import HTMLParser
from typing import Any, Optional

from ..utils import safe_print as _safe_print
from . import ScrapeCandidate, ScraperNetworkError
from .filename_parser import extract_dlsite_code, title_similarity
from .http_client import ScraperHttpClient

# DLsite 語系對照
_LOCALE_MAP = {
    "zh-tw": "zh_TW",
    "zh-cn": "zh_CN",
    "en": "en_US",
}

# DLsite Accept-Language 標頭對照
_ACCEPT_LANGUAGE_MAP = {
    "zh-tw": "zh-TW,zh;q=0.9,ja;q=0.8,en;q=0.7",
    "zh-cn": "zh-CN,zh;q=0.9,ja;q=0.8,en;q=0.7",
    "en": "en-US,en;q=0.9,ja;q=0.8",
}

# 商品頁中提取 RJ/BJ/VJ 編號（用於 HTML 搜尋 fallback）
_SEARCH_WORKNO_RE = re.compile(r"/product_id/([RBV]J\d{6,8})\.html", re.IGNORECASE)

# 批次高信心度標題相似度門檻
DLSITE_HIGH_CONFIDENCE_THRESHOLD = 0.78


def _resolve_locale(lang: str) -> str:
    return _LOCALE_MAP.get((lang or "zh-TW").strip().lower(), "zh_TW")


def _resolve_accept_language(lang: str) -> str:
    return _ACCEPT_LANGUAGE_MAP.get(
        (lang or "zh-TW").strip().lower(),
        _ACCEPT_LANGUAGE_MAP["zh-tw"],
    )


def _sites_for_code(code: str) -> tuple[str, ...]:
    prefix = code[:2].upper()
    if prefix == "BJ":
        return ("books", "maniax")
    if prefix == "VJ":
        return ("pro", "maniax")
    return ("maniax", "home")


class _HtmlToTextParser(HTMLParser):
    """將 HTML 簡介安全轉為保留換行的乾淨純文字（自動忽略 script / style）。"""

    _BLOCK_TAGS = frozenset({"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr"})
    _SKIP_TAGS = frozenset({"script", "style", "noscript"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
        elif self._skip_depth == 0 and t == "br":
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
        elif self._skip_depth == 0 and t in self._BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = "".join(self._parts)
        lines = [line.strip() for line in raw.splitlines()]
        out: list[str] = []
        blank_run = 0
        for line in lines:
            if not line:
                blank_run += 1
                if blank_run <= 1 and out:
                    out.append("")
            else:
                blank_run = 0
                out.append(line)
        return "\n".join(out).strip()


def html_to_plain_text(fragment: str) -> str:
    """將 HTML 片段轉為乾淨純文字。"""
    if not fragment:
        return ""
    parser = _HtmlToTextParser()
    parser.feed(fragment)
    parser.close()
    return parser.get_text()


def extract_summary_from_work_html(page_html: str) -> str:
    """
    從 DLsite 商品頁 HTML 抽取作品簡介。
    優先取 itemprop="description" 區塊，退回 <meta name="description">。
    """
    if not page_html:
        return ""

    m = re.search(
        r'<div[^>]+(?:itemprop=["\']description["\']|class=["\'][^"\']*work_parts_container[^"\']*["\'])[^>]*>'
        r'([\s\S]{10,20000}?)</div>\s*(?:<div[^>]+class=["\'][^"\']*work_parts|</section|<div[^>]+id=["\']work_)',
        page_html,
        re.IGNORECASE,
    )
    if m:
        text = html_to_plain_text(m.group(1))
        if len(text) >= 12:
            return text[:4000]

    meta_m = re.search(
        r'<meta[^>]+(?:property=["\']og:description["\']|name=["\']description["\'])[^>]+content=["\']([^"\']+)["\']',
        page_html,
        re.IGNORECASE,
    )
    if meta_m:
        return html.unescape(meta_m.group(1)).strip()[:4000]
    return ""


def _normalize_thumb_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http://"):
        return "https://" + url[7:]
    return url


def _parse_product_item(
    item: dict[str, Any],
    *,
    site: str,
    query_for_sim: str = "",
    matched_by_code: bool = False,
) -> Optional[ScrapeCandidate]:
    """將 DLsite product.json 中的單筆作品物件轉換為 ScrapeCandidate。"""
    if not isinstance(item, dict):
        return None
    workno = str(item.get("workno") or "").strip().upper()
    title = str(item.get("work_name") or "").strip()
    if not workno or not title:
        return None

    summary_raw = str(item.get("intro_s") or item.get("intro") or "").strip()
    summary = html_to_plain_text(summary_raw) if "<" in summary_raw else summary_raw

    tags: list[str] = []
    seen: set[str] = set()

    def _add(t: str) -> None:
        c = t.strip()
        if c and c.lower() not in seen:
            seen.add(c.lower())
            tags.append(c)

    maker = str(item.get("maker_name") or "").strip()
    if maker:
        _add(maker)

    genres = item.get("genres")
    if isinstance(genres, list):
        for g in genres:
            if isinstance(g, dict):
                gname = str(g.get("name") or "").strip()
                if gname:
                    _add(gname)
            elif isinstance(g, str):
                _add(g)

    thumb = ""
    img_main = item.get("image_main")
    if isinstance(img_main, dict):
        thumb = _normalize_thumb_url(str(img_main.get("url") or ""))
    if not thumb:
        thumb = _normalize_thumb_url(str(item.get("image_thumb") or ""))

    site_id = str(item.get("site_id") or site or "maniax").strip()
    source_url = f"https://www.dlsite.com/{site_id}/work/=/product_id/{workno}.html"

    sim = 1.0 if matched_by_code else title_similarity(query_for_sim, title)
    if matched_by_code:
        confidence = "exact"
        match_reason = "dlsite_code"
    elif sim >= DLSITE_HIGH_CONFIDENCE_THRESHOLD:
        confidence = "high"
        match_reason = "title_match"
    else:
        confidence = "low"
        match_reason = "title_match"

    return ScrapeCandidate(
        source="dlsite",
        source_id=workno,
        title=title,
        summary=summary,
        tags=tags,
        thumb_url=thumb,
        source_url=source_url,
        confidence=confidence,
        match_reason=match_reason,
        similarity=sim,
    )


def _extract_worknos_from_suggest(data: Any, limit: int) -> list[str]:
    """從 DLsite /suggest/ JSON 回應抽取去重後的 workno 清單。"""
    if not isinstance(data, dict):
        return []
    works = data.get("work")
    if not isinstance(works, list):
        return []
    worknos: list[str] = []
    seen: set[str] = set()
    for w in works:
        if not isinstance(w, dict):
            continue
        wno = str(w.get("workno") or "").strip().upper()
        if wno and wno not in seen:
            seen.add(wno)
            worknos.append(wno)
            if len(worknos) >= limit:
                break
    return worknos


class DLsiteScraper:
    """DLsite 同人誌中繼資料刮削器"""

    def __init__(self, http_client: ScraperHttpClient, lang: str = "zh-TW") -> None:
        self.http = http_client
        self.locale = _resolve_locale(lang)
        self.accept_language = _resolve_accept_language(lang)

    def _api_headers(self) -> dict[str, str]:
        """模擬瀏覽器 AJAX/JSON 請求頭（附帶 Referer 與 X-Requested-With 降低 403 機率）。"""
        return {
            "Cookie": f"adultchecked=1; locale={self.locale}",
            "Referer": "https://www.dlsite.com/maniax/",
            "Origin": "https://www.dlsite.com",
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Accept-Language": self.accept_language,
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
        }

    def _html_headers(self) -> dict[str, str]:
        """模擬瀏覽器頁面導覽請求頭（供商品頁簡介或 HTML 搜尋 fallback）。"""
        return {
            "Cookie": f"adultchecked=1; locale={self.locale}",
            "Referer": "https://www.dlsite.com/maniax/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": self.accept_language,
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "same-origin",
            "Upgrade-Insecure-Requests": "1",
        }

    def fetch_by_code(self, code: str, *, fetch_full_summary: bool = True) -> Optional[ScrapeCandidate]:
        """以 RJ/BJ/VJ 編號精準抓取作品中繼資料（繁中簡介＋標籤）。"""
        workno = extract_dlsite_code(code)
        if not workno:
            return None

        candidate: Optional[ScrapeCandidate] = None
        used_site = "maniax"

        for site in _sites_for_code(workno):
            api_url = (
                f"https://www.dlsite.com/{site}/api/=/product.json"
                f"?workno={urllib.parse.quote(workno)}&locale={self.locale}"
            )
            try:
                data = self.http.get_json(api_url, headers=self._api_headers())
            except ScraperNetworkError:
                continue

            if isinstance(data, list) and data:
                cand = _parse_product_item(data[0], site=site, matched_by_code=True)
                if cand is not None:
                    candidate = cand
                    used_site = site
                    break

        if candidate is None:
            return None

        # 若 API 回傳的簡介過短，補抓商品頁完整簡介（失敗不影響已抓到的資料）
        if fetch_full_summary and len(candidate.summary) < 60:
            try:
                page_url = (
                    f"https://www.dlsite.com/{used_site}/work/=/product_id/{workno}.html"
                    f"/?locale={self.locale}"
                )
                page_html = self.http.get_text(page_url, headers=self._html_headers())
                full_summary = extract_summary_from_work_html(page_html)
                if len(full_summary) > len(candidate.summary):
                    candidate.summary = full_summary
            except ScraperNetworkError as e:
                _safe_print(f"[scraper:dlsite] full summary skipped ({workno}): {e}")

        return candidate

    def _search_worknos_via_suggest(self, query: str, limit: int) -> tuple[list[str], bool]:
        """
        透過 DLsite /suggest/ 輕量 JSON API 搜尋候選編號。
        回傳 (worknos, endpoint_succeeded)。
        """
        encoded_q = urllib.parse.quote(query, safe="")
        ts = int(time.time() * 1000)
        worknos: list[str] = []
        any_ok = False

        for site_param in ("adult-jp", "general-jp"):
            suggest_url = (
                f"https://www.dlsite.com/suggest/?term={encoded_q}"
                f"&site={site_param}&time={ts}&touch=0"
            )
            try:
                data = self.http.get_json(suggest_url, headers=self._api_headers())
                any_ok = True
            except ScraperNetworkError:
                continue

            found = _extract_worknos_from_suggest(data, limit)
            for wno in found:
                if wno not in worknos:
                    worknos.append(wno)
                    if len(worknos) >= limit:
                        return worknos, True
            if worknos:
                break

        return worknos, any_ok

    def _search_worknos_via_html(self, query: str, limit: int) -> list[str]:
        """降級方案：解析 DLsite 搜尋結果 HTML 抽取候選編號。"""
        encoded_q = urllib.parse.quote(query, safe="")
        search_url = (
            f"https://www.dlsite.com/maniax/fsr/=/keyword/{encoded_q}"
            f"/order/trend/per_page/30/?locale={self.locale}"
        )
        page_html = self.http.get_text(search_url, headers=self._html_headers())
        worknos: list[str] = []
        seen: set[str] = set()
        for m in _SEARCH_WORKNO_RE.finditer(page_html):
            wno = m.group(1).upper()
            if wno not in seen:
                seen.add(wno)
                worknos.append(wno)
                if len(worknos) >= limit:
                    break
        return worknos

    def search(
        self,
        query: str,
        *,
        dlsite_code: Optional[str] = None,
        limit: int = 8,
        fetch_full_summary: bool = True,
    ) -> list[ScrapeCandidate]:
        """
        搜尋 DLsite 候選作品：
        1. 若含 RJ/BJ/VJ 編號，直接走 product.json 精準抓取。
        2. 否則優先走輕量 JSON /suggest/ 端點；若 /suggest/ 正常回應但無結果（例如未上架 DLsite 的場販本），
           嘗試 HTML 搜尋 fallback（若 HTML fallback 被 403 擋下則優雅回傳空清單而不誤報錯）。
        3. 取得候選編號後，單次批次請求 product.json 取回完整繁中資訊。
        """
        code = dlsite_code or extract_dlsite_code(query)
        if code:
            exact = self.fetch_by_code(code, fetch_full_summary=fetch_full_summary)
            if exact is not None:
                return [exact]

        cleaned_q = (query or "").strip()
        if not cleaned_q:
            return []

        capped = max(1, min(limit, 12))
        worknos, suggest_ok = self._search_worknos_via_suggest(cleaned_q, capped)

        if not worknos:
            try:
                worknos = self._search_worknos_via_html(cleaned_q, capped)
            except ScraperNetworkError:
                # 若 suggest JSON 端點已正常回空（代表 DLsite 上確實無此場販本），
                # 忽略 HTML 搜尋頁的 WAF 403，避免誤報錯誤干擾使用者與批次流程
                if suggest_ok:
                    return []
                raise

        if not worknos:
            return []

        batch_param = ",".join(worknos)
        api_url = (
            f"https://www.dlsite.com/maniax/api/=/product.json"
            f"?workno={urllib.parse.quote(batch_param, safe=',')}&locale={self.locale}"
        )
        data = self.http.get_json(api_url, headers=self._api_headers())
        if not isinstance(data, list):
            return []

        candidates: list[ScrapeCandidate] = []
        for item in data:
            cand = _parse_product_item(item, site="maniax", query_for_sim=cleaned_q)
            if cand is not None:
                candidates.append(cand)

        candidates.sort(key=lambda c: c.similarity, reverse=True)
        return candidates[:limit]
