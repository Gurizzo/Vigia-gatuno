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
    # Modo casa sola: dónde se avisa si entra una persona. Vacía = la del patio (ver zona_personas).
    personas: list[Punto] = field(default_factory=list)

    @property
    def zona_personas(self) -> list[Punto]:
        """La zona del modo casa sola; si no se dibujó, el patio. Si la cámara ve la vía
        pública, con la imagen entera cada peatón dispararía un aviso."""
        return self.personas or self.patio
    # Opcionales, para el aviso de llegada (ver porton.py): franja del riel y calle/entrada.
    riel: list[Punto] = field(default_factory=list)
    llegada: list[Punto] = field(default_factory=list)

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


class _Pista:
    """Un gato seguido a lo largo del tiempo (puede haber varios a la vez)."""

    def __init__(self, largo_suavizado: int, tiempo: float) -> None:
        self.historial: deque[Punto] = deque(maxlen=largo_suavizado)
        self.lado_confirmado: str | None = None
        self.lado_pendiente: str | None = None
        self.cuenta_pendiente = 0
        self.ultimo_punto_adentro: Punto | None = None
        self.cuenta_en_patio = 0
        self.ultima_vez = tiempo

    @property
    def posicion(self) -> Punto:
        return (median(p[0] for p in self.historial), median(p[1] for p in self.historial))


def _distancia2(a: Punto, b: Punto) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2


