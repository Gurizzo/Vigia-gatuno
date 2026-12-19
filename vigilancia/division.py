"""Cámara dividida: una sola conexión con dos vistas apiladas (la cámara dual del usuario).

Una cámara «dividida» se conecta una vez (un `LectorCamara`) y aparece como dos cámaras: cada
mitad tiene su id (`<id>-1`, `<id>-2`), su nombre, sus zonas, su alarma y su rol en el portón.
Puro (sólo numpy), probado con imágenes sintéticas en `tests/test_division.py`.
"""

from __future__ import annotations

import numpy as np

MODOS_DIVISION = ("no", "arriba-abajo", "izquierda-derecha")
ROTULOS = {"arriba-abajo": ("arriba", "abajo"), "izquierda-derecha": ("izquierda", "derecha")}


def recortar(imagen: np.ndarray, modo: str, parte: int) -> np.ndarray:
    """Devuelve la mitad `parte` (0 o 1) de la imagen según el modo. Sin modo, la imagen tal cual."""
    alto, ancho = imagen.shape[:2]
    if modo == "arriba-abajo":
        corte = alto // 2
        recorte = imagen[:corte] if parte == 0 else imagen[corte:]
    elif modo == "izquierda-derecha":
        corte = ancho // 2
        recorte = imagen[:, :corte] if parte == 0 else imagen[:, corte:]
    else:
        return imagen
    # Columnas recortadas no son contiguas: OpenCV/DNN necesitan la memoria ordenada.
    return np.ascontiguousarray(recorte)


def lector_para(camara, compartidos: dict, crear):
    """Lector de una cámara vista (física o mitad). `crear(camara)` abre la conexión una sola vez
    por cámara física: `compartidos` guarda los lectores por id de credencial."""
    ident = camara.id_credencial
    if ident not in compartidos:
        compartidos[ident] = crear(camara)
    lector = compartidos[ident]
    if camara.id != ident:  # una mitad de una cámara dividida
        return VistaParte(lector, camara.dividir, camara.parte)
    return lector


class VistaParte:
    """Lo que ve el motor o el visor de una mitad: pide la última imagen al lector compartido."""

    def __init__(self, lector, modo: str, parte: int) -> None:
        self.lector = lector
        self.modo = modo
        self.parte = parte

    def ultima_imagen(self):
        imagen, momento = self.lector.ultima_imagen()
        if imagen is None:
            return None, momento
        return recortar(imagen, self.modo, self.parte), momento

    def detener(self) -> None:
        pass  # la conexión la cierra quien la abrió (la cámara entera)
