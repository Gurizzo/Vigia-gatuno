"""Búsqueda automática de cámaras en la red local, como hace un VMS.

1. ONVIF WS-Discovery: se manda un "Probe" por multicast (239.255.255.250:3702) y las cámaras
   ONVIF responden con su dirección de servicio. Después se les pide marca y modelo.
2. Respaldo para cámaras sin ONVIF: escaneo liviano de la subred del propio equipo en los
   puertos típicos de cámaras (sólo se abre y cierra la conexión TCP).

Con usuario y clave (que carga el usuario), obtener_url_stream() pide a la cámara por ONVIF
la URL del video (GetProfiles + GetStreamUri). El descubrimiento nunca prueba contraseñas.

Sin dependencias extra: SOAP armado a mano con requests y WS-Security UsernameToken.
"""

from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import ipaddress
import os
import re
import socket
import time
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import unquote, urlparse

import requests

DIRECCION_MULTICAST = ("239.255.255.250", 3702)
PUERTOS_CAMARA = (554, 80, 8000, 8080, 8899, 34567, 37777)
ANCHO_MAXIMO = 2560
PISTAS_POR_PUERTO = {34567: "XMEye / XiongMai", 37777: "Dahua", 8000: "Hikvision"}


@dataclass
class CamaraEncontrada:
    ip: str
    xaddr: str = ""                 # dirección del servicio ONVIF (vacía si no tiene ONVIF)
    marca: str = ""
    modelo: str = ""
    nombre: str = ""
    puertos: list[int] = field(default_factory=list)

    @property
    def onvif(self) -> bool:
        return bool(self.xaddr)

    @property
    def descripcion(self) -> str:
        marca = self.marca
        if marca.upper() in ("", "H264", "IPC", "NVT") and 34567 in self.puertos:
            marca = "XMEye / XiongMai"  # las XiongMai informan una marca genérica
        texto = " ".join(p for p in (marca, self.modelo) if p).strip()
        if not texto and self.nombre:
            texto = self.nombre
        if not texto:
            pistas = [PISTAS_POR_PUERTO[p] for p in self.puertos if p in PISTAS_POR_PUERTO]
            texto = f"{pistas[0]} (probable)" if pistas else "Desconocida"
        return texto


# --- XML ---------------------------------------------------------------------------------
def _nombre_local(etiqueta: str) -> str:
    return etiqueta.rsplit("}", 1)[-1]


def _buscar_todos(raiz: ET.Element, nombre: str) -> list[ET.Element]:
    return [e for e in raiz.iter() if _nombre_local(e.tag) == nombre]


def _texto(raiz: ET.Element, nombre: str) -> str:
    encontrados = _buscar_todos(raiz, nombre)
    return (encontrados[0].text or "").strip() if encontrados else ""


def _leer_xml(texto: str | bytes) -> ET.Element | None:
    try:
        return ET.fromstring(texto)
    except ET.ParseError:
        return None


# --- WS-Discovery ------------------------------------------------------------------------
def armar_probe(id_mensaje: str | None = None) -> bytes:
    id_mensaje = id_mensaje or f"uuid:{uuid.uuid4()}"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope"
 xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing"
 xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"
 xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
