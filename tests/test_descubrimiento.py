"""Pruebas del descubrimiento de cámaras con respuestas ONVIF simuladas (sin red)."""

import base64
import hashlib

import pytest

from vigilancia import descubrimiento as d

PROBE_MATCH = b"""<?xml version="1.0" encoding="UTF-8"?>
<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery">
<s:Body><d:ProbeMatches><d:ProbeMatch>
<d:Scopes>onvif://www.onvif.org/type/video_encoder onvif://www.onvif.org/name/Camara%20Ejemplo
 onvif://www.onvif.org/hardware/IPC-EJEMPLO onvif://www.onvif.org/location/</d:Scopes>
<d:XAddrs>http://[fe80::1]/onvif/device_service http://10.0.0.5:8899/onvif/device_service</d:XAddrs>
</d:ProbeMatch></d:ProbeMatches></s:Body></s:Envelope>"""

INFO = """<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:tds="http://www.onvif.org/ver10/device/wsdl"><s:Body><tds:GetDeviceInformationResponse>
<tds:Manufacturer>H264</tds:Manufacturer><tds:Model>XM-EJEMPLO</tds:Model>
</tds:GetDeviceInformationResponse></s:Body></s:Envelope>"""

CAPACIDADES = """<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:tt="http://www.onvif.org/ver10/schema"><s:Body><GetCapabilitiesResponse><tt:Capabilities>
<tt:Media><tt:XAddr>http://10.0.0.5:8899/onvif/media_service</tt:XAddr></tt:Media>
</tt:Capabilities></GetCapabilitiesResponse></s:Body></s:Envelope>"""

PERFILES = """<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:trt="http://www.onvif.org/ver10/media/wsdl" xmlns:tt="http://www.onvif.org/ver10/schema">
<s:Body><trt:GetProfilesResponse>
<trt:Profiles token="000"><tt:VideoEncoderConfiguration><tt:Resolution><tt:Width>3840</tt:Width>
<tt:Height>2160</tt:Height></tt:Resolution></tt:VideoEncoderConfiguration></trt:Profiles>
<trt:Profiles token="001"><tt:VideoEncoderConfiguration><tt:Resolution><tt:Width>640</tt:Width>
<tt:Height>360</tt:Height></tt:Resolution></tt:VideoEncoderConfiguration></trt:Profiles>
<trt:Profiles token="002"><tt:VideoEncoderConfiguration><tt:Resolution><tt:Width>2304</tt:Width>
<tt:Height>1296</tt:Height></tt:Resolution></tt:VideoEncoderConfiguration></trt:Profiles>
</trt:GetProfilesResponse></s:Body></s:Envelope>"""

URI_XMEYE = """<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:tt="http://www.onvif.org/ver10/schema"><s:Body><GetStreamUriResponse><MediaUri>
<tt:Uri>rtsp://10.0.0.5:554/user=admin&amp;password=&amp;channel=1&amp;stream=1.sdp?</tt:Uri>
</MediaUri></GetStreamUriResponse></s:Body></s:Envelope>"""

FALLA_AUTENTICACION = """<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body>
<s:Fault><s:Code><s:Value>s:Sender</s:Value><s:Subcode><s:Value>ter:NotAuthorized</s:Value>
</s:Subcode></s:Code><s:Reason><s:Text>Sender not Authorized</s:Text></s:Reason></s:Fault>
</s:Body></s:Envelope>"""


class RespuestaFalsa:
    def __init__(self, texto, codigo=200):
        self.text = texto
        self.content = texto.encode()
        self.status_code = codigo


@pytest.fixture
def camara_simulada(monkeypatch):
    """Simula una cámara ONVIF: responde según el pedido y guarda lo que se mandó."""
    enviados = []

    def post(url, data, timeout, headers, allow_redirects=True):
        cuerpo = data.decode()
        enviados.append((url, cuerpo))
        if "GetCapabilities" in cuerpo:
            return RespuestaFalsa(CAPACIDADES)
        if "GetProfiles" in cuerpo:
            return RespuestaFalsa(PERFILES)
        if "GetStreamUri" in cuerpo:
            return RespuestaFalsa(URI_XMEYE)
        return RespuestaFalsa(INFO)

    monkeypatch.setattr(d.requests, "post", post)
    return enviados


def test_probe_lleva_el_tipo_de_camara():
    probe = d.armar_probe("uuid:prueba").decode()
    assert "NetworkVideoTransmitter" in probe and "uuid:prueba" in probe


