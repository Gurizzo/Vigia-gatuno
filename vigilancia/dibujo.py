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


def a_pixeles(punto, ancho: int, alto: int) -> tuple[int, int]:
    return int(punto[0] * ancho), int(punto[1] * alto)


def dibujar_zonas(imagen: np.ndarray, zonas: Zonas) -> None:
    alto, ancho = imagen.shape[:2]
    patio = np.array([a_pixeles(p, ancho, alto) for p in zonas.patio], np.int32)
    capa = imagen.copy()
    cv2.fillPoly(capa, [patio], VERDE)
    cv2.addWeighted(capa, 0.2, imagen, 0.8, 0, imagen)
    cv2.polylines(imagen, [patio], True, VERDE, 2)
    a, b = (a_pixeles(p, ancho, alto) for p in zonas.porton)
    cv2.line(imagen, a, b, ROJO, 3)
    cv2.putText(imagen, "porton", (a[0] + 5, a[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.6, ROJO, 2)


def dibujar_detecciones(imagen: np.ndarray, detecciones: list[Deteccion]) -> None:
    for d in detecciones:
        cv2.rectangle(imagen, (int(d.x1), int(d.y1)), (int(d.x2), int(d.y2)), AMARILLO, 2)
        cv2.putText(imagen, f"gato {d.confianza:.0%}", (int(d.x1), max(15, int(d.y1) - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, AMARILLO, 2)
        cv2.circle(imagen, (int((d.x1 + d.x2) / 2), int(d.y2)), 5, AMARILLO, -1)


def dibujar_texto(imagen: np.ndarray, texto: str, fila: int = 0) -> None:
    y = 25 + fila * 25
    cv2.putText(imagen, texto, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 4)
    cv2.putText(imagen, texto, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, BLANCO, 2)
