"""Modo casa sola: aviso con foto si una persona entra a la zona vigilada.

Puro (sin OpenCV ni Telegram): recibe las detecciones de la clase persona de cada imagen y
decide cuándo avisar. Para evitar falsos avisos, la persona tiene que verse en varios cuadros
seguidos con una confianza mínima, y entre dos avisos de la misma cámara pasan unos minutos.
Además tiene que haberse movido: algo fijo que el modelo confunde con una persona (un contador
de agua junto al muro, una maceta) nunca se mueve, y alguien que entra al patio sí.
Se prueba en tests/test_personas.py.

También interpreta el comando de Telegram /casasola on|off, que sólo se acepta desde el chat
configurado.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from zoneinfo import ZoneInfo

from .geometria import Punto, punto_en_poligono

CLASE_PERSONA = 0  # COCO "person"
PERSONA = "persona"  # tipo de aviso
TEXTO_AVISO = "Persona en el patio"
TODA_LA_IMAGEN = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]

ENCENDER = "on"
APAGAR = "off"
CONSULTAR = "estado"
COMANDO = "/casasola"

# Cuándo está activa la alarma (con el interruptor prendido).
CONTINUO = "continuo"   # siempre
HORARIO = "horario"     # sólo dentro de un rango de horas, que puede cruzar la medianoche
ZONA_HORARIA = ZoneInfo("America/Montevideo")
DESDE_POR_DEFECTO, HASTA_POR_DEFECTO = "23:00", "07:00"


def hora_valida(texto) -> str | None:
    """'7:5' no; '07:00' o '7:00' → '07:00'. Formato 24 h. Otra cosa → None.

    Un entero cuenta como minutos desde la medianoche: YAML lee `desde: 22:30` sin comillas
    como el número 1350 (base 60), y así una hora escrita a mano en ajustes.yaml igual vale.
    """
    if isinstance(texto, int) and not isinstance(texto, bool):
        return f"{texto // 60:02d}:{texto % 60:02d}" if 0 <= texto < 24 * 60 else None
    coincide = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(texto or ""))
    if not coincide:
        return None
    horas, minutos = int(coincide.group(1)), int(coincide.group(2))
    if horas > 23 or minutos > 59:
        return None
    return f"{horas:02d}:{minutos:02d}"


def _minutos(hora: str) -> int:
    horas, minutos = hora.split(":")
    return int(horas) * 60 + int(minutos)


def en_rango(momento: datetime, desde: str, hasta: str) -> bool:
    """¿La hora de `momento` está en [desde, hasta)? Si desde > hasta, el rango cruza la
    medianoche (23:00 a 07:00 = de noche). Si son iguales, vale el día entero."""
    ahora, inicio, fin = momento.hour * 60 + momento.minute, _minutos(desde), _minutos(hasta)
    if inicio == fin:
        return True
    if inicio < fin:
        return inicio <= ahora < fin
    return ahora >= inicio or ahora < fin


@dataclass
class ParametrosPersonas:
    activo: bool = False               # el interruptor: apagado por defecto
    confianza_minima: float = 0.5
    cuadros_seguidos: int = 3          # imágenes analizadas seguidas con una persona
    minutos_entre_avisos: float = 10.0  # por cámara
    # Cámaras con la alarma apagada (por id). Vacía = todas: así un ajustes.yaml viejo, sin
    # esta clave, se comporta igual que antes.
    camaras_sin_alarma: list[str] = field(default_factory=list)
    # Continuo (siempre) o por horario, en hora de Montevideo. Los ajustes viejos no lo tienen:
    # continuo, que es lo que hacía antes.
    modo: str = CONTINUO
    desde: str = DESDE_POR_DEFECTO
    hasta: str = HASTA_POR_DEFECTO
    # Cuánto se tiene que mover (en altos de su recuadro) para contar como persona. 0 = no se
    # exige. Los ajustes viejos no lo tienen: vale el de por defecto.
    movimiento_minimo: float = 0.5

    @classmethod
    def desde_dict(cls, datos: dict | None) -> "ParametrosPersonas":
        datos = datos if isinstance(datos, dict) else {}
        base = cls()
        activo = datos.get("activo", base.activo)
        try:
            return cls(
                # Sólo un booleano: «activo: "false"» escrito a mano no tiene que prenderla.
                activo=activo if isinstance(activo, bool) else base.activo,
                confianza_minima=min(0.95, max(0.2, float(datos.get("confianza_minima",
                                                                    base.confianza_minima)))),
                cuadros_seguidos=min(20, max(1, int(datos.get("cuadros_seguidos",
                                                              base.cuadros_seguidos)))),
                minutos_entre_avisos=min(240.0, max(0.0, float(datos.get(
                    "minutos_entre_avisos", base.minutos_entre_avisos)))),
                camaras_sin_alarma=_lista_de_ids(datos.get("camaras_sin_alarma")),
                modo=HORARIO if datos.get("modo") == HORARIO else CONTINUO,
                desde=hora_valida(datos.get("desde")) or base.desde,
                hasta=hora_valida(datos.get("hasta")) or base.hasta,
                movimiento_minimo=min(3.0, max(0.0, float(datos.get(
                    "movimiento_minimo", base.movimiento_minimo)))))
        except (TypeError, ValueError):
            return base

    def como_dict(self) -> dict:
        return asdict(self)

    def en_horario(self, momento: datetime | None = None) -> bool:
        """¿Toca vigilar ahora? En modo continuo, siempre. `momento` sin zona = hora local."""
        if self.modo != HORARIO:
            return True
        momento = momento or datetime.now(ZONA_HORARIA)
        if momento.tzinfo is not None:
            momento = momento.astimezone(ZONA_HORARIA)
        return en_rango(momento, self.desde, self.hasta)

    def vigila(self, id_camara: str, momento: datetime | None = None) -> bool:
        """¿Hay que buscar personas en esta cámara? Interruptor general, el de la cámara y,
        con `momento`, el horario."""
        if not self.activo or id_camara in self.camaras_sin_alarma:
            return False
        return momento is None or self.en_horario(momento)

    def describir_cuando(self) -> str:
        return ("siempre" if self.modo != HORARIO
                else f"de {self.desde} a {self.hasta} (hora de Montevideo)")

    def con_alarma(self, id_camara: str, prendida: bool) -> "ParametrosPersonas":
        """Copia con la alarma de esa cámara prendida o apagada."""
        sin = [i for i in self.camaras_sin_alarma if i != id_camara]
        if not prendida:
            sin.append(id_camara)
        return replace(self, camaras_sin_alarma=sorted(sin))


def _lista_de_ids(valor) -> list[str]:
    """Lista de ids de cámara; cualquier otra cosa (None, texto suelto) cuenta como vacía."""
    if not isinstance(valor, (list, tuple)):
        return []
    return sorted({str(i).strip() for i in valor if str(i).strip()})


def en_zona(punto: Punto, zona: list[Punto]) -> bool:
    """Sin zona (menos de 3 puntos) vale toda la imagen."""
    return len(zona) < 3 or punto_en_poligono(punto, zona)


SEGUNDOS_OLVIDO_RASTRO = 3.0  # un rastro sin detecciones este tiempo se descarta


@dataclass
class _Rastro:
    """Una misma «persona» a lo largo de las imágenes (puede ser algo fijo)."""
    origen: tuple[float, float]   # punto de apoyo la primera vez, en píxeles
    punto: tuple[float, float]
    alto: float                   # alto del recuadro, en píxeles
    ultima_vez: float
    se_movio: bool = False


def _punto(deteccion) -> tuple[float, float]:
    return ((deteccion.x1 + deteccion.x2) / 2, deteccion.y2)


class VigiaPersonas:
    """Decide, cámara por cámara, cuándo avisar que hay una persona en la zona."""

    def __init__(self, zona: list[Punto] | None = None) -> None:
        self.zona = list(zona or [])
        self.seguidos = 0
        self.ultimo_aviso: float | None = None
        self.rastros: list[_Rastro] = []

    def _que_se_movieron(self, momento: float, detecciones, minimo: float) -> list:
        """Sigue cada detección (la más cercana, a menos de un alto de recuadro) y devuelve las
        que ya se movieron al menos `minimo` altos de su recuadro desde que aparecieron."""
        self.rastros = [r for r in self.rastros if momento - r.ultima_vez <= SEGUNDOS_OLVIDO_RASTRO]
        libres = list(self.rastros)
        movidas = []
        for deteccion in sorted(detecciones, key=lambda d: -d.confianza):
            punto, alto = _punto(deteccion), max(1.0, deteccion.y2 - deteccion.y1)
            cercanos = [(((r.punto[0] - punto[0]) ** 2 + (r.punto[1] - punto[1]) ** 2) ** 0.5, i)
                        for i, r in enumerate(libres)]
            distancia, indice = min(cercanos, default=(None, None))
            if distancia is None or distancia > max(alto, libres[indice].alto):
                rastro = _Rastro(punto, punto, alto, momento)
                self.rastros.append(rastro)
            else:
                rastro = libres.pop(indice)
                rastro.punto, rastro.alto, rastro.ultima_vez = punto, alto, momento
            recorrido = ((punto[0] - rastro.origen[0]) ** 2 + (punto[1] - rastro.origen[1]) ** 2) ** 0.5
            rastro.se_movio = rastro.se_movio or recorrido >= minimo * alto
            if rastro.se_movio or minimo <= 0:
                movidas.append(deteccion)
        return movidas

    def actualizar(self, momento: float, detecciones, ancho: int, alto: int,
                   parametros: ParametrosPersonas) -> list:
        """Detecciones de persona de una imagen → las que disparan el aviso (o lista vacía).

        `detecciones` tiene x1, y1, x2, y2 en píxeles y confianza (detector.Deteccion). Cuenta
        el punto de apoyo (los pies): una persona del otro lado de la reja no está en el patio.
        """
        if not parametros.activo:
            self.seguidos = 0
            self.rastros = []
            return []
        adentro = [d for d in detecciones
                   if d.confianza >= parametros.confianza_minima
                   and en_zona(d.punto_de_apoyo(ancho, alto), self.zona)]
        adentro = self._que_se_movieron(momento, adentro, parametros.movimiento_minimo)
        if not adentro:
            self.seguidos = 0
            return []
        self.seguidos += 1
        if self.seguidos < parametros.cuadros_seguidos:
            return []
        espera = parametros.minutos_entre_avisos * 60
        if self.ultimo_aviso is not None and momento - self.ultimo_aviso < espera:
            return []
        self.ultimo_aviso = momento
        return adentro


# --- comando de Telegram ----------------------------------------------------------------------
def interpretar_comando(texto: str) -> str | None:
    """'/casasola on' → ENCENDER, 'off' → APAGAR, sin nada → CONSULTAR; otro texto → None."""
    partes = (texto or "").strip().lower().split()
    if not partes:
        return None
    comando = partes[0].split("@")[0]  # en grupos llega como /casasola@NombreDelBot
    if comando != COMANDO:
        return None
    if len(partes) == 1:
        return CONSULTAR
    argumento = partes[1]
    if argumento in ("on", "si", "sí", "activar", "prender", "1"):
        return ENCENDER
    if argumento in ("off", "no", "desactivar", "apagar", "0"):
        return APAGAR
    return CONSULTAR


def comandos_del_chat(datos: dict, chat_id: str, desde: float) -> tuple[list[str], int | None]:
    """De la respuesta de getUpdates: (órdenes de /casasola, próximo offset).

    Sólo se aceptan mensajes del chat configurado, escritos por ese mismo usuario (en un chat
    privado con el bot, el chat y quien escribe tienen el mismo id: así, si el chat configurado
    es un grupo, nadie puede cambiar el modo) y posteriores a `desde` (segundos Unix). Los demás
    se descartan sin contestar.
    """
    ordenes, proximo = [], None
    for actualizacion in datos.get("result", []):
        numero = actualizacion.get("update_id")
        if isinstance(numero, int):
            proximo = max(proximo or 0, numero + 1)
        mensaje = actualizacion.get("message") or {}
        chat = (mensaje.get("chat") or {}).get("id")
        autor = (mensaje.get("from") or {}).get("id")
        configurado = str(chat_id).strip()
        if not configurado or str(chat) != configurado or str(autor) != configurado:
            continue
        if float(mensaje.get("date") or 0) < desde:
            continue
        orden = interpretar_comando(mensaje.get("text", ""))
        if orden:
            ordenes.append(orden)
    return ordenes, proximo


def respuesta_comando(activo: bool, cuando: str = "siempre") -> str:
    if activo:
        horario = "" if cuando == "siempre" else f" (vigila {cuando})"
        return (f"🏠 Modo casa sola ACTIVADO{horario}: te aviso con foto si entra una persona.\n"
                "Para apagarlo: /casasola off")
    return "🏠 Modo casa sola desactivado. Para prenderlo: /casasola on"
