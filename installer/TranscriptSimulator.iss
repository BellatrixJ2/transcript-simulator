; Inno Setup script — build with build.ps1 (passes /DAppVersion=x.y.z).
; Per-user install: no admin rights needed, so updates install without a UAC prompt.
; Only the optional VB-Audio Virtual Cable step asks for elevation (once).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "Transcript Simulator"
#define AppExe "TranscriptSimulator.exe"

[Setup]
AppId={{6C1E5B7A-3F2D-4B8E-9A41-7D0C2E9F5A13}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=TranscriptSimulator-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
UninstallDisplayIcon={app}\{#AppExe}
SetupIconFile=..\assets\app.ico
; Tell Explorer to refresh icons when setup finishes, so machines updating from a build with
; the old (PyInstaller default) icon don't keep showing it from the icon cache.
ChangesAssociations=yes
UninstallDisplayName={#AppName}
SetupLogging=yes

; English only, no language prompt. The app's own language can be switched inside the app.
[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "vbcable"; Description: "Download and install VB-Audio Virtual Cable (needed for microphone simulation; skipped if already installed)"
Name: "desktopicon"; Description: "Create a desktop shortcut"

[InstallDelete]
; Drop files of the previous version so nothing stale is left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\TranscriptSimulator\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "install_vbcable.ps1"; DestDir: "{app}\tools"; Flags: ignoreversion

[Icons]
; IconFilename is explicit so Explorer re-reads the icon instead of reusing a cached one.
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; IconFilename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\install_vbcable.ps1"""; StatusMsg: "Downloading and installing VB-Audio Virtual Cable…"; Tasks: vbcable; Flags: runhidden waituntilterminated
; Not skipped in silent mode: after an in-app update the app starts again by itself.
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; Flags: nowait postinstall

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
; User data (%LOCALAPPDATA%\TranscriptSimulator) and VB-Cable are intentionally kept.
