"""PTZ por ONVIF con un cliente simulado: nada de cámaras reales en las pruebas."""
import xml.etree.ElementTree as ET

import pytest

from vigilancia.descubrimiento import ErrorOnvif
from vigilancia.ptz import PRESET_VIGILANCIA, SEGUNDOS_MOVIMIENTO, ControlPTZ
from vigilancia.visor import Visor

IP = "192.0.2.10"  # IP de documentación (RFC 5737), como en el resto de las pruebas
CAPS_CON_PTZ = f"""<tds:GetCapabilitiesResponse xmlns:tds="http://www.onvif.org/ver10/device/wsdl"
  xmlns:tt="http://www.onvif.org/ver10/schema"><tds:Capabilities>
  <tt:Media><tt:XAddr>http://{IP}:8899/onvif/media_service</tt:XAddr></tt:Media>
  <tt:PTZ><tt:XAddr>http://{IP}:8899/onvif/ptz_service</tt:XAddr></tt:PTZ>
  <tt:DeviceIO><tt:XAddr>http://{IP}:8899/onvif/deviceIO_service</tt:XAddr></tt:DeviceIO>
</tds:Capabilities></tds:GetCapabilitiesResponse>"""
CAPS_SIN_PTZ = f"""<tds:GetCapabilitiesResponse xmlns:tds="http://www.onvif.org/ver10/device/wsdl"
  xmlns:tt="http://www.onvif.org/ver10/schema"><tds:Capabilities>
  <tt:Media><tt:XAddr>http://{IP}:8899/onvif/media_service</tt:XAddr></tt:Media>
</tds:Capabilities></tds:GetCapabilitiesResponse>"""


def xml(texto):
    return ET.fromstring(texto)


class ClienteFalso:
    """Responde como una cámara con PTZ; guarda cada SOAP que recibe."""

    def __init__(self, caps=CAPS_CON_PTZ, presets=(), reles=("relay1",), error=None):
        self.caps, self.presets, self.reles, self.error = caps, list(presets), list(reles), error
        self.enviados = []

    def __call__(self, url, cuerpo):
        self.enviados.append((url, cuerpo))
        if self.error:
            raise self.error
        if "GetCapabilities" in cuerpo:
            return xml(self.caps)
        if "GetProfiles" in cuerpo:
            return xml('<trt:GetProfilesResponse xmlns:trt="http://www.onvif.org/ver10/media/wsdl">'
                       '<trt:Profiles token="000"/></trt:GetProfilesResponse>')
        if "GetPresets" in cuerpo:
            filas = "".join(f'<tptz:Preset token="{t}"><tt:Name xmlns:tt="http://www.onvif.org/ver10/schema">'
                            f'{n}</tt:Name></tptz:Preset>' for n, t in self.presets)
            return xml(f'<tptz:GetPresetsResponse xmlns:tptz="http://www.onvif.org/ver20/ptz/wsdl">'
                       f"{filas}</tptz:GetPresetsResponse>")
        if "GetRelayOutputs" in cuerpo:
            filas = "".join(f'<tds:RelayOutputs token="{t}"/>' for t in self.reles)
            return xml(f'<tmd:GetRelayOutputsResponse xmlns:tmd="http://www.onvif.org/ver10/deviceIO/wsdl"'
                       f' xmlns:tds="http://www.onvif.org/ver10/schema">{filas}</tmd:GetRelayOutputsResponse>')
        return xml("<x/>")

    def cuerpos(self, palabra):
        return [c for _, c in self.enviados if palabra in c]


class Reloj:
    def __init__(self):
        self.ahora = 100.0

    def __call__(self):
        return self.ahora


def abrir(cliente, reloj=None):
    return ControlPTZ.abrir(IP, "usuario", "clave", enviar=cliente, reloj=reloj or Reloj())


def test_detecta_ptz_relevos_y_perfil_de_video():
    cliente = ClienteFalso()
    control = abrir(cliente)
    assert control is not None
    assert control.url_ptz.endswith("/ptz_service") and control.url_io.endswith("/deviceIO_service")
    assert control.token == "000"
    assert cliente.cuerpos("GetNodes")  # comprueba que el PTZ responde


def test_camara_sin_ptz_no_muestra_nada():
    assert abrir(ClienteFalso(caps=CAPS_SIN_PTZ)) is None


def test_camara_que_no_responde_no_rompe_y_no_muestra_nada():
    assert abrir(ClienteFalso(error=ErrorOnvif("No respondió (Timeout)."))) is None


def test_mover_manda_velocidades_y_se_frena_solo():
    cliente, reloj = ClienteFalso(), Reloj()
    control = abrir(cliente, reloj)
    control.mover(0.5, -0.25, 0.1)
    velocidad = cliente.cuerpos("ContinuousMove")[0]
    assert 'x="0.50" y="-0.25"' in velocidad and 'x="0.10"' in velocidad
    assert "<tptz:ProfileToken>000</tptz:ProfileToken>" in velocidad
    assert control.movida is True
    reloj.ahora += SEGUNDOS_MOVIMIENTO - 0.1
    control.revisar_parada()
    assert not cliente.cuerpos("<tptz:Stop")            # todavía no
    reloj.ahora += 0.2
    control.revisar_parada()
    assert cliente.cuerpos("<tptz:Stop")                # después del toque, frena


