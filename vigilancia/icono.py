"""Ícono del gato en la barra de tareas de Windows (y en todas las ventanas Tkinter).

Con `python`/`pythonw`, Windows agrupa la ventana con el intérprete y muestra el ícono de Python.
Un AppUserModelID propio, puesto antes de crear la ventana, la separa; después, el ícono de la
ventana (`iconbitmap`/`iconphoto`) es el que se ve. Fuera de Windows o si algo falla, no hace
nada y la app sigue igual. El CI corre sólo en Windows: lo de otros sistemas se prueba
pasando la plataforma a mano (tests/test_icono.py).
"""

from __future__ import annotations

import sys

from .configuracion import RAIZ

ID_APLICACION = "Gurizzo.VigiaGatuno"
RUTA_ICO = RAIZ / "vigilancia" / "recursos" / "vigia_gatuno.ico"
RUTA_PNG = RAIZ / "vigilancia" / "recursos" / "logo.png"


def identificar_proceso(plataforma: str = sys.platform) -> bool:
    """Pone el AppUserModelID del proceso. Llamar antes de crear la primera ventana."""
    if plataforma != "win32":
        return False
    try:
        import ctypes
        resultado = ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ID_APLICACION)
    except (AttributeError, OSError):
        return False
    return resultado == 0  # S_OK


def poner_icono(ventana) -> object | None:
    """Ícono del gato en la ventana y, por defecto, en todas las que se abran después.

    Devuelve la PhotoImage (hay que guardarla para que Tk no la borre) o None.
    """
    import tkinter as tk

    if sys.platform == "win32" and RUTA_ICO.exists():
        try:
            # default=: también para los Toplevel (diálogos). El .ico trae 16 a 256 px.
            ventana.iconbitmap(default=str(RUTA_ICO))
        except tk.TclError:
            pass
    if not RUTA_PNG.exists():
        return None
    try:
        imagen = tk.PhotoImage(file=str(RUTA_PNG))
        ventana.iconphoto(True, imagen)  # True: también para las ventanas que se abran después
    except tk.TclError:
        return None
    return imagen
