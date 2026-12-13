"""Detector de gatos con YOLOX (modelo ONNX del OpenCV Model Zoo, licencia Apache-2.0).

Corre local, en el procesador, con el módulo DNN de OpenCV. Clase COCO 15 = "cat".
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

CLASE_GATO = 15
# Vehículos de COCO (para el aviso de llegada al portón): ver porton.CLASES_VEHICULO.
from .porton import CLASES_VEHICULO  # noqa: E402,F401
TAMANIO_ENTRADA = 640
ESTRIDES = (8, 16, 32)


@dataclass
class Deteccion:
    x1: float
    y1: float
    x2: float
    y2: float
    confianza: float
    clase: int = CLASE_GATO

    def punto_de_apoyo(self, ancho: int, alto: int) -> tuple[float, float]:
        """Centro del borde de abajo del recuadro (donde apoya las patas), normalizado 0-1."""
        return ((self.x1 + self.x2) / 2 / ancho, self.y2 / alto)


class DetectorGatos:
    def __init__(self, ruta_modelo: str | Path, confianza_minima: float = 0.35) -> None:
        ruta_modelo = Path(ruta_modelo)
        if not ruta_modelo.exists():
            raise SystemExit(f"No está el modelo {ruta_modelo}. Ver modelos/LEEME.md para bajarlo.")
        self._red = cv2.dnn.readNet(str(ruta_modelo))
        self.confianza_minima = confianza_minima
        self._grillas, self._estrides = self._armar_grillas()

    @staticmethod
    def _armar_grillas() -> tuple[np.ndarray, np.ndarray]:
        grillas, estrides = [], []
        for estride in ESTRIDES:
            lado = TAMANIO_ENTRADA // estride
            xs, ys = np.meshgrid(np.arange(lado), np.arange(lado))
            grillas.append(np.stack((xs, ys), 2).reshape(-1, 2))
            estrides.append(np.full((lado * lado, 1), estride))
        return (np.concatenate(grillas).astype(np.float32),
                np.concatenate(estrides).astype(np.float32))

    def medir(self, veces: int = 2) -> float:
        """Segundos que tarda una detección (con una imagen inventada del tamaño de la cámara)."""
        imagen = np.full((1296, 2304, 3), 114, np.uint8)
        self.detectar(imagen)  # la primera siempre tarda más
        inicio = time.perf_counter()
        for _ in range(veces):
            self.detectar(imagen)
        return (time.perf_counter() - inicio) / veces

    def ajustar_hilos(self, detecciones_por_segundo: float, hilos: int = 0,
                      ocupacion: float = 0.6) -> tuple[int, float]:
        """Elige cuántos hilos usa el detector. Devuelve (hilos, segundos por detección).

        Más hilos detectan más rápido pero gastan más procesador en total (medido en una PC
        de 16 hilos: 1 hilo = 317 ms y 0,33 s de CPU; 16 hilos = 51 ms y 0,72 s de CPU). Por eso
        se usan los menos hilos que alcanzan para analizar todas las cámaras a su ritmo,
        dejando el detector ocupado como mucho `ocupacion` del tiempo. hilos > 0 lo fija a mano.
        """
        if hilos > 0:
            cv2.setNumThreads(hilos)
            return hilos, self.medir(1)
        maximo = os.cpu_count() or 4
        candidatos = sorted({h for h in (2, 4, 6, 8, 12, 16) if h < maximo} | {maximo})
        for candidato in candidatos:
            cv2.setNumThreads(candidato)
            segundos = self.medir()
            if segundos * detecciones_por_segundo <= ocupacion:
                return candidato, segundos
        return candidatos[-1], segundos

    def detectar(self, imagen_bgr: np.ndarray) -> list[Deteccion]:
        """Gatos con la confianza mínima configurada."""
        return self.detectar_clases(imagen_bgr, {CLASE_GATO: self.confianza_minima})[CLASE_GATO]

    def detectar_clases(self, imagen_bgr: np.ndarray,
                        minimos: dict[int, float]) -> dict[int, list[Deteccion]]:
        """Una sola pasada del modelo para varias clases, cada una con su confianza mínima.

        Devuelve {clase: detecciones}. Sirve para buscar gatos y vehículos en la misma imagen
        sin pagar dos veces el detector.
        """
        alto, ancho = imagen_bgr.shape[:2]
        escala = min(TAMANIO_ENTRADA / alto, TAMANIO_ENTRADA / ancho)
        nuevo_alto, nuevo_ancho = int(alto * escala), int(ancho * escala)
        lienzo = np.full((TAMANIO_ENTRADA, TAMANIO_ENTRADA, 3), 114, dtype=np.uint8)
        lienzo[:nuevo_alto, :nuevo_ancho] = cv2.resize(imagen_bgr, (nuevo_ancho, nuevo_alto))
        entrada = cv2.cvtColor(lienzo, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None].astype(np.float32)

        self._red.setInput(entrada)
        salida = self._red.forward()[0]
        return {clase: self._filtrar(salida, clase, minimo, escala, ancho, alto)
                for clase, minimo in minimos.items()}

    def _filtrar(self, salida: np.ndarray, clase: int, minimo: float, escala: float,
                 ancho: int, alto: int) -> list[Deteccion]:
        puntajes = salida[:, 4] * salida[:, 5 + clase]
        candidatos = puntajes >= minimo
        if not np.any(candidatos):
            return []
        filas = salida[candidatos]
        puntajes = puntajes[candidatos]
        centros = (filas[:, :2] + self._grillas[candidatos]) * self._estrides[candidatos]
        medidas = np.exp(filas[:, 2:4]) * self._estrides[candidatos]
        cajas = np.concatenate((centros - medidas / 2, medidas), axis=1) / escala  # x, y, w, h

        indices = cv2.dnn.NMSBoxes(cajas.tolist(), puntajes.tolist(), minimo, 0.45)
        detecciones = []
        for i in np.array(indices).flatten():
            x, y, w, h = cajas[i]
            # float() de Python: con numpy.float32 el JSON de estado (estado.py) fallaba.
            detecciones.append(Deteccion(float(max(0.0, x)), float(max(0.0, y)),
                                         float(min(ancho, x + w)), float(min(alto, y + h)),
                                         float(puntajes[i]), clase))
        return detecciones
