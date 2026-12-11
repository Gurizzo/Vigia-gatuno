"""Vigilancia de varias cámaras a la vez con un solo detector compartido.

Cada cámara tiene su propio lector (un hilo que trae el video), sus zonas, su seguimiento y
su estado. El detector YOLOX es uno solo y analiza por turnos: en cada vuelta elige, entre
las cámaras que ya tienen una imagen nueva y a las que les toca, la que más espera. Así la
memoria del modelo no se multiplica por cámara y, si el procesador no da abasto, todas las
cámaras bajan su ritmo por igual en vez de atrasarse una.

Este módulo no sabe de OpenCV ni de Telegram: recibe el detector, los lectores y una función
para avisar, así se prueba con cámaras y detectores simulados (tests/test_motor.py).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

import numpy as np

from .estado import EstadoMotor, escribir_estado, normalizar
from .porton import CLASE_GATO, CLASES_VEHICULO, LLEGADA, VigiaPorton
from .seguimiento import Evento, MonitorGato, Zonas

CAMARA_CAIDA = "camara_caida"
CAMARA_VOLVIO = "camara_volvio"


class Lector(Protocol):
    def ultima_imagen(self) -> tuple[np.ndarray | None, float]: ...


# avisar(texto, imagen o None, tipo)
Aviso = Callable[[str, "np.ndarray | None", str], object]


@dataclass
class CamaraVigilada:
    id: str
    nombre: str
    lector: Lector
    zonas: Zonas
    monitor: MonitorGato
    avisar: Aviso
    archivo_estado: Path | None = None
    dibujar_evidencia: Callable[["CamaraVigilada", np.ndarray, list], np.ndarray] | None = None
    estado: EstadoMotor = field(default_factory=EstadoMotor)
    momento_anterior: float = 0.0     # momento de la última imagen analizada
    proximo: float = 0.0              # cuándo le toca el próximo análisis
    sin_imagen_desde: float | None = None
    caida_avisada: bool = False
    analizadas: int = 0

    @property
    def con_imagen(self) -> bool:
        return self.sin_imagen_desde is None


class MotorVarias:
    """Reparte el detector entre las cámaras y maneja las caídas de cada una."""

    def __init__(self, camaras: list[CamaraVigilada], detector, imagenes_por_segundo: float,
                 segundos_imagen_vieja: float = 10.0, minutos_aviso_caida: float = 5.0,
                 reloj: Callable[[], float] = time.time,
                 registrar: Callable[[str], None] = print,
                 porton: VigiaPorton | None = None) -> None:
        if not camaras:
            raise ValueError("No hay cámaras para vigilar.")
        self.camaras = camaras
        self.detector = detector
        self.intervalo = 1 / imagenes_por_segundo
        self.segundos_imagen_vieja = segundos_imagen_vieja
        self.segundos_aviso_caida = minutos_aviso_caida * 60
        self.reloj = reloj
        self.registrar = registrar
        self.porton = porton  # aviso de llegada al portón (opcional, ver porton.py)
        inicio = reloj()
        for camara in camaras:
            camara.sin_imagen_desde = inicio  # hasta que llegue la primera imagen
            camara.estado = EstadoMotor(inicio, conectada=False)

    # --- conexión ---------------------------------------------------------------------------
    def _imagen_nueva(self, camara: CamaraVigilada, ahora: float):
        """(imagen, momento) si hay una imagen sin analizar y fresca; si no, None."""
        imagen, momento = camara.lector.ultima_imagen()
        if imagen is None or ahora - momento > self.segundos_imagen_vieja:
            # Si la imagen quedó congelada, la cámara está caída desde la última que mandó.
            self._sin_imagen(camara, ahora, momento if imagen is not None else ahora)
            return None
        self._con_imagen(camara, ahora)
        if momento == camara.momento_anterior:
            return None
        return imagen, momento

    def _sin_imagen(self, camara: CamaraVigilada, ahora: float, desde: float) -> None:
        if camara.sin_imagen_desde is None:
            camara.sin_imagen_desde = desde
            self.registrar(f"{camara.nombre}: sin imagen; reconectando…")
        sin_imagen = ahora - camara.sin_imagen_desde
        if not camara.caida_avisada and sin_imagen >= self.segundos_aviso_caida:
            camara.caida_avisada = True  # una sola vez por caída
            camara.avisar(f"La cámara no manda imagen hace {int(sin_imagen // 60)} min. "
                          "Las demás siguen vigilando.", None, CAMARA_CAIDA)
        if camara.estado.conectada or ahora - camara.estado.momento >= 1:
            camara.estado = EstadoMotor(ahora, camara.estado.lado, camara.estado.armado, [],
                                        camara.estado.ultimo_aviso, camara.estado.momento_aviso,
                                        conectada=False)
            self._publicar(camara)

    def _con_imagen(self, camara: CamaraVigilada, ahora: float) -> None:
        if camara.sin_imagen_desde is None:
            return
        pausa = ahora - camara.sin_imagen_desde
        if camara.analizadas:  # no es la primera imagen: volvió después de una caída
            camara.monitor.descontar_pausa(pausa)
            self.registrar(f"{camara.nombre}: volvió la imagen (estuvo {int(pausa)} s sin imagen).")
        else:
            self.registrar(f"{camara.nombre}: conectada.")
        if camara.caida_avisada:
            camara.avisar(f"La cámara volvió a mandar imagen después de {int(pausa // 60)} min.",
                          None, CAMARA_VOLVIO)
        camara.sin_imagen_desde = None
        camara.caida_avisada = False

    # --- análisis ---------------------------------------------------------------------------
    def vuelta(self) -> CamaraVigilada | None:
        """Revisa todas las cámaras y analiza una (la que más espera). Devuelve cuál, o None."""
        ahora = self.reloj()
        listas = []
        for camara in self.camaras:
            nueva = self._imagen_nueva(camara, ahora)
            if nueva is not None and camara.proximo <= ahora:
                listas.append((camara, *nueva))
        if not listas:
            return None
        camara, imagen, momento = min(listas, key=lambda par: par[0].proximo)
        # El turno se cuenta desde que tocaba, no desde ahora, para mantener el ritmo pedido;
        # pero si quedó muy atrás (procesador saturado) no se acumulan turnos.
        camara.proximo = max(camara.proximo + self.intervalo, ahora)
        self.analizar(camara, imagen, momento)
        return camara

    def analizar(self, camara: CamaraVigilada, imagen: np.ndarray, momento: float) -> list[Evento]:
        """Detecta, sigue y avisa con una imagen de esa cámara (también lo usa --video)."""
        camara.momento_anterior = momento
        camara.analizadas += 1
        alto, ancho = imagen.shape[:2]
        porton = self.porton
        es_llegada = porton is not None and camara.id == porton.parametros.camara_llegada
        vehiculos = None
        if es_llegada:
            # Una sola pasada del detector para los gatos y los vehículos de esta cámara.
            confianza = getattr(self.detector, "confianza_minima", 0.35)
            resultado = self.detector.detectar_clases(imagen, porton.minimos_llegada(confianza))
            detecciones = resultado[CLASE_GATO]
            vehiculos = [(CLASES_VEHICULO[clase], (d.x1 / ancho, d.y1 / alto, d.x2 / ancho, d.y2 / alto))
                         for clase in CLASES_VEHICULO for d in resultado.get(clase, [])]
        else:
            detecciones = self.detector.detectar(imagen)
        puntos = [d.punto_de_apoyo(ancho, alto) for d in detecciones]
        eventos = camara.monitor.actualizar(momento, puntos)
        monitor = camara.monitor
        anterior = camara.estado
        camara.estado = EstadoMotor(self.reloj(), monitor.lado or "", monitor.armado,
                                    normalizar(detecciones, ancho, alto),
                                    anterior.ultimo_aviso, anterior.momento_aviso)
        if eventos:
            evidencia = (camara.dibujar_evidencia(camara, imagen, detecciones)
                         if camara.dibujar_evidencia else imagen)
            for evento in eventos:
                camara.avisar(evento.mensaje, evidencia, evento.tipo)
            camara.estado.ultimo_aviso = eventos[-1].mensaje
            camara.estado.momento_aviso = self.reloj()
        if porton is not None:
            self._analizar_porton(camara, imagen, momento, vehiculos, detecciones)
        self._publicar(camara)
        return eventos

    # --- aviso de llegada al portón ---------------------------------------------------------
    def camara_del_riel(self) -> CamaraVigilada | None:
        if self.porton is None:
            return None
        return next((c for c in self.camaras if c.id == self.porton.parametros.camara_riel), None)

    def _analizar_porton(self, camara: CamaraVigilada, imagen: np.ndarray, momento: float,
                         vehiculos, detecciones) -> None:
        porton = self.porton
        if camara.id == porton.parametros.camara_riel:
            porton.analizar_riel(self.detector, imagen, momento)
            camara.estado.riel = porton.estado_riel(momento, True)[0]
        if vehiculos is None:
            return
        riel = self.camara_del_riel()
        aviso = porton.analizar_llegada(momento, vehiculos, riel is not None and riel.con_imagen)
        if aviso is None:
            return
        foto = aviso.foto
        if foto is None:  # sin imagen del riel: se manda la de la llegada
            foto = (camara.dibujar_evidencia(camara, imagen, detecciones)
                    if camara.dibujar_evidencia else imagen)
        camara.avisar(aviso.texto, foto, LLEGADA)
        camara.estado.ultimo_aviso = aviso.texto
        camara.estado.momento_aviso = self.reloj()

    def _publicar(self, camara: CamaraVigilada) -> None:
        if camara.archivo_estado:
            escribir_estado(camara.archivo_estado, camara.estado)

    @property
    def detecciones_por_segundo(self) -> float:
        """Lo que se le pide al detector: imágenes por segundo de todas las cámaras juntas
        (más el riel: hasta `tramos_maximos` pasadas por segundo en su cámara)."""
        demanda = len(self.camaras) / self.intervalo
        if self.camara_del_riel() is not None:
            p = self.porton.parametros
            demanda += p.tramos_maximos / p.segundos_entre_riel
        return demanda

    def ajustar_detector(self, hilos: int = 0) -> None:
        """Elige los hilos del detector según cuántas cámaras hay (ver DetectorGatos)."""
        if not hasattr(self.detector, "ajustar_hilos"):
            return
        demanda = self.detecciones_por_segundo
        hilos, segundos = self.detector.ajustar_hilos(demanda, hilos)
        self.registrar(f"Detector: {hilos} hilos, {segundos * 1000:.0f} ms por imagen, para "
                       f"{len(self.camaras)} cámara(s) a {1 / self.intervalo:g} imágenes/s cada una.")
        if segundos * demanda > 0.9:
            self.registrar("El procesador no alcanza para ese ritmo: cada cámara se va a analizar "
                           "menos veces por segundo. Se puede bajar «imagenes_por_segundo» en "
                           "config.yaml.")

    def espera_sugerida(self) -> float:
        """Cuánto dormir hasta que a alguna cámara le toque (entre 10 ms y 100 ms)."""
        falta = min(c.proximo for c in self.camaras) - self.reloj()
        return min(0.1, max(0.01, falta))

    def borrar_estados(self) -> None:
        for camara in self.camaras:
            if camara.archivo_estado:
                camara.archivo_estado.unlink(missing_ok=True)
