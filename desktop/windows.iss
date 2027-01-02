[Setup]
AppId=io.github.shiva-shanmugam.adv-detection
AppName=Adv Detection
AppVersion=3.0.0
DefaultDirName={localappdata}\Programs\Adv Detection
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=..\dist
OutputBaseFilename=Adv-Detection-x64
Compression=lzma2
SolidCompression=yes
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\adv-detection.exe

[Files]
Source: "..\build\native\adv-detection\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\Adv Detection"; Filename: "{app}\adv-detection.exe"
