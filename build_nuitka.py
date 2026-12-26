"""
SC-Viewer Nuitka 自動化編譯腳本
===============================
將 SC-Viewer（FastAPI + pywebview + 靜態前端）以 Nuitka 編譯為
Windows 桌面應用程式。

策略：
- 嚴格採用 Standalone（獨立資料夾）模式，**不使用 Onefile**。
  Onefile 每次啟動會自解壓到 temp，較易觸發 360 / 火絨等防毒誤報，
  且啟動較慢；Standalone 資料夾模式對中國大陸測試環境最友善。

使用方式：
    python build_nuitka.py

前置需求：
    pip install nuitka zstandard

編譯完成後：
    產物位於  dist/run.dist/
    直接把整個 run.dist 資料夾壓成 ZIP 發給測試團隊即可
    （執行檔為 run.dist/run.exe）。

個人資料保護：
    user_config/ 與 .thumb_cache/ 為 exe 首次執行時在旁自動建立的
    使用者資料目錄（不屬於原始碼、Nuitka 也不會複製它們）。但若在
    打包環境執行過 run.exe 測試，產物內會殘留開發者個人設定（root_folder、
    書籤、標籤、縮圖快取）。因此編譯成功後會自動清除這兩個目錄，
    確保發布 ZIP 不含個人資料。
"""

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
ENTRY = "run.py"
OUTPUT_DIR = "dist"

# 執行期在 exe 旁自動建立的個人資料目錄（發布前必須清除，避免洩漏開發者設定）
RUNTIME_DATA_DIRS = ("user_config", ".thumb_cache")


def check_optional_packages() -> list:
    """
    檢查可選依賴是否安裝，回傳可加入命令列的 --include-package / --include-package-data 參數。

    pypdfium2（PDF）、rarfile（RAR/CBR）與 natsort（自然排序）在原始碼中皆為
    try/except 保護的可選依賴：打包環境有裝，產物就支援；沒裝則自動降級跳過。
    """
    extra = []
    optional_specs = (
        ("pypdfium2", "PDF 漫畫閱讀支援", True),
        ("rarfile", "RAR/CBR 壓縮檔（需目標機另有 unrar 命令）", False),
        ("natsort", "檔名自然排序", False),
    )
    for name, desc, include_data in optional_specs:
        if importlib.util.find_spec(name) is None:
            print(f"[build] ! 未安裝 {name}：產物將不支援 {desc}。")
            print(f"[build]   需要支援時請先執行：pip install {name}")
        else:
            # 注意：Nuitka 的 --include-package 僅接受等號形式（--include-package=xxx）
            extra.append(f"--include-package={name}")
            if include_data:
                extra.append(f"--include-package-data={name}")
            # pypdfium2 v4 將 pdfium 原生 DLL 放在獨立套件 pypdfium2_raw 中
            if name == "pypdfium2" and importlib.util.find_spec("pypdfium2_raw") is not None:
                extra.append("--include-package=pypdfium2_raw")
                extra.append("--include-package-data=pypdfium2_raw")
    return extra


def clean_runtime_data(dist_folder: Path) -> None:
    """
    清除產物中執行期產生的個人資料目錄（user_config/ 與 .thumb_cache/）。

    兩者皆由 exe 首次執行時自動建立（settings/bookmarks/tags/scan_cache
    與封面、縮圖快取）。打包環境若曾執行過 run.exe 測試，會殘留開發者
    個人設定而隨發布 ZIP 洩漏，故編譯成功後一律清除。
    """
    removed = []
    for name in RUNTIME_DATA_DIRS:
        target = dist_folder / name
        if target.exists():
            shutil.rmtree(target)
            removed.append(name)
    if removed:
        print(f"[build] 已清除執行期個人資料目錄：{', '.join(removed)}")
    else:
        print("[build] 產物無個人資料殘留（user_config/、.thumb_cache/）")


