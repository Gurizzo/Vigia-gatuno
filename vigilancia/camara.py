"""Lectura del flujo RTSP en un hilo aparte, quedándose siempre con la imagen más nueva."""

from __future__ import annotations

import os
import threading
import time

import cv2
import numpy as np


ESPERA_MAXIMA = 60.0          # segundos entre reintentos, como mucho
CUADROS_CONEXION_ESTABLE = 50  # con estos cuadros seguidos, la espera vuelve a empezar de 1 s
# Sin estos topes, una cámara que se cuelga sin cortar la conexión deja el hilo trabado.
TIEMPO_MAXIMO_APERTURA_MS = 15000
TIEMPO_MAXIMO_LECTURA_MS = 10000
# OpenCV decodifica con un hilo por núcleo (16 en la PC de prueba) y cada hilo guarda sus
# cuadros: ~405 MB por cámara de 2304×1296. Con 2 hilos son ~75 MB, el mismo ritmo (12 cuadros/s)
# y menos procesador. Medido el 11/12/2026 con la XM533.
HILOS_DECODIFICACION = 2


def siguiente_espera(espera: float) -> float:
    """Espera creciente entre reintentos: 1, 2, 4, 8… hasta ESPERA_MAXIMA."""
    return min(espera * 2, ESPERA_MAXIMA)


class LectorCamara:
    """Lee el flujo continuamente (para que no se acumule atraso) y se reconecta si se corta.

    Si la cámara no responde, reintenta con una espera creciente (ver siguiente_espera), así
    una cámara caída no gasta procesador ni llena el registro.
    """

    def __init__(self, url: str, transporte: str = "tcp", nombre: str = "la cámara") -> None:
        self._url = url  # contiene la clave: nunca imprimir
        self.nombre = nombre
        os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = f"rtsp_transport;{transporte}"
        # Los avisos internos de OpenCV/FFmpeg pueden incluir la URL con la clave: silenciarlos.
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
        self._imagen: np.ndarray | None = None
        self._momento = 0.0
        self._candado = threading.Lock()
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None
        self.conectado = False

    def iniciar(self) -> "LectorCamara":
        self._parar.clear()
        self._hilo = threading.Thread(target=self._bucle, daemon=True)
        self._hilo.start()
        return self

    def detener(self) -> None:
        self._parar.set()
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

    def _abrir(self) -> cv2.VideoCapture:
        return cv2.VideoCapture(self._url, cv2.CAP_FFMPEG,
                                [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, TIEMPO_MAXIMO_APERTURA_MS,
                                 cv2.CAP_PROP_READ_TIMEOUT_MSEC, TIEMPO_MAXIMO_LECTURA_MS,
                                 cv2.CAP_PROP_N_THREADS, HILOS_DECODIFICACION])

    def _bucle(self) -> None:
        espera = 1.0
        while not self._parar.is_set():
            captura = self._abrir()
            cuadros = 0
            if captura.isOpened():
                self.conectado = True
                while not self._parar.is_set():
                    ok, imagen = captura.read()
                    if not ok:
                        break
                    cuadros += 1
                    with self._candado:
                        self._imagen = imagen
                        self._momento = time.time()
            captura.release()
            self.conectado = False
            if self._parar.is_set():
                break
            if cuadros >= CUADROS_CONEXION_ESTABLE:
                espera = 1.0
            motivo = "se cortó el video" if cuadros else "no se pudo abrir"
            if espera < ESPERA_MAXIMA:  # cuando llega al máximo deja de repetirlo
                print(f"{self.nombre}: {motivo}; reintento en {espera:.0f} s.", flush=True)
            self._parar.wait(espera)
            espera = siguiente_espera(espera)


def capturar_una_imagen(url: str, transporte: str = "tcp") -> np.ndarray | None:
    lector = LectorCamara(url, transporte).iniciar()
    try:
        return lector.esperar_imagen()
    finally:
        lector.detener()
