"""Demo del modo casa sola: una persona dibujada entra al patio por el portón.

Uso:  python -m vigilancia.demo --casa-sola                    (ventana)
      python -m vigilancia.demo --casa-sola --grabar casa.mp4  (graba el video, sin ventana)

La escena es la misma de la demo del gato (dibujada con OpenCV) y la persona es una figura
dibujada con formas simples (cabeza, remera, pantalón): no es la foto de nadie. Primero camina
por la vereda, del otro lado de la reja (fuera de la zona: no avisa), y después entra al patio
(avisa una sola vez). Usa el mismo detector y el mismo motor que la vigilancia real; no manda
nada a Telegram.
"""

from __future__ import annotations

import time

import cv2
import numpy as np

from .demo import ALTO, ANCHO, CUADROS_POR_SEGUNDO, ZONAS_DEMO, cargar_detector, dibujar_escena
from .motor import CamaraVigilada, MotorVarias
from .personas import PERSONA, ParametrosPersonas
from .seguimiento import MonitorGato, Zonas
from .visor import Fuente, Visor, esperar

NOMBRE = "Patio (camara simulada)"
# La zona de personas es el patio (abajo de la reja).
ZONAS_CASA_SOLA = Zonas(ZONAS_DEMO.patio, ZONAS_DEMO.porton, ZONAS_DEMO.signo_afuera,
                        personas=list(ZONAS_DEMO.patio))
# (segundo, x, y) de los pies de la persona. Hasta el segundo 3 va por la vereda, detrás de
# la reja; entra por el portón y cruza el patio hacia la casa.
RECORRIDO_PERSONA = [
    (0.0, 0.97, 0.53), (3.0, 0.80, 0.53), (4.5, 0.74, 0.63), (7.0, 0.55, 0.80),
    (9.5, 0.32, 0.88), (12.0, 0.08, 0.90),
]
DURACION = 14.0
TAMANIO_GRABACION = (960, 540)
GRIS_REJA = (70, 70, 70)


def posicion_persona(segundo: float) -> tuple[float, float] | None:
    if segundo < 0 or segundo > RECORRIDO_PERSONA[-1][0]:
        return None
    for (t0, x0, y0), (t1, x1, y1) in zip(RECORRIDO_PERSONA, RECORRIDO_PERSONA[1:]):
        if t0 <= segundo <= t1:
            k = (segundo - t0) / (t1 - t0)
            return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k
    return None


def _gradiente(imagen: np.ndarray, puntos, color1, color2) -> None:
    """Polígono pintado con un degradé de izquierda a derecha (con color plano no lo detecta)."""
    mascara = np.zeros(imagen.shape[:2], np.uint8)
    cv2.fillPoly(mascara, [np.array(puntos, np.int32)], 255)
    x0, x1 = min(p[0] for p in puntos), max(p[0] for p in puntos)
    for x in range(max(0, x0), min(imagen.shape[1], x1 + 1)):
        k = (x - x0) / max(1, x1 - x0)
        imagen[mascara[:, x] > 0, x] = [int(a + (b - a) * k) for a, b in zip(color1, color2)]


def dibujar_persona(imagen: np.ndarray, centro_x: int, pies_y: int, alto: int,
                    fase: float = 0.0) -> None:
    """Una persona genérica dibujada (sin cara ni rasgos), de `alto` píxeles."""
    u = alto / 100

    def p(x, y):
        return int(centro_x + x * u), int(pies_y - y * u)

    piel, piel_sombra = (140, 170, 210), (100, 130, 175)
    remera, remera_sombra = (170, 90, 40), (110, 55, 25)
    pantalon, pantalon_sombra = (90, 60, 40), (50, 35, 25)
    paso = np.sin(fase) * 6  # piernas y brazos se mueven al caminar
    _gradiente(imagen, [p(-7, 48), p(0, 48), p(-3 + paso, 2), p(-10 + paso, 2)], pantalon, pantalon_sombra)
    _gradiente(imagen, [p(0, 48), p(7, 48), p(10 - paso, 2), p(3 - paso, 2)], pantalon, pantalon_sombra)
    for x in (-7 + paso, 7 - paso):
        cv2.ellipse(imagen, p(x, 1), (int(6 * u), int(2.5 * u)), 0, 0, 360, (30, 30, 30), -1)
    _gradiente(imagen, [p(-11, 80), p(-6, 80), p(-10 - paso, 48), p(-15 - paso, 49)], remera, remera_sombra)
    _gradiente(imagen, [p(6, 80), p(11, 80), p(15 + paso, 49), p(10 + paso, 48)], remera, remera_sombra)
    cv2.circle(imagen, p(-12 - paso, 47), int(2.5 * u), piel_sombra, -1)
    cv2.circle(imagen, p(12 + paso, 47), int(2.5 * u), piel_sombra, -1)
    _gradiente(imagen, [p(-10, 82), p(10, 82), p(8, 46), p(-8, 46)], remera, remera_sombra)
    cv2.rectangle(imagen, p(-2, 86), p(2, 81), piel_sombra, -1)
    cv2.ellipse(imagen, p(0, 92), (int(6 * u), int(7.5 * u)), 0, 0, 360, piel, -1)
    cv2.ellipse(imagen, p(0, 96), (int(6.3 * u), int(4.5 * u)), 0, 180, 360, (30, 30, 40), -1)


