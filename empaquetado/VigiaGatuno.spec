# PyInstaller: ejecutable de Windows en una carpeta (onedir), sin consola.
# Se usa desde empaquetado/armar_release.py, que además arma el .zip.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

RAIZ = Path(SPECPATH).parent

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
          upx=False, icon=str(RAIZ / "vigilancia" / "recursos" / "vigia_gatuno.ico"))
coleccion = COLLECT(exe, a.binaries, a.datas, name="VigiaGatuno", upx=False)