def test_volver_a_vigilancia_usa_el_preset_y_deja_de_avisar():
    cliente = ClienteFalso(presets=[(PRESET_VIGILANCIA, "7"), ("otro", "3")])
    control = abrir(cliente)
    control.mover(0.5)
    assert control.ir_a_vigilancia() is True
    assert cliente.cuerpos("GotoPreset")[0].count("<tptz:PresetToken>7</tptz:PresetToken>") == 1
    assert control.movida is False


def test_sin_preset_de_vigilancia_no_se_mueve():
    cliente = ClienteFalso(presets=[("otro", "3")])
    control = abrir(cliente)
    assert control.ir_a_vigilancia() is False
    assert not cliente.cuerpos("GotoPreset")


def test_guardar_vigilancia_crea_o_reemplaza_el_preset():
    cliente = ClienteFalso(presets=[])
    abrir(cliente).guardar_vigilancia()
    assert PRESET_VIGILANCIA in cliente.cuerpos("SetPreset")[0]
    assert "PresetToken" not in cliente.cuerpos("SetPreset")[0]

    cliente = ClienteFalso(presets=[(PRESET_VIGILANCIA, "7")])
    control = abrir(cliente)
    control.mover(0.5)
    control.guardar_vigilancia()
    assert "<tptz:PresetToken>7</tptz:PresetToken>" in cliente.cuerpos("SetPreset")[0]
    assert control.movida is False


def test_luz_con_rele_y_sin_rele():
    cliente = ClienteFalso(reles=["relay1"])
    control = abrir(cliente)
    control.luz(True)
    assert "<tmd:LogicalState>active</tmd:LogicalState>" in cliente.cuerpos("SetRelayOutputState")[0]
    assert "relay1" in cliente.cuerpos("SetRelayOutputState")[0]
    control.luz(False)
    assert "inactive" in cliente.cuerpos("SetRelayOutputState")[-1]

    sin_rele = abrir(ClienteFalso(reles=[]))
    with pytest.raises(ErrorOnvif):
        sin_rele.luz(True)


def test_teclas_ptz_en_el_visor_solo_si_la_camara_las_tiene():
    cliente = ClienteFalso()
    control = abrir(cliente)
    visor = Visor([], "prueba")  # no abre ventana: sólo se prueba la lógica de teclas
    visor.fuentes = [type("F", (), {"control": control})()]
    visor.indice = 0
    visor._tecla_ptz("i")
    assert cliente.cuerpos("ContinuousMove")
    visor.mosaico = True
    visor._tecla_ptz("k")                              # en mosaico no mueve: avisa
    assert visor._aviso_ptz[0].startswith("PTZ: elegi una camara")
    sin_ptz = Visor([], "prueba")
    sin_ptz.fuentes = [type("F", (), {"control": None})()]
    sin_ptz._tecla_ptz("i")                            # no pasa nada


def test_xaddr_de_otro_host_se_descarta():
    caps_ajenas = CAPS_CON_PTZ.replace(IP, "192.0.2.99")  # la cámara sugiere mandar a otro equipo
    assert abrir(ClienteFalso(caps=caps_ajenas)) is None


def test_los_tokens_de_la_camara_se_escapan_en_el_soap():
    cliente = ClienteFalso(presets=[(PRESET_VIGILANCIA, "a&amp;b")])  # la cámara lo manda escapado en el XML
    control = abrir(cliente)
    control.ir_a_vigilancia()
    assert "<tptz:PresetToken>a&amp;b</tptz:PresetToken>" in cliente.cuerpos("GotoPreset")[0]


def test_luz_y_guardar_piden_dos_pulsaciones(monkeypatch):
    cliente = ClienteFalso()
    control = abrir(cliente)
    visor = Visor([], "prueba")
    visor.fuentes = [type("F", (), {"control": control})()]
    visor.indice = 0
    visor._tecla_ptz("t")                      # una sola vez: no prende nada
    assert not cliente.cuerpos("SetRelayOutputState")
    visor._tecla_ptz("g")                      # otra tecla cancela la espera
    visor._tecla_ptz("t")
    assert not cliente.cuerpos("SetRelayOutputState")
    visor._tecla_ptz("t")                      # dos veces seguidas: recién ahora
    assert "<tmd:LogicalState>active</tmd:LogicalState>" in cliente.cuerpos("SetRelayOutputState")[0]
    visor._tecla_ptz("g")
    assert not cliente.cuerpos("SetPreset")
    visor._tecla_ptz("g")
    assert cliente.cuerpos("SetPreset")