<e:Header><w:MessageID>{id_mensaje}</w:MessageID>
<w:To e:mustUnderstand="true">urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>
<w:Action e:mustUnderstand="true">http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action>
</e:Header><e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body>
</e:Envelope>""".encode()


def parsear_scopes(scopes: str) -> dict[str, str]:
    """'onvif://www.onvif.org/name/IPC onvif://www.onvif.org/hardware/X' -> {name, hardware}."""
    datos: dict[str, str] = {}
    for scope in scopes.split():
        coincidencia = re.match(r"onvif://www\.onvif\.org/(name|hardware|location|mac)/(.+)", scope)
        if coincidencia:
            datos.setdefault(coincidencia.group(1), unquote(coincidencia.group(2)))
    return datos


def parsear_probe_match(texto: str | bytes) -> list[CamaraEncontrada]:
    raiz = _leer_xml(texto)
    if raiz is None:
        return []
    encontradas = []
    for coincidencia in _buscar_todos(raiz, "ProbeMatch"):
        xaddrs = _texto(coincidencia, "XAddrs").split()
        # Preferir la dirección IPv4 por http.
        xaddr = next((x for x in xaddrs if re.match(r"https?://\d+\.\d+\.\d+\.\d+", x)),
                     xaddrs[0] if xaddrs else "")
        if not xaddr:
            continue
        scopes = parsear_scopes(_texto(coincidencia, "Scopes"))
        encontradas.append(CamaraEncontrada(
            ip=urlparse(xaddr).hostname or "", xaddr=xaddr,
            nombre=scopes.get("name", ""), modelo=scopes.get("hardware", "")))
    return encontradas


def ips_locales() -> list[str]:
    """IPv4 privadas del propio equipo (sin 127.x)."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except socket.gaierror:
        pass
    try:  # la IP de la ruta por defecto, por si el nombre del equipo no resuelve todas
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as prueba:
            prueba.connect(("192.0.2.1", 9))  # no manda nada: sólo elige la interfaz
            ips.add(prueba.getsockname()[0])
    except OSError:
        pass
    return sorted(ip for ip in ips if ipaddress.ip_address(ip).is_private
                  and not ip.startswith(("127.", "169.254.")))


def buscar_ws_discovery(segundos: float = 3.0) -> list[CamaraEncontrada]:
    sockets = []
    for ip in ips_locales() or ["0.0.0.0"]:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
            s.bind((ip, 0))
            s.settimeout(0.3)
            s.sendto(armar_probe(), DIRECCION_MULTICAST)
            sockets.append(s)
        except OSError:
            continue
    encontradas: dict[str, CamaraEncontrada] = {}
    limite = time.time() + segundos
    try:
        while time.time() < limite and sockets:
            for s in sockets:
                try:
                    datos, _origen = s.recvfrom(65535)
                except (socket.timeout, OSError):
                    continue
                for camara in parsear_probe_match(datos):
                    encontradas.setdefault(camara.ip, camara)
    finally:
        for s in sockets:
            s.close()
    return list(encontradas.values())


# --- escaneo de puertos ------------------------------------------------------------------
def subredes_locales() -> list[ipaddress.IPv4Network]:
    """La /24 de cada IP privada del equipo (no se escanea nada fuera de la red propia)."""
    return sorted({ipaddress.ip_network(f"{ip}/24", strict=False) for ip in ips_locales()},
                  key=str)


def _puerto_abierto(ip: str, puerto: int, segundos: float) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(segundos)
        return s.connect_ex((ip, puerto)) == 0


def escanear_subred(puertos=PUERTOS_CAMARA, segundos: float = 0.4,
                    subredes: list[ipaddress.IPv4Network] | None = None) -> list[CamaraEncontrada]:
    """Equipos con el puerto RTSP (554) o el de XMEye/Dahua abiertos."""
    propias = set(ips_locales())
    objetivos = [(str(ip), p) for red in (subredes if subredes is not None else subredes_locales())
                 for ip in red.hosts() if str(ip) not in propias for p in puertos]
    abiertos: dict[str, list[int]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=200) as grupo:
        for (ip, puerto), abierto in zip(objetivos, grupo.map(
                lambda o: _puerto_abierto(o[0], o[1], segundos), objetivos)):
            if abierto:
                abiertos.setdefault(ip, []).append(puerto)
    return [CamaraEncontrada(ip=ip, puertos=sorted(ps)) for ip, ps in abiertos.items()
            if 554 in ps or 34567 in ps or 37777 in ps]


# --- SOAP ONVIF --------------------------------------------------------------------------
def encabezado_seguridad(usuario: str, clave: str, nonce: bytes | None = None,
                         creado: str | None = None) -> str:
    """WS-Security UsernameToken con PasswordDigest = base64(sha1(nonce + creado + clave))."""
    if not usuario:
        return ""
    nonce = nonce if nonce is not None else os.urandom(16)
    creado = creado or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    resumen = base64.b64encode(hashlib.sha1(nonce + creado.encode() + clave.encode()).digest()).decode()
    return f"""<s:Header><wsse:Security s:mustUnderstand="1"
 xmlns:wsse="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
 xmlns:wsu="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">
<wsse:UsernameToken><wsse:Username>{_escapar(usuario)}</wsse:Username>
<wsse:Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">{resumen}</wsse:Password>
<wsse:Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">{base64.b64encode(nonce).decode()}</wsse:Nonce>
<wsu:Created>{creado}</wsu:Created></wsse:UsernameToken></wsse:Security></s:Header>"""


