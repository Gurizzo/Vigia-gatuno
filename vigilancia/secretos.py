"""Guarda claves y tokens en el Administrador de credenciales de Windows (vía keyring).

Nunca se escriben en archivos de texto ni en el repo.
"""

from __future__ import annotations

import os

import keyring
from keyring.errors import PasswordDeleteError

# Nombre del servicio en el Administrador de credenciales. VIGILANCIA_CREDENCIALES lo cambia
# para probar (la app instalada, el desinstalador) sin tocar las claves de verdad, igual que
# VIGILANCIA_DATOS hace con la carpeta de datos.
SERVICIO = os.environ.get("VIGILANCIA_CREDENCIALES", "").strip() or "Vigilancia"


def guardar_secreto(nombre: str, valor: str) -> None:
    keyring.set_password(SERVICIO, nombre, valor)


def obtener_secreto(nombre: str) -> str | None:
    return keyring.get_password(SERVICIO, nombre)


def borrar_secreto(nombre: str) -> None:
    try:
        keyring.delete_password(SERVICIO, nombre)
    except PasswordDeleteError:
        pass


def enmascarar(texto: str, secretos: list[str | None]) -> str:
    """Reemplaza cada secreto (tal cual y codificado para URL) por ***."""
    from urllib.parse import quote

    for secreto in secretos:
        if secreto:
            for forma in {secreto, quote(secreto, safe="")}:
                texto = texto.replace(forma, "***")
    return texto
