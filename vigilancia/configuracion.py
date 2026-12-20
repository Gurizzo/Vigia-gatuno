"""Configuración: parámetros generales (config.yaml, en el repo) y cámaras del usuario.

Las cámaras, sus zonas y los ajustes de Telegram se guardan fuera del repo, en
%APPDATA%\\Vigilancia (o en la carpeta de la variable VIGILANCIA_DATOS). Las claves van al
Administrador de credenciales de Windows (ver secretos.py). Como opción avanzada, se puede
definir una cámara con un archivo .env en la raíz del repo (CAMARA_IP, CAMARA_USUARIO, ...).
"""

from __future__ import annotations

import ipaddress
import math
import os
import re
import sys
import threading
import time
import unicodedata
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import yaml
from dotenv import load_dotenv

from .division import ROTULOS
from .personas import ParametrosPersonas
from .porton import ParametrosPorton
from .secretos import borrar_secreto, enmascarar, guardar_secreto, obtener_secreto
from .seguimiento import ParametrosSeguimiento, Zonas

# En el ejecutable (PyInstaller) los datos (config.yaml, modelo) están en la carpeta _internal.
CONGELADO = getattr(sys, "frozen", False)
RAIZ = Path(sys._MEIPASS) if CONGELADO else Path(__file__).resolve().parent.parent
ARCHIVO_CONFIG = RAIZ / "config.yaml"
ID_CAMARA_ENV = "env"

RUTA_XMEYE_SECUNDARIO = "/user={usuario}&password={clave}&channel=1&stream=1.sdp?real_stream"
RUTA_XMEYE_PRINCIPAL = "/user={usuario}&password={clave}&channel=1&stream=0.sdp?real_stream"
# Se prefiere la alta calidad: con el flujo liviano (800×448), de noche el gato no llega al
# umbral de confianza; con el principal se detecta bien y el procesador casi no lo nota.
RUTAS_PREDEFINIDAS = {
    "XMEye / XiongMai (alta calidad)": RUTA_XMEYE_PRINCIPAL,
    "XMEye / XiongMai (liviano)": RUTA_XMEYE_SECUNDARIO,
    "Hikvision": "/Streaming/Channels/102",
    "Dahua / Imou": "/cam/realmonitor?channel=1&subtype=1",
    "Genérica (usuario y clave en la URL)": "/",
}


# --- parámetros generales ---------------------------------------------------------------
@dataclass
class Configuracion:
    datos: dict

    @property
    def detector(self) -> dict:
        return self.datos["detector"]

    @property
    def alertas(self) -> dict:
        return self.datos["alertas"]

    def parametros_seguimiento(self) -> ParametrosSeguimiento:
        return ParametrosSeguimiento(**self.datos["seguimiento"])


