; Inno Setup script for Searchery Desktop (Windows). Built by build.ps1:
;   iscc /DAppVersion=1.0.0 /DSourceDir=..\..\build\pyinstaller-dist\Searchery desktop\windows\searchery.iss
; Installs for the current user only, so no administrator rights are needed.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\build\pyinstaller-dist\Searchery"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\dist"
#endif

[Setup]
AppId={{7B0E5A52-3C1D-4F7E-9C2B-5E6A1D8F4B31}
AppName=Searchery
AppVersion={#AppVersion}
AppPublisher=Searchery
AppPublisherURL=https://github.com/automattik-tech/searchery-aiv2
DefaultDirName={localappdata}\Programs\Searchery
DefaultGroupName=Searchery
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=Searchery-Setup-{#AppVersion}
SetupIconFile=searchery.ico
UninstallDisplayIcon={app}\Searchery.exe
UninstallDisplayName=Searchery
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Searchery"; Filename: "{app}\Searchery.exe"
Name: "{autodesktop}\Searchery"; Filename: "{app}\Searchery.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Searchery.exe"; Description: "{cm:LaunchProgram,Searchery}"; Flags: nowait postinstall skipifsilent

[Registry]
; The app's "Open Searchery when I log in" switch writes this value; remove it on uninstall.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "Searchery"; Flags: uninsdeletevalue dontcreatekey

[InstallDelete]
; Clear the previous version's bundle first, so no stale libraries are left behind.
Type: filesandordirs; Name: "{app}\_internal"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