@dataclass
class MonitorGato:
    """Sigue a cada gato por separado y avisa si cualquiera cruza el portón.

    Seguir a uno solo no alcanza: si hay un objeto quieto que el detector confunde con un
    gato (o un segundo gato) dentro del patio, el seguimiento podía quedar "enganchado" a él
    y no ver al que sale.
    """
    zonas: Zonas
    parametros: ParametrosSeguimiento = field(default_factory=ParametrosSeguimiento)
    max_salto: float = 0.4       # distancia máxima (0-1) entre dos detecciones del mismo gato
    segundos_olvido: float = 5.0  # una pista sin detecciones durante este tiempo se descarta

    def __post_init__(self) -> None:
        self._pistas: list[_Pista] = []
        self._visto_en_patio_en: float | None = None   # None = todavía no está "armado"
        self._ausencia_avisada = False    # no volver a avisar la ausencia hasta verlo de nuevo
        self._aviso_por_ausencia = False  # el último aviso fue por tiempo sin verlo
        self._hubo_cruce = False          # salió por el portón y todavía no volvió a entrar
        self._ultima_alerta: dict[str, float] = {}

    # --- estado legible, útil para dibujar en pantalla ---------------------------------
    def _pista_principal(self) -> _Pista | None:
        return max(self._pistas, key=lambda p: p.ultima_vez, default=None)

    @property
    def posicion(self) -> Punto | None:
        pista = self._pista_principal()
        return pista.posicion if pista else None

    @property
    def lado(self) -> str | None:
        """AFUERA si algún gato confirmado está afuera; si no, el lado del más reciente."""
        lados = [p.lado_confirmado for p in self._pistas]
        if AFUERA in lados:
            return AFUERA
        pista = self._pista_principal()
        return pista.lado_confirmado if pista else None

    @property
    def armado(self) -> bool:
        return self._visto_en_patio_en is not None

    def descontar_pausa(self, segundos: float) -> None:
        """La cámara estuvo sin imagen: ese rato no cuenta como «sin ver al gato»."""
        if self._visto_en_patio_en is not None:
            self._visto_en_patio_en += segundos
        for pista in self._pistas:
            pista.ultima_vez += segundos

    # --- lógica principal ---------------------------------------------------------------
    def actualizar(self, tiempo: float, puntos: list[Punto]) -> list[Evento]:
        eventos: list[Evento] = []
        asignadas = self._asignar(tiempo, puntos)
        for pista in self._pistas:
            if pista in asignadas:
                posicion = pista.posicion
                lado = self.zonas.clasificar(posicion)
                self._procesar_presencia(tiempo, pista, posicion, lado, eventos)
                self._procesar_lado(tiempo, pista, posicion, lado, eventos)
            else:
                pista.cuenta_en_patio = 0
                pista.cuenta_pendiente = 0
        self._pistas = [p for p in self._pistas
                        if tiempo - p.ultima_vez <= self.segundos_olvido]
        self._procesar_ausencia(tiempo, eventos)
        return eventos

    def _asignar(self, tiempo: float, puntos: list[Punto]) -> set[_Pista]:
        """Asocia cada detección a la pista más cercana (voraz); las que sobran abren pista."""
        pares = sorted(((_distancia2(p.posicion, punto), i, j)
                        for i, p in enumerate(self._pistas) for j, punto in enumerate(puntos)),
                       key=lambda par: par[0])
        pistas_usadas: set[int] = set()
        puntos_usados: set[int] = set()
        for distancia, i, j in pares:
            if i in pistas_usadas or j in puntos_usados or distancia > self.max_salto ** 2:
                continue
            pistas_usadas.add(i)
            puntos_usados.add(j)
            self._pistas[i].historial.append(puntos[j])
            self._pistas[i].ultima_vez = tiempo
        asignadas = {self._pistas[i] for i in pistas_usadas}
        for j, punto in enumerate(puntos):
            if j not in puntos_usados:
                nueva = _Pista(self.parametros.largo_suavizado, tiempo)
                nueva.historial.append(punto)
                self._pistas.append(nueva)
                asignadas.add(nueva)
        return asignadas

    def _procesar_presencia(self, tiempo: float, pista: _Pista, posicion: Punto, lado: str | None,
                            eventos: list[Evento]) -> None:
        if lado != ADENTRO:
            pista.cuenta_en_patio = 0
            return
        pista.cuenta_en_patio += 1
        pista.ultimo_punto_adentro = posicion
        if self.armado or pista.cuenta_en_patio >= self.parametros.confirmaciones:
            if self._aviso_por_ausencia and self.parametros.avisar_regreso:
                eventos.append(Evento(VOLVIO, tiempo, posicion, "El gato volvió al patio."))
            self._visto_en_patio_en = tiempo
            self._ausencia_avisada = False
            self._aviso_por_ausencia = False

    def _procesar_lado(self, tiempo: float, pista: _Pista, posicion: Punto, lado: str | None,
                       eventos: list[Evento]) -> None:
        if lado is None or lado == pista.lado_confirmado:
            pista.lado_pendiente = None
            pista.cuenta_pendiente = 0
            return
        if lado != pista.lado_pendiente:
            pista.lado_pendiente = lado
            pista.cuenta_pendiente = 0
        pista.cuenta_pendiente += 1
        if pista.cuenta_pendiente < self.parametros.confirmaciones:
            return

        anterior = pista.lado_confirmado
        pista.lado_confirmado = lado
        pista.lado_pendiente = None
        pista.cuenta_pendiente = 0
        if anterior == ADENTRO and lado == AFUERA and pista.ultimo_punto_adentro is not None:
            a, b = self.zonas.porton
            if segmentos_se_cruzan(pista.ultimo_punto_adentro, posicion, a, b):
                # Ya avisamos del cruce: no hace falta avisar también la ausencia.
                self._ausencia_avisada = True
                self._aviso_por_ausencia = False
                self._hubo_cruce = True
                self._emitir(eventos, Evento(CRUZO_PORTON, tiempo, posicion,
                                             "¡El gato cruzó el portón hacia afuera!"))
        elif anterior == AFUERA and lado == ADENTRO and self._hubo_cruce:
            self._hubo_cruce = False
            if self.parametros.avisar_regreso:
                eventos.append(Evento(VOLVIO, tiempo, posicion, "El gato volvió al patio."))

    def _procesar_ausencia(self, tiempo: float, eventos: list[Evento]) -> None:
        if not self.armado or self._ausencia_avisada:
            return
        sin_ver = tiempo - self._visto_en_patio_en
        if sin_ver >= self.parametros.segundos_ausencia:
            self._ausencia_avisada = True
            self._aviso_por_ausencia = True
            ultimo = next((p.ultimo_punto_adentro for p in self._pistas if p.ultimo_punto_adentro), None)
            self._emitir(eventos, Evento(AUSENTE, tiempo, ultimo,
                                         f"Hace {int(sin_ver)} s que no se ve al gato en el patio."))

    def _emitir(self, eventos: list[Evento], evento: Evento) -> None:
        ultima = self._ultima_alerta.get(evento.tipo)
        if ultima is not None and evento.tiempo - ultima < self.parametros.espera_entre_alertas:
            return
        self._ultima_alerta[evento.tipo] = evento.tiempo
        eventos.append(evento)
