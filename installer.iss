[Setup]
AppId={{8F4E2C1A-9B3D-4E7A-A1C5-6D2F8E9B0412}}
AppName=ByteFit
AppVersion=1.0.1
AppPublisher=EyroxDZN
AppPublisherURL=https://github.com/EyroxDZN/ByteFit
DefaultDirName={autopf}\ByteFit
DefaultGroupName=ByteFit
AllowNoIcons=yes
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\ByteFit.exe
OutputDir=dist
OutputBaseFilename=ByteFit_1.0.1_x64-setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\ByteFit.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\ByteFit"; Filename: "{app}\ByteFit.exe"
Name: "{autodesktop}\ByteFit"; Filename: "{app}\ByteFit.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ByteFit.exe"; Description: "{cm:LaunchProgram,ByteFit}"; Flags: nowait postinstall skipifsilent
