"""
SC-Viewer Inno Setup 安裝檔建置腳本
====================================
將 `build_nuitka.py` 產出的 `dist/run.dist/` 透過 Inno Setup（`ISCC.exe`）
封裝為 Windows 免管理員安裝檔 `dist/installer/SC-Viewer-<version>-Setup.exe`。

使用方式：
    python build_installer.py
    python build_installer.py --iscc "C:\\Program Files (x86)\\Inno Setup 6\\ISCC.exe"

前置需求：
    1. 先執行 `python build_nuitka.py` 產生 `dist/run.dist/`（含 `SC-Viewer.exe`
       與 `SC-Viewer.exe.config`）
    2. 本機已安裝 Inno Setup 6（`winget install --id JRSoftware.InnoSetup -e`）
"""

# 1. 標準庫
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

# 3. 本地模組
from build_nuitka import APP_NAME, APP_VERSION, EXE_NAME, OUTPUT_DIR, PROJECT_ROOT

INSTALLER_DIR = PROJECT_ROOT / "installer"
ISS_SCRIPT = INSTALLER_DIR / "SC-Viewer.iss"
LOCAL_LANG_DIR = INSTALLER_DIR / "languages"
DIST_FOLDER = PROJECT_ROOT / OUTPUT_DIR / "run.dist"
INSTALLER_OUTPUT_DIR = PROJECT_ROOT / OUTPUT_DIR / "installer"
ICON_PATH = PROJECT_ROOT / "logo" / "sclogo.ico"


def find_iscc(explicit_path: Optional[str] = None) -> Optional[Path]:
    """尋找 Inno Setup 命令列編譯器 ISCC.exe。"""
    if explicit_path:
        candidate = Path(explicit_path).expanduser().resolve()
        return candidate if candidate.is_file() else None

    for cmd in ("iscc", "ISCC"):
        found = shutil.which(cmd)
        if found:
            return Path(found)

    candidates = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Inno Setup 6" / "ISCC.exe")
    candidates.append(Path.home() / "AppData" / "Local" / "Programs" / "Inno Setup 6" / "ISCC.exe")

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def resolve_language_file(filename: str, iscc_path: Path) -> Optional[Path]:
    """依序從專案目錄與 Inno Setup 安裝目錄尋找 .isl 語言檔。"""
    search_paths = [
        LOCAL_LANG_DIR / filename,
        iscc_path.parent / "Languages" / filename,
        iscc_path.parent / "Languages" / "Unofficial" / filename,
    ]
    for path in search_paths:
        if path.is_file():
            return path
    return None


def validate_inputs() -> bool:
    """檢查編譯安裝檔所需的前置檔案是否齊備。"""
    ok = True
    if not ISS_SCRIPT.is_file():
        print(f"[installer] x 找不到安裝腳本：{ISS_SCRIPT}")
        ok = False
    if not DIST_FOLDER.is_dir():
        print(f"[installer] x 找不到 Nuitka 產物目錄：{DIST_FOLDER}")
        print("[installer]   請先執行：python build_nuitka.py")
        ok = False
    else:
        exe_path = DIST_FOLDER / EXE_NAME
        cfg_path = DIST_FOLDER / f"{EXE_NAME}.config"
        if not exe_path.is_file():
            print(f"[installer] x 找不到主執行檔：{exe_path}")
            print("[installer]   請先執行：python build_nuitka.py")
            ok = False
        if not cfg_path.is_file():
            print(f"[installer] x 找不到 .NET 組態檔：{cfg_path}")
            print("[installer]   請先執行：python build_nuitka.py")
            ok = False
    if not ICON_PATH.is_file():
        print(f"[installer] x 找不到圖示檔：{ICON_PATH}")
        ok = False
    return ok


def build_installer(iscc_path: Path) -> int:
    """呼叫 ISCC.exe 編譯安裝檔並回傳結束碼。"""
    zh_tw_isl = resolve_language_file("ChineseTraditional.isl", iscc_path)
    zh_cn_isl = resolve_language_file("ChineseSimplified.isl", iscc_path)

    missing_langs = []
    if zh_tw_isl is None:
        missing_langs.append("ChineseTraditional.isl")
    if zh_cn_isl is None:
        missing_langs.append("ChineseSimplified.isl")
    if missing_langs:
        print(f"[installer] x 缺少 Inno Setup 中文語言檔：{', '.join(missing_langs)}")
        print(f"[installer]   請將語言檔置於：{LOCAL_LANG_DIR}")
        return 1

    INSTALLER_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    args = [
        str(iscc_path),
        f"/DMyAppName={APP_NAME}",
        f"/DMyAppVersion={APP_VERSION}",
        f"/DMyAppExeName={EXE_NAME}",
        f"/DSourceDistDir={DIST_FOLDER}",
        f"/DOutputInstallerDir={INSTALLER_OUTPUT_DIR}",
        f"/DZhTwIsl={zh_tw_isl}",
        f"/DZhCnIsl={zh_cn_isl}",
        str(ISS_SCRIPT),
    ]

    print("[installer] 執行 Inno Setup 編譯命令：")
    print("            " + " ".join(args))
    result = subprocess.run(args, cwd=str(PROJECT_ROOT))
    return result.returncode


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="將 dist/run.dist 封裝為 SC-Viewer Inno Setup 安裝檔"
    )
    parser.add_argument(
        "--iscc",
        type=str,
        default=None,
        help="手動指定 ISCC.exe 路徑（省略時自動偵測）",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if not validate_inputs():
        sys.exit(1)

    iscc_path = find_iscc(args.iscc)
    if iscc_path is None:
        print("[installer] x 找不到 Inno Setup 編譯器（ISCC.exe）。")
        print("[installer]   請先安裝 Inno Setup 6，例如：")
        print("[installer]   winget install --id JRSoftware.InnoSetup -e")
        sys.exit(1)

    code = build_installer(iscc_path)
    if code == 0:
        setup_exe = INSTALLER_OUTPUT_DIR / f"{APP_NAME}-{APP_VERSION}-Setup.exe"
        size_mb = setup_exe.stat().st_size / (1024 * 1024) if setup_exe.is_file() else 0.0
        print("\n[installer] OK 安裝檔編譯成功！")
        print(f"[installer] 輸出路徑：{setup_exe}（{size_mb:.1f} MB）")
    else:
        print(f"\n[installer] x 安裝檔編譯失敗（結束碼 {code}）。")
        sys.exit(code)


if __name__ == "__main__":
    main()
