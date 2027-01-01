"""
刮削總調度器（ScrapeManager）
=============================
負責整合本地隨附檔、DLsite、Bangumi、E-Hentai 與 EhTagTranslation 翻譯字典，提供：
1. 單本搜尋（search_single）：合併各啟用來源候選並隔離單一來源錯誤（P7）。
2. 單本套用（apply_result）：寫入 MetadataManager 與 TagManager（標準使用者自訂標籤）。
3. 整庫批次自動刮削（start_batch / cancel_batch / get_batch_status）：
   背景執行緒 + 保守高信心度匹配 + 可中斷請求間隔 + 限流自動退避與中止 + 定期批次落盤。
"""

import threading
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from ..metadata import MetadataManager
from ..settings import SettingsManager
from ..tags import TagManager
from ..utils import safe_print as _safe_print
from . import (
    DEFAULT_EHTAG_NAMESPACES,
    VALID_SOURCES,
    ScrapeCandidate,
    ScraperNetworkError,
    ScraperRateLimitError,
)
from .bangumi import BangumiScraper
from .dlsite import DLsiteScraper
from .ehentai import EHentaiScraper, compute_sha1_hex
from .ehtag_dict import EhTagDictionary
from .filename_parser import parse_doujin_filename
from .http_client import ScraperCancelledError, ScraperHttpClient, validate_proxy_url
from .local_meta import LocalMetadataScraper
from .zh_convert import convert_for_lang

_BATCH_FLUSH_EVERY = 5        # 每處理 5 本落盤一次
_RATE_LIMIT_BACKOFF_SEC = 15  # 遇限流時退避秒數
_MAX_CONSECUTIVE_RATE_LIMITS = 2
_RECENT_ITEMS_LIMIT = 20


class BatchScrapeAlreadyRunningError(RuntimeError):
    """已有整庫批次自動刮削任務正在執行中"""


def _sanitize_sources(sources: Optional[list[str]], fallback: list[str]) -> list[str]:
    """過濾並去重合法來源清單，維持使用者指定的優先順序。"""
    raw = sources if sources is not None else fallback
    cleaned: list[str] = []
    for s in raw:
        if isinstance(s, str):
            low = s.strip().lower()
            if low in VALID_SOURCES and low not in cleaned:
                cleaned.append(low)
    return cleaned or list(VALID_SOURCES)


def _clamp_delay(val: Any, default: float = 3.0) -> float:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    return max(1.0, min(10.0, f))


