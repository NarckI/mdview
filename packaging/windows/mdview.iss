; Inno Setup script for the Windows installer. Built by .github/workflows/release.yml from the
; PyInstaller output in dist\mdview:  ISCC /DMyVersion=1.2.3 packaging\windows\mdview.iss
#ifndef MyVersion
  #define MyVersion "0.0.0"
#endif

[Setup]
AppId={{8C4E3B1A-6F2D-4C7B-9A51-3D0E5B7F2A61}
AppName=mdview
AppVersion={#MyVersion}
AppVerName=mdview {#MyVersion}
AppPublisherURL=https://github.com/NarckI/mdview
AppUpdatesURL=https://github.com/NarckI/mdview/releases
DefaultDirName={autopf}\mdview
DefaultGroupName=mdview
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\mdview.exe
OutputDir=..\..\dist-installer
OutputBaseFilename=mdview-{#MyVersion}-windows-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; installs for the current user without admin rights; the dialog offers all users too
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ChangesAssociations=yes
CloseApplications=yes

[Tasks]
Name: "assoc"; Description: "Open Markdown files (.md, .markdown) with mdview"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "..\..\dist\mdview\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; a new version replaces the old bundle completely
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\mdview"; Filename: "{app}\mdview.exe"
Name: "{autodesktop}\mdview"; Filename: "{app}\mdview.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\mdview.markdown"; ValueType: string; ValueName: ""; ValueData: "Markdown document"; Flags: uninsdeletekey; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\mdview.markdown\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\mdview.exe,0"; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\mdview.markdown\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\mdview.exe"" ""%1"""; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.md\OpenWithProgids"; ValueType: string; ValueName: "mdview.markdown"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\.markdown\OpenWithProgids"; ValueType: string; ValueName: "mdview.markdown"; ValueData: ""; Flags: uninsdeletevalue; Tasks: assoc
Root: HKA; Subkey: "Software\Classes\Applications\mdview.exe\SupportedTypes"; ValueType: string; ValueName: ".md"; ValueData: ""; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\Applications\mdview.exe\SupportedTypes"; ValueType: string; ValueName: ".markdown"; ValueData: ""

[Run]
Filename: "{app}\mdview.exe"; Description: "{cm:LaunchProgram,mdview}"; Flags: nowait postinstall skipifsilent
; "Download and install" in the app runs this installer with /SILENT /relaunch=1: start mdview again afterwards
Filename: "{app}\mdview.exe"; Flags: nowait runasoriginaluser; Check: Relaunch

[Code]
function Relaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:relaunch|0}') = '1');
end;
