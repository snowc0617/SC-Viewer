---
name: sc-viewer-release-packaging
description: >-
  End-to-end Windows release packaging workflow for SC-Viewer: Nuitka standalone
  compilation (SC-Viewer.exe + SC-Viewer.exe.config), optional portable ZIP, and
  Inno Setup 6 non-admin installer (dist/installer/SC-Viewer-<version>-Setup.exe).
  Use when the user asks to package, build, bump release version for distribution,
  update the installer script or translations, or troubleshoot Windows build/Setup.exe
  packaging errors in this repository.
---

# SC-Viewer Windows 打包與安裝檔發佈流程

將 SC-Viewer 打包為 Windows 獨立資料夾（Nuitka Standalone）與免管理員 Inno Setup 安裝檔（`Setup.exe`）的標準作業程序。

## 相關檔案

- [build_nuitka.py](../../../build_nuitka.py) — Nuitka 編譯腳本（單一版本來源 `APP_VERSION`、產出 `SC-Viewer.exe` 與 `SC-Viewer.exe.config`）
- [build_installer.py](../../../build_installer.py) — Inno Setup 建置包裝腳本（自動對齊 `build_nuitka.py` 版本與偵測 `ISCC.exe`）
- [installer/SC-Viewer.iss](../../../installer/SC-Viewer.iss) — Inno Setup 6 安裝腳本（UTF-8 with BOM）
- [installer/languages/ChineseTraditional.isl](../../../installer/languages/ChineseTraditional.isl) — 繁體中文精靈語言檔（對齊 Inno Setup 6.5.0+）
- [installer/languages/ChineseSimplified.isl](../../../installer/languages/ChineseSimplified.isl) — 簡體中文精靈語言檔（對齊 Inno Setup 6.5.0+）

---

## 步驟一：版本與設定對齊（若有升版）

1. **同步版本號**：
   - `build_nuitka.py`：`APP_VERSION` 必須為純數字 `X.Y.Z`（例如 `0.8.0`，Nuitka 禁止 `-beta` / `-alpha` 字尾）。
   - `installer/SC-Viewer.iss`：`#define MyAppVersion` 預設值與 `APP_VERSION` 保持一致（供直接執行 `iscc` 時使用；`build_installer.py` 另會以 `/DMyAppVersion=` 注入）。
   - `backend/main.py`：FastAPI `version`（可含 `-beta` / `-alpha`）。
   - 同步更新 `AGENTS.md`、`docs/01-overview.md`、`docs/changelog.md`。
2. **不可變的關鍵識別碼**：
   - `installer/SC-Viewer.iss` 的 `AppId={{4BFBE4E9-E6FB-40CD-B760-D42EB3273580}` **嚴禁變更**，否則無法覆蓋升級舊版。
   - `[Icons]` 的 `AppUserModelID` 必須維持 `"SCViewer.Desktop.App"`，與 `backend/win32_window.py` 的 `APP_USER_MODEL_ID` 一致，避免工作列釘選出現重複圖示。
3. **圖示檢查**：確認 `logo/sclogo.ico` 存在（應為 16–256px 多解析度圖示）。

---

## 步驟二：編譯 Nuitka Standalone 產物

```powershell
python build_nuitka.py
```

### 注意事項

- **一律採用 `--standalone`，禁止 `--onefile`**（避免防毒誤報與啟動自解壓延遲）。
- **沙盒快取問題**：若在沙盒中執行遇到 Nuitka 嘗試下載 `depends22_x64.zip` 失敗（因沙盒隔離 `%LOCALAPPDATA%`，讀不到本機 Nuitka 快取），改以 `BypassSandbox: true` 重新執行 `python build_nuitka.py`。
- **編譯完成自動動作**：腳本會自動執行：
  1. `clean_legacy_artifacts()`：移除殘留的舊版 `run.exe` / `run.exe.config`。
  2. `write_dotnet_config()`：寫入 `dist/run.dist/SC-Viewer.exe.config`（`<loadFromRemoteSources enabled="true" />`，避免 `clr_loader` 載入 `Python.Runtime.dll` 失敗）。
  3. `clean_runtime_data()`：清除 `dist/run.dist/user_config/` 與 `dist/run.dist/.thumb_cache/`，避免洩漏個人資料。

---

## 步驟三：編譯 Inno Setup 安裝檔

### 前置確認

若本機尚未安裝 Inno Setup 6（`ISCC.exe`），先透過 `winget` 安裝（需網路與 `BypassSandbox: true`）：

```powershell
winget install --id JRSoftware.InnoSetup -e --accept-package-agreements --accept-source-agreements
```

### 執行建置

