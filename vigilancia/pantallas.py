"""Monitores de Windows: área de trabajo (sin la barra de tareas) y escalado (DPI).

Todo en píxeles físicos: se activa el modo "consciente del DPI por monitor" para que Windows
no estire la ventana y las medidas coincidan con las de OpenCV.
"""

from __future__ import annotations

import sys

Rect = tuple[int, int, int, int]
AREA_POR_DEFECTO: Rect = (0, 0, 1280, 720)

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _InfoMonitor(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def activar_dpi() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # por monitor
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def area_de_trabajo(punto: tuple[int, int] | None) -> Rect:
    """Área de trabajo del monitor que tiene el punto (o el más cercano); None = el principal."""
    if sys.platform != "win32":
        return AREA_POR_DEFECTO
    usuario = ctypes.windll.user32
    usuario.MonitorFromPoint.restype = wintypes.HMONITOR
    usuario.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    x, y = punto if punto else (0, 0)
    # 1 = principal si punto es None; 2 = el más cercano
    monitor = usuario.MonitorFromPoint(wintypes.POINT(x, y), 2 if punto else 1)
    info = _InfoMonitor()
    info.cbSize = ctypes.sizeof(_InfoMonitor)
    if not monitor or not usuario.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return AREA_POR_DEFECTO
    r = info.rcWork
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def bordes_de_ventana(titulo: str) -> tuple[int, int, int, int]:
    """Cuánto ocupa el marco de la ventana (barra de título y bordes) alrededor de la imagen:
    (izquierda, arriba, derecha, abajo). Sin Windows o sin ventana: ceros."""
    if sys.platform != "win32":
        return 0, 0, 0, 0
    usuario = ctypes.windll.user32
    ventana = usuario.FindWindowW(None, titulo)
    if not ventana:
        return 0, 0, 0, 0
    marco, cliente = wintypes.RECT(), wintypes.RECT()
    usuario.GetWindowRect(ventana, ctypes.byref(marco))
    usuario.GetClientRect(ventana, ctypes.byref(cliente))
    origen = wintypes.POINT(0, 0)
    usuario.ClientToScreen(ventana, ctypes.byref(origen))
    return (origen.x - marco.left, origen.y - marco.top,
            marco.right - (origen.x + cliente.right), marco.bottom - (origen.y + cliente.bottom))


def area_para_imagen(area: Rect, bordes: tuple[int, int, int, int]) -> Rect:
    """El área de trabajo descontando el marco: ahí tiene que entrar la imagen."""
    izquierda, arriba, derecha, abajo = bordes
    x, y, ancho, alto = area
    return x + izquierda, y + arriba, ancho - izquierda - derecha, alto - arriba - abajo


def maximizada(titulo: str) -> bool:
    """Una ventana maximizada ya ocupa justo su pantalla: no hay que corregirla."""
    if sys.platform != "win32":
        return False
    ventana = ctypes.windll.user32.FindWindowW(None, titulo)
    return bool(ventana and ctypes.windll.user32.IsZoomed(ventana))
