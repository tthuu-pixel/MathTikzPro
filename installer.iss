#define AppVersion "0.4.3"
#ifndef BuildDir
#define BuildDir "dist\MathTikzPro"
#endif
[Setup]
AppId={{91E88BE1-3690-4C90-A59B-4525E63492FA}
AppName=MathTikzPro
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\MathTikzPro
DefaultGroupName=MathTikzPro
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..
OutputBaseFilename=MathTikzPro-Setup-0.4.3
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=assets\app.ico
UninstallDisplayIcon={app}\_internal\assets\app.ico
[InstallDelete]
; Start from a clean runtime: files left by older builds (ICU DLLs, a stale PIL folder)
; break startup. User data lives in %USERPROFILE%\.mathtikz_pro, not here.
Type: filesandordirs; Name: "{app}\_internal"
[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\MathTikzPro"; Filename: "{app}\MathTikzPro.exe"; IconFilename: "{app}\_internal\assets\app.ico"
Name: "{autodesktop}\MathTikzPro"; Filename: "{app}\MathTikzPro.exe"; IconFilename: "{app}\_internal\assets\app.ico"
