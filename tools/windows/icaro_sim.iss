; Windows installer of ICARO Sim (Inno Setup 6.3 or later), made by
;   python scripts\package.py installer --system windows --folder dist\ICARO-Sim --out dist
; which passes the defines below to ISCC (docs/SVILUPPO.md "Gli installer").
; Per user, no administrator: ICARO Sim writes in its own folder (build\, logs\, robots\,
; new sketches), so it goes in %LOCALAPPDATA%\Programs\ICARO-Sim, not in Program Files.
; The folder has no spaces (make and the recipes of the sketches).

#ifndef SourceDir
  #error SourceDir (the folder ICARO-Sim made by package.py build) is required
#endif
#ifndef AppVersion
  #define AppVersion "dev"
#endif
#ifndef NumVersion
  #define NumVersion "0.0.0.0"
#endif
#ifndef OutputDir
  #define OutputDir "."
#endif
#ifndef OutputBase
  #define OutputBase "ICARO-Sim-setup"
#endif

[Setup]
; The same AppId in every version: a new installer updates the one already there.
AppId={{CC5C2F7A-6606-4670-B322-585DDDDBD36B}
AppName=ICARO Sim
AppVersion={#AppVersion}
AppVerName=ICARO Sim {#AppVersion}
AppPublisher=Team IKARO, laboratorio I.C.A.RO
VersionInfoVersion={#NumVersion}
PrivilegesRequired=lowest
DefaultDirName={autopf}\ICARO-Sim
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
OutputDir={#OutputDir}
OutputBaseFilename={#OutputBase}
UninstallDisplayName=ICARO Sim

[Languages]
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Webots and Python of an older version go away whole; the files of the team stay.
Type: filesandordirs; Name: "{app}\webots"
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\ICARO Sim"; Filename: "{app}\ICARO Sim.cmd"; WorkingDir: "{app}"
Name: "{autodesktop}\ICARO Sim"; Filename: "{app}\ICARO Sim.cmd"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\ICARO Sim.cmd"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,ICARO Sim}"; Flags: postinstall nowait skipifsilent shellexec

[UninstallDelete]
; What the app compiled, and Webots and Python whole (with what they wrote there after the
; installation). Robots, logs and sketches of the team stay in the folder.
Type: filesandordirs; Name: "{app}\build"
Type: filesandordirs; Name: "{app}\webots"
Type: filesandordirs; Name: "{app}\python"
