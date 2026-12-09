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
UninstallDisplayName={#AppName}
SetupLogging=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "vbcable"; Description: "VB-Audio Virtual Cable'ı indir ve kur (mikrofon simülasyonu için gerekli; kuruluysa atlanır)"
Name: "desktopicon"; Description: "Masaüstü kısayolu oluştur"

[InstallDelete]
; Drop files of the previous version so nothing stale is left behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\TranscriptSimulator\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "install_vbcable.ps1"; DestDir: "{app}\tools"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\tools\install_vbcable.ps1"""; StatusMsg: "VB-Audio Virtual Cable indiriliyor ve kuruluyor…"; Tasks: vbcable; Flags: runhidden waituntilterminated
; Not skipped in silent mode: after an in-app update the app starts again by itself.
Filename: "{app}\{#AppExe}"; Description: "{#AppName} uygulamasını başlat"; Flags: nowait postinstall

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
; User data (%LOCALAPPDATA%\TranscriptSimulator) and VB-Cable are intentionally kept.
