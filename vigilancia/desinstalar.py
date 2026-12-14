"""Borra la configuración de la app: lo llama el desinstalador sólo si la persona dice que sí.

  VigiaGatuno.exe --borrar-configuracion

Borra lo que la app guardó en su carpeta de datos (`%APPDATA%\\Vigilancia` o `VIGILANCIA_DATOS`:
cámaras, zonas, ajustes, estado, evidencias, capturas y el estado del aviso de versión), y la
carpeta sólo si queda vacía. Además, las credenciales que guardó la app en el Administrador de
credenciales de Windows: sólo las de su servicio (`Vigilancia` o `VIGILANCIA_CREDENCIALES`),
nunca otras. La app no guarda nada en `%LOCALAPPDATA%`.
Probado en tests/test_desinstalar.py (con un almacén de credenciales simulado).
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Callable, Iterable

# Lo único que deja la app en su carpeta de datos: sólo esto se borra, nunca la carpeta entera.
# Al final la carpeta se quita sólo si quedó vacía (si alguien guardó algo suyo ahí, queda).
PROPIOS = ("camaras.yaml", "ajustes.yaml", "actualizaciones.json", "zonas", "estado",
           "evidencias", "capturas")
# Temporales de las escrituras atómicas que pudieron quedar si la app se cortó a la mitad.
TEMPORALES = ("ajustes.yaml.*.tmp",)
# Si no está alguno de estos, no es la carpeta de la app (por ejemplo, VIGILANCIA_DATOS
# apuntando por error a otra carpeta) y no se toca nada.
SENIALES = ("camaras.yaml", "ajustes.yaml")


def es_carpeta_de_la_app(carpeta: Path) -> bool:
    carpeta = Path(carpeta)
    if not carpeta.is_dir() or carpeta.parent == carpeta or carpeta == Path.home():
        return False
    return any((carpeta / nombre).is_file() for nombre in SENIALES)


def borrar_carpeta_de_datos(carpeta: Path) -> list[str]:
    """Borra sólo las entradas de la app y, si la carpeta quedó vacía, la carpeta."""
    carpeta = Path(carpeta)
    if not es_carpeta_de_la_app(carpeta):
        return []
    borrado = []
    entradas = [carpeta / nombre for nombre in PROPIOS]
    for patron in TEMPORALES:
        entradas.extend(carpeta.glob(patron))
    for entrada in entradas:
        if entrada.is_symlink() or entrada.is_file():
            entrada.unlink(missing_ok=True)
        elif entrada.is_dir():
            shutil.rmtree(entrada, ignore_errors=True)
        else:
            continue
        borrado.append(str(entrada))
    try:
        carpeta.rmdir()  # sólo funciona si quedó vacía
        borrado.append(str(carpeta))
    except OSError:
        pass
    return borrado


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
    """Borra los datos de la app y las credenciales del servicio. Devuelve qué borró."""
    borrado = borrar_carpeta_de_datos(carpeta)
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
