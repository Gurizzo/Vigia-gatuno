"""Borra la configuración de la app: lo llama el desinstalador sólo si la persona dice que sí.

  VigiaGatuno.exe --borrar-configuracion

Borra la carpeta de datos (`%APPDATA%\\Vigilancia` o `VIGILANCIA_DATOS`: cámaras, zonas,
ajustes, estado, evidencias y el estado del aviso de versión) y las credenciales que guardó la
app en el Administrador de credenciales de Windows: sólo las de su servicio (`Vigilancia` o
`VIGILANCIA_CREDENCIALES`), nunca otras. La app no guarda nada en `%LOCALAPPDATA%`.
Probado en tests/test_desinstalar.py (con un almacén de credenciales simulado).
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Callable, Iterable

# Archivos que deja la app: si la carpeta no tiene ninguno, no es la de la app y no se toca
# (por ejemplo, VIGILANCIA_DATOS apuntando por error a otra carpeta).
PROPIOS = ("camaras.yaml", "ajustes.yaml", "actualizaciones.json", "zonas", "estado",
           "evidencias", "capturas")


def es_carpeta_de_la_app(carpeta: Path) -> bool:
    carpeta = Path(carpeta)
    if not carpeta.is_dir() or carpeta.parent == carpeta or carpeta == Path.home():
        return False
    return any((carpeta / nombre).exists() for nombre in PROPIOS)


def es_de_la_app(objetivo: str, servicio: str) -> bool:
    """keyring guarda cada clave como «nombre@servicio» (o sólo el servicio, en versiones viejas)."""
    return objetivo == servicio or objetivo.endswith("@" + servicio)


def credenciales_de_windows() -> list[str]:
    """Nombres (TargetName) de las credenciales genéricas del usuario."""
    import ctypes
    from ctypes import wintypes

    class CREDENTIAL(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                    ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                    ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.c_void_p), ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                    ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

    advapi = ctypes.windll.advapi32
    cantidad = wintypes.DWORD()
    lista = ctypes.POINTER(ctypes.POINTER(CREDENTIAL))()
    if not advapi.CredEnumerateW(None, 0, ctypes.byref(cantidad), ctypes.byref(lista)):
        return []
    try:
        return [lista[i].contents.TargetName for i in range(cantidad.value)
                if lista[i].contents.Type == 1 and lista[i].contents.TargetName]
    finally:
        advapi.CredFree(lista)


def borrar_credencial_de_windows(objetivo: str) -> None:
    import ctypes
    ctypes.windll.advapi32.CredDeleteW(objetivo, 1, 0)  # 1 = CRED_TYPE_GENERIC


def borrar_configuracion(carpeta: Path, servicio: str,
                         listar: Callable[[], Iterable[str]] = credenciales_de_windows,
                         borrar: Callable[[str], None] = borrar_credencial_de_windows) -> list[str]:
    """Borra la carpeta de datos y las credenciales del servicio. Devuelve qué borró."""
    borrado = []
    if es_carpeta_de_la_app(carpeta):
        shutil.rmtree(carpeta, ignore_errors=True)
        borrado.append(str(carpeta))
    for objetivo in list(listar()):
        if es_de_la_app(objetivo, servicio):
            borrar(objetivo)
            borrado.append(f"credencial {objetivo}")
    return borrado


def main() -> None:
    from .configuracion import carpeta_datos
    from .secretos import SERVICIO
    for cosa in borrar_configuracion(carpeta_datos(), SERVICIO):
        print(f"Borrado: {cosa}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