def _escapar(texto: str) -> str:
    return texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class ErrorOnvif(Exception):
    """Error de ONVIF con un mensaje apto para mostrar (nunca incluye la clave)."""


def llamar_onvif(url: str, cuerpo: str, usuario: str = "", clave: str = "",
                 segundos: float = 5) -> ET.Element:
    sobre = (f'<?xml version="1.0" encoding="UTF-8"?><s:Envelope '
             f'xmlns:s="http://www.w3.org/2003/05/soap-envelope" '
             f'xmlns:tds="http://www.onvif.org/ver10/device/wsdl" '
             f'xmlns:trt="http://www.onvif.org/ver10/media/wsdl" '
             f'xmlns:tt="http://www.onvif.org/ver10/schema">'
             f'{encabezado_seguridad(usuario, clave)}<s:Body>{cuerpo}</s:Body></s:Envelope>')
    try:
        respuesta = requests.post(url, data=sobre.encode(), timeout=segundos, allow_redirects=False,
                                  headers={"Content-Type": "application/soap+xml; charset=utf-8"})
    except requests.RequestException as error:
        raise ErrorOnvif(f"No respondió ({type(error).__name__}).") from None
    if 300 <= respuesta.status_code < 400:  # no se siguen redirecciones (podrían salir de la cámara)
        raise ErrorOnvif(f"La cámara redirigió la petición (HTTP {respuesta.status_code}).")
    raiz = _leer_xml(respuesta.content)
    if raiz is None:
        raise ErrorOnvif(f"Respuesta inválida (HTTP {respuesta.status_code}).")
    if _buscar_todos(raiz, "Fault"):
        motivo = _texto(raiz, "Text") or _texto(raiz, "Value") or "error"
        if "auth" in motivo.lower() or "NotAuthorized" in respuesta.text or respuesta.status_code == 401:
            raise ErrorOnvif("Usuario o contraseña incorrectos.")
        raise ErrorOnvif(f"La cámara respondió con un error: {motivo}")
    return raiz


def parsear_info_dispositivo(raiz: ET.Element) -> tuple[str, str]:
    return _texto(raiz, "Manufacturer"), _texto(raiz, "Model")


def parsear_media_xaddr(raiz: ET.Element) -> str:
    for media in _buscar_todos(raiz, "Media"):
        xaddr = _texto(media, "XAddr")
        if xaddr:
            return xaddr
    return ""


def parsear_perfiles(raiz: ET.Element) -> list[tuple[str, int, int]]:
    """[(token, ancho, alto)] de cada perfil de video."""
    perfiles = []
    for perfil in _buscar_todos(raiz, "Profiles"):
        token = perfil.get("token", "")
        ancho = _texto(perfil, "Width")
        alto = _texto(perfil, "Height")
        perfiles.append((token, int(ancho) if ancho.isdigit() else 0, int(alto) if alto.isdigit() else 0))
    return [p for p in perfiles if p[0]]


def parsear_stream_uri(raiz: ET.Element) -> str:
    return _texto(raiz, "Uri")


def completar_info(camara: CamaraEncontrada) -> None:
    """Pide marca y modelo sin credenciales (muchas cámaras lo permiten). Si falla, sigue."""
    if not camara.xaddr:
        return
    try:
        marca, modelo = parsear_info_dispositivo(
            llamar_onvif(camara.xaddr, "<tds:GetDeviceInformation/>", segundos=3))
        camara.marca = marca or camara.marca
        camara.modelo = modelo or camara.modelo
    except ErrorOnvif:
        pass


