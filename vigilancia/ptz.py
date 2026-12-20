"""Control PTZ por ONVIF (mover, zoom, presets) y luz o sirena si la cámara tiene relé.

Todo es opcional: si la cámara no responde PTZ, `ControlPTZ.abrir` devuelve None y la vista no
muestra nada. Las credenciales se usan para la conexión y nunca se imprimen (los errores de
`descubrimiento.ErrorOnvif` no las incluyen). Probado con un cliente simulado en
`tests/test_ptz.py`; la librería es la del propio ONVIF (SOAP armado a mano, sin dependencias).
"""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from typing import Callable

from urllib.parse import urlsplit

from .descubrimiento import ErrorOnvif, _escapar, llamar_onvif

PRESET_VIGILANCIA = "Vigilancia gatuno"  # la posición en la que las zonas coinciden con la imagen
VELOCIDAD = 0.5                          # 0 a 1, un toque de tecla mueve un poco
SEGUNDOS_MOVIMIENTO = 0.4                # un toque dura esto; después se frena sola
NS_PTZ = "http://www.onvif.org/ver20/ptz/wsdl"
NS_IO = "http://www.onvif.org/ver10/deviceIO/wsdl"
PUERTO_ONVIF = 8899                      # el de las cámaras XiongMai (ver CLAUDE.md)
MENSAJE_BLOQUEADO = "No se pudo guardar la posición; el movimiento queda bloqueado."


def _local(elemento: ET.Element) -> str:
    return elemento.tag.rsplit("}", 1)[-1]


def _todos(raiz: ET.Element, nombre: str) -> list[ET.Element]:
    return [e for e in raiz.iter() if _local(e) == nombre]


def _xaddr(raiz: ET.Element, seccion: str, ip: str) -> str:
    """Dirección de un servicio dentro de GetCapabilities («PTZ», «DeviceIO»...). Sólo se acepta
    si apunta a la propia cámara: una respuesta que mande a otro host se descarta."""
    for bloque in _todos(raiz, seccion):
        for hijo in bloque:
            if _local(hijo) == "XAddr" and hijo.text:
                direccion = hijo.text.strip()
                if urlsplit(direccion).hostname == ip:
                    return direccion
    return ""


