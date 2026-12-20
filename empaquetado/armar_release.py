"""Arma el .zip del Release para Windows: ejecutable autocontenido (no hace falta Python).

  .venv\\Scripts\\python -m pip install -r empaquetado\\requirements.txt
  .venv\\Scripts\\python empaquetado\\armar_release.py

La versión sale de vigilancia/version.py (la misma que muestra la app). Deja
dist\\VigiaGatuno-v<versión>-win64.zip (portable) y, si está Inno Setup 6 (gratis:
`winget install JRSoftware.InnoSetup`), dist\\VigiaGatuno-v<versión>-setup.exe (instalador,
empaquetado/VigiaGatuno.iss). No mete nada del usuario: ni %APPDATA%, ni .env,
ni capturas; sólo el código, config.yaml, el modelo YOLOX, las fotos de gato de la demo y el logo.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from vigilancia.version import VERSION  # noqa: E402 - un solo lugar para la versión
# El de config.yaml (YOLOX-M) y el liviano (YOLOX-S: demo y respaldo). Ver modelos/LEEME.md.
MODELOS = {
    RAIZ / "modelos" / "yolox_m.onnx": "21ff6cfdeb53b013bac2249599e55f00bff3cfdfdab37ed7a4620818c1d15b3f",
    RAIZ / "modelos" / "yolox_s.onnx": "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063",
}
PAQUETES = ["opencv-python", "numpy", "PyYAML", "python-dotenv", "requests", "certifi", "tzdata",
            "keyring"]
NOMBRE_LICENCIA = re.compile(r"(licen[cs]e|copying|notice|authors)", re.I)

BAT_DEMO = """@echo off
rem Abre el modo demo: 2 camaras simuladas, sin camaras reales ni Telegram.
start "" "%~dp0VigiaGatuno.exe" --modulo vigilancia.demo
"""

LEEME = """Vigía gatuno {version} - Windows de 64 bits
=========================================

Avisa por Telegram cuando el gato sale del patio, mirando las cámaras IP de la red local
(todas a la vez).
La detección corre en la PC (YOLOX + OpenCV); no se manda ninguna imagen a internet salvo
la foto del aviso a tu propio bot de Telegram.

PROBARLA SIN CÁMARA
  Doble clic en "Probar con camara simulada.bat" (o, en la ventana, el botón
  "Probar con cámara simulada"). Se ven dos cámaras simuladas (patios dibujados) y en cada
  una un gato que cruza el portón; el detector corre de verdad sobre esas escenas y cada
  aviso dice en qué cámara fue. No usa cámaras reales ni Telegram. El gato de la segunda
  cámara es el gato del autor, usado con su permiso.

USARLA CON TUS CÁMARAS
  1. Doble clic en VigiaGatuno.exe.
  2. "Buscar cámaras…" o "Agregar…", y cargar usuario y contraseña de la cámara.
     Las contraseñas y el token quedan en el Administrador de credenciales de Windows;
     la configuración, en %APPDATA%\\Vigilancia (no en esta carpeta).
  3. "Dibujar zonas" de cada cámara: el patio y la línea del portón.
  4. Bot de Telegram: token y chat ID, y "Probar aviso".
  5. "▶ Vigilar" vigila a la vez todas las cámaras marcadas ("Vigilar sí/no" elige cuáles).
     "Ver en vivo" / "Ver todas" muestran la imagen.

REQUISITOS
  Windows 10 u 11 de 64 bits. No hace falta instalar Python.
  Cámaras con RTSP (probadas con XiongMai / XMEye; hay rutas para Hikvision y Dahua).
  La primera vez Windows puede preguntar por el firewall al buscar cámaras.
  Windows SmartScreen puede avisar porque el ejecutable no está firmado:
  "Más información" > "Ejecutar de todas formas".

