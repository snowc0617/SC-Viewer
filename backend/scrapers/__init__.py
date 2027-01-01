"""
SC-Viewer 同人誌中繼資料刮削引擎
================================
提供統一的候選資料結構、例外階層與可插拔來源介面。
全程僅使用 Python 標準庫，無需額外第三方套件。
"""

from dataclasses import asdict, dataclass, field
from typing import Any

VALID_SOURCES: tuple[str, ...] = ("local", "dlsite", "bangumi", "ehentai")

DEFAULT_EHTAG_NAMESPACES: tuple[str, ...] = (
    "female",
    "male",
    "mixed",
    "parody",
    "character",
    "artist",
    "group",
)

# 允許透過 /api/scraper/image-proxy 代理預覽縮圖的網域白名單（防 SSRF）
IMAGE_PROXY_ALLOWED_HOSTS: frozenset[str] = frozenset({
    "img.dlsite.jp",
    "lain.bgm.tv",
    "ehgt.org",
    "s.exhentai.org",
    "exhentai.org",
    "e-hentai.org",
})


class ScraperError(Exception):
    """刮削模組基礎例外"""


class ScraperNetworkError(ScraperError):
    """外部網路連線、逾時或 HTTP 錯誤"""


class ScraperRateLimitError(ScraperNetworkError):
    """來源站點觸發請求頻率限制（HTTP 429 / 503 或 IP 暫時封鎖）"""


@dataclass
class ScrapeCandidate:
    """單一刮削候選結果（統一格式，供前端預覽與批次篩選）"""

    source: str                           # "local" | "dlsite" | "bangumi" | "ehentai"
    source_id: str                        # 例："RJ01234567" / "12345" / "123456/abcdef0123" / "ComicInfo.xml"
    title: str
    summary: str = ""
    tags: list[str] = field(default_factory=list)
    raw_tags: list[str] = field(default_factory=list)
    thumb_url: str = ""
    source_url: str = ""
    confidence: str = "low"               # "exact" | "high" | "low"
    match_reason: str = "title_match"     # "local_file" | "dlsite_code" | "cover_hash" | "title_match"
    similarity: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """轉換為可 JSON 序列化的字典"""
        return asdict(self)
