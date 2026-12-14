"""Aviso de versión nueva: consulta el último Release público de GitHub, como mucho una vez por día.

No manda datos (ni cámaras, ni IPs, ni fotos, ni el token de Telegram), no descarga ni instala
nada y, si algo falla, se queda callado. Sólo lo usa la ventana: el proceso que vigila y avisa
por Telegram no consulta nada. Pura salvo `consultar()`, probada en tests/test_actualizaciones.py.
Mismo diseño que Actualizaciones.cs de Quita-nodos-3000.
"""

from __future__ import annotations

import json
import re
import ssl
import threading
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Callable

URL_ULTIMA_VERSION = "https://api.github.com/repos/Gurizzo/Vigia-gatuno/releases/latest"
PREFIJO_DE_PAGINA = "https://github.com/Gurizzo/Vigia-gatuno/releases/tag/"
PREFIJO_DE_DESCARGA = "https://github.com/Gurizzo/Vigia-gatuno/releases/download/"

# Qué se descarga según cómo está la app: el instalador escribe `instalado.txt` junto al
# ejecutable; el .zip portable no lo trae; desde el código fuente no hay ejecutable.
INSTALADOR, PORTABLE, CODIGO = "instalador", "portable", "codigo"
MARCA_DE_INSTALACION = "instalado.txt"
TAMANIO_MAXIMO_BYTES = 256 * 1024  # la respuesta real pesa unos pocos KB
ESPERA_MAXIMA_SEGUNDOS = 5   # por operación de red
TOPE_TOTAL_SEGUNDOS = 10     # la consulta entera

# Sólo números separados por puntos: "sin-ia" no es una versión y "v1.2.0-beta" es una previa.
_FORMATO_DE_VERSION = re.compile(r"[vV]?([0-9]{1,9}(?:\.[0-9]{1,9}){1,3})")


@dataclass(frozen=True)
class AvisoDeVersion:
    """Versión nueva publicada: su etiqueta (por ejemplo "v1.2.0") y el enlace de «Descargar»:
    el archivo que corresponde (setup o .zip) o, si el Release no lo trae, su página."""
    etiqueta: str
    pagina: str


def variante(congelado: bool, ejecutable: str | Path) -> str:
    """INSTALADOR, PORTABLE o CODIGO (ver MARCA_DE_INSTALACION)."""
    if not congelado:
        return CODIGO
    return INSTALADOR if (Path(ejecutable).parent / MARCA_DE_INSTALACION).exists() else PORTABLE


def archivo_de_descarga(etiqueta: str, cual: str) -> str | None:
    """Nombre del archivo del Release para esa variante (el que arma armar_release.py)."""
    if cual == INSTALADOR:
        return f"VigiaGatuno-{etiqueta}-setup.exe"
    if cual == PORTABLE:
        return f"VigiaGatuno-{etiqueta}-win64.zip"
    return None


def leer_version(etiqueta: object) -> tuple[int, int, int, int] | None:
    """"v1.10" → (1, 10, 0, 0). None si no es la etiqueta de una versión final."""
    if not isinstance(etiqueta, str):
        return None
    coincidencia = _FORMATO_DE_VERSION.fullmatch(etiqueta)
    if not coincidencia:
        return None
    partes = [int(p) for p in coincidencia.group(1).split(".")]
    return tuple(partes + [0] * (4 - len(partes)))  # type: ignore[return-value]


def leer_respuesta(texto: str | bytes | None, cual: str = CODIGO) -> AvisoDeVersion | None:
    """Lee la respuesta de la API. None si no es un Release final con etiqueta de versión.

    El enlace se arma con la etiqueta ya validada, sin usar el `html_url` ni las URL de los
    archivos de la respuesta: así sólo puede ser un Release de este repo. Si el Release trae el
    archivo de esta variante (`cual`), con ese nombre exacto, el enlace lo descarga; si no, va a
    la página del Release."""
    if texto is None:
        return None
    try:
        raiz = json.loads(texto)
    except (ValueError, TypeError, RecursionError):
        return None
    if not isinstance(raiz, dict):
        return None
    if raiz.get("draft") is not False or raiz.get("prerelease") is not False:
        return None
    etiqueta = raiz.get("tag_name")
    if leer_version(etiqueta) is None:
        return None
    archivo = archivo_de_descarga(etiqueta, cual)
    archivos = raiz.get("assets")
    nombres = {a.get("name") for a in archivos if isinstance(a, dict)} if isinstance(archivos, list) else set()
    if archivo and archivo in nombres:
        return AvisoDeVersion(etiqueta, f"{PREFIJO_DE_DESCARGA}{etiqueta}/{archivo}")
    return AvisoDeVersion(etiqueta, PREFIJO_DE_PAGINA + etiqueta)