def build() -> int:
    """組裝並執行 Nuitka 編譯命令，回傳行程結束碼。"""
    args = [
        sys.executable, "-m", "nuitka",

        # --- 輸出模式 ---
        "--standalone",              # 獨立資料夾模式（降低防毒誤報、加快啟動）
        # 注意：絕不加 --onefile（會被防毒誤報、啟動較慢）

        # --- 前端靜態資源與圖示（完整複製整個目錄）---
        "--include-data-dir=frontend=frontend",
        # 排除本地設計草稿（.gitignore 忽略項），不隨發布包散佈
        "--noinclude-data-files=frontend/concept-*.html",
        "--include-data-dir=logo=logo",
        "--include-data-dir=icon=icon",

        # --- 隱藏依賴：uvicorn / fastapi 大量使用動態載入，
        #     不整包納入極易在 exe 啟動時閃退 ---
        "--include-package=uvicorn",
        "--include-package=fastapi",
        "--include-package=starlette",
        "--include-package=anyio",
        "--include-package=PIL",
        # --- pywebview 後端修正 ---
        # 不用 --include-package=webview（會與外掛對 android 等子模組決策衝突）。
        # Nuitka 內建的 pywebview 外掛在 Windows 白名單漏掉 winforms 必需的
        # webview.platforms.win32，導致執行期 `from webview.platforms import win32`
        # 失敗（誤報為「pythonnet cannot be loaded」）。
        # 故停用內建外掛，改用本專案修正版使用者外掛完整取代之。
        "--disable-plugin=pywebview",
        f"--user-plugin={PROJECT_ROOT / 'nuitka_plugins' / 'pywebview_fix.py'}",
        # pywebview 執行期需讀取套件內的 JS 注入腳本（webview/js/*.js）與
        # WebView2 原生 DLL（webview/lib/*.dll），這些是資料檔，須明確打包。
        "--include-package-data=webview",

        # --- tkinter：/api/select-folder 用 tkinter 開原生資料夾對話框 ---
        # 編譯後若未啟用 tk-inter 外掛，Tcl/Tk 執行期資料不會被打包，
        # tk.Tk() 會拋 TclError（找不到 init.tcl），使選資料夾 → 掃描時回 500。
        "--enable-plugin=tk-inter",

        # --- pythonnet：Windows 版 pywebview（winforms/EdgeChromium）後端的核心 ---
        # pywebview 的 winforms 後端 `import clr`，clr 由 pythonnet 透過 clr_loader +
        # cffi 載入原生 DLL 啟動 .NET runtime。這些 DLL / JSON 屬「資料檔」，
        # Nuitka 預設只編譯 .py 而不會複製，導致執行期 "pythonnet cannot be loaded"，
        # 進而退回被排除的 win32 後端而崩潰。以下把 Python 程式與資料檔一併納入。
        "--include-package=pythonnet",
        "--include-package=clr_loader",
        "--include-package=cffi",
        "--include-module=_cffi_backend",
        "--include-module=clr",
        # 關鍵：連同套件內的非 .py 資料檔一起打包
        #   pythonnet/runtime/*.dll + Python.Runtime.deps.json（.NET 組件與設定）
        #   clr_loader/ffi/dlls/amd64/ClrLoader.dll（cffi 載入的原生橋接 DLL）
        "--include-package-data=pythonnet",
        "--include-package-data=clr_loader",
        # 安全網：若仍有平台子模組被外掛排除，將「使用被排除模組」的致命錯誤
        # 降級為一般 ImportError，避免整個應用直接崩潰而無回退機會。
        "--no-deployment-flag=excluded-module-usage",

        # uvicorn 子模組（動態載入，明確保底）
        "--include-module=uvicorn.logging",
        "--include-module=uvicorn.loops.auto",
        "--include-module=uvicorn.loops.asyncio",
        "--include-module=uvicorn.protocols.http.auto",
        "--include-module=uvicorn.protocols.http.h11_impl",
        "--include-module=uvicorn.protocols.websockets.auto",
        "--include-module=uvicorn.protocols.websockets.wsproto_impl",
        "--include-module=uvicorn.lifespan.on",
        "--include-module=uvicorn.lifespan.off",

        # --- 可選依賴（存在才有意義，缺少不影響核心）---
        "--include-package=multipart",   # python-multipart（檔案上傳）
        # pypdfium2 / rarfile / natsort：可選依賴，依打包環境是否安裝動態加入
        *check_optional_packages(),

        # --- 控制台視窗（隱藏黑窗）---
        # disable：啟動時不開啟終端機視窗，執行期日誌改寫入 user_config/logs/app.log
        # （可於應用內「日誌」按鈕或直接開啟檔案檢視）。除錯時可改為 force 或執行 python run.py。
        "--windows-console-mode=disable",

        # --- 輸出位置 ---
        f"--output-dir={OUTPUT_DIR}",

        # --- 其他 ---
        "--assume-yes-for-downloads",    # 自動下載 Nuitka 所需的 C 編譯工具鏈
        "--remove-output",               # 重新編譯前清掉舊的 .build 中介檔
        "--company-name=SC-Viewer",
        "--product-name=SC-Viewer",
        # Nuitka 規定：只要給了 company/product name，就必須一併提供版本號，
        # 否則會 FATAL 中止。版本號須為純數字（不可含 -alpha 等字尾）。
        "--file-version=0.8.0",
        "--product-version=0.8.0",
        # exe 圖示（logo/sclogo.ico 存在時套用）
        "--windows-icon-from-ico=logo/sclogo.ico",

        ENTRY,
    ]

    print("[build] 執行 Nuitka 編譯命令：")
    print("        " + " ".join(args))
    print("[build] 首次編譯會下載工具鏈並耗時數分鐘，請耐心等候……\n")

    result = subprocess.run(args, cwd=str(PROJECT_ROOT))
    return result.returncode


def main() -> None:
    # 前置檢查：Nuitka 是否已安裝
    try:
        import nuitka  # noqa: F401
    except ImportError:
        print("[build] x 尚未安裝 Nuitka，請先執行：pip install nuitka zstandard")
        sys.exit(1)

    # 前置檢查：Windows 版 pywebview 後端需要 pythonnet（匯入名稱為 clr）。
    # 若編譯環境缺少 pythonnet，pywebview 外掛會主動排除 webview.platforms.win32，
    # 導致產物執行時拋 WebViewException（找不到 GUI 後端）。
    if sys.platform == "win32":
        try:
            import clr  # noqa: F401  # pythonnet 提供
        except ImportError:
            print("[build] x 尚未安裝 pythonnet，Windows 版 pywebview 後端無法打包。")
            print("[build]   請先執行：pip install pythonnet")
            sys.exit(1)

    code = build()
    if code == 0:
        dist_folder = PROJECT_ROOT / OUTPUT_DIR / "run.dist"
        # 清除執行期個人資料（若打包環境曾執行過 run.exe 測試）
        clean_runtime_data(dist_folder)
        print("\n[build] OK 編譯成功！")
        print(f"[build] 產物資料夾：{dist_folder}")
        print(f"[build] 執行檔：{dist_folder / 'run.exe'}")
        print("[build] 發布方式：將整個 run.dist 資料夾壓成 ZIP 交給測試團隊。")
        print("[build] 注意：產物不包含任何個人設定，測試者首次執行會自動建立預設設定。")
    else:
        print(f"\n[build] x 編譯失敗（結束碼 {code}），請檢查上方 Nuitka 輸出訊息。")
        sys.exit(code)


if __name__ == "__main__":
    main()
