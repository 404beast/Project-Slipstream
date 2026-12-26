; Project Slipstream setup (Inno Setup 6).
;   iscc /DAppVersion=0.1.0 packaging\installer\slipstream.iss
; Packs out\installer\app, made by scripts\release\stage_installer.py: the
; launcher, the port's source and the runtime. No game files, and no built
; game: gt6.exe holds code converted from the disc, so each player builds it.
#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z
#endif
#define Root "..\.."

[Setup]
AppId={{6B0E0C0A-6A1D-4E0B-9C57-2D1B8E5F7A36}
AppName=Project Slipstream
AppVersion={#AppVersion}
AppPublisher=Project Slipstream contributors
AppPublisherURL=https://github.com/404beast/Project-Slipstream
AppSupportURL=https://github.com/404beast/Project-Slipstream/issues
VersionInfoVersion={#AppVersion}
; Per user: the launcher and the build write in this folder.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Project Slipstream
DisableDirPage=no
DisableProgramGroupPage=yes
DefaultGroupName=Project Slipstream
UninstallDisplayIcon={app}\slipstream-launcher.exe
SetupIconFile={#Root}\assets\branding\slipstream.ico
LicenseFile={#Root}\LICENSE
InfoBeforeFile=before-install.txt
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
OutputDir={#Root}\out\installer
OutputBaseFilename=Project-Slipstream-Setup-{#AppVersion}

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; Flags: unchecked

[InstallDelete]
; An update must not leave old scripts or sources behind. These hold only installed files.
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\scripts"
Type: filesandordirs; Name: "{app}\server"
Type: filesandordirs; Name: "{app}\src"
; Build from scratch after an update: the compiler goes by file dates, and an
; update's files can be older than the last build.
Type: filesandordirs; Name: "{app}\build"
Type: filesandordirs; Name: "{app}\generated"

[Files]
Source: "{#Root}\out\installer\app\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\Project Slipstream"; Filename: "{app}\slipstream-launcher.exe"; WorkingDir: "{app}"
Name: "{group}\Build the game"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\player\build_game.ps1"""; WorkingDir: "{app}"; IconFilename: "{app}\slipstream-launcher.exe"
Name: "{group}\Host an online server"; Filename: "{app}\server\host.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\slipstream-launcher.exe"
Name: "{autodesktop}\Project Slipstream"; Filename: "{app}\slipstream-launcher.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\slipstream-launcher.exe"; Description: "Open the launcher and set up your game"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Made by the build; can always be made again. input\, gamedata\ (saves),
; server_data\, the settings file and the key of the online name stay unless the player says otherwise below.
Type: filesandordirs; Name: "{app}\build"
Type: filesandordirs; Name: "{app}\generated"
Type: filesandordirs; Name: "{app}\analysis"
Type: filesandordirs; Name: "{app}\third_party"
Type: filesandordirs; Name: "{app}\build-tools"
Type: filesandordirs; Name: "{app}\shadercache"
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\scripts"
Type: filesandordirs; Name: "{app}\server"
Type: filesandordirs; Name: "{app}\src"
Type: dirifempty; Name: "{app}"

[Code]
procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if (Step = usPostUninstall) and DirExists(ExpandConstant('{app}')) then
    if SuppressibleMsgBox('Also delete your saves, settings, online name and the installed copy of your game data?' + #13#10 + #13#10 +
        'Your own disc files elsewhere are not touched. Choose No to keep them in:' + #13#10 + ExpandConstant('{app}'),
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
    begin
      DelTree(ExpandConstant('{app}\gamedata'), True, True, True);
      DelTree(ExpandConstant('{app}\input'), True, True, True);
      DelTree(ExpandConstant('{app}\logs'), True, True, True);
      DelTree(ExpandConstant('{app}\server_data'), True, True, True);
      DeleteFile(ExpandConstant('{app}\gt6_settings.toml'));
      DeleteFile(ExpandConstant('{app}\player_key.txt'));
      RemoveDir(ExpandConstant('{app}'));
    end;
end;
