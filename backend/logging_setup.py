"""
SC-Viewer 日誌模組
==================
將執行期訊息寫入 `user_config/logs/app.log`（UTF-8、自動輪替），
同時保留 ASCII-safe 的終端機輸出。終端機之後移除時，日誌檔仍完整保留。

設計原則：
- 不接管 root logger（避免影響 uvicorn 自己的存取日誌）
- 使用專用 logger `scviewer` 並關閉 propagate
- `safe_print()` 在日誌系統就緒後改走 logger，所有既有訊息自動入檔
- 終端機輸出遇到 cp950 無法編碼的字元時以 `?` 取代，不讓程式崩潰
"""

import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from .paths import BASE_DIR

LOG_DIR = BASE_DIR / "user_config" / "logs"
LOG_FILE = LOG_DIR / "app.log"
LOGGER_NAME = "scviewer"

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# 單一檔案上限 2MB，保留 3 份備份（app.log.1 ~ app.log.3）
MAX_LOG_BYTES = 2 * 1024 * 1024
LOG_BACKUP_COUNT = 3

# 讀取尾端時最多讀 512KB，避免日誌變大後拖慢 API
TAIL_READ_BYTES = 512 * 1024

_DEFAULT_LEVEL_NAME = "INFO"
_configured = False
_file_ok = False
_file_handler: Optional[RotatingFileHandler] = None
_console_handler: Optional[logging.StreamHandler] = None
_hooks_installed = False
_orig_sys_excepthook = None
_orig_threading_excepthook = None


class _SafeStreamHandler(logging.StreamHandler):
    """終端機輸出處理器：cp950 無法編碼時以 ASCII 取代字元"""

    def emit(self, record: logging.LogRecord) -> None:
        # 打包為無主控台視窗（sys.stderr = None）時直接略過
        if self.stream is None:
            return
        try:
            super().emit(record)
        except UnicodeEncodeError:
            try:
                text = self.format(record).encode("ascii", errors="replace").decode("ascii")
                self.stream.write(text + self.terminator)
                self.flush()
            except Exception:
                self.handleError(record)


def _resolve_level(level: Optional[int]) -> int:
    """解析日誌等級：明確參數優先，其次環境變數 SCVIEWER_LOG_LEVEL，預設 INFO"""
    if level is not None:
        return level
    name = os.environ.get("SCVIEWER_LOG_LEVEL", _DEFAULT_LEVEL_NAME).upper()
    return getattr(logging, name, logging.INFO)


def _create_safe_stream_handler(stream) -> logging.StreamHandler:
    """建立套用統一格式的 ASCII-safe 終端機輸出處理器"""
    handler = _SafeStreamHandler(stream)
    handler.setFormatter(logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT))
    return handler


def setup_logging(level: Optional[int] = None, console: bool = True) -> bool:
    """
    初始化日誌系統（可重複呼叫，只會掛一次 handler）。

    :param level: 日誌等級；None 時讀取 SCVIEWER_LOG_LEVEL（預設 INFO）
    :param console: 是否同時輸出到終端機（測試可關閉以避免雜訊）
    :return: 日誌檔是否成功建立
    """
    global _configured, _file_ok, _file_handler, _console_handler

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(_resolve_level(level))
    logger.propagate = False

    if _configured:
        return _file_ok

    logger.handlers.clear()
    _file_ok = False
    _file_handler = None
    _console_handler = None

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=MAX_LOG_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setFormatter(logging.Formatter(LOG_FORMAT, LOG_DATE_FORMAT))
        logger.addHandler(file_handler)
        _file_handler = file_handler
        _file_ok = True
    except OSError:
        # 檔案不可寫（權限/磁碟滿）時仍保留終端機輸出，不讓應用崩潰
        _file_ok = False

    if console and sys.stderr is not None:
        console_handler = _create_safe_stream_handler(sys.stderr)
        logger.addHandler(console_handler)
        _console_handler = console_handler

    _configured = True
    return _file_ok


def configure_uvicorn_logging(console: Optional[bool] = None) -> None:
    """
    接管 Uvicorn 日誌（搭配 uvicorn.run(..., log_config=None)）。

    無主控台環境（pythonw / --windows-console-mode=disable）下 sys.stdout 與
    sys.stderr 為 None，Uvicorn 預設 log_config 會在 ColourizedFormatter 初始化
    呼叫 sys.stdout.isatty() 而崩潰。這裡改將 uvicorn.error 導向 app.log，
    uvicorn.access 僅在終端機存在時輸出，避免大量圖片請求洗版日誌檔。

    :param console: 是否輸出到終端機；None 時依 sys.stderr 是否可用自動決定
    """
    use_console = (sys.stderr is not None) if console is None else console
    if not _configured:
        setup_logging(console=use_console)

    err_logger = logging.getLogger("uvicorn.error")
    err_logger.handlers.clear()
    err_logger.propagate = False
    if _file_handler is not None:
        err_logger.addHandler(_file_handler)
    if use_console and sys.stderr is not None:
        err_logger.addHandler(
            _console_handler or _create_safe_stream_handler(sys.stderr)
        )

    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers.clear()
    access_logger.propagate = False
    if use_console and sys.stdout is not None:
        access_logger.addHandler(_create_safe_stream_handler(sys.stdout))

    logging.getLogger("uvicorn").propagate = False
    logging.getLogger("uvicorn.asgi").propagate = False


