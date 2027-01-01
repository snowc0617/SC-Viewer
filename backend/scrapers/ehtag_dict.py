"""
EhTagTranslation 翻譯字典管理模組
================================
負責線上更新、本地快取（user_config/ehtag_dict.json）、內建高頻離線備援字典查詢
與 E-Hentai 標籤中文翻譯（含繁簡正規化）。
查詢順序：線上快取 → 內建高頻離線字典 → 保留英文原標籤（絕不丟棄未翻譯標籤）。
"""

import json
import threading
import time
from datetime import datetime, timezone
from typing import Any, Optional

from ..paths import CONFIG_DIR
from ..utils import atomic_write_json, safe_print as _safe_print
from . import DEFAULT_EHTAG_NAMESPACES, ScraperNetworkError
from .ehtag_builtin import BUILTIN_EHTAG_COUNT, BUILTIN_EHTAG_ENTRIES
from .http_client import ScraperCancelledError, ScraperHttpClient
from .zh_convert import convert_for_lang, is_opencc_available

USER_CONFIG_DIR = CONFIG_DIR
EHTAG_DICT_FILE = USER_CONFIG_DIR / "ehtag_dict.json"

# 自動下載失敗後的冷卻秒數（避免斷網時每本漫畫重複卡住）
AUTO_DOWNLOAD_COOLDOWN_SEC: float = 300.0

# EhTagTranslation 鏡像與官方釋出 URL（依序嘗試；優先使用穩定可用的 master 分支鏡像，避免 404 浪費往返）
EHTAG_DICT_URLS: tuple[str, ...] = (
    "https://cdn.jsdelivr.net/gh/EhTagTranslation/DatabaseReleases@master/db.text.json",
    "https://raw.githubusercontent.com/EhTagTranslation/DatabaseReleases/master/db.text.json",
    "https://github.com/EhTagTranslation/DatabaseReleases/releases/latest/download/db.text.json",
)

# 允許納入平鋪字典的命名空間（略過 rows 等中繼區段）
_RELEVANT_NAMESPACES: frozenset[str] = frozenset({
    "reclass",
    "language",
    "parody",
    "character",
    "group",
    "artist",
    "cosplayer",
    "male",
    "female",
    "mixed",
    "other",
})

# 無命名空間反查（translate_bare_tag）時的命名空間優先序
_BARE_NAMESPACE_PRIORITY: tuple[str, ...] = (
    "female",
    "mixed",
    "other",
    "parody",
    "male",
    "character",
    "reclass",
    "group",
    "artist",
)
_BARE_NAMESPACE_RANK: dict[str, int] = {
    ns: idx for idx, ns in enumerate(_BARE_NAMESPACE_PRIORITY)
}


def _build_bare_index(online_entries: dict[str, str]) -> dict[str, str]:
    """
    合併內建高頻離線字典與線上快取字典，依命名空間優先序建立無前綴英文標籤反查索引。
    同一 namespace:tag 條目以線上快取優先；跨命名空間同名標籤依 _BARE_NAMESPACE_PRIORITY 決定。
    """
    merged = dict(BUILTIN_EHTAG_ENTRIES)
    merged.update(online_entries)

    bare: dict[str, str] = {}
    best_rank: dict[str, int] = {}
    for full_key, val in merged.items():
        if ":" not in full_key or not val:
            continue
        ns, raw_tag = full_key.split(":", 1)
        rank = _BARE_NAMESPACE_RANK.get(ns)
        if rank is None:
            continue
        prev_rank = best_rank.get(raw_tag)
        if prev_rank is None or rank < prev_rank:
            best_rank[raw_tag] = rank
            bare[raw_tag] = val
    return bare


def parse_ehtag_database(raw_db: Any) -> dict[str, str]:
    """
    將 EhTagTranslation 的 db.text.json 原始結構解析為精簡平鋪字典：
    {"female:glasses": "眼镜", "parody:original": "原创", ...}
    """
    if not isinstance(raw_db, dict):
        return {}
    sections = raw_db.get("data")
    if not isinstance(sections, list):
        return {}

    entries: dict[str, str] = {}
    for section in sections:
        if not isinstance(section, dict):
            continue
        ns = str(section.get("namespace") or "").strip().lower()
        if not ns or ns not in _RELEVANT_NAMESPACES:
            continue
        ns_data = section.get("data")
        if not isinstance(ns_data, dict):
            continue
        for raw_key, item in ns_data.items():
            if not isinstance(raw_key, str) or not isinstance(item, dict):
                continue
            translated = str(item.get("name") or "").strip()
            if translated:
                entries[f"{ns}:{raw_key.strip().lower()}"] = translated
    return entries


