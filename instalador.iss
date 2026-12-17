; Compilado por gerar_exe.py. Instala só para o usuário atual, sem pedir senha de administrador.
[Setup]
AppId={{6B0C4C0E-3C0B-4D0E-9C55-2F7A41D8E1B7}
AppName=Conversor de Processos
AppVersion=1.0
DefaultDirName={autopf}\Conversor de Processos
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
OutputDir=dist
OutputBaseFilename=Instalar Conversor de Processos
UninstallDisplayIcon={app}\Conversor de Processos.exe

[Languages]
Name: "br"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "_build\app\Conversor de Processos\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "_build\codigo-fonte.zip"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENCA.txt"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Conversor de Processos"; Filename: "{app}\Conversor de Processos.exe"
Name: "{autodesktop}\Conversor de Processos"; Filename: "{app}\Conversor de Processos.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Conversor de Processos.exe"; Description: "{cm:LaunchProgram,Conversor de Processos}"; Flags: nowait postinstall skipifsilent
