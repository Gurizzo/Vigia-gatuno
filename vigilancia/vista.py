"""Escalado de la vista en vivo: ajustar a la ventana (letterbox), 100 %, mosaico y pantalla.

Funciones puras (sin ventanas), probadas en tests/test_vista.py.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

Rect = tuple[int, int, int, int]  # x, y, ancho, alto


@dataclass(frozen=True)
class Transformacion:
    """Lleva coordenadas de la imagen original a la vista: vista = desplazamiento + escala · imagen."""
    escala: float
    dx: float
    dy: float
    ancho_imagen: int
    alto_imagen: int

    def punto(self, x_norm: float, y_norm: float) -> tuple[int, int]:
        """Punto normalizado (0-1) de la imagen -> píxel de la vista."""
        return (round(self.dx + x_norm * self.ancho_imagen * self.escala),
                round(self.dy + y_norm * self.alto_imagen * self.escala))


def ajustar(ancho_imagen: int, alto_imagen: int, ancho_caja: int, alto_caja: int) -> Transformacion:
    """Escala para que la imagen entre completa en la caja, centrada y sin deformar."""
    escala = min(ancho_caja / ancho_imagen, alto_caja / alto_imagen)
    dx = (ancho_caja - ancho_imagen * escala) / 2
    dy = (alto_caja - alto_imagen * escala) / 2
    return Transformacion(escala, dx, dy, ancho_imagen, alto_imagen)


def tamanio_100(ancho_imagen: int, alto_imagen: int, ancho_caja: int, alto_caja: int,
                centro: tuple[float, float] = (0.5, 0.5)) -> Transformacion:
    """100 %: un píxel de la cámara = un píxel de la pantalla, centrado en `centro` (0-1).

    Si la imagen es más grande que la caja se ve un recorte; el recorte nunca sale de la imagen.
    """
    def desplazamiento(tamanio_imagen: int, tamanio_caja: int, c: float) -> float:
        if tamanio_imagen <= tamanio_caja:
            return (tamanio_caja - tamanio_imagen) / 2
        deseado = tamanio_caja / 2 - c * tamanio_imagen
        return min(0.0, max(tamanio_caja - tamanio_imagen, deseado))

    return Transformacion(1.0, desplazamiento(ancho_imagen, ancho_caja, centro[0]),
                          desplazamiento(alto_imagen, alto_caja, centro[1]),
                          ancho_imagen, alto_imagen)


def componer(imagen: np.ndarray, transformacion: Transformacion, ancho: int, alto: int,
             fondo: tuple[int, int, int] = (20, 20, 20)) -> np.ndarray:
    """Dibuja la imagen transformada en un lienzo de ancho × alto (bandas del color de fondo)."""
    t = transformacion
    matriz = np.float32([[t.escala, 0, t.dx], [0, t.escala, t.dy]])
    interpolacion = cv2.INTER_AREA if t.escala < 1 else cv2.INTER_LINEAR
    return cv2.warpAffine(imagen, matriz, (ancho, alto), flags=interpolacion,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=fondo)


def grilla(cantidad: int) -> tuple[int, int]:
    """(filas, columnas) para un mosaico de `cantidad` cámaras: lo más cuadrado posible."""
    if cantidad <= 0:
        return 0, 0
    columnas = math.ceil(math.sqrt(cantidad))
    return math.ceil(cantidad / columnas), columnas


def celdas(ancho: int, alto: int, cantidad: int, separacion: int = 4) -> list[Rect]:
    """Rectángulos del mosaico, de izquierda a derecha y de arriba abajo."""
    filas, columnas = grilla(cantidad)
    resultado = []
    for i in range(cantidad):
        fila, columna = divmod(i, columnas)
        x0 = round(columna * ancho / columnas)
        x1 = round((columna + 1) * ancho / columnas)
        y0 = round(fila * alto / filas)
        y1 = round((fila + 1) * alto / filas)
        resultado.append((x0, y0, max(1, x1 - x0 - separacion), max(1, y1 - y0 - separacion)))
    return resultado


def tamanio_inicial(ancho_imagen: int, alto_imagen: int, area: Rect,
                    fraccion: float = 0.8) -> Rect:
    """Ventana inicial: la imagen ajustada a `fraccion` del área de trabajo, centrada."""
    ax, ay, aw, ah = area
    t = ajustar(ancho_imagen, alto_imagen, int(aw * fraccion), int(ah * fraccion))
    ancho = round(ancho_imagen * min(t.escala, 1.0))
    alto = round(alto_imagen * min(t.escala, 1.0))
    return ax + (aw - ancho) // 2, ay + (ah - alto) // 2, ancho, alto


def limitar_a_area(rect: Rect, area: Rect, minimo: int = 200) -> Rect:
    """Achica y mueve el rectángulo para que entre entero en el área (nunca más grande que ella)."""
    x, y, ancho, alto = rect
    ax, ay, aw, ah = area
    ancho = max(min(ancho, aw), min(minimo, aw))
    alto = max(min(alto, ah), min(minimo, ah))
    x = min(max(x, ax), ax + aw - ancho)
    y = min(max(y, ay), ay + ah - alto)
    return x, y, ancho, alto
