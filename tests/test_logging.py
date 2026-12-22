"""應用程式日誌測試（backend/logging_setup.py）"""

import logging
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn

import backend.logging_setup as logging_setup
from backend.utils import safe_print


def _remove_handlers(logger_name: str = logging_setup.LOGGER_NAME) -> None:
    logger = logging.getLogger(logger_name)
    for handler in list(logger.handlers):
        try:
            handler.flush()
            handler.close()
        finally:
            logger.removeHandler(handler)


def test_read_log_tail_returns_last_lines(tmp_path):
    log_file = tmp_path / "app.log"
    log_file.write_text(
        "\n".join(f"第{i}行" for i in range(1, 51)) + "\n", encoding="utf-8"
    )

    tail, truncated = logging_setup.read_log_tail(10, path=log_file)
    assert len(tail) == 10
    assert tail[0] == "第41行"
    assert tail[-1] == "第50行"
    assert truncated is True

    whole, truncated = logging_setup.read_log_tail(100, path=log_file)
    assert len(whole) == 50
    assert truncated is False


def test_read_log_tail_missing_file_is_empty(tmp_path):
    assert logging_setup.read_log_tail(10, path=tmp_path / "missing.log") == ([], False)


def test_setup_logging_routes_safe_print_and_clear(tmp_path, monkeypatch):
    log_dir = tmp_path / "logs"
    log_file = log_dir / "app.log"
    monkeypatch.setattr(logging_setup, "LOG_DIR", log_dir)
    monkeypatch.setattr(logging_setup, "LOG_FILE", log_file)
    monkeypatch.setattr(logging_setup, "_configured", False)
    monkeypatch.setattr(logging_setup, "_file_ok", False)

    try:
        assert logging_setup.setup_logging(console=False) is True
        assert log_file.exists()

        safe_print("掃描開始：漫畫A")
        for handler in logging.getLogger(logging_setup.LOGGER_NAME).handlers:
            handler.flush()

        tail, _ = logging_setup.read_log_tail(10)
        assert any("漫畫A" in line for line in tail)

        assert logging_setup.clear_log() is True
        assert logging_setup.read_log_tail(10) == ([], False)
    finally:
        _remove_handlers()
        monkeypatch.setattr(logging_setup, "_configured", False)
        monkeypatch.setattr(logging_setup, "_file_ok", False)


def test_clear_log_without_handler_creates_empty_file(tmp_path, monkeypatch):
    log_dir = tmp_path / "logs"
    log_file = log_dir / "app.log"
    monkeypatch.setattr(logging_setup, "LOG_DIR", log_dir)
    monkeypatch.setattr(logging_setup, "LOG_FILE", log_file)

    assert logging_setup.clear_log() is True
    assert log_file.exists()
    assert log_file.read_text(encoding="utf-8") == ""


def test_setup_logging_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(logging_setup, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(logging_setup, "LOG_FILE", tmp_path / "logs" / "app.log")
    monkeypatch.setattr(logging_setup, "_configured", False)
    monkeypatch.setattr(logging_setup, "_file_ok", False)

    try:
        assert logging_setup.setup_logging(console=False) is True
        handlers_after_first = len(logging.getLogger(logging_setup.LOGGER_NAME).handlers)
        assert logging_setup.setup_logging(console=False) is True
        assert len(logging.getLogger(logging_setup.LOGGER_NAME).handlers) == handlers_after_first
    finally:
        _remove_handlers()
        monkeypatch.setattr(logging_setup, "_configured", False)
        monkeypatch.setattr(logging_setup, "_file_ok", False)


def test_uvicorn_logging_works_without_console(tmp_path, monkeypatch):
    log_dir = tmp_path / "logs"
    log_file = log_dir / "app.log"
    monkeypatch.setattr(logging_setup, "LOG_DIR", log_dir)
    monkeypatch.setattr(logging_setup, "LOG_FILE", log_file)
    monkeypatch.setattr(logging_setup, "_configured", False)
    monkeypatch.setattr(logging_setup, "_file_ok", False)
    monkeypatch.setattr(logging_setup, "_file_handler", None)
    monkeypatch.setattr(logging_setup, "_console_handler", None)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)

    try:
        logging_setup.configure_uvicorn_logging()

        # 模擬 uvicorn.run(..., log_config=None, access_log=False) 的設定階段
        cfg = uvicorn.Config(
            "backend.main:app",
            host="127.0.0.1",
            port=8765,
            log_level="info",
            log_config=None,
            access_log=False,
        )
        assert cfg.log_config is None

        err_logger = logging.getLogger("uvicorn.error")
        err_logger.error("bind failed: address already in use")
        for handler in err_logger.handlers:
            handler.flush()

        tail, _ = logging_setup.read_log_tail(10)
        assert any("bind failed" in line for line in tail)
    finally:
        _remove_handlers("uvicorn.error")
        _remove_handlers("uvicorn.access")
        _remove_handlers()
        monkeypatch.setattr(logging_setup, "_configured", False)
        monkeypatch.setattr(logging_setup, "_file_ok", False)
        monkeypatch.setattr(logging_setup, "_file_handler", None)
        monkeypatch.setattr(logging_setup, "_console_handler", None)


def test_exception_hooks_write_to_app_log(tmp_path, monkeypatch):
    log_dir = tmp_path / "logs"
    log_file = log_dir / "app.log"
    monkeypatch.setattr(logging_setup, "LOG_DIR", log_dir)
    monkeypatch.setattr(logging_setup, "LOG_FILE", log_file)
    monkeypatch.setattr(logging_setup, "_configured", False)
    monkeypatch.setattr(logging_setup, "_file_ok", False)
    monkeypatch.setattr(logging_setup, "_file_handler", None)
    monkeypatch.setattr(logging_setup, "_console_handler", None)
    monkeypatch.setattr(logging_setup, "_hooks_installed", False)
    monkeypatch.setattr(sys, "excepthook", sys.__excepthook__)
    if hasattr(threading, "excepthook"):
        monkeypatch.setattr(threading, "excepthook", threading.__excepthook__)
    monkeypatch.setattr(sys, "stderr", None)

    try:
        logging_setup.setup_logging(console=False)
        logging_setup.install_exception_hooks()

        try:
            raise RuntimeError("模擬主執行緒閃退")
        except RuntimeError as exc:
            sys.excepthook(type(exc), exc, exc.__traceback__)

        for handler in logging.getLogger(logging_setup.LOGGER_NAME).handlers:
            handler.flush()

        tail, _ = logging_setup.read_log_tail(20)
        assert any("模擬主執行緒閃退" in line for line in tail)
    finally:
        _remove_handlers()
        monkeypatch.setattr(logging_setup, "_configured", False)
        monkeypatch.setattr(logging_setup, "_file_ok", False)
        monkeypatch.setattr(logging_setup, "_file_handler", None)
        monkeypatch.setattr(logging_setup, "_console_handler", None)
        monkeypatch.setattr(logging_setup, "_hooks_installed", False)
