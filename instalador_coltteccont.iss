; Instalador opcional con Inno Setup 6 (https://jrsoftware.org/isinfo.php)
; 1) Genere primero dist\COLTTECCONT.exe con build_exe.bat
; 2) Abra este archivo en Inno Setup y pulse Build > Compile
[Setup]
AppName=COLTTECCONT
AppVersion=3.1.0
DefaultDirName={autopf}\COLTTECCONT
DefaultGroupName=COLTTECCONT
OutputDir=instalador
OutputBaseFilename=COLTTECCONT_Setup_3.1.0
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Files]
Source: "dist\COLTTECCONT.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\COLTTECCONT"; Filename: "{app}\COLTTECCONT.exe"
Name: "{autodesktop}\COLTTECCONT"; Filename: "{app}\COLTTECCONT.exe"; Tasks: escritorio

[Tasks]
Name: "escritorio"; Description: "Crear acceso directo en el escritorio"
