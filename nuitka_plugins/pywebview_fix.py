"""
Nuitka 使用者外掛：修正 pywebview 在 Windows 遺漏 webview.platforms.win32
========================================================================
Nuitka 內建的 PywebViewPlugin（標準外掛）在 Windows 平台的白名單中
只允許 winforms / edgechromium / edgehtml / mshtml / cef，卻**漏掉**了
winforms 後端必需的輔助模組 `webview.platforms.win32`。

結果：內建外掛對 win32 回傳「排除」決策，導致 winforms.py 第 22 行
`from webview.platforms import win32` 在編譯後的 exe 找不到該模組而崩潰
（表象為誤導性的「pythonnet cannot be loaded」）。

修正方式：
- 以 `--disable-plugin=pywebview` 停用內建外掛（避免兩個外掛對同一模組
  做出衝突決策而 FATAL），
- 再用 `--user-plugin` 載入本外掛完整取代其邏輯，並把 win32 補進白名單。
"""

from nuitka.plugins.PluginBase import NuitkaPluginBase
from nuitka.utils.Utils import getOS, isMacOS, isWin32Windows


class NuitkaPluginPywebviewFix(NuitkaPluginBase):
    """取代內建 pywebview 外掛，補齊 Windows 缺漏的 win32 輔助模組。"""

    plugin_name = "pywebview-fix"
    plugin_desc = "修正 pywebview 於 Windows 遺漏 webview.platforms.win32 的問題。"
    plugin_category = "package-support"

    def onModuleEncounter(
        self, using_module_name, module_name, module_filename, module_kind
    ):
        # 僅針對 webview.platforms.* 底下的模組做取捨決策
        if not module_name.isBelowNamespace("webview.platforms"):
            return None

        if isWin32Windows():
            keep = module_name in (
                "webview.platforms.winforms",
                "webview.platforms.edgechromium",
                "webview.platforms.edgehtml",
                "webview.platforms.mshtml",
                "webview.platforms.cef",
                # ↓↓↓ 內建外掛漏掉、但 winforms 後端 import 必需的輔助模組
                "webview.platforms.win32",
            )
            return keep, "pywebview Windows 後端（含 win32 輔助模組）"

        if isMacOS():
            return (
                module_name == "webview.platforms.cocoa",
                "pywebview 於 %s 的後端" % getOS(),
            )

        # 其餘（Linux 等）採 GTK
        return (
            module_name == "webview.platforms.gtk",
            "pywebview 於 %s 的後端" % getOS(),
        )