LICENCIAS
  Vigía gatuno: MIT (LICENSE.txt).
  Modelos YOLOX-M (Megvii, Release 0.1.1rc0) y YOLOX-S (OpenCV Model Zoo): Apache-2.0.
  OpenCV: Apache-2.0. NumPy: BSD. PyYAML: MIT. requests: Apache-2.0. keyring: MIT.
  python-dotenv: BSD. certifi: MPL-2.0. tzdata: Apache-2.0. Python: PSF.
  Foto del gato "Chelsea" (datos de ejemplo de scikit-image): CC0, de Stefan van der Walt.
  Gato de la segunda cámara de la demo y logo: del autor (MIT, como la app).
  Ejecutable armado con PyInstaller (GPL con excepción que permite distribuirlo).
  Los textos completos están en la carpeta "licencias".

VERSIONES NUEVAS
  Al abrir la ventana, como mucho una vez por día, la app consulta en GitHub si hay un
  Release más nuevo. Si lo hay, muestra un aviso con "Descargar" (abre la página del
  Release) y "Ahora no". Nunca descarga ni instala nada sola, y la consulta no manda
  datos: ni cámaras, ni fotos, ni el token de Telegram. Sin conexión no pasa nada.
  "Ayuda > Acerca de" muestra la versión, el autor y los créditos.

Código fuente: https://github.com/Gurizzo/Vigia-gatuno
Autor: Gurizzo - https://gurizzo.github.io/Portfolio/
"""

TERCEROS = """Componentes de terceros incluidos en este ejecutable
=====================================================

- Modelo YOLOX-M (archivo _internal/modelos/yolox_m.onnx), de Megvii:
  https://github.com/Megvii-BaseDetection/YOLOX/releases/tag/0.1.1rc0
  Licencia Apache-2.0.
  SHA-256: {sha_m}
- Modelo YOLOX-S (archivo _internal/modelos/yolox_s.onnx, para la demo y de respaldo), del
  OpenCV Model Zoo: https://huggingface.co/opencv/object_detection_yolox
  Licencia Apache-2.0 (texto completo en opencv-python/LICENSE-3RD-PARTY.txt de esta carpeta).
  SHA-256: {sha_s}
- FFmpeg (va dentro de las DLL de OpenCV, en _internal/cv2): licencia LGPL-2.1. Texto completo en
  licencias/opencv-python/LICENSE-3RD-PARTY.txt. Fuente: https://ffmpeg.org/download.html
- Foto "Chelsea" (_internal/vigilancia/recursos/gato_cc0.png), de los datos de ejemplo de
  scikit-image: CC0 1.0 (dominio público), de Stefan van der Walt.
  https://creativecommons.org/publicdomain/zero/1.0/
- El gato de la segunda cámara de la demo (gato_autor.png) y el logo son del autor de la app,
  con la misma licencia MIT.
- Python {python}: licencia PSF (python/LICENSE.txt).
- PyInstaller: GPL 2.0 o posterior con una excepción que permite distribuir el ejecutable
  generado bajo cualquier licencia. https://pyinstaller.org/en/stable/license.html
