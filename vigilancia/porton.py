"""Aviso al llegar en auto: ¿está el gato sobre el riel del portón corredizo?

La app NO controla el portón: sólo avisa. Dos zonas nuevas, que se dibujan por cámara:
- **riel**: la franja del riel. Se analiza recortada (a más resolución que la imagen entera),
  porque el gato acostado es una figura baja y chica.
- **llegada**: la calle o la entrada frente al portón. Un vehículo que se queda quieto (o se
  acerca) ahí `segundos_llegada` segundos cuenta como «llegó»; uno que pasa de largo, no.

Al llegar un vehículo se avisa el estado del riel: LIBRE, GATO o DUDA. **Ante la duda nunca se
dice "libre"**: si la cámara del riel está caída, la imagen es mala (oscura, sin contraste) o
hay algo parecido a un gato con poca confianza, el aviso es «no puedo confirmar».

Este módulo es puro (sin OpenCV ni Telegram), así se prueba con escenas inventadas.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .geometria import Punto, punto_en_poligono

LIBRE = "libre"
GATO = "gato"
DUDA = "duda"
LLEGADA = "llegada"

# Confianza mínima del gato EN EL RIEL según la sensibilidad elegida en la ventana. Más
# sensible = avisa «gato» con menos confianza (más falsas alarmas, menos gatos sin ver).
SENSIBILIDADES = {"baja": 0.45, "media": 0.30, "alta": 0.20}
# Por debajo de la sensibilidad pero por encima de esto: «algo que podría ser el gato» → DUDA.
CONFIANZA_DUDOSA = 0.12

MENSAJES = {
    LIBRE: "✅ el riel está libre",
    GATO: "⚠️ ¡el gato está sobre el riel!",
    DUDA: "❓ no puedo confirmar si el riel está libre",
}
NOMBRES_VEHICULO = {"auto": "un auto", "moto": "una moto", "omnibus": "un ómnibus",
                    "camion": "un camión"}


FOTOS_LLEGADA = ("entera", "riel")


@dataclass
class ParametrosPorton:
    """Lo que se elige en la ventana (y unos valores técnicos con su predeterminado)."""
    activo: bool = False
    camara_riel: str = ""
    camara_llegada: str = ""
    segundos_llegada: float = 4.0       # quieto (o acercándose) este tiempo = llegó
    sensibilidad: str = "media"         # baja, media o alta (ver SENSIBILIDADES)
    minutos_entre_avisos: float = 5.0   # no repetir el aviso de llegada antes de esto
    foto_llegada: str = "entera"        # «entera»: la imagen de la cámara de llegada; «riel»: el recorte
    # técnicos
    movimiento_maximo: float = 0.12     # fracción del ancho que puede moverse en esos segundos
    segundos_memoria_riel: float = 20.0  # un gato visto hace menos que esto sigue «en el riel»
    imagenes_limpias: int = 3           # análisis seguidos sin nada para decir «libre»
    segundos_riel_viejo: float = 10.0   # sin análisis del riel hace más que esto = DUDA
    brillo_minimo: float = 35.0         # media de gris del recorte (0-255)
    contraste_minimo: float = 12.0      # desvío de gris del recorte
    tramos_maximos: int = 3             # el riel largo se analiza en hasta 3 tramos
    segundos_entre_riel: float = 1.0    # el riel se analiza como mucho una vez por segundo

    @property
    def confianza_riel(self) -> float:
        return SENSIBILIDADES.get(self.sensibilidad, SENSIBILIDADES["media"])

    @classmethod
    def desde_dict(cls, datos: dict | None) -> "ParametrosPorton":
        datos = datos or {}
        conocidos = {k: v for k, v in datos.items() if k in cls.__dataclass_fields__}
        if conocidos.get("foto_llegada") not in FOTOS_LLEGADA:
            conocidos.pop("foto_llegada", None)  # valor desconocido o viejo: el predeterminado
        return cls(**conocidos)


def calidad_imagen(gris_o_color: np.ndarray, brillo_minimo: float,
                   contraste_minimo: float) -> str:
    """'' si la imagen sirve; si no, el motivo (para el aviso «no puedo confirmar»)."""
    imagen = gris_o_color.mean(axis=2) if gris_o_color.ndim == 3 else gris_o_color
    if float(imagen.mean()) < brillo_minimo:
        return "la imagen del riel está muy oscura"
    if float(imagen.std()) < contraste_minimo:
        return "la imagen del riel tiene poco contraste (lluvia, niebla o la lente sucia)"
    return ""


def caja_de_zona(poligono: list[Punto], ancho: int, alto: int,
                 margen: float = 0.10) -> tuple[int, int, int, int]:
    """Rectángulo en píxeles (x1, y1, x2, y2) que contiene la zona, con un margen relativo.

    El margen deja ver al gato entero aunque sólo una parte esté adentro de la zona.
    """
    xs = [p[0] * ancho for p in poligono]
    ys = [p[1] * alto for p in poligono]
    mx = (max(xs) - min(xs)) * margen
    # Grosor de la franja (área / lado más largo): sirve aunque el riel esté en diagonal.
    area = abs(sum(xs[i] * ys[i - 1] - xs[i - 1] * ys[i] for i in range(len(xs)))) / 2
    lado = max(((xs[i] - xs[i - 1]) ** 2 + (ys[i] - ys[i - 1]) ** 2) ** 0.5 for i in range(len(xs)))
    grosor = area / lado if lado else 0
    # Arriba se deja más lugar: un gato sentado sobre el riel sobresale de la franja.
    arriba = max(grosor * 3, alto * 0.12)
    abajo = max(grosor, alto * 0.04)
    return (max(0, int(min(xs) - mx)), max(0, int(min(ys) - arriba)),
            min(ancho, int(max(xs) + mx)), min(alto, int(max(ys) + abajo)))


def caja_toca_zona(caja: tuple[float, float, float, float], poligono: list[Punto]) -> bool:
    """True si el centro, el punto de apoyo o algún punto de la caja (normalizada) cae en la zona."""
    x1, y1, x2, y2 = caja
    cx = (x1 + x2) / 2
    puntos = [(cx, (y1 + y2) / 2), (cx, y2), (x1, y2), (x2, y2),
              (cx, y1 + (y2 - y1) * 0.75)]
    return any(punto_en_poligono(p, poligono) for p in puntos)


@dataclass
class ObservadorRiel:
    """Recuerda lo que se vio en el riel y decide LIBRE, GATO o DUDA."""
    parametros: ParametrosPorton
    ultima_observacion: float | None = None
    ultimo_gato: float | None = None
    ultimo_dudoso: float | None = None
    limpias_seguidas: int = 0
    motivo_calidad: str = ""
    mejor_confianza: float = 0.0

    def registrar(self, momento: float, confianzas: list[float], motivo_calidad: str = "") -> None:
        """confianzas: las de los gatos detectados adentro de la zona del riel."""
        self.ultima_observacion = momento
        self.motivo_calidad = motivo_calidad
        self.mejor_confianza = max(confianzas, default=0.0)
        if self.mejor_confianza >= self.parametros.confianza_riel:
            self.ultimo_gato = momento
            self.limpias_seguidas = 0
        elif self.mejor_confianza >= CONFIANZA_DUDOSA:
            self.ultimo_dudoso = momento
            self.limpias_seguidas = 0
        elif motivo_calidad:
            self.limpias_seguidas = 0
        else:
            self.limpias_seguidas += 1

    def estado(self, ahora: float, camara_con_imagen: bool = True) -> tuple[str, str]:
        """(LIBRE | GATO | DUDA, motivo). El motivo explica las dudas."""
        p = self.parametros
        if self.ultimo_gato is not None and ahora - self.ultimo_gato <= p.segundos_memoria_riel:
            return GATO, ""
        if (not camara_con_imagen or self.ultima_observacion is None
                or ahora - self.ultima_observacion > p.segundos_riel_viejo):
            return DUDA, "la cámara del riel no manda imagen"
        if self.motivo_calidad:
            return DUDA, self.motivo_calidad
        if self.ultimo_dudoso is not None and ahora - self.ultimo_dudoso <= p.segundos_memoria_riel:
            return DUDA, "hay algo en el riel que podría ser el gato (poca confianza)"
        if self.limpias_seguidas < p.imagenes_limpias:
            return DUDA, "todavía no hay suficientes imágenes claras del riel"
        return LIBRE, ""


@dataclass
class Vehiculo:
    """Un vehículo seguido adentro de la zona de llegada."""
    clase: str
    historial: deque = field(default_factory=lambda: deque(maxlen=200))  # (momento, cx, cy, área)
    primera_vez: float = 0.0
    ultima_vez: float = 0.0
    avisado: bool = False   # ya se avisó (o no corresponde avisar) por este vehículo

    @property
    def centro(self) -> tuple[float, float]:
        _, cx, cy, _ = self.historial[-1]
        return cx, cy


@dataclass
class DetectorLlegada:
    """Decide cuándo «llegó» un vehículo a la zona de llegada (y no pasó de largo)."""
    zona: list[Punto]
    parametros: ParametrosPorton
    vehiculos: list[Vehiculo] = field(default_factory=list)
    ultimo_aviso: float | None = None
    primera_observacion: bool = True
    salto_maximo: float = 0.2      # distancia máxima (normalizada) para seguir al mismo vehículo
    segundos_olvido: float = 3.0   # sin verlo este tiempo, se fue

    def actualizar(self, momento: float,
                   vehiculos: list[tuple[str, tuple[float, float, float, float]]]) -> Vehiculo | None:
        """vehiculos: (clase, caja normalizada x1,y1,x2,y2). Devuelve el que llegó, o None."""
        en_zona = [(clase, caja) for clase, caja in vehiculos if caja_toca_zona(caja, self.zona)]
        self.vehiculos = [v for v in self.vehiculos if momento - v.ultima_vez <= self.segundos_olvido]
        libres = list(self.vehiculos)
        for clase, (x1, y1, x2, y2) in en_zona:
            centro = ((x1 + x2) / 2, (y1 + y2) / 2)
            cercano = min(libres, default=None,
                          key=lambda v: (v.centro[0] - centro[0]) ** 2 + (v.centro[1] - centro[1]) ** 2)
            if cercano is not None and ((cercano.centro[0] - centro[0]) ** 2 +
                                        (cercano.centro[1] - centro[1]) ** 2) <= self.salto_maximo ** 2:
                libres.remove(cercano)
                vehiculo = cercano
            else:
                # Los que ya estaban al arrancar no se avisan (por ejemplo un auto estacionado).
                vehiculo = Vehiculo(clase, primera_vez=momento, avisado=self.primera_observacion)
                self.vehiculos.append(vehiculo)
            vehiculo.historial.append((momento, centro[0], centro[1], (x2 - x1) * (y2 - y1)))
            vehiculo.ultima_vez = momento
        self.primera_observacion = False

        for vehiculo in self.vehiculos:
            if vehiculo.avisado or vehiculo.ultima_vez != momento:
                continue
            if not self._llego(vehiculo, momento):
                continue
            vehiculo.avisado = True  # por este vehículo no se vuelve a avisar
            espera = self.parametros.minutos_entre_avisos * 60
            if self.ultimo_aviso is not None and momento - self.ultimo_aviso < espera:
                continue
            self.ultimo_aviso = momento
            return vehiculo
        return None

    def _llego(self, vehiculo: Vehiculo, momento: float) -> bool:
        """Lleva `segundos_llegada` en la zona y en ese tiempo casi no se movió de costado
        (está parado) o se agrandó (se acerca). Uno que pasa de largo se mueve mucho."""
        p = self.parametros
        if momento - vehiculo.primera_vez < p.segundos_llegada:
            return False
        ventana = [h for h in vehiculo.historial if h[0] >= momento - p.segundos_llegada]
        if len(ventana) < 2:
            return False
        xs = [h[1] for h in ventana]
        corrimiento = max(xs) - min(xs)
        if corrimiento <= p.movimiento_maximo:
            return True
        se_acerca = ventana[-1][3] >= ventana[0][3] * 1.3
        return se_acerca and corrimiento <= p.movimiento_maximo * 2


def texto_aviso(clase: str, estado: str, motivo: str = "") -> str:
    """«🚗 Llegó un auto — ✅ el riel está libre» (y el motivo cuando hay duda)."""
    quien = NOMBRES_VEHICULO.get(clase, "un vehículo")
    icono = "🏍️" if clase == "moto" else "🚗"
    texto = f"{icono} Llegó {quien} — {MENSAJES[estado]}"
    if estado == DUDA and motivo:
        texto += f" ({motivo})"
    return texto


CLASE_GATO = 15
CLASES_VEHICULO = {2: "auto", 3: "moto", 5: "omnibus", 7: "camion"}  # COCO (como detector.py)
CONFIANZA_VEHICULO = 0.35


@dataclass
class Aviso:
    texto: str
    estado: str
    motivo: str
    foto: np.ndarray | None   # recorte del riel (o None si la cámara del riel no tiene imagen)


class VigiaPorton:
    """Une el riel y la llegada dentro del motor (que le pasa el detector y las imágenes).

    `dibujar_riel(recorte, cajas, estado)` arma la foto del aviso (con OpenCV, desde afuera);
    sin ella se manda el recorte tal cual.
    """

    def __init__(self, parametros: ParametrosPorton, zona_riel: list[Punto],
                 zona_llegada: list[Punto], dibujar_riel=None) -> None:
        self.parametros = parametros
        self.zona_riel = zona_riel
        self.observador = ObservadorRiel(parametros)
        self.llegada = DetectorLlegada(zona_llegada, parametros)
        self.dibujar_riel = dibujar_riel
        self._recorte: np.ndarray | None = None
        self._cajas: list = []   # (x1, y1, x2, y2, confianza) en píxeles del recorte
        self._ultimo_riel: float | None = None

    def minimos_llegada(self, confianza_gato: float) -> dict[int, float]:
        """Clases a pedirle al detector en la cámara de llegada (gatos y vehículos)."""
        return {CLASE_GATO: confianza_gato, **{c: CONFIANZA_VEHICULO for c in CLASES_VEHICULO}}

    def analizar_riel(self, detector, imagen: np.ndarray, momento: float) -> None:
        """Busca al gato en el recorte del riel, con la confianza baja de la zona.

        Como mucho una vez por `segundos_entre_riel`: un gato en el riel casi no se mueve y
        cada análisis son hasta `tramos_maximos` pasadas del detector."""
        if (self._ultimo_riel is not None
                and momento - self._ultimo_riel < self.parametros.segundos_entre_riel):
            return
        self._ultimo_riel = momento
        alto, ancho = imagen.shape[:2]
        x1, y1, x2, y2 = caja_de_zona(self.zona_riel, ancho, alto)
        recorte = imagen[y1:y2, x1:x2]
        gatos = self._gatos_en(detector, recorte)
        en_riel = [d for d in gatos
                   if caja_toca_zona(((d.x1 + x1) / ancho, (d.y1 + y1) / alto,
                                      (d.x2 + x1) / ancho, (d.y2 + y1) / alto), self.zona_riel)]
        p = self.parametros
        self.observador.registrar(momento, [d.confianza for d in en_riel],
                                  calidad_imagen(recorte, p.brillo_minimo, p.contraste_minimo))
        self._recorte = recorte
        self._cajas = [(d.x1, d.y1, d.x2, d.y2, d.confianza) for d in en_riel]

    def _gatos_en(self, detector, recorte: np.ndarray) -> list:
        """Gatos en el recorte. Si es muy apaisado, se parte en tramos superpuestos (cada uno
        más cuadrado), así el modelo ve al gato más grande: acostado es una figura chica."""
        alto, ancho = recorte.shape[:2]
        # Tramos más o menos cuadrados (medido en la cámara real: con 3 tramos un gato de 80 px
        # de alto en 2304×1296 se ve 5 de 5 veces; con el recorte entero, 2 de 5).
        partes = max(1, min(self.parametros.tramos_maximos, round(ancho / alto)))
        if partes == 1:
            return detector.detectar_clases(recorte, {CLASE_GATO: CONFIANZA_DUDOSA})[CLASE_GATO]
        paso = ancho / partes
        solape = paso * 0.25
        gatos = []
        for i in range(partes):
            x1 = int(max(0, i * paso - solape))
            x2 = int(min(ancho, (i + 1) * paso + solape))
            for d in detector.detectar_clases(recorte[:, x1:x2],
                                              {CLASE_GATO: CONFIANZA_DUDOSA})[CLASE_GATO]:
                d.x1 += x1
                d.x2 += x1
                gatos.append(d)
        return gatos

    def estado_riel(self, ahora: float, riel_con_imagen: bool) -> tuple[str, str]:
        return self.observador.estado(ahora, riel_con_imagen)

    def analizar_llegada(self, momento: float, vehiculos, riel_con_imagen: bool) -> Aviso | None:
        """vehiculos: (clase, caja normalizada). Devuelve el aviso si llegó uno."""
        llegado = self.llegada.actualizar(momento, vehiculos)
        if llegado is None:
            return None
        estado, motivo = self.estado_riel(momento, riel_con_imagen)
        foto = None
        if self._recorte is not None and riel_con_imagen:
            foto = (self.dibujar_riel(self._recorte, self._cajas, estado)
                    if self.dibujar_riel else self._recorte.copy())
        return Aviso(texto_aviso(llegado.clase, estado, motivo), estado, motivo, foto)