def hay_que_avisar(publicada: str, instalada: str, descartada: str | None) -> bool:
    """Se avisa si la publicada es mayor que la instalada y no se le dijo «Ahora no» a esa versión."""
    nueva, actual = leer_version(publicada), leer_version(instalada)
    if nueva is None or actual is None:
        return False
    return nueva > actual and nueva != leer_version(descartada)


def _cargar_estado(archivo: Path) -> dict:
    try:
        estado = json.loads(archivo.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {}  # archivo dañado: se empieza de nuevo
    return estado if isinstance(estado, dict) else {}


def _guardar_estado(estado: dict, archivo: Path) -> None:
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps(estado), encoding="utf-8")


def buscar(instalada: str, hoy: date, archivo: Path,
           consultar_fn: Callable[[], bytes | None], cual: str = CODIGO) -> AvisoDeVersion | None:
    """El aviso a mostrar, o None si hoy ya se consultó, no hay nada nuevo o algo falló. Nunca lanza."""
    try:
        estado = _cargar_estado(archivo)
        if estado.get("ultima_consulta") == hoy.isoformat():
            return None
        # La fecha se anota antes de consultar: si no se puede guardar, no se consulta,
        # y así nunca hay más de una consulta por día (un intento fallido también cuenta).
        estado["ultima_consulta"] = hoy.isoformat()
        _guardar_estado(estado, archivo)

        aviso = leer_respuesta(consultar_fn(), cual)
        descartada = estado.get("version_descartada")
        if aviso and hay_que_avisar(aviso.etiqueta, instalada,
                                    descartada if isinstance(descartada, str) else None):
            return aviso
        return None
    except Exception:  # noqa: BLE001 - el aviso es opcional: nunca molesta ni rompe la app
        return None


def descartar(aviso: AvisoDeVersion, archivo: Path) -> None:
    """«Ahora no»: no se vuelve a avisar de esa versión (sí de las siguientes)."""
    try:
        estado = _cargar_estado(archivo)
        estado["version_descartada"] = aviso.etiqueta
        _guardar_estado(estado, archivo)
    except OSError:
        pass  # si no se pudo guardar, a lo sumo se vuelve a avisar otro día


def _abrir_con_certificados(pedido: urllib.request.Request, timeout: float):
    """Abre con los certificados de Mozilla (certifi, que ya viene con requests).

    Con los de Windows algunos servidores de GitHub fallaban («unable to get issuer
    certificate», 2 de cada 5 veces al probar el 13/12/2026): Windows baja ciertos
    certificados raíz recién cuando hacen falta, y Python no lo dispara."""
    try:
        import certifi
        contexto = ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError):
        contexto = ssl.create_default_context()
    abridor = urllib.request.build_opener(urllib.request.HTTPSHandler(context=contexto))
    return abridor.open(pedido, timeout=timeout)


def _pedir(abrir: Callable, espera: float) -> bytes | None:
    pedido = urllib.request.Request(URL_ULTIMA_VERSION, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "VigiaGatuno",  # GitHub lo exige; va sin versión ni datos de la PC
    })
    try:
        with abrir(pedido, timeout=espera) as respuesta:
            if getattr(respuesta, "status", 200) != 200:
                return None
            final = respuesta.geturl() if hasattr(respuesta, "geturl") else URL_ULTIMA_VERSION
            if not str(final).startswith("https://api.github.com/"):
                return None
            datos = respuesta.read(TAMANIO_MAXIMO_BYTES + 1)
            return None if len(datos) > TAMANIO_MAXIMO_BYTES else datos
    except Exception:  # noqa: BLE001 - sin conexión, tiempo agotado, certificado, etc.
        return None


def consultar(abrir: Callable | None = None, espera: float = ESPERA_MAXIMA_SEGUNDOS,
              tope_total: float = TOPE_TOTAL_SEGUNDOS) -> bytes | None:
    """Pide el último Release, sin claves ni datos. None si no hay conexión, tarda, falla,
    termina en otro sitio o pesa demasiado.

    `espera` limita cada operación de red (conectar, cada lectura); `tope_total`, la consulta
    entera: un servidor que manda de a poco no puede estirarla. Corre en un hilo aparte que,
    si se pasa del tope, se abandona (es daemon y su resultado se descarta)."""
    resultado: list = []
    hilo = threading.Thread(target=lambda: resultado.append(
        _pedir(abrir or _abrir_con_certificados, espera)), daemon=True)
    hilo.start()
    hilo.join(tope_total)
    if hilo.is_alive() or not resultado:
        return None
    return resultado[0]