class ControlPTZ:
    """Una cámara física con PTZ (las dos mitades de una cámara dividida comparten el control).

    `enviar(url, cuerpo)` manda un SOAP y devuelve la respuesta; por defecto usa ONVIF con las
    credenciales de la cámara, y en las pruebas se cambia por un cliente simulado."""

    def __init__(self, enviar: Callable[[str, str], ET.Element], url_ptz: str, url_io: str,
                 token: str, reloj: Callable[[], float] = time.time,
                 guardar_antes: bool = True, movida: bool = False) -> None:
        self.enviar = enviar
        self.url_ptz = url_ptz
        self.url_io = url_io
        self.token = token          # perfil de video de la cámara (el mismo que se vigila)
        self.reloj = reloj
        self.guardar_antes = guardar_antes  # guardar la posición de vigilancia antes de mover
        self.movida = movida        # la cámara se movió desde la posición de vigilancia (ya guardado)
        self._parar_en = 0.0
        self._lista = False         # ya se guardó (o se confirmó) la posición en esta sesión

    @classmethod
    def abrir(cls, ip: str, usuario: str, clave: str, enviar=None,
              reloj: Callable[[], float] = time.time, guardar_antes: bool = True,
              movida: bool = False) -> "ControlPTZ | None":
        """None si la cámara no tiene PTZ o no responde (no es un error: la vista sigue igual)."""
        if enviar is None:
            def enviar(url: str, cuerpo: str) -> ET.Element:
                return llamar_onvif(url, cuerpo, usuario, clave, segundos=4)
        dispositivo = f"http://{ip}:{PUERTO_ONVIF}/onvif/device_service"
        try:
            caps = enviar(dispositivo, "<tds:GetCapabilities><tds:Category>All</tds:Category>"
                                       "</tds:GetCapabilities>")
            url_ptz = _xaddr(caps, "PTZ", ip)
            if not url_ptz:
                return None
            url_io = _xaddr(caps, "DeviceIO", ip)
            media = _xaddr(caps, "Media", ip) or dispositivo
            perfiles = _todos(enviar(media, "<trt:GetProfiles/>"), "Profiles")
            token = perfiles[0].get("token", "") if perfiles else ""
            if not token:
                return None
            enviar(url_ptz, "<tptz:GetNodes xmlns:tptz=\"" + NS_PTZ + "\"/>")
        except ErrorOnvif:
            return None
        return cls(enviar, url_ptz, url_io, token, reloj, guardar_antes, movida)

    # --- movimiento -----------------------------------------------------------------------------
    def _cuerpo(self, accion: str, contenido: str = "") -> str:
        return (f'<tptz:{accion} xmlns:tptz="{NS_PTZ}" xmlns:tt="http://www.onvif.org/ver10/schema">'
                f"<tptz:ProfileToken>{_escapar(self.token)}</tptz:ProfileToken>"
                f"{contenido}</tptz:{accion}>")

    def preparar(self) -> None:
        """Antes del primer movimiento de la sesión: guarda la posición actual como la de
        vigilancia. Si ya hay un preset con ese nombre no se pisa. Si no se puede guardar (o no
        se puede leer la lista de presets), levanta ErrorOnvif y no se mueve: se reintenta en la
        próxima tecla."""
        if self._lista or not self.guardar_antes:
            self._lista = True
            return
        try:
            if PRESET_VIGILANCIA not in self.presets():
                self.enviar(self.url_ptz, self._cuerpo(
                    "SetPreset", f"<tptz:PresetName>{PRESET_VIGILANCIA}</tptz:PresetName>"))
        except ErrorOnvif as error:
            raise ErrorOnvif(MENSAJE_BLOQUEADO) from error
        self._lista = True

    def mover(self, x: float = 0.0, y: float = 0.0, zoom: float = 0.0) -> None:
        """Velocidades entre -1 y 1 (x: izquierda/derecha, y: abajo/arriba, zoom: - / +)."""
        self.preparar()
        velocidad = (f'<tptz:Velocity><tt:PanTilt x="{x:.2f}" y="{y:.2f}"/>'
                     f'<tt:Zoom x="{zoom:.2f}"/></tptz:Velocity>')
        self.enviar(self.url_ptz, self._cuerpo("ContinuousMove", velocidad))
        self.movida = True
        self._parar_en = self.reloj() + SEGUNDOS_MOVIMIENTO

    def parar(self) -> None:
        self._parar_en = 0.0
        self.enviar(self.url_ptz, self._cuerpo(
            "Stop", "<tptz:PanTilt>true</tptz:PanTilt><tptz:Zoom>true</tptz:Zoom>"))

    def revisar_parada(self) -> None:
        """Frena el último movimiento cuando se cumple el tiempo de un toque de tecla."""
        if self._parar_en and self.reloj() >= self._parar_en:
            self.parar()

    # --- presets --------------------------------------------------------------------------------
    def presets(self) -> dict[str, str]:
        """Nombre → token de cada preset guardado en la cámara."""
        raiz = self.enviar(self.url_ptz, self._cuerpo("GetPresets"))
        salida = {}
        for preset in _todos(raiz, "Preset"):
            nombre = next((_texto(h) for h in preset if _local(h) == "Name"), "")
            if nombre:
                salida[nombre] = preset.get("token", "")
        return salida

    def ir_a_preset(self, token: str) -> None:
        self.enviar(self.url_ptz, self._cuerpo(
            "GotoPreset", f"<tptz:PresetToken>{_escapar(token)}</tptz:PresetToken>"))

    def ir_a_vigilancia(self) -> bool:
        """Vuelve a la posición de vigilancia. False si todavía no se guardó.

        Primero corta un movimiento en curso (Stop) y después va al preset: un Stop enviado
        justo después del GotoPreset podría cancelar la vuelta."""
        token = self.presets().get(PRESET_VIGILANCIA)
        if not token:
            return False
        self.parar()
        self.ir_a_preset(token)
        self.movida = False
        return True

    def guardar_vigilancia(self) -> None:
        """Guarda la posición actual como la de vigilancia (la que usan las zonas)."""
        token = self.presets().get(PRESET_VIGILANCIA, "")
        contenido = (f"<tptz:PresetName>{PRESET_VIGILANCIA}</tptz:PresetName>"
                     + (f"<tptz:PresetToken>{_escapar(token)}</tptz:PresetToken>" if token else ""))
        self.enviar(self.url_ptz, self._cuerpo("SetPreset", contenido))
        self.movida = False
        self._lista = True

    def ir_a_inicio(self) -> None:
        self.preparar()
        self.enviar(self.url_ptz, self._cuerpo("GotoHomePosition"))
        self.movida = True          # la posición de inicio no es la de vigilancia

    # --- luz o sirena (relé) --------------------------------------------------------------------
    def salidas_de_relevo(self) -> list[str]:
        """Tokens de los relés de la cámara (vacío si no tiene: entonces no se muestra la luz)."""
        if not self.url_io:
            return []
        raiz = self.enviar(self.url_io, f'<tmd:GetRelayOutputs xmlns:tmd="{NS_IO}"/>')
        return [r.get("token", "") for r in _todos(raiz, "RelayOutputs") if r.get("token")]

    def luz(self, encender: bool) -> None:
        """Enciende o apaga el primer relé (luz o sirena, según cómo esté conectado)."""
        salidas = self.salidas_de_relevo()
        if not salidas:
            raise ErrorOnvif("La cámara no tiene salida de luz o sirena.")
        estado = "active" if encender else "inactive"
        self.enviar(self.url_io, (f'<tmd:SetRelayOutputState xmlns:tmd="{NS_IO}">'
                                  f"<tmd:RelayOutputToken>{_escapar(salidas[0])}</tmd:RelayOutputToken>"
                                  f"<tmd:LogicalState>{estado}</tmd:LogicalState>"
                                  "</tmd:SetRelayOutputState>"))


def _texto(elemento: ET.Element) -> str:
    return (elemento.text or "").strip()
