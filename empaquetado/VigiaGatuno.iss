; Instalador de Windows (Inno Setup 6, gratis). Lo arma empaquetado/armar_release.py después del
; build de PyInstaller: iscc /DVersion=X.Y.Z /DCarpeta=dist\VigiaGatuno /DSalida=dist
;
; - Por usuario, sin permisos de administrador (%LOCALAPPDATA%\Programs\Vigia gatuno).
; - Accesos directos en el escritorio (opcional) y en el menú Inicio, con el ícono del gato.
; - Desinstalar desde Configuración > Aplicaciones. Por defecto NO borra la configuración
;   (%APPDATA%\Vigilancia y las credenciales): pregunta, y sólo si la persona dice que sí
;   corre «VigiaGatuno.exe --borrar-configuracion». En modo silencioso no borra nada.
; - Actualizar = instalar la versión nueva encima: la configuración de la carpeta de datos queda
;   igual. config.yaml viene dentro de la app y se reemplaza: lo que se cambie ahí se pierde
;   (la retención de fotos va en ajustes.yaml, que sí queda).

#ifndef Version
  #error Falta /DVersion=X.Y.Z (lo pasa armar_release.py)
#endif
#ifndef Carpeta
  #define Carpeta "..\dist\VigiaGatuno"
#endif
#ifndef Salida
  #define Salida "..\dist"
#endif

[Setup]
; El AppId identifica la app para actualizar y desinstalar: no cambiarlo nunca.
AppId={{6B0E9F3A-2C5D-4E8B-9A71-3F4D2B8C1E57}
AppName=Vigía gatuno
AppVersion={#Version}
AppVerName=Vigía gatuno {#Version}
AppPublisher=Gurizzo
AppPublisherURL=https://gurizzo.github.io/Portfolio/
AppSupportURL=https://github.com/Gurizzo/Vigia-gatuno
AppUpdatesURL=https://github.com/Gurizzo/Vigia-gatuno/releases
AppCopyright=Gurizzo - licencia MIT
VersionInfoVersion={#Version}
VersionInfoCompany=Gurizzo
VersionInfoDescription=Instalador de Vigía gatuno
VersionInfoProductName=Vigía gatuno
VersionInfoProductVersion={#Version}
PrivilegesRequired=lowest
DefaultDirName={autopf}\Vigia gatuno
DefaultGroupName=Vigía gatuno
DisableProgramGroupPage=yes
LicenseFile={#Carpeta}\LICENSE.txt
OutputDir={#Salida}
OutputBaseFilename=VigiaGatuno-v{#Version}-setup
SetupIconFile=..\vigilancia\recursos\vigia_gatuno.ico
UninstallDisplayIcon={app}\VigiaGatuno.exe
UninstallDisplayName=Vigía gatuno
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Si la app está abierta, la cierra para actualizar (y la vuelve a abrir al terminar).
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "{#Carpeta}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "instalado.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Vigía gatuno"; Filename: "{app}\VigiaGatuno.exe"; IconFilename: "{app}\VigiaGatuno.exe"; AppUserModelID: "Gurizzo.VigiaGatuno"
Name: "{group}\Vigía gatuno - probar con cámara simulada"; Filename: "{app}\VigiaGatuno.exe"; Parameters: "--modulo vigilancia.demo"; IconFilename: "{app}\VigiaGatuno.exe"
Name: "{group}\Desinstalar Vigía gatuno"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Vigía gatuno"; Filename: "{app}\VigiaGatuno.exe"; IconFilename: "{app}\VigiaGatuno.exe"; AppUserModelID: "Gurizzo.VigiaGatuno"; Tasks: escritorio

[Run]
Filename: "{app}\VigiaGatuno.exe"; Description: "Abrir Vigía gatuno"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Resultado: Integer;
begin
  { Antes de borrar los archivos: el ejecutable todavía está para borrar la configuración. }
  if (CurUninstallStep = usUninstall) and not UninstallSilent then
  begin
    if MsgBox('¿Borrar también toda la configuración de Vigía gatuno?' + #13#10#13#10 +
              'Se borran las cámaras, las zonas, los ajustes, las fotos de evidencia y las ' +
              'contraseñas y el token de Telegram que guardó la app en el Administrador de ' +
              'credenciales de Windows.' + #13#10#13#10 +
              'Si elegís No, quedan guardados y una nueva instalación los vuelve a usar.',
              mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      Exec(ExpandConstant('{app}\VigiaGatuno.exe'), '--borrar-configuracion', '',
           SW_HIDE, ewWaitUntilTerminated, Resultado);
    end;
  end;
end;
