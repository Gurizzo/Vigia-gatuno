"""Detector de gatos con YOLOX (modelo ONNX del OpenCV Model Zoo, licencia Apache-2.0).

Corre local, en el procesador, con el módulo DNN de OpenCV. Clase COCO 15 = "cat".
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

CLASE_GATO = 15
TAMANIO_ENTRADA = 640
ESTRIDES = (8, 16, 32)


@dataclass
class Deteccion:
    x1: float
    y1: float
    x2: float
    y2: float
    confianza: float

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

    def detectar(self, imagen_bgr: np.ndarray) -> list[Deteccion]:
        alto, ancho = imagen_bgr.shape[:2]
        escala = min(TAMANIO_ENTRADA / alto, TAMANIO_ENTRADA / ancho)
        nuevo_alto, nuevo_ancho = int(alto * escala), int(ancho * escala)
        lienzo = np.full((TAMANIO_ENTRADA, TAMANIO_ENTRADA, 3), 114, dtype=np.uint8)
        lienzo[:nuevo_alto, :nuevo_ancho] = cv2.resize(imagen_bgr, (nuevo_ancho, nuevo_alto))
        entrada = cv2.cvtColor(lienzo, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None].astype(np.float32)

        self._red.setInput(entrada)
        salida = self._red.forward()[0]

        puntajes = salida[:, 4] * salida[:, 5 + CLASE_GATO]
        candidatos = puntajes >= self.confianza_minima
        if not np.any(candidatos):
            return []
        filas = salida[candidatos]
        puntajes = puntajes[candidatos]
        centros = (filas[:, :2] + self._grillas[candidatos]) * self._estrides[candidatos]
        medidas = np.exp(filas[:, 2:4]) * self._estrides[candidatos]
        cajas = np.concatenate((centros - medidas / 2, medidas), axis=1) / escala  # x, y, w, h

        indices = cv2.dnn.NMSBoxes(cajas.tolist(), puntajes.tolist(), self.confianza_minima, 0.45)
        detecciones = []
        for i in np.array(indices).flatten():
            x, y, w, h = cajas[i]
            detecciones.append(Deteccion(max(0.0, x), max(0.0, y), min(ancho, x + w),
                                         min(alto, y + h), float(puntajes[i])))
        return detecciones