def dias_valido(valor) -> float | None:
    """Días de retención válidos: 0 (no borrar) o un número de al menos 1. None si no sirve.
    Los booleanos (true/on/yes), los textos, las listas, nan y los valores entre 0 y 1 no valen."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    if not math.isfinite(valor) or valor < 0 or 0 < valor < 1:
        return None
    return float(valor)


def falta_elegir_foto(ajustes: dict) -> bool:
    """Aviso de llegada activo y sin «foto_llegada» guardada: viene de antes de la 1.4.0."""
    porton = ajustes.get("porton")
    return isinstance(porton, dict) and bool(porton.get("activo")) and "foto_llegada" not in porton


def cargar_configuracion() -> Configuracion:
    with open(ARCHIVO_CONFIG, encoding="utf-8") as archivo:
        return Configuracion(yaml.safe_load(archivo))


# --- cámaras ----------------------------------------------------------------------------
def construir_url(ip: str, puerto: int, usuario: str, clave: str, ruta: str) -> str:
    """Arma la URL RTSP. Si la ruta tiene {usuario}/{clave} (XMEye) van ahí; si no, en la URL."""
    ruta = ruta.strip() or "/"
    if not ruta.startswith("/"):
        ruta = "/" + ruta
    if "{usuario}" in ruta or "{clave}" in ruta:
        ruta = ruta.replace("{usuario}", quote(usuario, safe="")).replace("{clave}", quote(clave, safe=""))
        return f"rtsp://{ip}:{puerto}{ruta}"
    credenciales = f"{quote(usuario, safe='')}:{quote(clave, safe='')}@" if usuario else ""
    return f"rtsp://{credenciales}{ip}:{puerto}{ruta}"


def ruta_secundaria(ruta: str) -> str:
    """Ruta del flujo liviano (substream) para la vista en vivo; si no se conoce, la misma ruta."""
    reemplazos = [("stream=0.sdp", "stream=1.sdp"),          # XMEye / XiongMai
                  ("/Streaming/Channels/101", "/Streaming/Channels/102"),  # Hikvision
                  ("subtype=0", "subtype=1")]                # Dahua
    for principal, secundario in reemplazos:
        if principal in ruta:
            return ruta.replace(principal, secundario)
    return ruta


class AjustesIlegibles(ValueError):
    """ajustes.yaml existe pero no se puede leer (roto o a medio escribir): no se escribe encima."""


@dataclass
class Camara:
    id: str
    nombre: str
    ip: str
    puerto: int = 554
    usuario: str = ""
    ruta: str = RUTA_XMEYE_PRINCIPAL
    transporte: str = "tcp"
    vigilar: bool = True  # entra en «Vigilar» (todas las marcadas, en un solo proceso)
    origen: str = field(default="app", compare=False)  # "app" o "env"
    dividir: str = "no"  # cámara dual: «arriba-abajo» o «izquierda-derecha» (ver division.py)
    guardar_posicion: bool = True  # PTZ: guardar la posición de vigilancia antes del primer movimiento

    @property
    def id_credencial(self) -> str:
        """Con qué id se guarda la clave (las mitades de una cámara comparten la misma)."""
        return self.id

    def url_rtsp(self, clave: str, liviano: bool = False) -> str:
        """Contiene la clave: no imprimir. Para mostrar, usar url_enmascarada()."""
        ruta = ruta_secundaria(self.ruta) if liviano else self.ruta
        return construir_url(self.ip, self.puerto, self.usuario, clave, ruta)

    def url_enmascarada(self) -> str:
        marca = "CLAVEOCULTA"  # sin caracteres que se codifiquen en la URL
        return construir_url(self.ip, self.puerto, self.usuario, marca, self.ruta).replace(marca, "***")


@dataclass
class CamaraDividida(Camara):
    """Una mitad de una cámara dividida: se vigila y se ve como una cámara más, pero la conexión
    y la clave son las de la cámara física (`fisica`)."""
    fisica: str = ""
    parte: int = 0

    @property
    def id_credencial(self) -> str:
        return self.fisica


def ids_de_vista(id_camara: str, parte: int) -> str:
    """Id de una mitad. Con «_» (que generar_id nunca produce) no puede chocar con una cámara."""
    return f"{id_camara}_{parte + 1}"


def validar_camara(nombre: str, ip: str, puerto: str | int) -> list[str]:
    """Devuelve la lista de errores (vacía si todo está bien)."""
    errores = []
    if not nombre.strip():
        errores.append("Falta el nombre.")
    ip = ip.strip()
    if not ip:
        errores.append("Falta la IP.")
    else:
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            if re.fullmatch(r"[\d.]+", ip) or not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-]{0,62})(\.[A-Za-z0-9-]{1,63})*", ip):
                errores.append("La IP o el nombre de equipo no es válido.")
    try:
        if not 1 <= int(puerto) <= 65535:
            raise ValueError
    except (TypeError, ValueError):
        errores.append("El puerto tiene que ser un número entre 1 y 65535.")
    return errores


def generar_id(nombre: str, existentes: set[str]) -> str:
    """'Cámara del Patio' -> 'camara-del-patio' (sin tildes), único entre los existentes."""
    base = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-") or "camara"
    if base == ID_CAMARA_ENV:
        base = "camara-env"
    candidato, numero = base, 2
    while candidato in existentes:
        candidato = f"{base}-{numero}"
        numero += 1
    return candidato


def carpeta_datos() -> Path:
    if os.environ.get("VIGILANCIA_DATOS"):
        return Path(os.environ["VIGILANCIA_DATOS"])
    return Path(os.environ.get("APPDATA", Path.home())) / "Vigilancia"


class Almacen:
    """Cámaras, zonas y ajustes del usuario, fuera del repo."""

    def __init__(self, carpeta: Path | None = None, usar_env: bool = True) -> None:
        self.carpeta = Path(carpeta) if carpeta else carpeta_datos()
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self._usar_env = usar_env
        if usar_env:
            load_dotenv(RAIZ / ".env")

    # rutas
    @property
    def _archivo_camaras(self) -> Path:
        return self.carpeta / "camaras.yaml"

    @property
    def _archivo_ajustes(self) -> Path:
        return self.carpeta / "ajustes.yaml"

    def carpeta_evidencias(self, id_camara: str) -> Path:
        return self.carpeta / "evidencias" / id_camara

    def carpeta_capturas(self) -> Path:
        return self.carpeta / "capturas"

    def archivo_zonas(self, id_camara: str) -> Path:
        return self.carpeta / "zonas" / f"{id_camara}.yaml"

    # cámaras
    def _leer_camaras(self) -> list[Camara]:
        if not self._archivo_camaras.exists():
            return []
        with open(self._archivo_camaras, encoding="utf-8") as archivo:
            datos = yaml.safe_load(archivo) or {}
        # Sólo los campos que conoce esta versión: un camaras.yaml escrito por una versión más
        # nueva (con campos de más) se sigue pudiendo abrir.
        conocidos = {f.name for f in fields(Camara)}
        return [Camara(**{k: v for k, v in c.items() if k in conocidos})
                for c in datos.get("camaras", [])]

    def _escribir_camaras(self, camaras: list[Camara]) -> None:
        datos = {"camaras": [{k: v for k, v in asdict(c).items() if k != "origen"} for c in camaras]}
        with open(self._archivo_camaras, "w", encoding="utf-8") as archivo:
            archivo.write("# Cámaras de Vigilancia. Las claves NO están acá: están en el "
                          "Administrador de credenciales de Windows.\n")
            yaml.safe_dump(datos, archivo, allow_unicode=True, sort_keys=False)

    def _camara_env(self) -> Camara | None:
        if not self._usar_env or not os.environ.get("CAMARA_IP", "").strip():
            return None
        return Camara(id=ID_CAMARA_ENV, nombre="Cámara del .env", ip=os.environ["CAMARA_IP"].strip(),
                      puerto=int(os.environ.get("CAMARA_PUERTO", "554") or 554),
                      usuario=os.environ.get("CAMARA_USUARIO", "").strip(),
                      ruta=os.environ.get("CAMARA_RUTA", "").strip() or RUTA_XMEYE_PRINCIPAL,
                      origen="env")

    def listar(self) -> list[Camara]:
        camaras = self._leer_camaras()
        desde_env = self._camara_env()
        return camaras + ([desde_env] if desde_env else [])

    def vistas(self) -> list[Camara]:
        """Lo que se vigila y se ve: cada cámara dividida son dos (`<id>_1`, `<id>_2`)."""
        salida: list[Camara] = []
        for camara in self.listar():
            if camara.dividir not in ROTULOS:
                salida.append(camara)
                continue
            for parte, rotulo in enumerate(ROTULOS[camara.dividir]):
                salida.append(CamaraDividida(
                    id=ids_de_vista(camara.id, parte), nombre=f"{camara.nombre} ({rotulo})",
                    ip=camara.ip, puerto=camara.puerto, usuario=camara.usuario, ruta=camara.ruta,
                    transporte=camara.transporte, vigilar=camara.vigilar, origen=camara.origen,
                    dividir=camara.dividir, guardar_posicion=camara.guardar_posicion,
                    fisica=camara.id, parte=parte))
        return salida

    def obtener(self, id_camara: str) -> Camara:
        for camara in self.vistas():
            if camara.id == id_camara:
                return camara
        raise KeyError(f"No hay ninguna cámara con id '{id_camara}'.")

    def obtener_fisica(self, camara: Camara) -> Camara:
        """La cámara como está guardada (la que se edita, se borra o se apaga)."""
        ident = camara.id_credencial
        for guardada in self.listar():
            if guardada.id == ident:
                return guardada
        raise KeyError(f"No hay ninguna cámara con id '{ident}'.")

    def nuevo_id(self, nombre: str) -> str:
        # Las vistas de una cámara dividida también cuentan como ids en uso.
        return generar_id(nombre, {c.id for c in self.vistas()})

    def guardar_camara(self, camara: Camara, clave: str | None = None) -> None:
        """Agrega o reemplaza la cámara. clave=None deja la clave guardada como estaba."""
        if camara.origen == "env":
            raise ValueError("La cámara del .env se edita en el archivo .env.")
        previas = self._leer_camaras()
        camaras = [c for c in previas if c.id != camara.id]
        anterior = [c.id for c in previas]
        if camara.id in anterior:
            camaras.insert(anterior.index(camara.id), camara)
        else:
            camaras.append(camara)
        self._escribir_camaras(camaras)
        if clave is not None:
            guardar_secreto(f"camara:{camara.id}", clave)
        # Si dejó de estar dividida (o cambió la división), las zonas y alarmas de las
        # mitades viejas no sirven para la nueva imagen: se borran.
        for previa in previas:
            if previa.id == camara.id and previa.dividir != camara.dividir and previa.dividir in ROTULOS:
                self._quitar_vistas(previa.id, previa.dividir)

    def borrar_camara(self, id_camara: str) -> None:
        previas = self._leer_camaras()
        self._escribir_camaras([c for c in previas if c.id != id_camara])
        borrar_secreto(f"camara:{id_camara}")
        self.archivo_zonas(id_camara).unlink(missing_ok=True)
        # Que una cámara nueva con el mismo id no herede la alarma apagada.
        if id_camara in self.casa_sola().camaras_sin_alarma:
            self.cambiar_alarma_camara(id_camara, True)
        for previa in previas:
            if previa.id == id_camara and previa.dividir in ROTULOS:
                self._quitar_vistas(id_camara, previa.dividir)

    def _quitar_vistas(self, id_camara: str, dividir: str) -> None:
        """Borra las zonas y la alarma de las dos mitades de una cámara."""
        for parte in range(len(ROTULOS[dividir])):
            vista = ids_de_vista(id_camara, parte)
            self.archivo_zonas(vista).unlink(missing_ok=True)
            if vista in self.casa_sola().camaras_sin_alarma:
                self.cambiar_alarma_camara(vista, True)

    def clave(self, camara: Camara) -> str:
        if camara.origen == "env":
            return os.environ.get("CAMARA_CLAVE", "")
        return obtener_secreto(f"camara:{camara.id_credencial}") or ""

    def url_rtsp(self, camara: Camara, liviano: bool = False) -> str:
        """Contiene la clave: no imprimir. liviano=True usa el flujo secundario (vista en vivo)."""
        return camara.url_rtsp(self.clave(camara), liviano)

    def archivo_estado(self, id_camara: str) -> Path:
        """Lo que ve el motor (detecciones, lado del gato), para que lo dibuje el visor."""
        return self.carpeta / "estado" / f"{id_camara}.json"

    def archivo_ptz(self, id_camara: str) -> Path:
        """Si el visor movió la cámara fuera de la posición de vigilancia (la ventana lo muestra)."""
        return self.carpeta / "estado" / f"{id_camara}-ptz.json"

    def enmascarar(self, texto: str, camara: Camara | None = None) -> str:
        secretos = [self.token_telegram()]
        if camara:
            secretos.append(self.clave(camara))
        return enmascarar(texto, secretos)

    # zonas
    def tiene_zonas(self, id_camara: str) -> bool:
        return self.archivo_zonas(id_camara).exists()

    def cargar_zonas(self, id_camara: str) -> Zonas | None:
        archivo = self.archivo_zonas(id_camara)
        if not archivo.exists():
            return None
        with open(archivo, encoding="utf-8") as f:
            datos = yaml.safe_load(f)["zonas"]
        return Zonas(patio=[tuple(p) for p in datos["patio"]],
                     porton=(tuple(datos["porton"][0]), tuple(datos["porton"][1])),
                     signo_afuera=int(datos["signo_afuera"]),
                     personas=[tuple(p) for p in datos.get("personas") or []],
                     riel=[tuple(p) for p in datos.get("riel") or []],
                     llegada=[tuple(p) for p in datos.get("llegada") or []])

    def guardar_zonas(self, id_camara: str, zonas: Zonas) -> None:
        archivo = self.archivo_zonas(id_camara)
        archivo.parent.mkdir(parents=True, exist_ok=True)
        datos = {"zonas": {
            "patio": [[round(x, 4), round(y, 4)] for x, y in zonas.patio],
            "porton": [[round(x, 4), round(y, 4)] for x, y in zonas.porton],
            "signo_afuera": zonas.signo_afuera,
        }}
        if zonas.personas:
            datos["zonas"]["personas"] = [[round(x, 4), round(y, 4)] for x, y in zonas.personas]
        for nombre in ("riel", "llegada"):
            puntos = getattr(zonas, nombre)
            if puntos:
                datos["zonas"][nombre] = [[round(x, 4), round(y, 4)] for x, y in puntos]
        with open(archivo, "w", encoding="utf-8") as f:
            f.write("# Zonas dibujadas con la herramienta de zonas (coordenadas 0-1)\n")
            yaml.safe_dump(datos, f, allow_unicode=True, sort_keys=False)

    # ajustes.yaml: Telegram, modo casa sola, aviso de llegada y ventana del visor
    def _leer_ajustes(self, estricto: bool = False) -> dict:
        """Los ajustes como diccionario. Para leer un valor alcanza con `estricto=False`: un
        archivo vacío, roto o que no es un diccionario se toma como vacío (el motor no se cae).
        Antes de escribir se usa `estricto=True` (ver `_modificar_ajustes`): un archivo roto
        levanta `AjustesIlegibles` en vez de devolver {} y borrar las demás secciones."""
        try:
            with open(self._archivo_ajustes, encoding="utf-8") as f:
                datos = yaml.safe_load(f)
        except FileNotFoundError:
            return {}
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
            if estricto:
                raise AjustesIlegibles(str(self._archivo_ajustes)) from error
            return {}
        if datos is None:  # archivo vacío
            return {}
        if not isinstance(datos, dict):
            if estricto:
                raise AjustesIlegibles(str(self._archivo_ajustes))
            return {}
        return datos

    def _modificar_ajustes(self, cambio: Callable[[dict], None], intentos: int = 5) -> dict:
        """Relee ajustes.yaml justo antes de escribir, aplica `cambio` y escribe de forma
        atómica. Si el archivo no se puede leer (por ejemplo, otro programa lo está escribiendo
        sin .tmp), reintenta; si sigue igual, levanta `AjustesIlegibles` y no escribe nada:
        mejor no guardar un cambio que perder las otras secciones."""
        for intento in range(intentos):
            try:
                ajustes = self._leer_ajustes(estricto=True)
                break
            except AjustesIlegibles:
                if intento == intentos - 1:
                    raise
                time.sleep(0.1)
        cambio(ajustes)
        self._escribir_ajustes(ajustes)
        return ajustes

    def chat_telegram(self) -> str:
        return str(self._leer_ajustes().get("telegram_chat_id") or
                   os.environ.get("TELEGRAM_CHAT_ID", "")).strip()

    def token_telegram(self) -> str:
        return (obtener_secreto("telegram") or os.environ.get("TELEGRAM_TOKEN", "")).strip()

    def _escribir_ajustes(self, ajustes: dict) -> None:
        """Escritura atómica: la ventana, el motor y el hilo de Telegram leen y escriben este
        archivo; con un .tmp y os.replace nadie lee un archivo a medio escribir."""
        temporal = self._archivo_ajustes.with_name(
            f"{self._archivo_ajustes.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        with open(temporal, "w", encoding="utf-8") as f:
            yaml.safe_dump(ajustes, f, allow_unicode=True)
        for intento in range(10):
            try:
                os.replace(temporal, self._archivo_ajustes)
                return
            except PermissionError:  # en Windows, si otro proceso lo tiene abierto justo ahora
                if intento == 9:
                    temporal.unlink(missing_ok=True)
                    raise
                time.sleep(0.05)

    # retención de evidencias y foto del aviso de llegada: ajustes.yaml gana sobre config.yaml,
    # que la app instalada reemplaza al actualizar (queda en _internal).
    def dias_evidencias(self, de_config=0) -> float:
        """Días de retención (0 = no borrar). ajustes.yaml gana si tiene la clave; config.yaml sólo
        cuando la clave falta. Ante la duda no se borra nada: un ajustes.yaml ilegible o un valor
        inválido dan 0 y queda anotado en el registro."""
        try:
            ajustes = self._leer_ajustes(estricto=True)
        except AjustesIlegibles:
            print("Retención de fotos: no se puede leer ajustes.yaml; no se borra nada.", flush=True)
            return 0.0
        valor = ajustes["dias_evidencias"] if "dias_evidencias" in ajustes else de_config
        dias = dias_valido(valor)
        if dias is None:
            print(f"Retención de fotos: dias_evidencias = {valor!r} no es válido; no se borra nada.",
                  flush=True)
            return 0.0
        return dias

    def foto_llegada_sin_elegir(self) -> bool:
        return falta_elegir_foto(self._leer_ajustes())

    def elegir_foto_llegada(self, foto: str) -> None:
        def cambio(ajustes: dict) -> None:
            porton = ajustes.get("porton") if isinstance(ajustes.get("porton"), dict) else {}
            ajustes["porton"] = {**porton, "foto_llegada": foto}
        self._modificar_ajustes(cambio)

    # modo casa sola
    def casa_sola(self) -> ParametrosPersonas:
        return ParametrosPersonas.desde_dict(self._leer_ajustes().get("casa_sola"))

    def guardar_casa_sola(self, parametros: ParametrosPersonas) -> None:
        self._modificar_ajustes(lambda ajustes: ajustes.__setitem__("casa_sola",
                                                                    parametros.como_dict()))

    def actualizar_casa_sola(self, **cambios) -> ParametrosPersonas:
        """Cambia sólo esas claves del modo casa sola, releyendo el archivo justo antes de
        escribir: así un /casasola on desde Telegram no pisa lo que guardó la ventana (y al
        revés). Devuelve cómo quedó."""
        desconocidas = set(cambios) - {f.name for f in fields(ParametrosPersonas)}
        if desconocidas:
            raise ValueError(f"Ajustes desconocidos: {sorted(desconocidas)}")
        resultado: list[ParametrosPersonas] = []

        def cambio(ajustes: dict) -> None:
            actual = ParametrosPersonas.desde_dict(ajustes.get("casa_sola")).como_dict()
            resultado.append(ParametrosPersonas.desde_dict({**actual, **cambios}))
            ajustes["casa_sola"] = resultado[-1].como_dict()

        self._modificar_ajustes(cambio)
        return resultado[-1]

    def cambiar_casa_sola(self, activo: bool) -> ParametrosPersonas:
        """Prende o apaga el modo casa sola sin tocar sus demás ajustes."""
        return self.actualizar_casa_sola(activo=activo)

    def cambiar_alarma_camara(self, id_camara: str, prendida: bool) -> ParametrosPersonas:
        """Prende o apaga la alarma de personas de una cámara, sin tocar lo demás."""
        sin = self.casa_sola().con_alarma(id_camara, prendida).camaras_sin_alarma
        return self.actualizar_casa_sola(camaras_sin_alarma=sin)

    def momento_ajustes(self) -> float:
        """Cuándo cambiaron los ajustes (para que el motor y la ventana se enteren)."""
        try:
            return self._archivo_ajustes.stat().st_mtime_ns / 1e9
        except OSError:
            return 0.0

    def ventana_visor(self) -> tuple[int, int, int, int] | None:
        """Posición y tamaño guardados de la ventana del visor (x, y, ancho, alto)."""
        rect = self._leer_ajustes().get("ventana_visor")
        return tuple(int(v) for v in rect) if rect and len(rect) == 4 else None

    def guardar_ventana_visor(self, rect: tuple[int, int, int, int]) -> None:
        try:
            self._modificar_ajustes(
                lambda ajustes: ajustes.__setitem__("ventana_visor", [int(v) for v in rect]))
        except AjustesIlegibles:
            pass  # es sólo dónde abrir el visor: no vale la pena cortar su cierre

    def porton(self) -> ParametrosPorton:
        """Lo elegido en la ventana para el aviso de llegada (ver porton.py)."""
        return ParametrosPorton.desde_dict(self._leer_ajustes().get("porton"))

    def guardar_porton(self, parametros: ParametrosPorton) -> None:
        # Relee justo antes de escribir y escribe atómico (el motor lee ajustes.yaml mientras
        # vigila y /casasola lo cambia desde Telegram): no pisa la casa sola ni Telegram.
        self._modificar_ajustes(lambda ajustes: ajustes.__setitem__("porton", {
            "activo": bool(parametros.activo), "camara_riel": parametros.camara_riel,
            "camara_llegada": parametros.camara_llegada,
            "segundos_llegada": float(parametros.segundos_llegada),
            "sensibilidad": parametros.sensibilidad,
            "minutos_entre_avisos": float(parametros.minutos_entre_avisos),
            "foto_llegada": parametros.foto_llegada,
        }))

    def guardar_telegram(self, chat_id: str, token: str | None) -> None:
        """token=None deja el token guardado como estaba."""
        self._modificar_ajustes(
            lambda ajustes: ajustes.__setitem__("telegram_chat_id", chat_id.strip()))
        if token is not None:
            guardar_secreto("telegram", token.strip())


def elegir_camara(almacen: Almacen, id_camara: str | None) -> Camara:
    camaras = almacen.vistas()
    if id_camara:
        try:
            return almacen.obtener(id_camara)
        except KeyError as error:
            raise SystemExit(error.args[0]) from None
    if len(camaras) == 1:
        return camaras[0]
    if not camaras:
        raise SystemExit("No hay cámaras configuradas. Abrir la ventana: python -m vigilancia.interfaz")
    raise SystemExit("Hay varias cámaras; elegir una con --camara: "
                     + ", ".join(c.id for c in camaras))


def camaras_a_vigilar(almacen: Almacen, id_camara: str | None = None,
                      avisar: Callable[[str], None] = print) -> list[Camara]:
    """Con --camara, esa sola; si no, todas las marcadas para vigilar que tengan zonas."""
    if id_camara:
        return [elegir_camara(almacen, id_camara)]
    camaras = almacen.vistas()
    if not camaras:
        raise SystemExit("No hay cámaras configuradas. Abrir la ventana: python -m vigilancia.interfaz")
    elegidas = []
    for camara in camaras:
        if not camara.vigilar:
            continue
        if not almacen.tiene_zonas(camara.id):
            avisar(f"«{camara.nombre}» no tiene zonas dibujadas: no se vigila.")
            continue
        elegidas.append(camara)
    if not elegidas:
        raise SystemExit("Ninguna cámara para vigilar: marcar «Vigilar: sí» y dibujar sus zonas.")
    return elegidas