def sondear_onvif_directo(camara: CamaraEncontrada) -> None:
    """Para equipos que no respondieron al multicast (pasa en Wi-Fi): prueba la dirección
    ONVIF típica en los puertos abiertos, sin credenciales."""
    if camara.xaddr:
        return
    candidatos = [p for p in (8899, 80, 8000, 8080) if p in camara.puertos]
    for puerto in candidatos:
        xaddr = f"http://{camara.ip}{'' if puerto == 80 else f':{puerto}'}/onvif/device_service"
        try:
            marca, modelo = parsear_info_dispositivo(
                llamar_onvif(xaddr, "<tds:GetDeviceInformation/>", segundos=3))
        except ErrorOnvif as error:
            if "contraseña" in str(error):  # responde ONVIF pero pide credenciales
                camara.xaddr = xaddr
                return
            continue
        if marca or modelo:
            camara.xaddr, camara.marca, camara.modelo = xaddr, marca, modelo
            return


def uri_a_ruta(uri: str) -> tuple[int, str]:
    """Convierte la URL RTSP que da la cámara en (puerto, ruta) con {usuario}/{clave}.

    Las XMEye devuelven 'rtsp://ip:554/user=admin&password=&channel=1&stream=1.sdp?': se
    reemplazan esos valores por los marcadores. En las demás, las credenciales van en la URL.
    """
    partes = urlparse(uri)
    puerto = partes.port or 554
    ruta = partes.path or "/"
    if partes.query:
        ruta += "?" + partes.query
    elif uri.endswith("?"):
        ruta += "?"
    ruta = re.sub(r"(?<=user=)[^&]*", "{usuario}", ruta)
    ruta = re.sub(r"(?<=password=)[^&]*", "{clave}", ruta)
    return puerto, ruta


def obtener_url_stream(xaddr: str, usuario: str, clave: str) -> tuple[int, str, str]:
    """Pide la URL del video por ONVIF. Devuelve (puerto, ruta, resolución).

    Elige el perfil más grande de hasta 2560 de ancho (la alta resolución mejora mucho la
    detección de noche); si todos son más grandes, el más chico."""
    try:
        media = parsear_media_xaddr(llamar_onvif(
            xaddr, "<tds:GetCapabilities><tds:Category>Media</tds:Category></tds:GetCapabilities>",
            usuario, clave)) or xaddr
    except ErrorOnvif:
        media = xaddr
    if urlparse(media).hostname != urlparse(xaddr).hostname:  # Media tiene que ser la misma cámara
        media = xaddr
    perfiles = parsear_perfiles(llamar_onvif(media, "<trt:GetProfiles/>", usuario, clave))
    if not perfiles:
        raise ErrorOnvif("La cámara no informó perfiles de video.")
    con_tamanio = [p for p in perfiles if p[1] * p[2] > 0]
    hasta_2k = [p for p in con_tamanio if p[1] <= ANCHO_MAXIMO]
    if hasta_2k:
        token, ancho, alto = max(hasta_2k, key=lambda p: p[1] * p[2])
    elif con_tamanio:
        token, ancho, alto = min(con_tamanio, key=lambda p: p[1] * p[2])
    else:
        token, ancho, alto = perfiles[0]
    cuerpo = (f"<trt:GetStreamUri><trt:StreamSetup><tt:Stream>RTP-Unicast</tt:Stream>"
              f"<tt:Transport><tt:Protocol>RTSP</tt:Protocol></tt:Transport></trt:StreamSetup>"
              f"<trt:ProfileToken>{_escapar(token)}</trt:ProfileToken></trt:GetStreamUri>")
    uri = parsear_stream_uri(llamar_onvif(media, cuerpo, usuario, clave))
    if not uri:
        raise ErrorOnvif("La cámara no devolvió la URL del video.")
    puerto, ruta = uri_a_ruta(uri)
    return puerto, ruta, f"{ancho}×{alto}" if ancho else ""


def buscar_camaras(escanear: bool = True) -> list[CamaraEncontrada]:
    """Búsqueda completa: WS-Discovery, marca/modelo por ONVIF y escaneo de respaldo."""
    encontradas = {c.ip: c for c in buscar_ws_discovery()}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as grupo:
        list(grupo.map(completar_info, encontradas.values()))
    if escanear:
        nuevas = []
        for camara in escanear_subred():
            if camara.ip in encontradas:
                encontradas[camara.ip].puertos = camara.puertos
            else:
                encontradas[camara.ip] = camara
                nuevas.append(camara)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as grupo:
            list(grupo.map(sondear_onvif_directo, nuevas))
    return sorted(encontradas.values(), key=lambda c: ipaddress.ip_address(c.ip))
