"""
SC-Viewer 共用工具函式
======================
提供跨模組共用的輔助函式，避免循環匯入。
"""

import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any, Callable, Optional


def _fallback_print(msg: str) -> None:
    """未初始化日誌系統時，使用 ASCII-safe 方式輸出，避免 Windows cp950 編碼錯誤"""
    try:
        print(msg)
    except UnicodeEncodeError:
        try:
            print(msg.encode("ascii", errors="replace").decode("ascii"))
        except (AttributeError, OSError, ValueError):
            pass
    except (AttributeError, OSError, ValueError):
        # 無主控台視窗（sys.stdout = None）時不讓輸出失敗中斷掃描
        pass


def safe_print(msg: str) -> None:
    """
    輸出訊息並寫入應用程式日誌。

    日誌系統已初始化時走 `scviewer` logger（檔案 + 終端機）；
    尚未初始化（例如單元測試直接呼叫模組）時維持原本的終端機輸出。
    """
    try:
        from .logging_setup import get_logger, is_configured

        if is_configured():
            get_logger().info(msg)
            return
    except Exception:
        # 日誌系統異常不應影響掃描等主流程，退回終端機輸出
        pass

    _fallback_print(msg)


def atomic_write_json(
    path: Path,
    data: Any,
    *,
    dump_fn: Optional[Callable[..., Any]] = None,
) -> None:
    """
    以「同目錄暫存檔 → flush/fsync → os.replace()」原子方式寫入 JSON 檔案，
    避免多裝置併發或寫入途中斷電導致 JSON 截斷損毀。

    :param path: 目標 JSON 檔案路徑
    :param data: 要序列化的資料物件
    :param dump_fn: 可選的自訂 json.dump 函式（預設使用標準 json.dump）
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(
        f".{target.name}.{threading.get_ident()}.{uuid.uuid4().hex[:6]}.tmp"
    )
    writer = dump_fn if dump_fn is not None else json.dump
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            writer(data, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