class ScrapeManager:
    """集中管理單本刮削、字典翻譯與整庫批次自動刮削狀態機（遵守 G1）"""

    def __init__(
        self,
        settings_mgr: SettingsManager,
        metadata_mgr: MetadataManager,
        tag_mgr: TagManager,
        cover_bytes_provider: Optional[Callable[[dict], Optional[bytes]]] = None,
    ) -> None:
        self._settings = settings_mgr
        self._metadata = metadata_mgr
        self._tags = tag_mgr
        self._cover_bytes_provider = cover_bytes_provider
        self._local_scraper = LocalMetadataScraper()
        self.ehtag_dict = EhTagDictionary()

        # 批次任務狀態（執行緒安全；RLock 防止重入死鎖，所有鎖內操作僅限 O(1) 記憶體讀寫）
        self._batch_lock = threading.RLock()
        self._cancel_event = threading.Event()
        self._batch_thread: Optional[threading.Thread] = None
        self._active_batch_client: Optional[Any] = None
        self._batch_state: dict[str, Any] = self._make_idle_state()

    @staticmethod
    def _make_idle_state() -> dict[str, Any]:
        return {
            "status": "idle",   # idle | running | stopping | completed | cancelled | error
            "current": 0,
            "total": 0,
            "current_name": "",
            "succeeded": 0,
            "skipped": 0,
            "failed": 0,
            "last_error": "",
            "started_at": "",
            "finished_at": "",
            "recent_items": [],
        }

    def _build_http_client(self, timeout: float = 15.0) -> ScraperHttpClient:
        raw_proxy = str(self._settings.get("scraper_proxy", "") or "")
        proxy = ""
        if raw_proxy:
            try:
                proxy = validate_proxy_url(raw_proxy)
            except ValueError:
                proxy = ""
        return ScraperHttpClient(proxy=proxy, timeout=timeout)

    def _get_configured_sources(self) -> list[str]:
        val = self._settings.get("scraper_sources", list(VALID_SOURCES))
        if not isinstance(val, list):
            return list(VALID_SOURCES)
        return _sanitize_sources(val, list(VALID_SOURCES))

    def _get_allowed_namespaces(self) -> list[str]:
        val = self._settings.get("scraper_ehtag_namespaces", list(DEFAULT_EHTAG_NAMESPACES))
        if isinstance(val, list) and val:
            return [str(x).strip().lower() for x in val if isinstance(x, str) and x.strip()]
        return list(DEFAULT_EHTAG_NAMESPACES)

    def _get_lang(self) -> str:
        return str(self._settings.get("lang", "zh-TW") or "zh-TW")

    def _localize_candidate(
        self,
        cand: ScrapeCandidate,
        client: Optional[ScraperHttpClient] = None,
    ) -> ScrapeCandidate:
        """
        對刮削候選結果進行在地化處理：
        1. 若候選為 E-Hentai（或帶有 raw_tags 且尚無 tags），於中文語系先自動引導字典就緒再翻譯標籤。
        2. 中文語系下對所有來源（local / dlsite / bangumi / ehentai）的簡介與標籤統一套用繁簡正規化並去重。
        """
        lang = self._get_lang()
        is_chinese = not lang.lower().startswith("en")

        if cand.raw_tags:
            if is_chinese:
                self.ehtag_dict.ensure_ready(client, lang=lang)
            translated = self.ehtag_dict.translate_tags(
                cand.raw_tags,
                allowed_namespaces=self._get_allowed_namespaces(),
                lang=lang,
            )
            if cand.source == "ehentai":
                cand.tags = translated
            else:
                # 本地 info.json / galleryinfo.txt 可能同時混有無命名空間標籤與 E-Hentai 命名空間標籤：
                # 先放入已翻譯的命名空間標籤，再保留非 raw_tags 來源的額外標籤（去重）
                raw_bare_set = {
                    (rt.split(":", 1)[1].strip().lower() if ":" in rt else rt.strip().lower())
                    for rt in cand.raw_tags
                    if isinstance(rt, str) and rt.strip()
                }
                extras = [
                    t for t in (cand.tags or [])
                    if isinstance(t, str) and t.strip() and t.strip().lower() not in raw_bare_set
                ]
                cand.tags = list(dict.fromkeys(translated + extras))

        if is_chinese:
            if cand.summary:
                cand.summary = convert_for_lang(cand.summary, lang)
            if cand.tags:
                normalized: list[str] = []
                seen: set[str] = set()
                for tag in cand.tags:
                    if not isinstance(tag, str):
                        continue
                    conv = convert_for_lang(tag, lang).strip()
                    if conv and conv.lower() not in seen:
                        seen.add(conv.lower())
                        normalized.append(conv)
                cand.tags = normalized

        return cand

    def _get_cover_sha1(self, manga: dict) -> Optional[str]:
        if self._cover_bytes_provider is None:
            return None
        try:
            data = self._cover_bytes_provider(manga)
            if data:
                return compute_sha1_hex(data)
        except Exception as e:
            _safe_print(f"[scraper] cover sha1 failed ({manga.get('id')}): {e}")
        return None

    # ------------------------------------------------------------------
    # EhTagTranslation 字典管理
    # ------------------------------------------------------------------
    def get_ehtag_dict_status(self) -> dict[str, Any]:
        return self.ehtag_dict.get_status()

    def update_ehtag_dict(self) -> dict[str, Any]:
        client = self._build_http_client(timeout=30.0)
        return self.ehtag_dict.update_from_remote(client)

    def localize_existing_tags(self) -> Optional[dict[str, Any]]:
        """
        依目前介面語系批次中文化既有使用者自訂標籤（英文反查翻譯 + 簡繁統一 + 重複合併）。
        中文語系下先呼叫 ensure_ready() 嘗試自動引導完整字典（失敗時優雅退回內建離線字典）；
        英文語系保持原樣不更動。寫盤失敗時回傳 None。
        """
        lang = self._get_lang()
        is_chinese = not lang.lower().startswith("en")
        if is_chinese:
            client = self._build_http_client(timeout=30.0)
            self.ehtag_dict.ensure_ready(client, lang=lang)
            translator = lambda name: self.ehtag_dict.translate_bare_tag(name, lang=lang)
        else:
            translator = lambda name: name

        stats = self._tags.localize_user_tags(translator)
        if stats is None:
            return None

        return {
            **stats,
            "lang": lang,
            "dict_status": self.get_ehtag_dict_status(),
        }

    def fetch_proxy_image(self, url: str) -> tuple[bytes, str]:
        """受白名單保護的候選縮圖代理抓取（套用相同的 scraper_proxy 設定）。"""
        client = self._build_http_client(timeout=15.0)
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if "dlsite" in host:
            referer = "https://www.dlsite.com/"
        elif host == "bgm.tv" or host.endswith(".bgm.tv"):
            referer = "https://bgm.tv/"
        else:
            referer = "https://e-hentai.org/"
        return client.get_image_bytes(url, referer=referer)

    # ------------------------------------------------------------------
    # 單本互動刮削：搜尋與套用
    # ------------------------------------------------------------------
    def search_single(
        self,
        manga: dict,
        *,
        query: Optional[str] = None,
        sources: Optional[list[str]] = None,
        use_cover_hash: bool = False,
        limit_per_source: int = 8,
    ) -> dict[str, Any]:
        """
        針對單本漫畫在選定來源執行搜尋並回傳候選清單（各來源錯誤隔離）。
        """
        parsed = parse_doujin_filename(manga.get("name", ""))
        active_sources = _sanitize_sources(sources, self._get_configured_sources())
        effective_query = (query if query is not None and query.strip() else parsed["search_query"]) or manga.get("name", "")
        # 若使用者手動改寫了查詢字，優先依使用者輸入偵測是否含 RJ 編號，不再強塞舊檔名編號
        user_overrode_query = query is not None and query.strip() != ""
        dlsite_code = None if user_overrode_query else parsed.get("dlsite_code")

        candidates: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        client = self._build_http_client()
        lang = self._get_lang()

        for src in active_sources:
            try:
                if src == "local":
                    local_cand = self._local_scraper.read_for_manga(manga)
                    if local_cand is not None:
                        self._localize_candidate(local_cand, client)
                        candidates.append(local_cand.to_dict())
                elif src == "dlsite":
                    dlsite = DLsiteScraper(client, lang=lang)
                    found = dlsite.search(
                        effective_query,
                        dlsite_code=dlsite_code,
                        limit=limit_per_source,
                        fetch_full_summary=True,
                    )
                    for c in found:
                        self._localize_candidate(c, client)
                        candidates.append(c.to_dict())
                elif src == "bangumi":
                    bgm = BangumiScraper(client, lang=lang)
                    bgm_query = effective_query if user_overrode_query else (parsed.get("clean_title") or effective_query)
                    found = bgm.search(bgm_query, limit=limit_per_source)
                    for c in found:
                        self._localize_candidate(c, client)
                        candidates.append(c.to_dict())
                elif src == "ehentai":
                    eh = EHentaiScraper(client)
                    cover_sha1 = self._get_cover_sha1(manga) if use_cover_hash else None
                    # E-Hentai 搜尋使用清洗後標題效果通常比純 RJ 編號更好
                    eh_query = effective_query if user_overrode_query else (parsed.get("clean_title") or effective_query)
                    found = eh.search(
                        eh_query,
                        cover_sha1=cover_sha1,
                        limit=limit_per_source,
                    )
                    for c in found:
                        self._localize_candidate(c, client)
                        candidates.append(c.to_dict())
            except ScraperRateLimitError as e:
                errors.append({"source": src, "message": str(e), "rate_limited": "true"})
            except ScraperNetworkError as e:
                errors.append({"source": src, "message": str(e)})
            except Exception as e:
                _safe_print(f"[scraper:single] unexpected error in {src}: {e}")
                errors.append({"source": src, "message": str(e)})

        return {
            "manga_id": manga.get("id", ""),
            "parsed": parsed,
            "query_used": effective_query,
            "candidates": candidates,
            "errors": errors,
        }

    def apply_result(
        self,
        manga_id: str,
        *,
        summary: str = "",
        tags: Optional[list[str]] = None,
        apply_summary: bool = True,
        apply_tags: bool = True,
        tag_mode: str = "append",
        source: str = "",
        source_id: str = "",
        source_url: str = "",
    ) -> Optional[dict[str, Any]]:
        """
        將單本刮削結果套用到 MetadataManager 與 TagManager（建立為標準使用者自訂標籤 is_auto=False）。
        任一寫盤失敗回傳 None（由 API 端點轉為 HTTP 500）。
        """
        # 1. 更新中繼資料（簡介與刮削紀錄）
        meta_updates: dict[str, Any] = {}
        if source:
            meta_updates["source"] = source
        if source_id:
            meta_updates["source_id"] = source_id
        if source_url:
            meta_updates["source_url"] = source_url
        if apply_summary:
            meta_updates["summary"] = summary

        if meta_updates or apply_summary or apply_tags:
            ok_meta = self._metadata.set_metadata(manga_id, meta_updates, mark_scraped=True)
            if not ok_meta:
                return None

        # 2. 更新標籤（直接建立為 is_auto=False 使用者自訂標籤）
        if apply_tags and tags is not None:
            new_tag_ids: list[str] = []
            for raw_name in tags:
                if not isinstance(raw_name, str):
                    continue
                cleaned = raw_name.strip()
                if not cleaned:
                    continue
                tid = self._tags.batch_ensure_definition(cleaned, is_auto=False)
                if tid and tid not in new_tag_ids:
                    new_tag_ids.append(tid)

            if not self._tags.save_definitions():
                return None

            existing_ids = self._tags.get_manga_tags(manga_id)
            if tag_mode == "replace":
                # 保留檔名自動標籤（is_auto=True），替換所有使用者自訂標籤
                auto_ids = {
                    t["id"]
                    for t in self._tags.get_all_definitions()
                    if t.get("is_auto")
                }
                kept_auto = [tid for tid in existing_ids if tid in auto_ids]
                final_ids = list(dict.fromkeys(kept_auto + new_tag_ids))
            else:
                # 追加合併，保留全部既有標籤
                final_ids = list(dict.fromkeys(existing_ids + new_tag_ids))

            if not self._tags.set_manga_tags(manga_id, final_ids):
                return None

        return {
            "manga_id": manga_id,
            "metadata": self._metadata.get(manga_id),
            "tags": self._tags.get_tags_for_manga_with_names(manga_id),
        }

    # ------------------------------------------------------------------
    # 整庫批次自動刮削（背景執行緒 + 保守高信心度匹配 + 請求節流）
    # ------------------------------------------------------------------
    def _snapshot_batch_status_locked(self) -> dict[str, Any]:
        """建立批次任務狀態快照（呼叫端必須已持有 _batch_lock）。"""
        snapshot = dict(self._batch_state)
        snapshot["recent_items"] = list(self._batch_state["recent_items"])
        return snapshot

    def is_batch_running(self) -> bool:
        with self._batch_lock:
            return self._batch_state["status"] in ("running", "stopping")

    def get_batch_status(self) -> dict[str, Any]:
        with self._batch_lock:
            return self._snapshot_batch_status_locked()

    def cancel_batch(self) -> dict[str, Any]:
        """中止進行中的批次刮削任務並即時中斷飛行中的 HTTP 請求。"""
        active_client: Optional[Any] = None
        with self._batch_lock:
            if self._batch_state["status"] == "running":
                self._batch_state["status"] = "stopping"
                self._cancel_event.set()
                active_client = self._active_batch_client
            elif self._batch_state["status"] == "stopping":
                self._cancel_event.set()
                active_client = self._active_batch_client
            snapshot = self._snapshot_batch_status_locked()

        # 鎖外中斷進行中的 HTTP 連線，避免長時間佔鎖或阻塞事件迴圈
        if active_client is not None and hasattr(active_client, "abort"):
            try:
                active_client.abort()
            except Exception as e:
                _safe_print(f"[scraper:batch] abort active http client error: {e}")

        return snapshot

    def wait_for_batch(self, timeout: Optional[float] = None) -> bool:
        """等待背景批次執行緒結束（回傳 True 表示已結束或無任務）。"""
        with self._batch_lock:
            thread = self._batch_thread
        if thread is None or not thread.is_alive():
            return True
        thread.join(timeout=timeout)
        return not thread.is_alive()

    def start_batch(
        self,
        manga_list: list[dict],
        *,
        sources: Optional[list[str]] = None,
        force: bool = False,
        delay_sec: Optional[float] = None,
    ) -> dict[str, Any]:
        """啟動整庫批次自動刮削背景執行緒。"""
        active_sources = _sanitize_sources(sources, self._get_configured_sources())
        effective_delay = _clamp_delay(
            delay_sec if delay_sec is not None else self._settings.get("scraper_delay_sec", 3.0)
        )
        # 取當下漫畫清單快照，避免背景掃描修改列表
        targets = [dict(m) for m in manga_list]

        with self._batch_lock:
            if self._batch_state["status"] in ("running", "stopping"):
                raise BatchScrapeAlreadyRunningError("整庫批次刮削已在執行中")
            self._cancel_event.clear()
            self._active_batch_client = None
            self._batch_state = self._make_idle_state()
            self._batch_state["status"] = "running"
            self._batch_state["total"] = len(targets)
            self._batch_state["started_at"] = datetime.now(timezone.utc).isoformat()

            t = threading.Thread(
                target=self._run_batch,
                args=(targets, active_sources, bool(force), effective_delay),
                name="sc-viewer-batch-scrape",
                daemon=True,
            )
            self._batch_thread = t
            t.start()
            return self._snapshot_batch_status_locked()

    def _record_recent(self, name: str, outcome: str, detail: str = "") -> None:
        with self._batch_lock:
            items = self._batch_state["recent_items"]
            items.append({"name": name, "outcome": outcome, "detail": detail})
            if len(items) > _RECENT_ITEMS_LIMIT:
                del items[:-_RECENT_ITEMS_LIMIT]

    def _flush_batch_writes(self) -> None:
        """統一批次落盤標籤定義、標籤對應與中繼資料（失敗僅記錄，不中斷批次）。"""
        if not self._tags.save_definitions():
            _safe_print("[scraper:batch] warning: save tag definitions failed")
        if not self._tags.save_mappings():
            _safe_print("[scraper:batch] warning: save tag mappings failed")
        if not self._metadata.save():
            _safe_print("[scraper:batch] warning: save metadata failed")

    def _scrape_one_conservative(
        self,
        manga: dict,
        active_sources: list[str],
        client: ScraperHttpClient,
        lang: str,
        delay_sec: float,
        used_network_ref: list[bool],
        circuit_state: dict[str, int],
    ) -> tuple[Optional[dict[str, Any]], list[tuple[str, str]], Optional[ScraperRateLimitError]]:
        """
        保守高信心度匹配單本漫畫（供批次流程呼叫）。
        每個來源獨立錯誤隔離（P7）：DLsite 403 等單源錯誤不阻斷後續 E-Hentai 查詢。
        回傳 (merged_result_or_None, source_errors, rate_limit_error)。
        """
        manga_name = manga.get("name", "")
        parsed = parse_doujin_filename(manga_name)
        dlsite_code = parsed.get("dlsite_code")
        clean_title = parsed.get("clean_title") or manga_name

        merged_summary = ""
        merged_tags: list[str] = []
        seen_tags: set[str] = set()
        primary_source = ""
        primary_id = ""
        primary_url = ""

        source_errors: list[tuple[str, str]] = []
        rate_limit_err: Optional[ScraperRateLimitError] = None
        any_network_source_succeeded = False

        def _absorb(cand: ScrapeCandidate) -> None:
            nonlocal merged_summary, primary_source, primary_id, primary_url
            if not primary_source:
                primary_source = cand.source
                primary_id = cand.source_id
                primary_url = cand.source_url
            # 簡介優先採用較完整的非空簡介（優先 DLsite 或 Bangumi 的豐富簡介）
            if cand.summary and (not merged_summary or len(cand.summary) > len(merged_summary)):
                merged_summary = cand.summary
                if cand.source in ("dlsite", "bangumi"):
                    primary_source = cand.source
                    primary_id = cand.source_id
                    primary_url = cand.source_url
            for t in cand.tags:
                if t and t.lower() not in seen_tags:
                    seen_tags.add(t.lower())
                    merged_tags.append(t)

        def _wait_before_network() -> bool:
            if used_network_ref[0] and delay_sec > 0:
                if self._cancel_event.wait(delay_sec):
                    return False
            used_network_ref[0] = True
            return not self._cancel_event.is_set()

        for src in active_sources:
            if self._cancel_event.is_set():
                return None, source_errors, rate_limit_err

            if src == "local":
                try:
                    local_cand = self._local_scraper.read_for_manga(manga)
                    if local_cand is not None:
                        self._localize_candidate(local_cand, client)
                        _absorb(local_cand)
                        # 本地檔已同時提供簡介與標籤時無需再打外網
                        if merged_summary and merged_tags:
                            break
                except Exception as e:
                    _safe_print(f"[scraper:batch] local read error ({manga_name}): {e}")
                continue

            if src == "dlsite":
                # 若本次批次 DLsite 連續多次回 403 且本作品無 RJ 編號，直接略過以免白等
                if not dlsite_code and circuit_state.get("dlsite_403", 0) >= 3:
                    continue
                if not _wait_before_network():
                    return None, source_errors, rate_limit_err
                try:
                    dlsite = DLsiteScraper(client, lang=lang)
                    found = dlsite.search(
                        clean_title,
                        dlsite_code=dlsite_code,
                        limit=5,
                        fetch_full_summary=True,
                    )
                    any_network_source_succeeded = True
                    circuit_state["dlsite_403"] = 0
                    best = next((c for c in found if c.confidence in ("exact", "high")), None)
                    if best is not None:
                        self._localize_candidate(best, client)
                        _absorb(best)
                except ScraperCancelledError:
                    return None, source_errors, rate_limit_err
                except ScraperRateLimitError as e:
                    rate_limit_err = e
                    source_errors.append(("dlsite", str(e)))
                    _safe_print(f"[scraper:batch] dlsite rate limited ({manga_name}): {e}")
                except ScraperNetworkError as e:
                    if self._cancel_event.is_set():
                        return None, source_errors, rate_limit_err
                    msg = str(e)
                    if "403" in msg:
                        circuit_state["dlsite_403"] = circuit_state.get("dlsite_403", 0) + 1
                    source_errors.append(("dlsite", msg))
                    _safe_print(f"[scraper:batch] dlsite error ({manga_name}): {msg}")
                except Exception as e:
                    if self._cancel_event.is_set():
                        return None, source_errors, rate_limit_err
                    source_errors.append(("dlsite", str(e)))
                    _safe_print(f"[scraper:batch] dlsite unexpected ({manga_name}): {e}")
                continue

            if src == "bangumi":
                if not _wait_before_network():
                    return None, source_errors, rate_limit_err
                try:
                    bgm = BangumiScraper(client, lang=lang)
                    found = bgm.search(clean_title, limit=5)
                    any_network_source_succeeded = True
                    best = next((c for c in found if c.confidence in ("exact", "high")), None)
                    if best is not None:
                        self._localize_candidate(best, client)
                        _absorb(best)
                except ScraperCancelledError:
                    return None, source_errors, rate_limit_err
                except ScraperRateLimitError as e:
                    rate_limit_err = e
                    source_errors.append(("bangumi", str(e)))
                    _safe_print(f"[scraper:batch] bangumi rate limited ({manga_name}): {e}")
                except ScraperNetworkError as e:
                    if self._cancel_event.is_set():
                        return None, source_errors, rate_limit_err
                    source_errors.append(("bangumi", str(e)))
                    _safe_print(f"[scraper:batch] bangumi error ({manga_name}): {e}")
                except Exception as e:
                    if self._cancel_event.is_set():
                        return None, source_errors, rate_limit_err
                    source_errors.append(("bangumi", str(e)))
                    _safe_print(f"[scraper:batch] bangumi unexpected ({manga_name}): {e}")
                continue

            if src == "ehentai":
                if not _wait_before_network():
                    return None, source_errors, rate_limit_err
                try:
                    eh = EHentaiScraper(client)
                    # 優先以清洗後的原標題搜尋（僅 1 次搜尋 + 1 次 gdata，大幅省請求）；
                    # 若未命中高信心結果，再視需要以封面 SHA-1 補查（兩次間遵守延遲）
                    found = eh.search(clean_title, cover_sha1=None, limit=5)
                    any_network_source_succeeded = True
                    best = next((c for c in found if c.confidence in ("exact", "high")), None)
                    if best is None and not self._cancel_event.is_set():
                        cover_sha1 = self._get_cover_sha1(manga)
                        if cover_sha1 and _wait_before_network():
                            hash_found = eh.search_by_cover_hash(cover_sha1, limit=5)
                            best = next((c for c in hash_found if c.confidence in ("exact", "high")), None)
                    if best is not None:
                        self._localize_candidate(best, client)
                        _absorb(best)
                except ScraperCancelledError:
                    return None, source_errors, rate_limit_err
                except ScraperRateLimitError as e:
                    rate_limit_err = e
                    source_errors.append(("ehentai", str(e)))
                    _safe_print(f"[scraper:batch] ehentai rate limited ({manga_name}): {e}")
                except ScraperNetworkError as e:
                    if self._cancel_event.is_set():
                        return None, source_errors, rate_limit_err
                    source_errors.append(("ehentai", str(e)))
                    _safe_print(f"[scraper:batch] ehentai error ({manga_name}): {e}")
                except Exception as e:
                    if self._cancel_event.is_set():
                        return None, source_errors, rate_limit_err
                    source_errors.append(("ehentai", str(e)))
                    _safe_print(f"[scraper:batch] ehentai unexpected ({manga_name}): {e}")

        if not primary_source:
            # 只要至少有一個外部來源正常跑完（例如 DLsite 403 但 E-Hentai 正常查完無高信心結果），
            # 視為略過而非失敗，避免單一被擋來源將全庫標紅
            if any_network_source_succeeded and rate_limit_err is None:
                return None, [], None
            return None, source_errors, rate_limit_err

        return (
            {
                "summary": merged_summary,
                "tags": merged_tags,
                "source": primary_source,
                "source_id": primary_id,
                "source_url": primary_url,
            },
            source_errors,
            rate_limit_err,
        )

    def _run_batch(
        self,
        targets: list[dict],
        active_sources: list[str],
        force: bool,
        delay_sec: float,
    ) -> None:
        client = self._build_http_client()
        if hasattr(client, "set_cancel_event"):
            client.set_cancel_event(self._cancel_event)
        with self._batch_lock:
            self._active_batch_client = client
            already_cancelled = self._cancel_event.is_set()
        if already_cancelled and hasattr(client, "abort"):
            client.abort()

        lang = self._get_lang()
        used_network_ref = [False]
        circuit_state: dict[str, int] = {}
        consecutive_rate_limits = 0
        dirty_count = 0
        aborted_error = ""

        try:
            for idx, manga in enumerate(targets):
                if self._cancel_event.is_set():
                    break

                manga_id = manga.get("id", "")
                manga_name = manga.get("name", "")
                with self._batch_lock:
                    self._batch_state["current"] = idx
                    self._batch_state["current_name"] = manga_name

                # 預設跳過已刮削項目
                if not force and self._metadata.is_scraped(manga_id):
                    with self._batch_lock:
                        self._batch_state["skipped"] += 1
                    self._record_recent(manga_name, "skipped", "already_scraped")
                    continue

                result, source_errors, rate_limit_err = self._scrape_one_conservative(
                    manga,
                    active_sources,
                    client,
                    lang,
                    delay_sec,
                    used_network_ref,
                    circuit_state,
                )

                if self._cancel_event.is_set():
                    break

                # 若本次命中（即使其中一個來源報錯，另一來源已成功命中），正常寫入並記為成功
                if result is not None:
                    consecutive_rate_limits = 0
                    updates: dict[str, Any] = {
                        "source": result["source"],
                        "source_id": result["source_id"],
                        "source_url": result["source_url"],
                    }
                    if result["summary"] and (force or not self._metadata.has_summary(manga_id)):
                        updates["summary"] = result["summary"]
                    self._metadata.batch_set_metadata(manga_id, updates, mark_scraped=True)

                    if result["tags"]:
                        new_ids: list[str] = []
                        for tag_name in result["tags"]:
                            tid = self._tags.batch_ensure_definition(tag_name, is_auto=False)
                            if tid and tid not in new_ids:
                                new_ids.append(tid)
                        existing_ids = self._tags.get_manga_tags(manga_id)
                        merged_ids = list(dict.fromkeys(existing_ids + new_ids))
                        self._tags.batch_set_manga_tags(manga_id, merged_ids)

                    dirty_count += 1
                    with self._batch_lock:
                        self._batch_state["succeeded"] += 1
                    self._record_recent(manga_name, "succeeded", result["source"])

                    if dirty_count >= _BATCH_FLUSH_EVERY:
                        self._flush_batch_writes()
                        dirty_count = 0
                    continue

                # 未命中：區分「觸發限流」、「全部外部來源報錯」與「正常查完無高信心結果（略過）」
                if rate_limit_err is not None:
                    consecutive_rate_limits += 1
                    with self._batch_lock:
                        self._batch_state["failed"] += 1
                        self._batch_state["last_error"] = str(rate_limit_err)
                    self._record_recent(manga_name, "failed", str(rate_limit_err))
                    if consecutive_rate_limits >= _MAX_CONSECUTIVE_RATE_LIMITS:
                        aborted_error = f"連續觸發來源站限流，已自動中止以保護連線：{rate_limit_err}"
                        break
                    if self._cancel_event.wait(_RATE_LIMIT_BACKOFF_SEC):
                        break
                    continue

                if source_errors:
                    err_summary = "; ".join(f"{s}: {m}" for s, m in source_errors)
                    with self._batch_lock:
                        self._batch_state["failed"] += 1
                        self._batch_state["last_error"] = err_summary
                    self._record_recent(manga_name, "failed", err_summary)
                    continue

                consecutive_rate_limits = 0
                with self._batch_lock:
                    self._batch_state["skipped"] += 1
                self._record_recent(manga_name, "skipped", "no_high_confidence_match")

        finally:
            if dirty_count > 0:
                self._flush_batch_writes()

            now = datetime.now(timezone.utc).isoformat()
            with self._batch_lock:
                self._active_batch_client = None
                self._batch_state["finished_at"] = now
                self._batch_state["current_name"] = ""
                if aborted_error:
                    self._batch_state["status"] = "error"
                    self._batch_state["last_error"] = aborted_error
                elif self._cancel_event.is_set():
                    self._batch_state["status"] = "cancelled"
                else:
                    self._batch_state["current"] = self._batch_state["total"]
                    self._batch_state["status"] = "completed"