class PintorCasaSola:
    """Arma el cuadro de un segundo dado: la escena con la persona en su recorrido."""

    def __init__(self, semilla: int = 11) -> None:
        self.escena = dibujar_escena()
        # Los barrotes del portón se vuelven a pintar encima de la persona mientras está afuera.
        self.reja = np.all(self.escena == GRIS_REJA, axis=2)
        self.generador = np.random.default_rng(semilla)

    def cuadro(self, segundo: float) -> np.ndarray:
        cuadro = self.escena.copy()
        posicion = posicion_persona(segundo)
        if posicion:
            x, y = posicion
            alto = int(150 + (y - 0.5) * 300)  # más cerca de la cámara, más grande
            dibujar_persona(cuadro, int(x * ANCHO), int(y * ALTO), alto, fase=segundo * 5)
            if y < ZONAS_DEMO.porton[0][1]:
                cuadro[self.reja] = self.escena[self.reja]
        ruido = self.generador.normal(0, 4, cuadro.shape)
        return np.clip(cuadro + ruido, 0, 255).astype(np.uint8)


class CamaraSimuladaCasaSola:
    def __init__(self, pintor: PintorCasaSola, reloj, inicio: float) -> None:
        self.pintor, self.reloj, self.inicio = pintor, reloj, inicio
        self._indice, self._imagen, self._momento = -1, None, 0.0

    def ultima_imagen(self):
        indice = int((self.reloj() - self.inicio) * CUADROS_POR_SEGUNDO)
        if indice != self._indice:
            self._indice = indice
            self._imagen = self.pintor.cuadro(indice / CUADROS_POR_SEGUNDO)
            self._momento = self.inicio + indice / CUADROS_POR_SEGUNDO
        return self._imagen, self._momento


def dibujar_aviso(camara: CamaraVigilada, imagen: np.ndarray, personas) -> np.ndarray:
    from .__main__ import dibujar_evidencia_personas  # la misma foto que manda la app real
    return dibujar_evidencia_personas(camara, imagen, personas)


def correr_demo_casa_sola(mostrar: bool = True, reloj=time.time, al_esperar=None,
                          grabar: str | None = None, fotos: list | None = None) -> list[tuple[float, str]]:
    """Corre la demo. Devuelve (segundo, tipo) de cada aviso; `fotos` recibe la foto de cada uno."""
    detector, parametros = cargar_detector()
    inicio = reloj()
    avisos: list[tuple[float, str]] = []

    def avisar(texto, imagen, tipo):
        avisos.append((round(reloj() - inicio, 1), tipo))
        if fotos is not None and imagen is not None:
            fotos.append(imagen)
        print(f"🚨 {texto} (cámara {NOMBRE}) — demo, segundo {reloj() - inicio:.1f}", flush=True)

    camara = CamaraVigilada("demo-casa-sola", NOMBRE,
                            CamaraSimuladaCasaSola(PintorCasaSola(), reloj, inicio),
                            ZONAS_CASA_SOLA, MonitorGato(ZONAS_CASA_SOLA, parametros), avisar,
                            dibujar_personas=dibujar_aviso)
    casa_sola = ParametrosPersonas(activo=True, confianza_minima=0.5, cuadros_seguidos=3,
                                   minutos_entre_avisos=10)
    motor = MotorVarias([camara], detector, CUADROS_POR_SEGUNDO, reloj=reloj,
                        registrar=lambda _texto: None, casa_sola=casa_sola)
    motor.ajustar_detector()
    fuentes = [Fuente(NOMBRE, camara.lector, camara.zonas, lambda: camara.estado)]
    visor = Visor(fuentes, "Vigilancia - modo casa sola (demo)") if mostrar else None
    escritor, grabador, proximo = None, None, inicio
    if grabar:
        grabador = Visor(fuentes)  # sin ventana: sólo compone la imagen igual que en pantalla
        grabador.ayuda_hasta = 0
        escritor = cv2.VideoWriter(grabar, cv2.VideoWriter_fourcc(*"mp4v"), CUADROS_POR_SEGUNDO,
                                   TAMANIO_GRABACION)
    print("Modo casa sola (demo): una persona dibujada pasa por la vereda y después entra al "
          "patio. Escena inventada; no se manda nada. Esc o q para salir.", flush=True)
    try:
        while reloj() < inicio + DURACION:
            if escritor and reloj() >= proximo and camara.analizadas:
                escritor.write(grabador._componer(*TAMANIO_GRABACION))
                proximo = max(proximo + 1 / CUADROS_POR_SEGUNDO, reloj())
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
        if escritor:
            escritor.release()
        cv2.destroyAllWindows()
    return avisos


__all__ = ["PERSONA", "correr_demo_casa_sola", "dibujar_persona", "posicion_persona"]
