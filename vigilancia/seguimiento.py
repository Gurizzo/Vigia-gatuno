"""Lógica de seguimiento del gato: decide cuándo cruzó el portón o cuándo dejó de verse.

No sabe nada de la cámara ni del detector: recibe, en cada instante, la lista de puntos
donde se detectó un gato (coordenadas normalizadas 0-1) y devuelve eventos. Así se puede
probar con recorridos inventados.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from statistics import median

from .geometria import Punto, lado_de_linea, punto_en_poligono, segmentos_se_cruzan

CRUZO_PORTON = "cruzo_porton"
AUSENTE = "ausente"
VOLVIO = "volvio"

ADENTRO = "adentro"
AFUERA = "afuera"


@dataclass
class Zonas:
    """Patio (polígono), línea del portón (dos puntos) y de qué lado de la línea es afuera."""
    patio: list[Punto]
    porton: tuple[Punto, Punto]
    signo_afuera: int  # +1 o -1: signo de lado_de_linea() para los puntos de afuera

    def clasificar(self, punto: Punto) -> str | None:
        """ADENTRO si está en el patio, AFUERA si está del lado de afuera del portón, si no None."""
        if punto_en_poligono(punto, self.patio):
            return ADENTRO
        a, b = self.porton
        if lado_de_linea(punto, a, b) * self.signo_afuera > 0:
            return AFUERA
        return None


@dataclass
class Evento:
    tipo: str
    tiempo: float
    punto: Punto | None
    mensaje: str


@dataclass
class ParametrosSeguimiento:
    segundos_ausencia: float = 60.0
    confirmaciones: int = 2          # detecciones seguidas para dar por buena una posición
    espera_entre_alertas: float = 120.0
    avisar_regreso: bool = True
    largo_suavizado: int = 3         # mediana de las últimas N posiciones


@dataclass
class MonitorGato:
    zonas: Zonas
    parametros: ParametrosSeguimiento = field(default_factory=ParametrosSeguimiento)

    def __post_init__(self) -> None:
        self._historial: deque[Punto] = deque(maxlen=self.parametros.largo_suavizado)
        self._lado_confirmado: str | None = None
        self._lado_pendiente: str | None = None
        self._cuenta_pendiente = 0
        self._ultimo_punto_adentro: Punto | None = None
        self._cuenta_en_patio = 0
        self._visto_en_patio_en: float | None = None   # None = todavía no está "armado"
        self._ausencia_avisada = False
        self._ultima_alerta: dict[str, float] = {}

    # --- estado legible, útil para dibujar en pantalla ---------------------------------
    @property
    def posicion(self) -> Punto | None:
        if not self._historial:
            return None
        return (median(p[0] for p in self._historial), median(p[1] for p in self._historial))

    @property
    def lado(self) -> str | None:
        return self._lado_confirmado

    @property
    def armado(self) -> bool:
        return self._visto_en_patio_en is not None

    # --- lógica principal ---------------------------------------------------------------
    def actualizar(self, tiempo: float, puntos: list[Punto]) -> list[Evento]:
        eventos: list[Evento] = []
        if puntos:
            self._historial.append(self._elegir_punto(puntos))
            posicion = self.posicion
            lado = self.zonas.clasificar(posicion)
            self._procesar_presencia(tiempo, posicion, lado, eventos)
            self._procesar_lado(tiempo, posicion, lado, eventos)
        else:
            self._cuenta_en_patio = 0
            self._cuenta_pendiente = 0
        self._procesar_ausencia(tiempo, eventos)
        return eventos

    def _elegir_punto(self, puntos: list[Punto]) -> Punto:
        """Con varios gatos detectados, sigue al más cercano a la última posición."""
        anterior = self.posicion
        if anterior is None:
            en_patio = [p for p in puntos if self.zonas.clasificar(p) == ADENTRO]
            return (en_patio or puntos)[0]
        return min(puntos, key=lambda p: (p[0] - anterior[0]) ** 2 + (p[1] - anterior[1]) ** 2)

    def _procesar_presencia(self, tiempo: float, posicion: Punto, lado: str | None,
                            eventos: list[Evento]) -> None:
        if lado != ADENTRO:
            self._cuenta_en_patio = 0
            return
        self._cuenta_en_patio += 1
        self._ultimo_punto_adentro = posicion
        if self.armado or self._cuenta_en_patio >= self.parametros.confirmaciones:
            if self._ausencia_avisada and self.parametros.avisar_regreso:
                eventos.append(Evento(VOLVIO, tiempo, posicion, "El gato volvió al patio."))
            self._visto_en_patio_en = tiempo
            self._ausencia_avisada = False

    def _procesar_lado(self, tiempo: float, posicion: Punto, lado: str | None,
                       eventos: list[Evento]) -> None:
        if lado is None or lado == self._lado_confirmado:
            self._lado_pendiente = None
            self._cuenta_pendiente = 0
            return
        if lado != self._lado_pendiente:
            self._lado_pendiente = lado
            self._cuenta_pendiente = 0
        self._cuenta_pendiente += 1
        if self._cuenta_pendiente < self.parametros.confirmaciones:
            return

        anterior = self._lado_confirmado
        self._lado_confirmado = lado
        self._lado_pendiente = None
        self._cuenta_pendiente = 0
        if anterior == ADENTRO and lado == AFUERA and self._ultimo_punto_adentro is not None:
            a, b = self.zonas.porton
            if segmentos_se_cruzan(self._ultimo_punto_adentro, posicion, a, b):
                # Ya avisamos del cruce: no hace falta avisar también la ausencia.
                self._ausencia_avisada = True
                self._emitir(eventos, Evento(CRUZO_PORTON, tiempo, posicion,
                                             "¡El gato cruzó el portón hacia afuera!"))

    def _procesar_ausencia(self, tiempo: float, eventos: list[Evento]) -> None:
        if not self.armado or self._ausencia_avisada:
            return
        sin_ver = tiempo - self._visto_en_patio_en
        if sin_ver >= self.parametros.segundos_ausencia:
            self._ausencia_avisada = True
            self._emitir(eventos, Evento(AUSENTE, tiempo, self._ultimo_punto_adentro,
                                         f"Hace {int(sin_ver)} s que no se ve al gato en el patio."))

    def _emitir(self, eventos: list[Evento], evento: Evento) -> None:
        ultima = self._ultima_alerta.get(evento.tipo)
        if ultima is not None and evento.tiempo - ultima < self.parametros.espera_entre_alertas:
            return
        self._ultima_alerta[evento.tipo] = evento.tiempo
        eventos.append(evento)