- Las librerías de Python y sus dependencias: cada carpeta tiene la licencia que trae el paquete.
"""


def dependencias(nombres: list[str]) -> list[metadata.Distribution]:
    """Los paquetes y sus dependencias (sin extras), para copiar sus licencias."""
    vistos: dict[str, metadata.Distribution] = {}
    pendientes = list(nombres)
    while pendientes:
        nombre = re.split(r"[ ;<>=!~\[]", pendientes.pop().strip(), maxsplit=1)[0]
        clave = nombre.lower().replace("_", "-")
        if not nombre or clave in vistos:
            continue
        try:
            distribucion = metadata.distribution(nombre)
        except metadata.PackageNotFoundError:
            continue
        vistos[clave] = distribucion
        for requisito in distribucion.requires or []:
            if "extra ==" not in requisito:
                pendientes.append(requisito)
    return list(vistos.values())


def copiar_licencias(destino: Path) -> None:
    destino.mkdir(parents=True, exist_ok=True)
    for distribucion in dependencias(PAQUETES):
        carpeta = destino / distribucion.metadata["Name"]
        for archivo in distribucion.files or []:
            if NOMBRE_LICENCIA.search(archivo.name):
                carpeta.mkdir(exist_ok=True)
                shutil.copy(archivo.locate(), carpeta / archivo.name)
    python = destino / "python"
    python.mkdir(exist_ok=True)
    shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", python / "LICENSE.txt")
    sha_m, sha_s = MODELOS.values()
    (destino / "TERCEROS.txt").write_text(
        TERCEROS.format(sha_m=sha_m, sha_s=sha_s, python=sys.version.split()[0]), encoding="utf-8")


def buscar_iscc() -> Path | None:
    """El compilador de Inno Setup: variable ISCC o las carpetas donde lo deja el instalador."""
    candidatos = [os.environ.get("ISCC", "")]
    for base in ("LOCALAPPDATA", "ProgramFiles(x86)", "ProgramFiles"):
        if os.environ.get(base):
            sub = "Programs/Inno Setup 6" if base == "LOCALAPPDATA" else "Inno Setup 6"
            candidatos.append(str(Path(os.environ[base]) / sub / "ISCC.exe"))
    return next((Path(c) for c in candidatos if c and Path(c).is_file()), None)


def armar_instalador(carpeta: Path, dist: Path, version: str) -> Path | None:
    iscc = buscar_iscc()
    if iscc is None:
        print("Sin Inno Setup 6: no se arma el instalador (winget install JRSoftware.InnoSetup).")
        return None
    subprocess.run([str(iscc), "/Q", f"/DVersion={version}", f"/DCarpeta={carpeta}",
                    f"/DSalida={dist}", str(RAIZ / "empaquetado" / "VigiaGatuno.iss")],
                   check=True)
    return dist / f"VigiaGatuno-v{version}-setup.exe"


def main() -> None:
    version = VERSION
    if len(sys.argv) > 1 and sys.argv[1].lstrip("v") != VERSION:
        raise SystemExit(f"La versión de la app es {VERSION} (vigilancia/version.py); "
                         "cambiala ahí, no en el comando.")
    for modelo, sha in MODELOS.items():
        if not modelo.exists() or hashlib.sha256(modelo.read_bytes()).hexdigest() != sha:
            raise SystemExit(f"Falta {modelo.name} o no coincide con el SHA-256 esperado "
                             "(ver modelos/LEEME.md).")
    trabajo, dist = RAIZ / "build", RAIZ / "dist"
    shutil.rmtree(trabajo, ignore_errors=True)
    shutil.rmtree(dist, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--workpath", str(trabajo), "--distpath", str(dist),
                    str(RAIZ / "empaquetado" / "VigiaGatuno.spec")], check=True)
    carpeta = dist / "VigiaGatuno"
    (carpeta / "Probar con camara simulada.bat").write_text(BAT_DEMO, encoding="ascii",
                                                             newline="\r\n")
    (carpeta / "LEEME.txt").write_text(LEEME.format(version=version), encoding="utf-8-sig",
                                       newline="\r\n")
    shutil.copy(RAIZ / "LICENSE", carpeta / "LICENSE.txt")
    copiar_licencias(carpeta / "licencias")

    zip_final = dist / f"VigiaGatuno-v{version}-win64.zip"
    with zipfile.ZipFile(zip_final, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archivo_zip:
        for ruta in sorted(carpeta.rglob("*")):
            if ruta.is_file():
                archivo_zip.write(ruta, Path("VigiaGatuno") / ruta.relative_to(carpeta))
    print(f"Listo: {zip_final} ({zip_final.stat().st_size / 2**20:.1f} MB)")
    instalador = armar_instalador(carpeta, dist, version)
    if instalador:
        print(f"Listo: {instalador} ({instalador.stat().st_size / 2**20:.1f} MB)")


if __name__ == "__main__":
    main()
