; Heusk installer (built by GitHub Actions). Per-user install, no administrator rights.
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6F0C3B1E-4E7B-4C8D-9A51-2D8E7C1F4A90}
AppName=Heusk
AppVersion={#AppVersion}
AppPublisher=Heusk
DefaultDirName={localappdata}\Programs\Heusk
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
WizardStyle=modern
SetupIconFile=..\assets\heusk.ico
UninstallDisplayIcon={app}\Heusk.exe
OutputDir=..\dist
OutputBaseFilename=Heusk-Setup-{#AppVersion}
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: files; Name: "{app}\pending.json"
Type: files; Name: "{app}\previous.txt"

[Files]
Source: "..\dist\Heusk.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\HeuskUpdater.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\current.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\HeuskCore\*"; DestDir: "{app}\app\{#AppVersion}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Heusk"; Filename: "{app}\Heusk.exe"
Name: "{userdesktop}\Heusk"; Filename: "{app}\Heusk.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Heusk.exe"; Description: "Start Heusk"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Heusk');
    if MsgBox('Also delete your Heusk settings, logs and voice data?', mbConfirmation, MB_YESNO) = IDYES then
    begin
      DelTree(ExpandConstant('{userappdata}\Heusk'), True, True, True);
      DelTree(ExpandConstant('{localappdata}\Heusk'), True, True, True);
    end;
  end;
end;
