"""Dibuja zonas, detecciones y estado sobre una imagen (para la ventana y las evidencias)."""

from __future__ import annotations

import unicodedata

import cv2
import numpy as np

from .detector import Deteccion
from .seguimiento import Zonas

VERDE = (80, 200, 80)
ROJO = (60, 60, 230)
AMARILLO = (0, 210, 255)
BLANCO = (255, 255, 255)
MAGENTA = (200, 60, 220)  # personas (modo casa sola)
NARANJA = (0, 140, 255)   # zona del riel
CELESTE = (230, 170, 60)  # zona de llegada


def sin_tildes(texto: str) -> str:
    """OpenCV no dibuja tildes: 'cruzó el portón' -> 'cruzo el porton'."""
    texto = texto.replace("—", "-").replace("¡", "")
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(texto.split())  # sin los espacios dobles que dejan los emojis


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
    dibujar_zonas_porton(imagen, zonas, lambda p: a_pixeles(p, ancho, alto), k)


def dibujar_zonas_porton(imagen: np.ndarray, zonas: Zonas, a_punto, k: float = 1.0) -> None:
    """Zonas del aviso de llegada: riel (naranja) y llegada (celeste), si están dibujadas."""
    for puntos, color, nombre in ((zonas.riel, NARANJA, "riel"), (zonas.llegada, CELESTE, "llegada")):
        if len(puntos) < 3:
            continue
        poligono = np.array([a_punto(p) for p in puntos], np.int32)
        cv2.polylines(imagen, [poligono], True, color, max(1, int(2 * k)), cv2.LINE_AA)
        x = poligono[:, 0].min()
        # el riel va pegado a la línea del portón: su nombre se escribe abajo para no taparla
        y = (poligono[:, 1].max() + 20 * k) if nombre == "riel" else (poligono[:, 1].min() - 6 * k)
        cv2.putText(imagen, nombre, (int(x + 4 * k), int(max(14 * k, y))),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6 * k, color, max(1, int(2 * k)), cv2.LINE_AA)


def dibujar_detecciones(imagen: np.ndarray, detecciones: list[Deteccion]) -> None:
    k = escala(imagen)
    for d in detecciones:
        cv2.rectangle(imagen, (int(d.x1), int(d.y1)), (int(d.x2), int(d.y2)), AMARILLO, int(2 * k))
        cv2.putText(imagen, f"gato {d.confianza:.0%}", (int(d.x1), max(int(15 * k), int(d.y1 - 6 * k))),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6 * k, AMARILLO, int(2 * k))
        cv2.circle(imagen, (int((d.x1 + d.x2) / 2), int(d.y2)), int(5 * k), AMARILLO, -1)


def dibujar_zona_personas(imagen: np.ndarray, zona) -> None:
    """Borde de la zona del modo casa sola (sin relleno, para no tapar el patio)."""
    if len(zona) < 3:
        return
    alto, ancho = imagen.shape[:2]
    k = escala(imagen)
    puntos = np.array([a_pixeles(p, ancho, alto) for p in zona], np.int32)
    cv2.polylines(imagen, [puntos], True, MAGENTA, int(2 * k))
    x, y = puntos.min(axis=0)
    cv2.putText(imagen, "personas", (int(x + 5 * k), int(y + 22 * k)), cv2.FONT_HERSHEY_SIMPLEX,
                0.6 * k, MAGENTA, int(2 * k))


def dibujar_personas(imagen: np.ndarray, detecciones: list[Deteccion]) -> None:
    k = escala(imagen)
    for d in detecciones:
        cv2.rectangle(imagen, (int(d.x1), int(d.y1)), (int(d.x2), int(d.y2)), MAGENTA, int(3 * k))
        cv2.putText(imagen, f"persona {d.confianza:.0%}",
                    (int(d.x1), max(int(15 * k), int(d.y1 - 6 * k))),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6 * k, MAGENTA, int(2 * k))


