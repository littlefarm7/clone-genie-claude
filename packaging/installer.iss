; Instalador do Windows (Inno Setup 6). O build do GitHub Actions roda: iscc packaging\installer.iss
#define AppName "Genie Dark"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8C4C8E7E-5D0A-4B7E-9E2B-6A1F0C3D9A11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Genie Dark
DefaultDirName={localappdata}\Programs\GenieDark
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=GenieDark-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\GenieDark.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\GenieDark\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\GenieDark.exe"
Name: "{group}\Desinstalar {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\GenieDark.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\GenieDark.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
