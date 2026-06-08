"""
SC-Viewer 共用工具函式
======================
提供跨模組共用的輔助函式，避免循環匯入。
"""


def safe_print(msg: str) -> None:
    """使用 ASCII-safe 方式輸出，避免 Windows cp950 編碼錯誤"""
    try:
        print(msg)
    except UnicodeEncodeError:
        print(msg.encode("ascii", errors="replace").decode("ascii"))