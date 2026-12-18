; BabelBuddy Windows installer (Inno Setup 6).
; Built automatically by .github/workflows/build-installer.yml - you don't need to run this yourself.
; Installs per-user (no admin prompt) into %LOCALAPPDATA%\Programs\BabelBuddy.

#define AppName "BabelBuddy"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8F3C2A51-6B7D-4E9A-9C1B-2D5E7F8A0B3C}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=BabelBuddy contributors
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=BabelBuddy-Setup-{#AppVersion}
SetupIconFile=..\babelbuddy.ico
UninstallDisplayIcon={app}\app\babelbuddy.ico
UninstallDisplayName={#AppName}
LicenseFile=..\LICENSE
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
; Windows 10 or 11, 64-bit
MinVersion=10.0
; The wizard's "needs at least X GB" also counts the AI models downloaded on first start (~1 GB)
ExtraDiskSpaceRequired=1073741824

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Updates start from a clean copy of the private Python, so library versions can never get mixed up.
; (If you use AI voices / My voice, click "Install add-on" again after updating - it reuses pip's download cache.)
Type: filesandordirs; Name: "{app}\python"

[Files]
; A private copy of the official, signed Python with BabelBuddy's libraries already installed
Source: "..\build\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\babelbuddy.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\babelbuddy.ico"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\babelbuddy.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\app\babelbuddy.ico"; Comment: "Offline voice translator for games and voice chat"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\babelbuddy.py"""; WorkingDir: "{app}\app"; IconFilename: "{app}\app\babelbuddy.ico"; Tasks: desktopicon

[Run]
Filename: "https://vb-audio.com/Cable/"; Description: "Open the VB-Cable download page (needed so others can hear your translated voice)"; Flags: postinstall shellexec skipifsilent unchecked
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\app\babelbuddy.py"""; WorkingDir: "{app}\app"; Description: "Launch BabelBuddy"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; The 'My voice' add-on installs extra packages into the private Python after setup
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app\__pycache__"
; Your personal files and AI models are removed only if you say Yes when uninstalling (see [Code]).

[Code]
// Uninstalling: offer to remove everything BabelBuddy put on this PC, so nothing is left behind.
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
  begin
    if MsgBox('Also remove your BabelBuddy settings, voice sample and downloaded AI models?' + #13#10 + #13#10 +
              'Yes: remove everything (frees all the space BabelBuddy used).' + #13#10 +
              'No: keep them for a future reinstall.', mbConfirmation, MB_YESNO) = IDYES then
    begin
      DelTree(ExpandConstant('{userappdata}\BabelBuddy'), True, True, True);
      DelTree(ExpandConstant('{localappdata}\BabelBuddy'), True, True, True);
    end;
  end;
end;

