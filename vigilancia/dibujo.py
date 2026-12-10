"""Dibuja zonas, detecciones y estado sobre una imagen (para la ventana y las evidencias)."""

from __future__ import annotations

import cv2
import numpy as np

from .detector import Deteccion
from .seguimiento import Zonas

VERDE = (80, 200, 80)
ROJO = (60, 60, 230)
AMARILLO = (0, 210, 255)
BLANCO = (255, 255, 255)


def escala(imagen: np.ndarray) -> float:
    """Factor para que textos y líneas se vean igual en 800 px que en 2304 px de ancho."""
    return max(1.0, imagen.shape[1] / 900)


def a_pixeles(punto, ancho: int, alto: int) -> tuple[int, int]:
    return int(punto[0] * ancho), int(punto[1] * alto)


def dibujar_zonas(imagen: np.ndarray, zonas: Zonas) -> None:
    alto, ancho = imagen.shape[:2]
    patio = np.array([a_pixeles(p, ancho, alto) for p in zonas.patio], np.int32)
    capa = imagen.copy()
    cv2.fillPoly(capa, [patio], VERDE)
    cv2.addWeighted(capa, 0.2, imagen, 0.8, 0, imagen)
    k = escala(imagen)
    cv2.polylines(imagen, [patio], True, VERDE, int(2 * k))
    a, b = (a_pixeles(p, ancho, alto) for p in zonas.porton)
    cv2.line(imagen, a, b, ROJO, int(3 * k))
    izquierdo = min(a, b)
    cv2.putText(imagen, "porton", (izquierdo[0] + int(5 * k), izquierdo[1] - int(10 * k)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7 * k, ROJO, int(2 * k))


def dibujar_detecciones(imagen: np.ndarray, detecciones: list[Deteccion]) -> None:
    k = escala(imagen)
    for d in detecciones:
        cv2.rectangle(imagen, (int(d.x1), int(d.y1)), (int(d.x2), int(d.y2)), AMARILLO, int(2 * k))
        cv2.putText(imagen, f"gato {d.confianza:.0%}", (int(d.x1), max(int(15 * k), int(d.y1 - 6 * k))),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6 * k, AMARILLO, int(2 * k))
        cv2.circle(imagen, (int((d.x1 + d.x2) / 2), int(d.y2)), int(5 * k), AMARILLO, -1)


def dibujar_texto(imagen: np.ndarray, texto: str, fila: int = 0) -> None:
    k = escala(imagen)
    y = int((25 + fila * 25) * k)
    cv2.putText(imagen, texto, (int(10 * k), y), cv2.FONT_HERSHEY_SIMPLEX, 0.65 * k, (0, 0, 0), int(4 * k))
    cv2.putText(imagen, texto, (int(10 * k), y), cv2.FONT_HERSHEY_SIMPLEX, 0.65 * k, BLANCO, int(2 * k))
