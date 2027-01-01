; =============================================================================
; SC-Viewer Inno Setup 安裝腳本
; =============================================================================
; 前置條件：
;   1. 先執行 `python build_nuitka.py` 產生 `dist/run.dist/`
;      （內含 `SC-Viewer.exe` 與 `SC-Viewer.exe.config`）
;   2. 確認 `installer/languages/` 下已有繁中／簡中翻譯檔（`.isl`）
;
; 編譯方式（擇一）：
;   - python build_installer.py（自動對齊 build_nuitka.py 版本並尋找 ISCC.exe）
;   - iscc installer\SC-Viewer.iss
;
; 產物位置：
;   dist/installer/SC-Viewer-<version>-Setup.exe（不污染 dist/run.dist/）
; =============================================================================

#ifndef MyAppName
  #define MyAppName "SC-Viewer"
#endif
#ifndef MyAppVersion
  #define MyAppVersion "0.9.2"
#endif
#ifndef MyAppPublisher
  #define MyAppPublisher "SC-Viewer"
#endif
#ifndef MyAppURL
  #define MyAppURL "https://github.com/snowc0617/SC-viewer"
#endif
#ifndef MyAppExeName
  #define MyAppExeName "SC-Viewer.exe"
#endif
#ifndef MyAppUserModelID
  #define MyAppUserModelID "SCViewer.Desktop.App"
#endif
#ifndef SourceDistDir
  #define SourceDistDir "..\dist\run.dist"
#endif
#ifndef OutputInstallerDir
  #define OutputInstallerDir "..\dist\installer"
#endif
#ifndef ZhTwIsl
  #define ZhTwIsl "languages\ChineseTraditional.isl"
#endif
#ifndef ZhCnIsl
  #define ZhCnIsl "languages\ChineseSimplified.isl"
#endif

[Setup]
; 固定 GUID（切勿隨版本更改，以確保覆蓋升級與應用程式識別一致）
; 注意：Inno Setup 中字面 '{' 必須寫為 '{{'
AppId={{4BFBE4E9-E6FB-40CD-B760-D42EB3273580}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

; 免管理員權限、免 UAC；預設安裝至使用者可寫入目錄，
; 避免安裝至 Program Files 造成同層 user_config/ 與 .thumb_cache/ 無法寫入
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableDirPage=no
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes

; 僅支援 64 位元 Windows（配合 Nuitka x64 產物）
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; 覆蓋升級時自動偵測並關閉正在執行的 SC-Viewer 行程
CloseApplications=yes
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no

; 圖示與安裝精靈樣式
SetupIconFile=..\logo\sclogo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
WizardStyle=modern
ShowLanguageDialog=yes

; 輸出至 dist/installer/，絕不寫入或污染 dist/run.dist/
OutputDir={#OutputInstallerDir}
OutputBaseFilename={#MyAppName}-{#MyAppVersion}-Setup

; 壓縮選項
Compression=lzma2/normal
SolidCompression=yes

[Languages]
Name: "chinesetraditional"; MessagesFile: "{#ZhTwIsl}"
Name: "chinesesimplified"; MessagesFile: "{#ZhCnIsl}"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
; 解除安裝時詢問是否清除 user_config/ 與 .thumb_cache/（預設選「否」保留資料）
chinesetraditional.UninstallDeleteUserData=是否同時刪除使用者設定與縮圖快取資料（user_config 與 .thumb_cache）？%n%n選擇「否」將保留您的設定、書籤、標籤與自訂封面，供日後重新安裝時延續使用。%n（此操作絕不會刪除您的漫畫檔案。）
chinesesimplified.UninstallDeleteUserData=是否同时删除用户设置与缩略图缓存数据（user_config 与 .thumb_cache）？%n%n选择“否”将保留您的设置、书签、标签与自定义封面，便于日后重新安装时继续使用。%n（此操作绝不会删除您的漫画文件。）
english.UninstallDeleteUserData=Do you also want to delete your user settings and thumbnail cache (user_config and .thumb_cache)?%n%nChoose "No" to keep your settings, bookmarks, tags, and custom covers for future reinstalls.%n(Your manga files will never be deleted.)

; 若使用者手動挑選受系統保護的 Program Files 目錄時提示警告
chinesetraditional.ProgramFilesWarning=您選擇的安裝目錄位於受系統保護的 Program Files 下。%n%nSC-Viewer 會在程式同層建立 user_config 與 .thumb_cache 目錄；安裝於 Program Files 可能因權限不足而無法儲存設定或快取。%n%n建議改用預設目錄（%1）。確定仍要繼續嗎？
chinesesimplified.ProgramFilesWarning=您选择的安装目录位于受系统保护的 Program Files 下。%n%nSC-Viewer 会在程序同级创建 user_config 与 .thumb_cache 目录；安装于 Program Files 可能因权限不足而无法保存设置或缓存。%n%n建议改用默认目录（%1）。确定仍要继续吗？
english.ProgramFilesWarning=The selected folder is inside the protected Program Files directory.%n%nSC-Viewer stores user_config and .thumb_cache alongside the executable, which may fail to write in Program Files without elevated permissions.%n%nUsing the default location (%1) is strongly recommended. Continue anyway?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; 覆蓋升級舊版產物時移除已改名的舊執行檔與組態檔
Type: files; Name: "{app}\run.exe"
Type: files; Name: "{app}\run.exe.config"

[Files]
; 明確納入主執行檔與 .NET 組態檔（若缺漏於編譯階段即中止報錯）
Source: "{#SourceDistDir}\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDistDir}\{#MyAppExeName}.config"; DestDir: "{app}"; Flags: ignoreversion
; 完整保留 dist/run.dist/ 子目錄結構，排除執行期資料目錄與舊版檔名
Source: "{#SourceDistDir}\*"; DestDir: "{app}"; Excludes: "\user_config,\user_config\*,\.thumb_cache,\.thumb_cache\*,\{#MyAppExeName},\{#MyAppExeName}.config,\run.exe,\run.exe.config"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; 開始功能表捷徑（套用與 backend/win32_window.py 一致的 AppUserModelID）
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; AppUserModelID: "{#MyAppUserModelID}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
; 可選桌面捷徑
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; AppUserModelID: "{#MyAppUserModelID}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
function IsUnderDirectory(const TargetPath, BasePath: string): Boolean;
var
  NormTarget, NormBase: string;
begin
  Result := False;
  if (TargetPath = '') or (BasePath = '') then
    Exit;
  NormTarget := AddBackslash(LowerCase(TargetPath));
  NormBase := AddBackslash(LowerCase(BasePath));
  Result := Pos(NormBase, NormTarget) = 1;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  SelectedDir: string;
  DefaultDir: string;
  Pf64, Pf32: string;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and (not WizardSilent) then
  begin
    SelectedDir := WizardDirValue;
    Pf64 := ExpandConstant('{commonpf64}');
    Pf32 := ExpandConstant('{commonpf32}');
    if IsUnderDirectory(SelectedDir, Pf64) or IsUnderDirectory(SelectedDir, Pf32) then
    begin
      DefaultDir := ExpandConstant('{localappdata}\Programs\{#MyAppName}');
      if MsgBox(
           FmtMessage(ExpandConstant('{cm:ProgramFilesWarning}'), [DefaultDir]),
           mbConfirmation,
           MB_YESNO or MB_DEFBUTTON2
         ) <> IDYES then
      begin
        Result := False;
      end;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  UserConfigDir: string;
  ThumbCacheDir: string;
  HasUserData: Boolean;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    UserConfigDir := ExpandConstant('{app}\user_config');
    ThumbCacheDir := ExpandConstant('{app}\.thumb_cache');
    HasUserData := DirExists(UserConfigDir) or DirExists(ThumbCacheDir);

    // 預設保留 user_config/ 與 .thumb_cache/（含自訂封面）；
    // 僅在互動式解除安裝且使用者明確確認「是」時才清除。
    if HasUserData and (not UninstallSilent) then
    begin
      if MsgBox(
           ExpandConstant('{cm:UninstallDeleteUserData}'),
           mbConfirmation,
           MB_YESNO or MB_DEFBUTTON2
         ) = IDYES then
      begin
        if DirExists(UserConfigDir) then
          DelTree(UserConfigDir, True, True, True);
        if DirExists(ThumbCacheDir) then
          DelTree(ThumbCacheDir, True, True, True);
        // 若安裝目錄已清空則一併移除空殼資料夾
        RemoveDir(ExpandConstant('{app}'));
      end;
    end;
  end;
end;
