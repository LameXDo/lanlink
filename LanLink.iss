#define AppName "LanLink"
#define AppVersion "0.1.1"
#define AppExe "LanLink.exe"

[Setup]
AppId={{8E840D09-0FA4-4B5B-BF7C-B9EB536C58C1}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=LanLink contributors
AppPublisherURL=https://github.com/LameXDo/lanlink
AppSupportURL=https://github.com/LameXDo/lanlink/issues
DefaultDirName={localappdata}\Programs\LanLink
DefaultGroupName=LanLink
PrivilegesRequired=lowest
OutputDir=.
OutputBaseFilename=LanLink-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
UninstallDisplayIcon={app}\{#AppExe}
CloseApplications=yes
VersionInfoVersion=0.1.1.0
LicenseFile=LICENSE

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts"; Flags: unchecked

[Files]
Source: "LanLink.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "INSTALL.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\LanLink"; Filename: "{app}\{#AppExe}"
Name: "{userdesktop}\LanLink"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Open LanLink"; Flags: nowait postinstall skipifsilent
