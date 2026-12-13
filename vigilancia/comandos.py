"""Comando de Telegram /casasola on|off para prender o apagar el modo casa sola a distancia.

Corre en un hilo del proceso de vigilancia: pregunta a Telegram por mensajes nuevos al bot
(getUpdates con espera larga, sin abrir puertos en la PC) y sólo obedece al chat configurado;
los mensajes de cualquier otro chat se descartan sin contestar. El cambio se guarda en los
ajustes, igual que el interruptor de la ventana, y el motor lo toma de ahí.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from .personas import (APAGAR, CONSULTAR, ENCENDER, ParametrosPersonas, comandos_del_chat,
                       respuesta_comando)


class EscuchaComandos:
    def __init__(self, telegram, chat_id: str,
                 cambiar: Callable[[bool], ParametrosPersonas],
                 consultar: Callable[[], ParametrosPersonas],
                 registrar: Callable[[str], None] = print,
                 reloj: Callable[[], float] = time.time) -> None:
        self.telegram = telegram
        self.chat_id = str(chat_id).strip()
        self.cambiar = cambiar
        self.consultar = consultar
        self.registrar = registrar
        # Los mensajes de antes de arrancar (por ejemplo, con la PC apagada) no se obedecen.
        self.desde = reloj() - 5
        self.offset: int | None = None
        self._parar = threading.Event()
        self._hilo: threading.Thread | None = None

    def procesar(self, datos: dict) -> list[str]:
        """Aplica las órdenes de una respuesta de getUpdates. Devuelve las órdenes aplicadas."""
        ordenes, proximo = comandos_del_chat(datos, self.chat_id, self.desde)
        if proximo is not None:
            self.offset = proximo
        for orden in ordenes:
            if orden == ENCENDER:
                parametros = self.cambiar(True)
            elif orden == APAGAR:
                parametros = self.cambiar(False)
            else:  # CONSULTAR
                parametros = self.consultar()
            if orden != CONSULTAR:
                self.registrar("Telegram: modo casa sola "
                               + ("activado." if parametros.activo else "desactivado."))
            self.telegram.enviar(respuesta_comando(parametros.activo, parametros.describir_cuando()))
        return ordenes

    def _escuchar(self) -> None:
        espera = 5.0
        while not self._parar.is_set():
            datos = self.telegram.leer_actualizaciones(self.offset)
            if datos is None:  # sin conexión o la ventana justo buscó el chat: reintentar
                self._parar.wait(espera)
                espera = min(espera * 2, 120)
                continue
            espera = 5.0
            try:
                self.procesar(datos)
            except Exception as error:  # noqa: BLE001 - un mensaje raro no corta la escucha
                self.registrar(f"No se pudo atender un comando de Telegram ({type(error).__name__}).")

    def iniciar(self) -> "EscuchaComandos":
        self._hilo = threading.Thread(target=self._escuchar, name="comandos-telegram", daemon=True)
        self._hilo.start()
        return self

    def detener(self) -> None:
        self._parar.set()
