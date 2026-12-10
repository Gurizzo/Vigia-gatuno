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

    def enviar(self, texto: str, ruta_foto: Path | None = None) -> bool:
        if not self.configurado:
            print("Telegram sin configurar: cargar el token y el chat en la ventana de Vigilancia.")
            return False
        base = f"https://api.telegram.org/bot{self._token}"
        try:
            if ruta_foto:
                with open(ruta_foto, "rb") as foto:
                    respuesta = requests.post(f"{base}/sendPhoto", timeout=30,
                                              data={"chat_id": self._chat, "caption": texto},
                                              files={"photo": foto})
            else:
                respuesta = requests.post(f"{base}/sendMessage", timeout=30,
                                          data={"chat_id": self._chat, "text": texto})
        except requests.RequestException as error:
            # El mensaje de error puede traer la URL con el token: mostrar solo el tipo.
            print(f"No se pudo mandar el aviso por Telegram ({type(error).__name__}).")
            return False
        if not respuesta.ok:
            descripcion = respuesta.json().get("description", "") if respuesta.content else ""
            print(f"Telegram respondió {respuesta.status_code}: {descripcion.replace(self._token, '***')}")
            return False
        return True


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
        origen = f" ({self._nombre_camara})" if self._nombre_camara else ""
        texto = f"🐱 {texto}{origen}\n{ahora_texto()}"
        print(texto.replace("\n", " — "), flush=True)
        ruta = None
        if imagen is not None:
            ruta = guardar_evidencia(imagen, self._carpeta, tipo)
        if self._telegram:
            self._telegram.enviar(texto, ruta)
        if self._config.get("windows"):
            notificar_windows("Vigilancia", texto)
        return ruta
