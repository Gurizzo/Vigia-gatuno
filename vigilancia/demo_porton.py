"""Demo del aviso al llegar en auto, con dos cámaras simuladas (escenas inventadas).

- «Patio»: la escena de siempre, con el gato del autor sentado sobre el riel del portón.
- «Calle»: una calle dibujada. Pasa un auto de largo (no avisa), llega otro con el gato en
  el riel (⚠️), llega un tercero con el riel libre (✅) y, con la cámara del patio caída,
  un cuarto (❓ no puedo confirmar).

Los autos están dibujados con OpenCV, sin matrícula. Nada de esto usa cámaras reales.
Uso: python -m vigilancia.demo --porton
"""

from __future__ import annotations

import time

import cv2
import numpy as np

from .demo import (ALTO, ANCHO, CUADROS_POR_SEGUNDO, FOTO_GATO_AUTOR, ZONAS_DEMO, CamaraSimulada,
                   cargar_detector, dibujar_escena)
from .motor import CamaraVigilada, MotorVarias
from .porton import ParametrosPorton, VigiaPorton
from .seguimiento import MonitorGato, Zonas
from .visor import Fuente, Visor, esperar

NOMBRE_PATIO = "Patio (camara simulada)"
NOMBRE_CALLE = "Calle (camara simulada)"
RIEL_DEMO = [(0.53, 0.52), (0.97, 0.52), (0.97, 0.59), (0.53, 0.59)]
LLEGADA_DEMO = [(0.30, 0.42), (0.98, 0.42), (0.98, 0.82), (0.30, 0.82)]
ZONAS_PATIO = Zonas(ZONAS_DEMO.patio, ZONAS_DEMO.porton, ZONAS_DEMO.signo_afuera, riel=RIEL_DEMO)
# La calle no tiene patio que vigilar: un patio chico al pie de la imagen, para el motor.
ZONAS_CALLE = Zonas(patio=[(0.0, 0.92), (1.0, 0.92), (1.0, 1.0), (0.0, 1.0)],
                    porton=((0.55, 0.92), (0.95, 0.92)), signo_afuera=-1, llegada=LLEGADA_DEMO)

LARGO_AUTO = 300
BASE_AUTO = int(ALTO * 0.74)
GATO_EN_RIEL_HASTA = 20.0       # después el gato se va del riel
CAIDA_PATIO_DESDE = 37.0        # la cámara del patio deja de mandar imagen
DURACION_PORTON = 52.0
# (desde, hasta, color, recorrido): recorrido = lista de (segundo, x del auto en píxeles)
AUTOS = [
    (1.0, 6.0, (190, 190, 195), [(1.0, -LARGO_AUTO), (6.0, ANCHO + 20)]),            # pasa
    (7.0, 22.0, (40, 60, 175), [(7.0, -LARGO_AUTO), (10.5, 700), (18.0, 700), (22.0, ANCHO + 20)]),
    (25.0, 37.0, (150, 70, 30), [(25.0, -LARGO_AUTO), (28.5, 690), (34.0, 690), (37.0, ANCHO + 20)]),
    (38.0, DURACION_PORTON, (60, 130, 60), [(38.0, -LARGO_AUTO), (41.5, 710), (60.0, 710)]),
]


def _degradado(alto: int, ancho: int, arriba, abajo) -> np.ndarray:
    t = np.linspace(0, 1, alto)[:, None, None]
    return (np.array(arriba, float)[None, None] * (1 - t)
            + np.array(abajo, float)[None, None] * t).repeat(ancho, 1)


def _pintar(lienzo: np.ndarray, poligono: np.ndarray, textura: np.ndarray) -> None:
    mascara = np.zeros(lienzo.shape[:2], np.uint8)
    cv2.fillPoly(mascara, [poligono], 255, cv2.LINE_AA)
    a = (mascara / 255.0)[..., None]
    lienzo[:] = (lienzo * (1 - a) + textura * a).astype(np.uint8)


