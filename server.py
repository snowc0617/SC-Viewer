"""
SC-Viewer 純 Web 伺服器進入點（無頭模式 / Linux NAS / Docker）
================================================================
僅啟動 FastAPI + Uvicorn 並提供前端靜態頁面，不匯入 pywebview 或
任何 Windows 原生視窗模組（ctypes / win32_window）。

使用方式：
    python server.py
    python server.py --host 0.0.0.0 --port 8765 --manga-dir /manga
    python server.py --config-dir /config --cache-dir /cache --lock-manga-dir
"""

import argparse
import os
import sys
from pathlib import Path

# 確保專案原始碼根目錄在 sys.path 中
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def parse_args() -> argparse.Namespace:
    """解析命令列參數（優先權高於環境變數）。"""
    parser = argparse.ArgumentParser(
        description="SC-Viewer Web Server（無頭模式，適用於 Linux NAS / Docker）"
    )
    default_host = (os.environ.get("SCVIEWER_HOST") or "0.0.0.0").strip() or "0.0.0.0"
    raw_port = (os.environ.get("SCVIEWER_PORT") or "8765").strip()
    try:
        default_port = int(raw_port)
        if not (1 <= default_port <= 65535):
            default_port = 8765
    except ValueError:
        default_port = 8765

    parser.add_argument(
        "--host",
        type=str,
        default=default_host,
        help="監聽主機位址（預設：0.0.0.0，環境變數：SCVIEWER_HOST）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=default_port,
        help="監聽埠號（預設：8765，環境變數：SCVIEWER_PORT）",
    )
    parser.add_argument(
        "--manga-dir",
        type=str,
        default=None,
        help="漫畫根目錄（覆寫 SCVIEWER_MANGA_DIR）",
    )
    parser.add_argument(
        "--config-dir",
        type=str,
        default=None,
        help="持久化設定目錄（覆寫 SCVIEWER_CONFIG_DIR）",
    )
    parser.add_argument(
        "--cache-dir",
        type=str,
        default=None,
        help="縮圖快取目錄（覆寫 SCVIEWER_CACHE_DIR）",
    )
    parser.add_argument(
        "--lock-manga-dir",
        action="store_true",
        help="鎖定漫畫根目錄，禁止前端切換目錄（對應 SCVIEWER_LOCK_MANGA_DIR=1）",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="啟用唯讀模式，禁止修改或刪除漫畫檔案（對應 SCVIEWER_READ_ONLY=1）",
    )
    parser.add_argument(
        "--auto-scan-interval",
        type=int,
        default=None,
        help="背景定時增量掃描間隔分鐘數，0 為停用（覆寫 SCVIEWER_AUTO_SCAN_INTERVAL_MIN）",
    )
    return parser.parse_args()


def _apply_env_from_args(args: argparse.Namespace) -> None:
    """在匯入 backend.* 之前將 CLI 參數套用至環境變數。"""
    if args.manga_dir:
        os.environ["SCVIEWER_MANGA_DIR"] = args.manga_dir
    if args.config_dir:
        os.environ["SCVIEWER_CONFIG_DIR"] = args.config_dir
    if args.cache_dir:
        os.environ["SCVIEWER_CACHE_DIR"] = args.cache_dir
    if args.lock_manga_dir:
        os.environ["SCVIEWER_LOCK_MANGA_DIR"] = "1"
    if args.read_only:
        os.environ["SCVIEWER_READ_ONLY"] = "1"
    if args.auto_scan_interval is not None:
        os.environ["SCVIEWER_AUTO_SCAN_INTERVAL_MIN"] = str(max(0, args.auto_scan_interval))
    if not os.environ.get("SCVIEWER_HEADLESS", "").strip():
        os.environ["SCVIEWER_HEADLESS"] = "1"


def main() -> None:
    """啟動純 Web 伺服器。"""
    args = parse_args()
    _apply_env_from_args(args)

    import uvicorn

    from backend import paths as paths_mod
    from backend.logging_setup import (
        configure_uvicorn_logging,
        install_exception_hooks,
        setup_logging,
    )
    from backend.main import app, mount_static_files
    from backend.utils import safe_print as _safe_print

    setup_logging(console=True)
    install_exception_hooks()
    configure_uvicorn_logging(console=True)
    mount_static_files(app)

    trusted_proxies = paths_mod.get_trusted_proxies()
    uvicorn_kwargs = {
        "host": args.host,
        "port": args.port,
        "log_level": "info",
        "log_config": None,
        "access_log": True,
    }
    if trusted_proxies:
        uvicorn_kwargs["proxy_headers"] = True
        uvicorn_kwargs["forwarded_allow_ips"] = ",".join(trusted_proxies)

    _safe_print(f"[伺服器] SC-Viewer Web 伺服器啟動於 http://{args.host}:{args.port}")
    uvicorn.run(app, **uvicorn_kwargs)


if __name__ == "__main__":
    main()
