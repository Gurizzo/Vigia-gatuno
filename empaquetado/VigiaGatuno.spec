# PyInstaller: ejecutable de Windows en una carpeta (onedir), sin consola.
# Se usa desde empaquetado/armar_release.py, que además arma el .zip.
from pathlib import Path

import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                 StringTable, VarFileInfo, VarStruct, VSVersionInfo)

RAIZ = Path(SPECPATH).parent
sys.path.insert(0, str(RAIZ))
from vigilancia.version import AUTOR, NOMBRE_APP, URL_REPO, VERSION  # noqa: E402

# Propiedades del .exe (clic derecho > Propiedades > Detalles): versión, nombre y autor.
numeros = tuple(int(n) for n in VERSION.split(".")) + (0,)
PROPIEDADES = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numeros, prodvers=numeros),
    kids=[StringFileInfo([StringTable("0C0A04B0", [   # español, Unicode
        StringStruct("CompanyName", AUTOR),
        StringStruct("FileDescription", NOMBRE_APP),
        StringStruct("FileVersion", VERSION),
        StringStruct("InternalName", "VigiaGatuno"),
        StringStruct("LegalCopyright", f"{AUTOR} - licencia MIT - {URL_REPO}"),
        StringStruct("OriginalFilename", "VigiaGatuno.exe"),
        StringStruct("ProductName", NOMBRE_APP),
        StringStruct("ProductVersion", VERSION)])]),
          VarFileInfo([VarStruct("Translation", [0x0C0A, 1200])])])

datos = [
    (str(RAIZ / "config.yaml"), "."),
    (str(RAIZ / "modelos" / "yolox_m.onnx"), "modelos"),
    # YOLOX-S: lo usa la demo (tiempo real) y es el respaldo (ver modelos/LEEME.md).
    (str(RAIZ / "modelos" / "yolox_s.onnx"), "modelos"),
    (str(RAIZ / "vigilancia" / "recursos" / "gato_cc0.png"), "vigilancia/recursos"),
    (str(RAIZ / "vigilancia" / "recursos" / "gato_autor.png"), "vigilancia/recursos"),
    (str(RAIZ / "vigilancia" / "recursos" / "logo.png"), "vigilancia/recursos"),
    (str(RAIZ / "vigilancia" / "recursos" / "vigia_gatuno.ico"), "vigilancia/recursos"),
    *collect_data_files("tzdata"),
]

a = Analysis(
    [str(RAIZ / "lanzador.py")],
    pathex=[str(RAIZ)],
    datas=datos,
    hiddenimports=collect_submodules("vigilancia") + collect_submodules("keyring.backends"),
    excludes=["pytest", "_pytest", "PyInstaller"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="VigiaGatuno", console=False,
          upx=False, icon=str(RAIZ / "vigilancia" / "recursos" / "vigia_gatuno.ico"),
          version=PROPIEDADES)
coleccion = COLLECT(exe, a.binaries, a.datas, name="VigiaGatuno", upx=False)
