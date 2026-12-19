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
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

import numpy as np

from .estado import EstadoMotor, escribir_estado, normalizar
from .personas import (CLASE_PERSONA, PERSONA, TEXTO_AVISO, ZONA_HORARIA, ParametrosPersonas,
                       VigiaPersonas)
from .porton import CLASES_VEHICULO, LLEGADA, VigiaPorton
from .seguimiento import Evento, MonitorGato, Zonas

CLASE_GATO = 15  # COCO "cat" (igual que detector.CLASE_GATO, sin importar OpenCV)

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
    # La foto del aviso de persona (zona de personas y sus recuadros); sin esto, la imagen tal cual.
    dibujar_personas: Callable[["CamaraVigilada", np.ndarray, list], np.ndarray] | None = None
    estado: EstadoMotor = field(default_factory=EstadoMotor)
    momento_anterior: float = 0.0     # momento de la última imagen analizada
    proximo: float = 0.0              # cuándo le toca el próximo análisis
    sin_imagen_desde: float | None = None
    caida_avisada: bool = False
    analizadas: int = 0
    personas: VigiaPersonas | None = None  # modo casa sola (lo arma el motor)

    @property
    def con_imagen(self) -> bool:
        return self.sin_imagen_desde is None


class MotorVarias:
    """Reparte el detector entre las cámaras y maneja las caídas de cada una."""

    def __init__(self, camaras: list[CamaraVigilada], detector, imagenes_por_segundo: float,
                 segundos_imagen_vieja: float = 10.0, minutos_aviso_caida: float = 5.0,
                 reloj: Callable[[], float] = time.time,
                 registrar: Callable[[str], None] = print,
                 casa_sola: ParametrosPersonas | None = None,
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
        # Modo casa sola: se puede cambiar mientras vigila (ventana o /casasola en Telegram).
        self.casa_sola = casa_sola or ParametrosPersonas()
        self._en_horario: bool | None = None  # para avisar en el registro cuando cambia
        self.porton = porton  # aviso de llegada al portón (opcional, ver porton.py)
        inicio = reloj()
        for camara in camaras:
            camara.personas = VigiaPersonas(camara.zonas.zona_personas)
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
        alarma = self._alarma_activa(camara)
        porton = self.porton
        es_llegada = porton is not None and camara.id == porton.parametros.camara_llegada
        detecciones, personas, vehiculos = self._detectar(imagen, alarma, es_llegada)
        puntos = [d.punto_de_apoyo(ancho, alto) for d in detecciones]
        eventos = camara.monitor.actualizar(momento, puntos)
        monitor = camara.monitor
        anterior = camara.estado
        camara.estado = EstadoMotor(self.reloj(), monitor.lado or "", monitor.armado,
                                    normalizar(detecciones, ancho, alto),
                                    anterior.ultimo_aviso, anterior.momento_aviso,
                                    personas=normalizar(personas, ancho, alto),
                                    casa_sola=alarma)
        if eventos:
            evidencia = (camara.dibujar_evidencia(camara, imagen, detecciones)
                         if camara.dibujar_evidencia else imagen)
            for evento in eventos:
                camara.avisar(evento.mensaje, evidencia, evento.tipo)
            camara.estado.ultimo_aviso = eventos[-1].mensaje
            camara.estado.momento_aviso = self.reloj()
        self._avisar_personas(camara, imagen, momento, personas, alarma)
        if porton is not None:
            self._analizar_porton(camara, imagen, momento, vehiculos)
        self._publicar(camara)
        return eventos

    def _alarma_activa(self, camara: CamaraVigilada) -> bool:
        """Interruptor, cámara y horario (hora de Montevideo, según el reloj del motor)."""
        ahora = datetime.fromtimestamp(self.reloj(), ZONA_HORARIA)
        en_horario = self.casa_sola.activo and self.casa_sola.en_horario(ahora)
        if self.casa_sola.activo and en_horario != self._en_horario:
            if self._en_horario is not None:
                self.registrar("Alarma de personas: " + (
                    "empieza el horario, vigilando." if en_horario else
                    f"fuera del horario ({self.casa_sola.describir_cuando()}), en pausa."))
            self._en_horario = en_horario
        return self.casa_sola.vigila(camara.id, ahora)

    def _detectar(self, imagen: np.ndarray, alarma: bool,
                  es_llegada: bool = False) -> tuple[list, list, list | None]:
        """(gatos, personas, vehículos). Una sola pasada del modelo da todas las clases que hacen
        falta: con la alarma de personas activa se suman las personas y en la cámara de llegada
        del portón, los vehículos. Si no hace falta ninguna, sólo gatos. Los vehículos son None
        fuera de la cámara de llegada y vienen normalizados (0-1) con su tipo."""
        minimos: dict[int, float] = {}
        if es_llegada:
            minimos.update(self.porton.minimos_llegada(
                getattr(self.detector, "confianza_minima", 0.35)))
        if alarma:
            minimos[CLASE_PERSONA] = self.casa_sola.confianza_minima
        # El detector real tiene detectar_escena (mosaico, perro como gato y filtro de personas);
        # los simulados de las pruebas, sólo detectar/detectar_clases.
        escena = getattr(self.detector, "detectar_escena", None)
        if escena is None and (not minimos or not hasattr(self.detector, "detectar_clases")):
            return self.detector.detectar(imagen), [], ([] if es_llegada else None)
        minimos.setdefault(CLASE_GATO, getattr(self.detector, "confianza_minima", 0.35))
        clases = (escena or self.detector.detectar_clases)(imagen, minimos)
        vehiculos = None
        if es_llegada:
            alto, ancho = imagen.shape[:2]
            vehiculos = [(CLASES_VEHICULO[clase],
                          (d.x1 / ancho, d.y1 / alto, d.x2 / ancho, d.y2 / alto))
                         for clase in CLASES_VEHICULO for d in clases.get(clase, [])]
        return clases.get(CLASE_GATO, []), clases.get(CLASE_PERSONA, []), vehiculos

    def _avisar_personas(self, camara: CamaraVigilada, imagen: np.ndarray, momento: float,
                         personas: list, alarma: bool) -> None:
        alto, ancho = imagen.shape[:2]
        parametros = self.casa_sola
        if not alarma:  # apagada en esta cámara o fuera del horario: como el interruptor
            parametros = ParametrosPersonas(activo=False)
        avisar = camara.personas.actualizar(momento, personas, ancho, alto, parametros)
        if not avisar:
            return
        foto = camara.dibujar_personas(camara, imagen, avisar) if camara.dibujar_personas else imagen
        camara.avisar(TEXTO_AVISO, foto, PERSONA)
        camara.estado.ultimo_aviso = TEXTO_AVISO
        camara.estado.momento_aviso = self.reloj()

    def cambiar_casa_sola(self, parametros: ParametrosPersonas) -> None:
        if parametros.activo != self.casa_sola.activo:
            self.registrar("Modo casa sola " + (
                f"ACTIVADO ({parametros.describir_cuando()}): aviso si entra una persona."
                if parametros.activo else "desactivado."))
        elif parametros.activo and (parametros.modo, parametros.desde, parametros.hasta) != (
                self.casa_sola.modo, self.casa_sola.desde, self.casa_sola.hasta):
            self.registrar(f"Alarma de personas: ahora vigila {parametros.describir_cuando()}.")
        self._en_horario = None
        for camara in self.camaras:
            antes = camara.id not in self.casa_sola.camaras_sin_alarma
            ahora = camara.id not in parametros.camaras_sin_alarma
            if antes != ahora:
                self.registrar(f"Alarma de personas en «{camara.nombre}»: "
                               + ("prendida." if ahora else "apagada."))
        self.casa_sola = parametros

    # --- aviso de llegada al portón ---------------------------------------------------------
    def camara_del_riel(self) -> CamaraVigilada | None:
        if self.porton is None:
            return None
        return next((c for c in self.camaras if c.id == self.porton.parametros.camara_riel), None)

    def _analizar_porton(self, camara: CamaraVigilada, imagen: np.ndarray, momento: float,
                         vehiculos) -> None:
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
        # Predeterminado «entera»: la imagen de la cámara de llegada (sirve para saber qué auto
        # llegó). Puede mostrar la calle, matrículas o peatones, y queda en evidencias: por eso
        # «riel» manda sólo el recorte del riel (patio propio; sin imagen del riel, sin foto).
        foto = aviso.foto
        if porton.parametros.foto_llegada == "entera" and imagen is not None:
            foto = imagen.copy()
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
