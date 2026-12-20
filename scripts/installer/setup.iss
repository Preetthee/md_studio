; Inno Setup script for the MD Studio installer.
;
; Built by .github\workflows\release.yml (iscc is preinstalled on GitHub
; windows runners). To build locally after scripts\build_exe.ps1:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" scripts\installer\setup.iss
;
; The application version is passed in by the release workflow:
;   iscc /DMyAppVersion=1.0.0 scripts\installer\setup.iss
; (defaults to 1.0.0 for local runs)

#define MyAppName "MD Studio"
#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif
#define MyAppExeName "MD Studio.exe"
#define MyRepoUrl "https://github.com/Preetthee/md_studio"

[Setup]
AppId={{8F4A9C2E-6D13-4B7A-9E58-2C7D1A6B4F90}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Preetthee
AppPublisherURL={#MyRepoUrl}
AppSupportURL={#MyRepoUrl}
AppUpdatesURL={#MyRepoUrl}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist
OutputBaseFilename=MD-Studio-Setup-{#MyAppVersion}
SetupIconFile=..\..\assets\icons\logo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\..\dist\MD Studio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent