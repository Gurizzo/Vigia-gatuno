"""Estado que publica el motor para que el visor lo dibuje sobre la imagen en vivo.

El motor detecta sobre el flujo principal y escribe un JSON chico por cámara; el visor muestra
el flujo liviano y lee ese JSON. Así se puede abrir y cerrar el visor sin cortar la vigilancia.
Las coordenadas van normalizadas (0-1), así sirven para cualquier resolución.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .detector import Deteccion

VIGENCIA_DETECCIONES = 1.5  # segundos: después ya no se dibujan los recuadros
VIGENCIA_MOTOR = 5.0        # segundos sin novedades = el motor no está vigilando


@dataclass
class EstadoMotor:
    momento: float = 0.0
    lado: str = ""
    armado: bool = False
    # (x1, y1, x2, y2, confianza), normalizados
    detecciones: list[tuple[float, float, float, float, float]] = field(default_factory=list)
    ultimo_aviso: str = ""
    momento_aviso: float = 0.0
    conectada: bool = True   # False = el motor no está recibiendo imagen de esta cámara
    # Modo casa sola: personas vistas (x1, y1, x2, y2, confianza), normalizadas
    personas: list[tuple[float, float, float, float, float]] = field(default_factory=list)
    casa_sola: bool = False
    riel: str = ""           # cámara del riel: libre, gato o duda (aviso de llegada)

    def vigente(self, ahora: float | None = None) -> bool:
        return (ahora or time.time()) - self.momento < VIGENCIA_MOTOR

    def detecciones_vigentes(self, ahora: float | None = None):
        if (ahora or time.time()) - self.momento > VIGENCIA_DETECCIONES:
            return []
        return self.detecciones

    def personas_vigentes(self, ahora: float | None = None):
        if (ahora or time.time()) - self.momento > VIGENCIA_DETECCIONES:
            return []
        return self.personas


def normalizar(detecciones: list[Deteccion], ancho: int, alto: int):
    # float(): si llegan valores de numpy (float32), json.dumps no los acepta.
    return [(float(d.x1 / ancho), float(d.y1 / alto), float(d.x2 / ancho), float(d.y2 / alto),
             float(d.confianza)) for d in detecciones]


def escribir_estado(archivo: Path, estado: EstadoMotor) -> None:
    """Escritura atómica: el visor nunca lee un archivo a medias."""
    archivo.parent.mkdir(parents=True, exist_ok=True)
    temporal = archivo.with_suffix(".tmp")
    temporal.write_text(json.dumps(asdict(estado)), encoding="utf-8")
    try:
        os.replace(temporal, archivo)
    except PermissionError:
        pass  # el visor justo lo está leyendo: se escribe en la próxima vuelta


def escribir_movida(archivo: Path, movida: bool) -> bool:
    """Lo escribe el visor (que mueve la cámara); la ventana principal lo lee para avisar.
    Devuelve False si no pudo escribir (error de disco): nunca levanta OSError."""
    try:
        archivo.parent.mkdir(parents=True, exist_ok=True)
        archivo.write_text(json.dumps({"movida": bool(movida)}), encoding="utf-8")
        return True
    except OSError:
        return False


def leer_movida(archivo: Path) -> bool:
    try:
        return bool(json.loads(archivo.read_text(encoding="utf-8")).get("movida"))
    except (OSError, ValueError, AttributeError):
        return False


def leer_estado(archivo: Path) -> EstadoMotor | None:
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        datos["detecciones"] = [tuple(d) for d in datos.get("detecciones", [])]
        datos["personas"] = [tuple(d) for d in datos.get("personas", [])]
        return EstadoMotor(**datos)
    except (OSError, ValueError, TypeError):
        return None


def texto_gatos(cantidad: int, lado: str | None = "", armado: bool = False) -> str:
    """Lo que se muestra del gato: cuántos ve ahora en la imagen y si alguno está afuera.

    Antes decía «gato: sin ver (armado)», que se leía como «no hay gatos» aunque sólo quería
    decir que en esa imagen el detector no encontró ninguno y que el aviso de ausencia estaba
    activo (avisa si siguen sin verse el tiempo configurado).
    """
    if cantidad <= 0:
        texto = "ningún gato a la vista"
        return texto + (" (avisa si sigue así)" if armado else "")
    texto = "1 gato a la vista" if cantidad == 1 else f"{cantidad} gatos a la vista"
    if lado == "afuera":
        texto += " - uno AFUERA del portón"
    return texto
