"""Funciones geométricas puras: punto en polígono, lado de una línea y cruce de segmentos.

Todas las coordenadas son normalizadas (0 a 1) respecto al ancho y alto de la imagen,
así las zonas sirven igual para el flujo principal y el secundario de la cámara.
"""

from __future__ import annotations

Punto = tuple[float, float]


def punto_en_poligono(punto: Punto, poligono: list[Punto]) -> bool:
    """Ray casting: True si el punto está dentro del polígono."""
    x, y = punto
    dentro = False
    cantidad = len(poligono)
    if cantidad < 3:
        return False
    j = cantidad - 1
    for i in range(cantidad):
        xi, yi = poligono[i]
        xj, yj = poligono[j]
        if (yi > y) != (yj > y):
            x_cruce = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < x_cruce:
                dentro = not dentro
        j = i
    return dentro


def lado_de_linea(punto: Punto, a: Punto, b: Punto) -> float:
    """Producto cruz: positivo de un lado de la recta AB, negativo del otro, 0 sobre ella."""
    return (b[0] - a[0]) * (punto[1] - a[1]) - (b[1] - a[1]) * (punto[0] - a[0])


def segmentos_se_cruzan(p1: Punto, p2: Punto, q1: Punto, q2: Punto) -> bool:
    """True si el segmento p1-p2 corta al segmento q1-q2 (incluye tocar el borde)."""
    d1 = lado_de_linea(p1, q1, q2)
    d2 = lado_de_linea(p2, q1, q2)
    d3 = lado_de_linea(q1, p1, p2)
    d4 = lado_de_linea(q2, p1, p2)
    if ((d1 > 0 > d2) or (d1 < 0 < d2)) and ((d3 > 0 > d4) or (d3 < 0 < d4)):
        return True

    def sobre(p: Punto, a: Punto, b: Punto) -> bool:
        return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
                and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))

    return ((d1 == 0 and sobre(p1, q1, q2)) or (d2 == 0 and sobre(p2, q1, q2))
            or (d3 == 0 and sobre(q1, p1, p2)) or (d4 == 0 and sobre(q2, p1, p2)))