```powershell
python build_installer.py
```

- 預設於沙盒內即可完成編譯；`build_installer.py` 會自動偵測 `ISCC.exe`（含 `PATH`、`Program Files (x86)`、`Program Files` 與 `%LOCALAPPDATA%\Programs\Inno Setup 6`），並驗證 `dist/run.dist/SC-Viewer.exe` 與 `SC-Viewer.exe.config` 皆存在。
- 產物輸出至 `dist/installer/SC-Viewer-<version>-Setup.exe`，絕不寫入或污染 `dist/run.dist/`。

### 修改 `.iss` 或 `.isl` 時的強制規範

1. **編碼必為 UTF-8 with BOM + CRLF**：修改 `installer/SC-Viewer.iss` 或 `installer/languages/*.isl` 後，務必確保檔案前 3 個位元組為 `EF BB BF`，否則 Inno Setup 會以 ANSI 解讀造成中文亂碼：
   ```powershell
   python -c "from pathlib import Path; p = Path('installer/SC-Viewer.iss'); t = p.read_text(encoding='utf-8-sig'); p.write_bytes(b'\xef\xbb\xbf' + t.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-8'))"
   ```
2. **權限與安裝路徑不可變更**：維持 `PrivilegesRequired=lowest`、`DefaultDirName={localappdata}\Programs\{#MyAppName}` 與 `DisableDirPage=no`；不可預設裝至 `Program Files`（同層 `user_config/` 與 `.thumb_cache/` 需要寫入權限）。
3. **保留使用者資料**：`[Files]` 必須排除 `\user_config` 與 `\.thumb_cache`；解除安裝時於 `usPostUninstall` 預設保留兩者（因 `user_config/custom_covers.json` 指向 `.thumb_cache/custom_covers/`），僅在非靜默且使用者主動點「是」時才刪除。
4. **翻譯鍵對齊**：升級 Inno Setup 版本後，若編譯出現語言鍵警告，將 `installer/languages/*.isl` 與 Inno Setup 安裝目錄的 `Default.isl` 比對，確保 0 缺漏、0 多餘鍵。

---

## 步驟四（可選）：封裝免安裝 ZIP

若本次發佈同時需要免安裝 ZIP，確認 `dist/run.dist/` 無 `user_config/` 與 `.thumb_cache/` 後，將 `dist/run.dist/*` 壓縮至 `dist/SC-Viewer-<version>-portable.zip`（勿將 ZIP 放進 `dist/run.dist/`）。

---

## 步驟五：產物驗證檢查清單

編譯完成後依序執行以下驗證：

1. **檢查壓縮與產物完整性**：
   - `dist/installer/SC-Viewer-<version>-Setup.exe` 存在且大小合理（約 30–45 MB）。
   - `ISCC` 輸出日誌中：`SC-Viewer.exe` 與 `SC-Viewer.exe.config` 各出現 **1 次**；**不含** `user_config`、`.thumb_cache`、`run.exe`；包含 `frontend/index.html`、`logo/sclogo.ico`、`Python.Runtime.dll`。
   - `dist/run.dist/` 未混入 `Setup.exe`、`user_config/` 或 `.thumb_cache/`。
2. **檢查 PE 版本與免 UAC 清單**：
   ```powershell
   (Get-Item dist\installer\SC-Viewer-*-Setup.exe).VersionInfo | Select-Object ProductName, ProductVersion, FileVersion
   ```
   並確認清單內為 `requestedExecutionLevel level="asInvoker"`（無 UAC 提權）。
3. **語法與單元測試**：
   ```powershell
   python -m py_compile build_nuitka.py build_installer.py
   python -m pytest tests/ -q
   ```

---

## 常見坑點排查

### 本機雙擊 `dist/installer/SC-Viewer-*-Setup.exe` 報 `錯誤 5：存取被拒`（`AppData\Local\Temp\is-*.tmp`）

- **原因**：沙盒工作區資料夾帶有 Windows `Mandatory Label\Low Mandatory Level:(I)(NW)`，直接雙擊資料夾內的 `.exe` 會以低完整性啟動，無法寫入一般權限（Medium）的 `%TEMP%`。
- **注意**：**切勿**修改整個工作區資料夾的 ACL／完整性等級；從 GitHub Releases 下載的使用者不受影響。
- **本機測試解法（擇一）**：
  1. 將 `Setup.exe` **複製**（非同磁碟剪下）到桌面或「下載」資料夾後雙擊執行。
  2. 由使用者在一般終端機針對單一安裝檔執行：
     ```powershell
     icacls dist\installer\SC-Viewer-<version>-Setup.exe /setintegritylevel Medium
     ```