def dibujar_texto(imagen: np.ndarray, texto: str, fila: int = 0) -> None:
    k = escala(imagen)
    y = int((25 + fila * 25) * k)
    cv2.putText(imagen, texto, (int(10 * k), y), cv2.FONT_HERSHEY_SIMPLEX, 0.65 * k, (0, 0, 0), int(4 * k))
    cv2.putText(imagen, texto, (int(10 * k), y), cv2.FONT_HERSHEY_SIMPLEX, 0.65 * k, BLANCO, int(2 * k))


# --- sobre la vista escalada (visor en vivo) ----------------------------------------------
def dibujar_zonas_en_vista(lienzo: np.ndarray, t, zonas: Zonas) -> None:
    """Como dibujar_zonas, pero sobre la vista ya escalada: `t` es la vista.Transformacion."""
    patio = np.array([t.punto(*p) for p in zonas.patio], np.int32)
    capa = lienzo.copy()
    cv2.fillPoly(capa, [patio], VERDE)
    cv2.addWeighted(capa, 0.2, lienzo, 0.8, 0, lienzo)
    cv2.polylines(lienzo, [patio], True, VERDE, 2, cv2.LINE_AA)
    a, b = (t.punto(*p) for p in zonas.porton)
    cv2.line(lienzo, a, b, ROJO, 3, cv2.LINE_AA)
    izquierdo = min(a, b)
    cv2.putText(lienzo, "porton", (izquierdo[0] + 5, izquierdo[1] - 8),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, ROJO, 2, cv2.LINE_AA)
    dibujar_zonas_porton(lienzo, zonas, lambda p: t.punto(*p))


def dibujar_detecciones_en_vista(lienzo: np.ndarray, t, detecciones) -> None:
    """`detecciones`: (x1, y1, x2, y2, confianza) normalizados, como los publica el motor."""
    for x1, y1, x2, y2, confianza in detecciones:
        a, b = t.punto(x1, y1), t.punto(x2, y2)
        cv2.rectangle(lienzo, a, b, AMARILLO, 2)
        cv2.putText(lienzo, f"gato {confianza:.0%}", (a[0], max(15, a[1] - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, AMARILLO, 2, cv2.LINE_AA)
        cv2.circle(lienzo, ((a[0] + b[0]) // 2, b[1]), 5, AMARILLO, -1)


def dibujar_personas_en_vista(lienzo: np.ndarray, t, personas, zona=()) -> None:
    """Personas (normalizadas, como las publica el motor) y el borde de su zona, si hay."""
    if len(zona) >= 3:
        cv2.polylines(lienzo, [np.array([t.punto(*p) for p in zona], np.int32)], True, MAGENTA,
                      1, cv2.LINE_AA)
    for x1, y1, x2, y2, confianza in personas:
        a, b = t.punto(x1, y1), t.punto(x2, y2)
        cv2.rectangle(lienzo, a, b, MAGENTA, 2)
        cv2.putText(lienzo, f"persona {confianza:.0%}", (a[0], max(15, a[1] - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, MAGENTA, 2, cv2.LINE_AA)


def texto_con_borde(lienzo: np.ndarray, texto: str, origen: tuple[int, int],
                    tamanio: float = 0.6, color=BLANCO) -> None:
    texto = sin_tildes(texto)
    # El borde se hace con el mismo grosor corrido unos píxeles: en OpenCV 5 un grosor mayor
    # también ensancha las letras y el borde quedaba desfasado del texto.
    x, y = origen
    for dx in (-2, -1, 0, 1, 2):
        for dy in (-2, -1, 0, 1, 2):
            if dx or dy:
                cv2.putText(lienzo, texto, (x + dx, y + dy), cv2.FONT_HERSHEY_SIMPLEX, tamanio,
                            (0, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(lienzo, texto, origen, cv2.FONT_HERSHEY_SIMPLEX, tamanio, color, 1, cv2.LINE_AA)
