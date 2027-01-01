"""
簡繁中文轉換工具模組
====================
封裝可選依賴 `opencc`（由 Apache-2.0 授權之純 Python 套件
`opencc-python-reimplemented` 提供），依介面語系將刮削結果的標題、簡介
與標籤正規化為台灣繁體（`s2twp`）或簡體中文（`t2s`）。

設計重點：
- 遵守可選依賴原則：未安裝 `opencc` 時設 `_OPENCC_AVAILABLE = False`，
  所有轉換呼叫自動優雅退回原文，絕不拋出例外。
- 執行緒安全：轉換器實例採延遲初始化並以鎖快取，避免重複載入詞庫。
"""

import threading
from typing import Any, Optional

try:
    from opencc import OpenCC
    _OPENCC_AVAILABLE = True
except ImportError:
    OpenCC = None  # type: ignore[assignment]
    _OPENCC_AVAILABLE = False

from ..utils import safe_print as _safe_print

# 繁體中文語系代碼（統一對應至 OpenCC s2twp：簡體轉台灣繁體含詞彙）
_TRADITIONAL_LANGS: frozenset[str] = frozenset({
    "zh-tw",
    "zh-hk",
    "zh-mo",
    "zh-hant",
})

# 簡體中文語系代碼（統一對應至 OpenCC t2s：繁體轉簡體）
_SIMPLIFIED_LANGS: frozenset[str] = frozenset({
    "zh-cn",
    "zh-sg",
    "zh-hans",
})

_LOCK = threading.Lock()
_CONVERTERS: dict[str, Optional[Any]] = {}


def is_opencc_available() -> bool:
    """回傳目前環境是否已安裝可用的 opencc 簡繁轉換套件"""
    return bool(_OPENCC_AVAILABLE)


def _resolve_opencc_config(lang: str) -> Optional[str]:
    """依語系代碼決定 OpenCC 設定檔名稱；非中文語系回傳 None"""
    if not isinstance(lang, str):
        return None
    norm = lang.strip().lower().replace("_", "-")
    if not norm:
        return None
    if norm in _TRADITIONAL_LANGS or norm.startswith(("zh-tw-", "zh-hk-", "zh-mo-", "zh-hant-")):
        return "s2twp"
    if norm in _SIMPLIFIED_LANGS or norm.startswith(("zh-cn-", "zh-sg-", "zh-hans-")):
        return "t2s"
    return None


def _get_converter(config: str) -> Optional[Any]:
    """執行緒安全地延遲建立並快取指定設定的 OpenCC 實例"""
    if not _OPENCC_AVAILABLE or OpenCC is None:
        return None
    with _LOCK:
        if config in _CONVERTERS:
            return _CONVERTERS[config]
        try:
            converter = OpenCC(config)
        except Exception as e:
            _safe_print(f"[zh_convert] 初始化 OpenCC({config}) 失敗，將退回原文：{e}")
            converter = None
        _CONVERTERS[config] = converter
        return converter


def convert_for_lang(text: str, lang: str) -> str:
    """
    依目標語系將文字正規化為對應的繁體或簡體中文。

    - 空字串、非字串或非中文語系（如 "en"）直接回傳原文。
    - zh-TW / zh-HK / zh-MO / zh-Hant 使用 `s2twp` 轉為台灣繁體（含慣用詞）。
    - zh-CN / zh-SG / zh-Hans 使用 `t2s` 轉為簡體中文。
    - 若未安裝 `opencc` 或轉換器初始化失敗，優雅降級回傳原文。
    """
    if not isinstance(text, str) or not text:
        return text
    if not _OPENCC_AVAILABLE:
        return text

    config = _resolve_opencc_config(lang)
    if config is None:
        return text

    converter = _get_converter(config)
    if converter is None:
        return text

    try:
        return converter.convert(text)
    except Exception as e:
        _safe_print(f"[zh_convert] 轉換失敗（{config}），退回原文：{e}")
        return text