def _has_console_handler(logger: logging.Logger) -> bool:
    """檢查 logger 是否已掛載安全的終端機輸出 handler"""
    return any(isinstance(h, _SafeStreamHandler) for h in logger.handlers)


def install_exception_hooks() -> None:
    """
    安裝主執行緒與背景執行緒的未捕獲例外處理器（冪等）。

    隱藏終端機後，未捕獲的 traceback 若只寫向 sys.stderr（為 None）會完全遺失；
    透過此 hook 統一寫入 app.log，方便排查閃退與啟動失敗。
    """
    global _hooks_installed, _orig_sys_excepthook, _orig_threading_excepthook

    if _hooks_installed:
        return

    _orig_sys_excepthook = sys.excepthook
    _orig_threading_excepthook = getattr(threading, "excepthook", None)

    def _sys_excepthook(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            if _orig_sys_excepthook is not None and sys.stderr is not None:
                _orig_sys_excepthook(exc_type, exc_value, exc_tb)
            return

        logger = get_logger()
        logger.error("未捕獲的例外：", exc_info=(exc_type, exc_value, exc_tb))
        if (
            sys.stderr is not None
            and not _has_console_handler(logger)
            and _orig_sys_excepthook is not None
        ):
            _orig_sys_excepthook(exc_type, exc_value, exc_tb)

    def _thread_excepthook(args) -> None:
        if issubclass(args.exc_type, SystemExit):
            return

        thread_name = args.thread.name if args.thread is not None else "unknown"
        logger = get_logger()
        logger.error(
            "執行緒 %s 發生未捕獲例外：",
            thread_name,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )
        if (
            sys.stderr is not None
            and not _has_console_handler(logger)
            and _orig_threading_excepthook is not None
        ):
            _orig_threading_excepthook(args)

    sys.excepthook = _sys_excepthook
    if hasattr(threading, "excepthook"):
        threading.excepthook = _thread_excepthook
    _hooks_installed = True


def is_configured() -> bool:
    """日誌系統是否已完成初始化"""
    return _configured


def get_logger() -> logging.Logger:
    """取得專用 logger；尚未初始化時加入 NullHandler 避免 lastResort 輸出"""
    logger = logging.getLogger(LOGGER_NAME)
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
        logger.propagate = False
    return logger


def get_log_file_path() -> Path:
    """目前日誌檔路徑"""
    return LOG_FILE


def read_log_tail(
    lines: int = 200, path: Optional[Path] = None
) -> tuple[list[str], bool]:
    """
    讀取日誌檔尾端指定行數。

    :param lines: 最多回傳幾行（1-1000）
    :param path: 測試用替代路徑；None 時使用正式日誌檔
    :return: (日誌行列表, 是否因行數或大小限制而截斷)
    """
    target = path or LOG_FILE
    try:
        size = target.stat().st_size
    except OSError:
        return [], False

    if size <= 0:
        return [], False

    start = max(0, size - TAIL_READ_BYTES)
    try:
        with open(target, "rb") as f:
            if start > 0:
                f.seek(start)
            raw = f.read()
    except OSError:
        raise

    text = raw.decode("utf-8", errors="replace")
    all_lines = text.splitlines()

    # 從檔案中間開始讀時，第一行通常是被截斷的片段，丟棄
    if start > 0 and all_lines:
        all_lines = all_lines[1:]

    truncated = start > 0 or len(all_lines) > lines
    if lines > 0:
        all_lines = all_lines[-lines:]
    return all_lines, truncated


def clear_log() -> bool:
    """
    清除目前的日誌內容並刪除輪替備份。

    直接操作 handler 的檔案串流，避免 Windows 上「檔案被開啟中無法刪除」。
    :return: 是否成功清除
    """
    logger = logging.getLogger(LOGGER_NAME)
    cleared = False

    for handler in list(logger.handlers):
        if not isinstance(handler, RotatingFileHandler):
            continue
        handler.acquire()
        try:
            if handler.stream is not None:
                handler.stream.seek(0)
                handler.stream.truncate(0)
                handler.stream.flush()
                cleared = True
        except (OSError, ValueError):
            cleared = False
        finally:
            handler.release()

    if not cleared:
        # 未初始化或沒有檔案 handler 時，直接截斷檔案（不存在則建立空檔）
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            with open(LOG_FILE, "wb"):
                pass
            cleared = True
        except OSError:
            cleared = False

    # 失敗不影響主流程：備份檔刪不掉只影響佔用空間
    try:
        for backup in LOG_DIR.glob("app.log.*"):
            try:
                backup.unlink()
            except OSError:
                pass
    except OSError:
        pass

    return cleared
