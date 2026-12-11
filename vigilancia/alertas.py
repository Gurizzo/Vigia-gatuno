"""Avisos: foto de evidencia, mensaje por Telegram y notificación de Windows."""

from __future__ import annotations

import base64
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import cv2
import numpy as np
import requests

ZONA_HORARIA = ZoneInfo("America/Montevideo")


def ahora_texto() -> str:
    return datetime.now(ZONA_HORARIA).strftime("%d/%m/%Y %H:%M:%S")


def armar_leyenda(texto: str, nombre_camara: str = "", momento: str | None = None,
                  icono: str = "🐱") -> str:
    """Texto del aviso: qué pasó, en qué cámara y cuándo (dd/mm/aaaa HH:MM:SS, Montevideo)."""
    lineas = [f"{icono} {texto}" if icono else texto]
    if nombre_camara:
        lineas.append(f"📷 {nombre_camara}")
    lineas.append(f"🕒 {momento or ahora_texto()}")
    return "\n".join(lineas)


def imagen_de_prueba() -> np.ndarray:
    """Imagen inventada para el aviso de prueba cuando no hay cámara a mano."""
    imagen = np.full((360, 640, 3), (60, 90, 60), np.uint8)
    cv2.putText(imagen, "Vigilancia", (40, 150), cv2.FONT_HERSHEY_SIMPLEX, 2, (255, 255, 255), 4)
    cv2.putText(imagen, "aviso de prueba", (40, 230), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 210, 255), 3)
    return imagen


def guardar_evidencia(imagen: np.ndarray, carpeta: str | Path, tipo: str) -> Path:
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    nombre = datetime.now(ZONA_HORARIA).strftime("%Y-%m-%d_%H-%M-%S") + f"_{tipo}.jpg"
    ruta = carpeta / nombre
    cv2.imwrite(str(ruta), imagen, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return ruta


class AvisoTelegram:
    """Manda texto y foto a un chat de Telegram con un bot propio (gratis)."""

    def __init__(self, token: str, chat_id: str) -> None:
        self._token = token.strip()
        self._chat = chat_id.strip()

    @property
    def configurado(self) -> bool:
        return bool(self._token and self._chat)

    @staticmethod
    def buscar_chat(token: str) -> tuple[str, str] | None:
        """Busca el chat del último mensaje que recibió el bot. Devuelve (id, nombre) o None.

        Telegram sólo lo informa después de que le escribís algo al bot.
        """
        try:
            respuesta = requests.get(f"https://api.telegram.org/bot{token.strip()}/getUpdates",
                                     timeout=15)
        except requests.RequestException as error:
            raise ConnectionError(f"Sin conexión con Telegram ({type(error).__name__}).") from None
        if respuesta.status_code == 401 or respuesta.status_code == 404:
            raise ValueError("El token no es válido.")
        return elegir_chat(respuesta.json() if respuesta.content else {})

    def enviar(self, texto: str, ruta_foto: Path | None = None) -> bool:
        """Manda la foto con el texto como leyenda. Si la foto falla, manda igual el texto."""
        if not self.configurado:
            print("Telegram sin configurar: cargar el token y el chat en la ventana de Vigilancia.")
            return False
        if ruta_foto:
            try:
                with open(ruta_foto, "rb") as foto:
                    if self._llamar("sendPhoto", {"chat_id": self._chat, "caption": texto[:1024]},
                                    {"photo": foto}):
                        return True
            except OSError as error:
                print(f"No se pudo leer la foto del aviso ({type(error).__name__}).")
            print("La foto no salió: mando el aviso sólo con texto.")
        return self._llamar("sendMessage", {"chat_id": self._chat, "text": texto})

    def _llamar(self, metodo: str, datos: dict, archivos: dict | None = None) -> bool:
        """Llama a la API de Telegram. Los errores se registran sin mostrar el token."""
        try:
            respuesta = requests.post(f"https://api.telegram.org/bot{self._token}/{metodo}",
                                      data=datos, files=archivos, timeout=30)
        except requests.RequestException as error:
            # El mensaje de error trae la URL con el token: mostrar solo el tipo.
            print(f"No se pudo mandar el aviso por Telegram ({metodo}: {type(error).__name__}).")
            return False
        if not respuesta.ok:
            try:
                descripcion = respuesta.json().get("description", "")
            except ValueError:
                descripcion = ""
            print(f"Telegram respondió {respuesta.status_code} a {metodo}: "
                  f"{descripcion.replace(self._token, '***')}")
            return False
        return True


def elegir_chat(datos: dict) -> tuple[str, str] | None:
    """Del resultado de getUpdates, el chat del mensaje más nuevo: (id, nombre)."""
    for actualizacion in reversed(datos.get("result", [])):
        mensaje = (actualizacion.get("message") or actualizacion.get("edited_message")
                   or actualizacion.get("my_chat_member") or {})
        chat = mensaje.get("chat")
        if chat and "id" in chat:
            nombre = chat.get("first_name") or chat.get("title") or chat.get("username") or ""
            return str(chat["id"]), nombre
    return None


def notificar_windows(titulo: str, texto: str) -> None:
    """Notificación del sistema con la API de Windows, sin dependencias extra."""
    # El texto va en base64 para no tener problemas de comillas dentro del script.
    titulo_b64 = base64.b64encode(titulo.encode("utf-8")).decode()
    texto_b64 = base64.b64encode(texto.encode("utf-8")).decode()
    script = f"""
$d = {{ param($b) [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b)) }}
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t = $x.GetElementsByTagName('text')
$t.Item(0).AppendChild($x.CreateTextNode((& $d '{titulo_b64}'))) > $null
$t.Item(1).AppendChild($x.CreateTextNode((& $d '{texto_b64}'))) > $null
$app = '{{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       timeout=15, capture_output=True, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass


class Avisador:
    def __init__(self, configuracion_alertas: dict, telegram: AvisoTelegram | None,
                 carpeta_evidencias: Path, nombre_camara: str = "") -> None:
        self._config = configuracion_alertas
        self._telegram = telegram if configuracion_alertas.get("telegram") else None
        self._carpeta = carpeta_evidencias
        self._nombre_camara = nombre_camara

    def avisar(self, texto: str, imagen: np.ndarray | None, tipo: str) -> Path | None:
        # Los avisos de llegada al portón ya empiezan con su ícono (🚗).
        texto = armar_leyenda(texto, self._nombre_camara, icono="" if tipo == "llegada" else "🐱")
        print(texto.replace("\n", " — "), flush=True)
        ruta = None
        if imagen is not None:
            ruta = guardar_evidencia(imagen, self._carpeta, tipo)
        if self._telegram:
            self._telegram.enviar(texto, ruta)
        if self._config.get("windows"):
            notificar_windows("Vigilancia", texto)
        return ruta
