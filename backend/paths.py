"""
SC-Viewer 路徑定位模組
======================
統一解析「專案基準目錄」，同時相容於：
- 一般開發環境（直接執行 python run.py，以原始碼位置為基準）
- Nuitka standalone 編譯後的 .exe（資源與 .exe 同層目錄為基準）

背景：
原本各模組各自以 `Path(__file__).resolve().parent.parent` 計算專案根目錄。
編譯成 exe 後，`__file__` 會指向編譯產物內部的位置，導致
frontend/、logo/、icon/、user_config/、.thumb_cache/ 全部定位錯誤而閃退。
因此集中於此模組解析（遵守 DRY），所有模組一律改用 get_base_dir()。
"""

import sys
from pathlib import Path


def is_frozen() -> bool:
    """
    判斷目前是否執行於編譯後（凍結）環境。

    - Nuitka：編譯後會在每個模組命名空間注入 __compiled__，
      因本模組亦被一同編譯，故 "__compiled__" in globals() 可靠。
    - PyInstaller / cx_Freeze：會設定 sys.frozen（防禦性一併偵測）。
    """
    return bool(getattr(sys, "frozen", False)) or ("__compiled__" in globals())


def get_base_dir() -> Path:
    """
    回傳專案基準目錄（所有資源與資料檔案的根）。

    編譯環境：可執行檔（.exe）所在目錄。Nuitka standalone 會把
        --include-data-dir 指定的資源複製到與 .exe 同層，
        故以 sys.executable 的上層目錄為基準最穩定。
    開發環境：本檔案（backend/paths.py）的上兩層，即專案根目錄。
    """
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


# 匯入時計算一次即可（基準目錄在程式生命週期內不會變動）
BASE_DIR = get_base_dir()
