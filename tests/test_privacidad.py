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
    "vigilancia/recursos/gato_cc0.png",  # "Chelsea", CC0, de los datos de ejemplo de scikit-image
}
EXTENSIONES = (".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".mp4", ".avi", ".mkv", ".mov")


@pytest.mark.skipif(not shutil.which("git") or not (RAIZ / ".git").exists(),
                    reason="hace falta el repositorio git")
def test_solo_imagenes_permitidas_en_el_repo():
    archivos = subprocess.run(["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True,
                              check=True).stdout.splitlines()
    imagenes = {a for a in archivos if a.lower().endswith(EXTENSIONES)}
    assert imagenes <= PERMITIDAS, f"Imágenes no permitidas en el repo: {imagenes - PERMITIDAS}"


def test_gitignore_excluye_capturas_y_evidencias():
    reglas = (RAIZ / ".gitignore").read_text(encoding="utf-8").split()
    for carpeta in ("capturas/", "evidencias/", "zonas/", ".env"):
        assert carpeta in reglas