class EhTagDictionary:
    """管理 EhTagTranslation 離線快取與內建備援字典（執行緒安全 + 原子寫入）"""

    AUTO_DOWNLOAD_COOLDOWN_SEC: float = AUTO_DOWNLOAD_COOLDOWN_SEC

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._download_lock = threading.Lock()
        self._entries: dict[str, str] = {}
        self._bare_entries: dict[str, str] = {}
        self._updated_at: str = ""
        self._version: str = ""
        self._last_auto_download_fail: Optional[float] = None
        self.load()

    def load(self) -> None:
        """從 user_config/ehtag_dict.json 載入快取字典並重建無命名空間反查索引"""
        with self._lock:
            if not EHTAG_DICT_FILE.exists():
                self._entries = {}
                self._updated_at = ""
                self._version = ""
                self._bare_entries = _build_bare_index(self._entries)
                return
            try:
                with open(EHTAG_DICT_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("entries"), dict):
                    self._entries = {
                        str(k).lower(): str(v)
                        for k, v in data["entries"].items()
                        if k and v
                    }
                    self._updated_at = str(data.get("updated_at") or "")
                    self._version = str(data.get("version") or "")
                else:
                    self._entries = {}
                    self._updated_at = ""
                    self._version = ""
            except (json.JSONDecodeError, OSError, TypeError):
                self._entries = {}
                self._updated_at = ""
                self._version = ""
            self._bare_entries = _build_bare_index(self._entries)

    def get_status(self) -> dict[str, Any]:
        """回傳字典安裝狀態、線上與內建詞條數、OpenCC 可用性與更新時間"""
        with self._lock:
            return {
                "installed": len(self._entries) > 0,
                "entry_count": len(self._entries),
                "builtin_count": BUILTIN_EHTAG_COUNT,
                "opencc_available": is_opencc_available(),
                "updated_at": self._updated_at,
                "version": self._version,
            }

    def ensure_ready(
        self,
        http_client: Optional[ScraperHttpClient] = None,
        lang: str = "zh-TW",
    ) -> bool:
        """
        確保中文語系下的線上字典就緒：
        - 已安裝線上字典 → 直接回傳 True
        - 英文語系（en*）→ 不觸發下載，依目前是否安裝回傳 bool
        - 尚未安裝且未處於失敗冷卻期 → 於鎖保護下嘗試自動下載一次；
          網路失敗時記錄冷卻時間與警告並回傳 False（靜默退回內建離線字典，絕不中斷刮削）。
        """
        with self._lock:
            installed = len(self._entries) > 0
        if installed:
            return True
        if (lang or "").lower().startswith("en"):
            return False

        with self._download_lock:
            with self._lock:
                if len(self._entries) > 0:
                    return True
                last_fail = self._last_auto_download_fail

            now = time.monotonic()
            if last_fail is not None and (now - last_fail) < self.AUTO_DOWNLOAD_COOLDOWN_SEC:
                return False

            try:
                self.update_from_remote(http_client)
                return True
            except ScraperCancelledError:
                # 使用者主動取消（例如中止批次刮削）不視為網路故障，不寫入冷卻計時
                return False
            except ScraperNetworkError as e:
                with self._lock:
                    self._last_auto_download_fail = time.monotonic()
                _safe_print(f"[ehtag] auto-download failed, fallback to builtin: {e}")
                return False

    def update_from_remote(self, http_client: Optional[ScraperHttpClient] = None) -> dict[str, Any]:
        """
        線上抓取最新 EhTagTranslation db.text.json 並原子寫入 user_config/ehtag_dict.json。
        所有鏡像皆失敗時擲出 ScraperNetworkError；若客戶端已取消則立即擲出 ScraperCancelledError。
        """
        client = http_client or ScraperHttpClient(timeout=30.0)
        last_err: Optional[Exception] = None
        raw_db: Any = None

        for url in EHTAG_DICT_URLS:
            if hasattr(client, "is_cancelled") and client.is_cancelled():
                raise ScraperCancelledError("翻譯字典下載已取消")
            try:
                raw_db = client.get_json(url)
                if isinstance(raw_db, dict) and isinstance(raw_db.get("data"), list):
                    break
            except ScraperCancelledError:
                raise
            except ScraperNetworkError as e:
                last_err = e
                _safe_print(f"[ehtag] download failed from {url}: {e}")
                raw_db = None

        if raw_db is None:
            raise ScraperNetworkError(
                f"無法下載 EhTagTranslation 字典：{last_err or '回應格式無效'}"
            )

        entries = parse_ehtag_database(raw_db)
        if not entries:
            raise ScraperNetworkError("下載的 EhTagTranslation 字典內容為空")

        head = raw_db.get("head") if isinstance(raw_db.get("head"), dict) else {}
        version = str(head.get("sha") or "")[:10]
        updated_at = datetime.now(timezone.utc).isoformat()
        payload = {
            "version": version,
            "updated_at": updated_at,
            "entries": entries,
        }

        bare_index = _build_bare_index(entries)

        # 磁碟原子寫入置於記憶體鎖外，避免阻塞 get_status() 等事件迴圈讀取
        try:
            USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            atomic_write_json(EHTAG_DICT_FILE, payload)
        except OSError as e:
            _safe_print(f"[ehtag] write failed: {e}")
            raise ScraperNetworkError(f"無法儲存翻譯字典檔案：{e}") from e

        with self._lock:
            self._entries = entries
            self._bare_entries = bare_index
            self._updated_at = updated_at
            self._version = version
            self._last_auto_download_fail = None
            return self.get_status()

    def lookup(self, namespace: str, raw_tag: str, lang: str = "zh-TW") -> str:
        """
        查詢單一「namespace + raw_tag」的顯示名稱。
        查表順序：線上快取 → 內建高頻離線字典 → 保留英文原文。
        中文語系命中時統一套用 convert_for_lang 正規化繁簡體。
        """
        val_clean = (raw_tag or "").strip()
        if not val_clean:
            return ""
        if (lang or "").lower().startswith("en"):
            return val_clean

        lookup_key = f"{(namespace or '').strip().lower()}:{val_clean.lower()}"
        with self._lock:
            translated = self._entries.get(lookup_key) or BUILTIN_EHTAG_ENTRIES.get(lookup_key)
        if translated:
            return convert_for_lang(translated, lang)
        return val_clean

    def translate_bare_tag(self, name: str, lang: str = "zh-TW") -> str:
        """
        將已剝離命名空間的既有標籤（或帶冒號的 ns:tag）轉換為目標語系顯示名稱：
        - 英文語系（en*）→ 原樣回傳去除前後空白後的文字
        - 中文語系 → 優先比對 ns:tag（若含冒號）或無命名空間反查索引；
          命中譯名後套用 convert_for_lang；未命中亦套用 convert_for_lang，
          使既有簡／繁中文標籤自動正規化，同時完整保留字典未收錄之英文原文。
        """
        cleaned = (name or "").strip()
        if not cleaned:
            return ""
        if (lang or "").lower().startswith("en"):
            return cleaned

        with self._lock:
            entries = self._entries
            bare_entries = self._bare_entries

        if ":" in cleaned:
            ns, val = cleaned.split(":", 1)
            lookup_key = f"{ns.strip().lower()}:{val.strip().lower()}"
            hit = entries.get(lookup_key) or BUILTIN_EHTAG_ENTRIES.get(lookup_key)
            if hit:
                return convert_for_lang(hit, lang)

        hit = bare_entries.get(cleaned.lower())
        if hit:
            return convert_for_lang(hit, lang)

        return convert_for_lang(cleaned, lang)

    def translate_tags(
        self,
        raw_tags: list[str],
        *,
        allowed_namespaces: Optional[list[str]] = None,
        lang: str = "zh-TW",
    ) -> list[str]:
        """
        過濾命名空間並將 E-Hentai 原始標籤（如 "female:glasses"）翻譯為顯示標籤。
        - 中文語系查表順序：線上快取 → 內建離線字典 → 保留英文原標籤（去除 namespace 前綴）
        - 中文結果皆經 convert_for_lang 統一繁簡體，並自動不分大小寫去重且保留原始順序
        - 英文語系直接保留英文原標籤
        """
        ns_set = {
            ns.strip().lower()
            for ns in (allowed_namespaces if allowed_namespaces is not None else DEFAULT_EHTAG_NAMESPACES)
            if ns and ns.strip()
        }
        use_chinese = not (lang or "").lower().startswith("en")

        result: list[str] = []
        seen: set[str] = set()

        with self._lock:
            entries = self._entries

        for raw in raw_tags:
            if not isinstance(raw, str):
                continue
            cleaned = raw.strip()
            if not cleaned:
                continue

            if ":" in cleaned:
                ns, val = cleaned.split(":", 1)
                ns_low = ns.strip().lower()
                val_clean = val.strip()
                if ns_set and ns_low not in ns_set:
                    continue
                if use_chinese:
                    lookup_key = f"{ns_low}:{val_clean.lower()}"
                    translated = entries.get(lookup_key) or BUILTIN_EHTAG_ENTRIES.get(lookup_key)
                    display = convert_for_lang(translated, lang) if translated else val_clean
                else:
                    display = val_clean
            else:
                display = convert_for_lang(cleaned, lang) if use_chinese else cleaned

            display = display.strip()
            if display and display.lower() not in seen:
                seen.add(display.lower())
                result.append(display)

        return result

    def clear_cache(self) -> bool:
        """清除本機翻譯字典快取檔與線上記憶體內容（保留內建離線備援索引，供 app/reset 使用）"""
        with self._lock:
            try:
                EHTAG_DICT_FILE.unlink(missing_ok=True)
            except OSError as e:
                _safe_print(f"[ehtag] remove cache failed: {e}")
                return False
            self._entries = {}
            self._bare_entries = _build_bare_index(self._entries)
            self._updated_at = ""
            self._version = ""
            self._last_auto_download_fail = None
            return True