def test_parsear_probe_match_prefiere_ipv4_y_lee_scopes():
    [camara] = d.parsear_probe_match(PROBE_MATCH)
    assert camara.ip == "10.0.0.5"
    assert camara.xaddr == "http://10.0.0.5:8899/onvif/device_service"
    assert camara.nombre == "Camara Ejemplo"
    assert camara.modelo == "IPC-EJEMPLO"
    assert camara.onvif


def test_parsear_probe_match_ignora_basura():
    assert d.parsear_probe_match(b"no es xml") == []


def test_descripcion_de_xiongmai_con_marca_generica():
    camara = d.CamaraEncontrada(ip="10.0.0.5", marca="H264", modelo="XM533", puertos=[554, 34567])
    assert camara.descripcion == "XMEye / XiongMai XM533"
    assert d.CamaraEncontrada(ip="10.0.0.6", puertos=[554, 37777]).descripcion == "Dahua (probable)"
    assert d.CamaraEncontrada(ip="10.0.0.7", puertos=[554]).descripcion == "Desconocida"


def test_encabezado_seguridad_password_digest():
    nonce, creado = b"0123456789abcdef", "2026-12-10T22:00:00.000Z"
    encabezado = d.encabezado_seguridad("admin", "clave", nonce, creado)
    esperado = base64.b64encode(hashlib.sha1(nonce + creado.encode() + b"clave").digest()).decode()
    assert esperado in encabezado
    assert "clave<" not in encabezado and ">clave" not in encabezado  # nunca en texto plano
    assert d.encabezado_seguridad("", "x") == ""


def test_uri_a_ruta_xmeye_usa_marcadores():
    puerto, ruta = d.uri_a_ruta("rtsp://10.0.0.5:554/user=admin&password=&channel=1&stream=1.sdp?")
    assert puerto == 554
    assert ruta == "/user={usuario}&password={clave}&channel=1&stream=1.sdp?"


def test_uri_a_ruta_generica():
    assert d.uri_a_ruta("rtsp://10.0.0.5:8554/Streaming/Channels/102?transportmode=unicast") == \
        (8554, "/Streaming/Channels/102?transportmode=unicast")


def test_obtener_url_stream_elige_el_mayor_perfil_hasta_2k(camara_simulada):
    puerto, ruta, resolucion = d.obtener_url_stream(
        "http://10.0.0.5:8899/onvif/device_service", "admin", "secreta")
    assert (puerto, ruta, resolucion) == (554, "/user={usuario}&password={clave}&channel=1&stream=1.sdp?",
                                          "2304×1296")
    url_uri, cuerpo_uri = camara_simulada[-1]
    assert url_uri.endswith("/onvif/media_service")
    assert "<trt:ProfileToken>002</trt:ProfileToken>" in cuerpo_uri  # no el 4K ni el chico
    assert all("secreta" not in cuerpo for _url, cuerpo in camara_simulada)


def test_falla_de_autenticacion_da_mensaje_claro(monkeypatch):
    monkeypatch.setattr(d.requests, "post",
                        lambda *a, **k: RespuestaFalsa(FALLA_AUTENTICACION, 400))
    with pytest.raises(d.ErrorOnvif, match="contraseña"):
        d.obtener_url_stream("http://10.0.0.5/onvif/device_service", "admin", "mala")


def test_sondeo_directo_para_camaras_sin_multicast(camara_simulada):
    camara = d.CamaraEncontrada(ip="10.0.0.9", puertos=[80, 554, 8899, 34567])
    d.sondear_onvif_directo(camara)
    assert camara.xaddr == "http://10.0.0.9:8899/onvif/device_service"
    assert camara.modelo == "XM-EJEMPLO"
    assert "Security" not in camara_simulada[0][1]  # sin credenciales


def test_escaneo_no_sale_de_la_subred_indicada(monkeypatch):
    import ipaddress
    probados = []

    def puerto_abierto(ip, puerto, segundos):
        probados.append(ip)
        return ip == "10.9.9.2" and puerto in (554, 34567)

    monkeypatch.setattr(d, "_puerto_abierto", puerto_abierto)
    monkeypatch.setattr(d, "ips_locales", lambda: ["10.9.9.1"])
    encontradas = d.escanear_subred(subredes=[ipaddress.ip_network("10.9.9.0/29")])
    assert [(c.ip, c.puertos) for c in encontradas] == [("10.9.9.2", [554, 34567])]
    assert set(probados) <= {f"10.9.9.{n}" for n in range(2, 7)}  # ni la propia ni fuera de la red
