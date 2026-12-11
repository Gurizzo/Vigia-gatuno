"""Ninguna imagen ni video real de la cámara puede entrar al repo.

Las únicas imágenes permitidas son las de la demo, que son inventadas o CC0. Para sumar otra,
tiene que ser sintética o de licencia libre, y agregarse a esta lista a propósito.
"""

import shutil
import subprocess

import pytest

from vigilancia.configuracion import RAIZ

PERMITIDAS = {
    "docs/demo.gif",                    # generada con python -m vigilancia.demo (escena dibujada)
    "docs/casa_sola.gif",               # python -m vigilancia.demo --casa-sola (persona dibujada)
    "vigilancia/recursos/gato_cc0.png",  # "Chelsea", CC0, de los datos de ejemplo de scikit-image
    # El gato del autor, recortado (sin fondo ni nada de la casa) y sin metadatos, con su permiso.
    "vigilancia/recursos/gato_autor.png",
    "vigilancia/recursos/logo.png",      # logo: ilustración propia (docs/logo.svg)
    "docs/logo.png",
}
EXTENSIONES = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".mp4", ".avi", ".mkv", ".mov")


@pytest.mark.skipif(not shutil.which("git") or not (RAIZ / ".git").exists(),
                    reason="hace falta el repositorio git")
def test_solo_imagenes_permitidas_en_el_repo():
    archivos = subprocess.run(["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True,
                              check=True).stdout.splitlines()
    imagenes = {a for a in archivos if a.lower().endswith(EXTENSIONES)}
    assert imagenes <= PERMITIDAS, f"Imágenes no permitidas en el repo: {imagenes - PERMITIDAS}"


def test_imagenes_sin_metadatos():
    """Los PNG del repo no llevan EXIF, texto, fecha ni nada fuera de los píxeles."""
    import struct
    permitidos = {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"}
    for ruta in PERMITIDAS:
        if not ruta.endswith(".png"):
            continue
        datos = (RAIZ / ruta).read_bytes()
        i, trozos = 8, set()
        while i < len(datos):
            tamanio = struct.unpack(">I", datos[i:i + 4])[0]
            trozos.add(datos[i + 4:i + 8])
            i += 12 + tamanio
        assert trozos <= permitidos, f"{ruta} tiene metadatos: {trozos - permitidos}"


def test_gitignore_excluye_capturas_y_evidencias():
    reglas = (RAIZ / ".gitignore").read_text(encoding="utf-8").split()
    for carpeta in ("capturas/", "evidencias/", "zonas/", ".env"):
        assert carpeta in reglas
