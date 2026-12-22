"""
SC-Viewer 共用工具函式
======================
提供跨模組共用的輔助函式，避免循環匯入。
"""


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