def dibujar_auto(lienzo: np.ndarray, x: int, base: int, largo: int, color) -> None:
    """Auto de costado, sombreado para que el detector lo reconozca. Sin matrícula."""
    alto_auto = int(largo * 0.30)
    alto, ancho = lienzo.shape[:2]
    c = np.array(color, float)

    def p(fx, fy):
        return [x + int(largo * fx), base - int(alto_auto * fy)]

    def tono(factor):
        return tuple(int(v) for v in np.clip(c * factor, 0, 255))

    cuerpo = np.array([p(0, .3), p(.01, .72), p(.24, .86), p(.33, 1.42), p(.68, 1.45), p(.80, .9),
                       p(.97, .8), p(1, .55), p(1, .22), p(0, .2)], np.int32)
    textura = np.zeros_like(lienzo, float)
    y0 = max(0, base - int(alto_auto * 1.45))
    g = _degradado(int(alto_auto * 1.5) + 2, ancho, c * 1.35, c * 0.45)
    textura[y0:y0 + g.shape[0]] = g[:max(0, min(g.shape[0], alto - y0))]
    _pintar(lienzo, cuerpo, np.clip(textura, 0, 255))
    cv2.line(lienzo, tuple(p(.03, .70)), tuple(p(.97, .74)), tono(1.6), max(2, alto_auto // 25), cv2.LINE_AA)
    cv2.line(lienzo, tuple(p(.02, .40)), tuple(p(.99, .42)), tono(.4), max(1, alto_auto // 40), cv2.LINE_AA)
    for ventanilla in ([p(.29, .9), p(.355, 1.35), p(.505, 1.37), p(.505, .9)],
                       [p(.53, .9), p(.53, 1.37), p(.665, 1.37), p(.77, .9)]):
        ventanilla = np.array(ventanilla, np.int32)
        tv = np.zeros_like(lienzo, float)
        yv = max(0, ventanilla[:, 1].min())
        gv = _degradado(ventanilla[:, 1].max() - yv + 2, ancho, (150, 140, 120), (50, 40, 35))
        tv[yv:yv + gv.shape[0]] = gv[:max(0, min(gv.shape[0], alto - yv))]
        _pintar(lienzo, ventanilla, tv)
    cv2.polylines(lienzo, [cuerpo], True, tono(.35), 2, cv2.LINE_AA)
    cv2.line(lienzo, tuple(p(.52, .9)), tuple(p(.52, .25)), tono(.4), 2, cv2.LINE_AA)
    cv2.line(lienzo, tuple(p(.30, .9)), tuple(p(.28, .3)), tono(.4), 2, cv2.LINE_AA)
    for fx in (.44, .66):
        cv2.line(lienzo, tuple(p(fx, .72)), tuple(p(fx + .04, .72)), (40, 40, 40), 3, cv2.LINE_AA)
    cv2.ellipse(lienzo, tuple(p(.975, .6)), (max(3, largo // 60), max(3, alto_auto // 12)), 0, 0,
                360, (200, 235, 255), -1, cv2.LINE_AA)
    cv2.rectangle(lienzo, tuple(p(0, .65)), tuple(p(.015, .48)), (30, 30, 200), -1)
    cv2.ellipse(lienzo, (x + largo // 2, base + 3), (int(largo * .52), max(4, alto_auto // 9)), 0, 0,
                360, (35, 35, 35), -1, cv2.LINE_AA)
    radio = int(alto_auto * .40)
    for fx in (.19, .81):
        cx, cy = x + int(largo * fx), base - radio + 4
        cv2.circle(lienzo, (cx, cy), int(radio * 1.12), tono(.25), -1, cv2.LINE_AA)
        cv2.circle(lienzo, (cx, cy), radio, (22, 22, 22), -1, cv2.LINE_AA)
        cv2.circle(lienzo, (cx, cy), int(radio * .62), (185, 185, 190), -1, cv2.LINE_AA)
        for k in range(5):
            angulo = k * 2 * np.pi / 5
            cv2.line(lienzo, (cx, cy), (cx + int(radio * .55 * np.cos(angulo)),
                                        cy + int(radio * .55 * np.sin(angulo))),
                     (110, 110, 115), max(2, radio // 8), cv2.LINE_AA)
        cv2.circle(lienzo, (cx, cy), int(radio * .15), (80, 80, 85), -1, cv2.LINE_AA)


def dibujar_calle() -> np.ndarray:
    """Vereda de enfrente, calle y cordón; abajo, el muro con el portón (todo inventado)."""
    escena = np.zeros((ALTO, ANCHO, 3), np.uint8)
    escena[:] = (175, 180, 178)
    escena[:int(ALTO * 0.30)] = (150, 160, 165)                       # casas de enfrente
    for x in range(40, ANCHO, 260):
        cv2.rectangle(escena, (x, int(ALTO * 0.08)), (x + 180, int(ALTO * 0.30)), (170, 182, 190), -1)
        cv2.rectangle(escena, (x + 30, int(ALTO * 0.14)), (x + 80, int(ALTO * 0.22)), (110, 100, 90), -1)
    escena[int(ALTO * 0.30):int(ALTO * 0.42)] = (185, 188, 186)       # vereda de enfrente
    escena[int(ALTO * 0.42):int(ALTO * 0.82)] = (95, 95, 98)          # calle
    for x in range(0, ANCHO, 120):                                    # línea del medio
        cv2.line(escena, (x, int(ALTO * 0.62)), (x + 60, int(ALTO * 0.62)), (210, 210, 210), 4)
    escena[int(ALTO * 0.82):] = (180, 182, 180)                       # vereda propia
    cv2.line(escena, (0, int(ALTO * 0.82)), (ANCHO, int(ALTO * 0.82)), (140, 140, 140), 4)
    cv2.putText(escena, "Escena inventada - modo demo", (20, ALTO - 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (60, 60, 60), 2)
    return escena


def _x_en(recorrido, segundo: float) -> float:
    if segundo <= recorrido[0][0]:
        return recorrido[0][1]
    for (t0, x0), (t1, x1) in zip(recorrido, recorrido[1:]):
        if t0 <= segundo <= t1:
            # frena al llegar: interpolación suave
            k = (segundo - t0) / (t1 - t0)
            k = 1 - (1 - k) ** 2 if x1 != x0 else k
            return x0 + (x1 - x0) * k
    return recorrido[-1][1]


class PintorCalle:
    def __init__(self, semilla: int = 11) -> None:
        self.escena = dibujar_calle()
        self.generador = np.random.default_rng(semilla)

    def cuadro(self, segundo: float) -> np.ndarray:
        cuadro = self.escena.copy()
        for desde, hasta, color, recorrido in AUTOS:
            if desde <= segundo <= hasta:
                dibujar_auto(cuadro, int(_x_en(recorrido, segundo)), BASE_AUTO, LARGO_AUTO, color)
        ruido = self.generador.normal(0, 4, cuadro.shape)
        return np.clip(cuadro + ruido, 0, 255).astype(np.uint8)


class PintorPatioRiel:
    """La escena del patio con el gato del autor sentado sobre el riel del portón."""

    def __init__(self, semilla: int = 12) -> None:
        self.escena = dibujar_escena()
        foto = cv2.imread(str(FOTO_GATO_AUTOR), cv2.IMREAD_UNCHANGED)
        alto = 150
        foto = cv2.resize(foto, (round(foto.shape[1] * alto / foto.shape[0]), alto),
                          interpolation=cv2.INTER_AREA)
        self.gato, self.alfa = foto[..., :3], foto[..., 3:] / 255
        self.generador = np.random.default_rng(semilla)

    def cuadro(self, segundo: float) -> np.ndarray:
        cuadro = self.escena.copy()
        if segundo < GATO_EN_RIEL_HASTA:
            alto_gato, ancho_gato = self.gato.shape[:2]
            x, y = int(ANCHO * 0.74) - ancho_gato // 2, int(ALTO * 0.565) - alto_gato
            zona = cuadro[y:y + alto_gato, x:x + ancho_gato]
            cuadro[y:y + alto_gato, x:x + ancho_gato] = (
                self.gato * self.alfa + zona * (1 - self.alfa)).astype(np.uint8)
        ruido = self.generador.normal(0, 4, cuadro.shape)
        return np.clip(cuadro + ruido, 0, 255).astype(np.uint8)


class CamaraQueSeCae(CamaraSimulada):
    """Como CamaraSimulada, pero desde `caida_desde` segundos no manda imagen."""

    def __init__(self, pintor, reloj, inicio: float, caida_desde: float) -> None:
        super().__init__(pintor, 0.0, reloj, inicio)
        self.caida_desde = caida_desde

    def ultima_imagen(self):
        if self.reloj() - self.inicio >= self.caida_desde:
            return None, 0.0
        return super().ultima_imagen()


def correr_demo_porton(mostrar: bool = True, reloj=time.time, al_esperar=None,
                       imagenes_por_segundo: float = CUADROS_POR_SEGUNDO) -> list[str]:
    """Corre la demo del portón. Devuelve los textos de los avisos de llegada."""
    detector, parametros = cargar_detector()
    inicio = reloj()
    avisos: list[str] = []

    def avisar(texto, _imagen, tipo, nombre):
        if tipo == "llegada":
            avisos.append(texto)
        print(f"{texto} — 📷 {nombre} (demo)", flush=True)

    patio = CamaraVigilada(
        "demo-patio", NOMBRE_PATIO, CamaraQueSeCae(PintorPatioRiel(), reloj, inicio, CAIDA_PATIO_DESDE),
        ZONAS_PATIO, MonitorGato(ZONAS_PATIO, parametros),
        lambda texto, imagen, tipo: avisar(texto, imagen, tipo, NOMBRE_PATIO))
    calle = CamaraVigilada(
        "demo-calle", NOMBRE_CALLE, CamaraSimulada(PintorCalle(), 0.0, reloj, inicio),
        ZONAS_CALLE, MonitorGato(ZONAS_CALLE, parametros),
        lambda texto, imagen, tipo: avisar(texto, imagen, tipo, NOMBRE_CALLE))
    # La demo va acelerada: el aviso se puede repetir a los 6 s y el gato se «olvida» a los 8 s
    # de irse del riel (en la casa: lo elegido en la ventana y 20 s).
    porton = VigiaPorton(ParametrosPorton(activo=True, camara_riel=patio.id, camara_llegada=calle.id,
                                          segundos_llegada=3, minutos_entre_avisos=0.1,
                                          segundos_memoria_riel=8),
                         RIEL_DEMO, LLEGADA_DEMO)
    motor = MotorVarias([patio, calle], detector, imagenes_por_segundo, reloj=reloj,
                        registrar=lambda _texto: None, porton=porton)
    motor.ajustar_detector()
    visor = None
    if mostrar:
        fuentes = [Fuente(c.nombre, c.lector, c.zonas, (lambda c=c: c.estado)) for c in motor.camaras]
        visor = Visor(fuentes, "Vigilancia - modo demo (porton)", mosaico=True)
    print("Modo demo del portón: cámara del patio (riel) y de la calle (llegada), escenas "
          "inventadas. Esc o q para salir.", flush=True)
    try:
        while reloj() < inicio + DURACION_PORTON:
            if motor.vuelta() is None:
                if al_esperar:
                    al_esperar(motor.espera_sugerida())
                elif not esperar(visor, motor.espera_sugerida()):
                    break
            elif visor and not visor.paso(espera_ms=1):
                break
    finally:
        if visor:
            visor.cerrar()
        cv2.destroyAllWindows()
    return avisos
