"""Lectura del flujo RTSP en un hilo aparte, quedándose siempre con la imagen más nueva."""

from __future__ import annotations

import os
import threading
import time

import cv2
import numpy as np


class LectorCamara:
    """Lee el flujo continuamente (para que no se acumule atraso) y se reconecta si se corta."""

    def __init__(self, url: str, transporte: str = "tcp") -> None:
        self._url = url  # contiene la clave: nunca imprimir
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = f"rtsp_transport;{transporte}"
        # Los avisos internos de OpenCV/FFmpeg pueden incluir la URL con la clave: silenciarlos.
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
        self._imagen: np.ndarray | None = None
        self._momento = 0.0
        self._candado = threading.Lock()
        self._activo = False
        self._hilo: threading.Thread | None = None
        self.conectado = False

    def iniciar(self) -> "LectorCamara":
        self._activo = True
        self._hilo = threading.Thread(target=self._bucle, daemon=True)
        self._hilo.start()
        return self

    def detener(self) -> None:
        self._activo = False
        if self._hilo:
            self._hilo.join(timeout=5)

    def ultima_imagen(self) -> tuple[np.ndarray | None, float]:
        with self._candado:
            return self._imagen, self._momento

    def esperar_imagen(self, segundos: float = 15) -> np.ndarray | None:
        limite = time.time() + segundos
        while time.time() < limite:
            imagen, _ = self.ultima_imagen()
            if imagen is not None:
                return imagen
            time.sleep(0.1)
        return None

    def _bucle(self) -> None:
        espera = 1.0
        while self._activo:
            captura = cv2.VideoCapture(self._url, cv2.CAP_FFMPEG)
            if not captura.isOpened():
                self.conectado = False
                print(f"No se pudo abrir la cámara; reintento en {espera:.0f} s.")
                time.sleep(espera)
                espera = min(espera * 2, 30)
                continue
            self.conectado = True
            espera = 1.0
            while self._activo:
                ok, imagen = captura.read()
                if not ok:
                    print("Se cortó el video; reconectando…")
                    break
                with self._candado:
                    self._imagen = imagen
                    self._momento = time.time()
            captura.release()
            self.conectado = False


def capturar_una_imagen(url: str, transporte: str = "tcp") -> np.ndarray | None:
    lector = LectorCamara(url, transporte).iniciar()
    try:
        return lector.esperar_imagen()
    finally:
        lector.detener()
