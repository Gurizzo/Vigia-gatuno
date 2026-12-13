"""Modo casa sola: aviso con foto si una persona entra a la zona vigilada.

Puro (sin OpenCV ni Telegram): recibe las detecciones de la clase persona de cada imagen y
decide cuándo avisar. Para evitar falsos avisos, la persona tiene que verse en varios cuadros
seguidos con una confianza mínima, y entre dos avisos de la misma cámara pasan unos minutos.
Se prueba en tests/test_personas.py.

También interpreta el comando de Telegram /casasola on|off, que sólo se acepta desde el chat
configurado.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .geometria import Punto, punto_en_poligono

CLASE_PERSONA = 0  # COCO "person"
PERSONA = "persona"  # tipo de aviso
TEXTO_AVISO = "Persona en el patio"
TODA_LA_IMAGEN = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]

ENCENDER = "on"
APAGAR = "off"
CONSULTAR = "estado"
COMANDO = "/casasola"


@dataclass
class ParametrosPersonas:
    activo: bool = False               # el interruptor: apagado por defecto
    confianza_minima: float = 0.5
    cuadros_seguidos: int = 3          # imágenes analizadas seguidas con una persona
    minutos_entre_avisos: float = 10.0  # por cámara
    # Cámaras con la alarma apagada (por id). Vacía = todas: así un ajustes.yaml viejo, sin
    # esta clave, se comporta igual que antes.
    camaras_sin_alarma: list[str] = field(default_factory=list)

    @classmethod
    def desde_dict(cls, datos: dict | None) -> "ParametrosPersonas":
        datos = datos or {}
        base = cls()
        try:
            return cls(
                activo=bool(datos.get("activo", base.activo)),
                confianza_minima=min(0.95, max(0.2, float(datos.get("confianza_minima",
                                                                    base.confianza_minima)))),
                cuadros_seguidos=min(20, max(1, int(datos.get("cuadros_seguidos",
                                                              base.cuadros_seguidos)))),
                minutos_entre_avisos=min(240.0, max(0.0, float(datos.get(
                    "minutos_entre_avisos", base.minutos_entre_avisos)))),
                camaras_sin_alarma=_lista_de_ids(datos.get("camaras_sin_alarma")))
        except (TypeError, ValueError):
            return base

    def como_dict(self) -> dict:
        return asdict(self)

    def vigila(self, id_camara: str) -> bool:
        """¿Hay que buscar personas en esta cámara? (interruptor general y el de la cámara)"""
        return self.activo and id_camara not in self.camaras_sin_alarma

    def con_alarma(self, id_camara: str, prendida: bool) -> "ParametrosPersonas":
        """Copia con la alarma de esa cámara prendida o apagada."""
        sin = [i for i in self.camaras_sin_alarma if i != id_camara]
        if not prendida:
            sin.append(id_camara)
        return ParametrosPersonas(self.activo, self.confianza_minima, self.cuadros_seguidos,
                                  self.minutos_entre_avisos, sorted(sin))


def _lista_de_ids(valor) -> list[str]:
    """Lista de ids de cámara; cualquier otra cosa (None, texto suelto) cuenta como vacía."""
    if not isinstance(valor, (list, tuple)):
        return []
    return sorted({str(i).strip() for i in valor if str(i).strip()})


def en_zona(punto: Punto, zona: list[Punto]) -> bool:
    """Sin zona (menos de 3 puntos) vale toda la imagen."""
    return len(zona) < 3 or punto_en_poligono(punto, zona)


class VigiaPersonas:
    """Decide, cámara por cámara, cuándo avisar que hay una persona en la zona."""

    def __init__(self, zona: list[Punto] | None = None) -> None:
        self.zona = list(zona or [])
        self.seguidos = 0
        self.ultimo_aviso: float | None = None

    def actualizar(self, momento: float, detecciones, ancho: int, alto: int,
                   parametros: ParametrosPersonas) -> list:
        """Detecciones de persona de una imagen → las que disparan el aviso (o lista vacía).

        `detecciones` tiene x1, y1, x2, y2 en píxeles y confianza (detector.Deteccion). Cuenta
        el punto de apoyo (los pies): una persona del otro lado de la reja no está en el patio.
        """
        if not parametros.activo:
            self.seguidos = 0
            return []
        adentro = [d for d in detecciones
                   if d.confianza >= parametros.confianza_minima
                   and en_zona(d.punto_de_apoyo(ancho, alto), self.zona)]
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


def respuesta_comando(activo: bool) -> str:
    if activo:
        return ("🏠 Modo casa sola ACTIVADO: te aviso con foto si entra una persona.\n"
                "Para apagarlo: /casasola off")
    return "🏠 Modo casa sola desactivado. Para prenderlo: /casasola on"
