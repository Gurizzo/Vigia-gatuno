"""Punto de entrada del ejecutable de Windows (PyInstaller).

  VigiaGatuno.exe                              abre la ventana
  VigiaGatuno.exe --modulo vigilancia.demo     corre un módulo (la ventana lanza así el motor,
                                               el visor, las zonas y la demo)
  VigiaGatuno.exe --borrar-configuracion       borra cámaras, zonas, ajustes y credenciales
                                               (lo usa el desinstalador si la persona dice sí)
"""

import msvcrt
import os
import runpy
import sys


def _reparar_salida() -> None:
    """Un ejecutable sin consola arranca con sys.stdout en None aunque el padre le haya pasado
    una tubería: se la conecta para que la ventana pueda leer lo que imprime cada proceso."""
    import ctypes
    for numero, nombre in ((-11, "stdout"), (-12, "stderr")):
        if getattr(sys, nombre) is not None:
            continue
        manija = ctypes.windll.kernel32.GetStdHandle(numero)
        try:
            descriptor = msvcrt.open_osfhandle(manija, os.O_WRONLY)
            setattr(sys, nombre, open(descriptor, "w", encoding="utf-8", errors="replace",
                                      buffering=1))
        except OSError:
            setattr(sys, nombre, open(os.devnull, "w", encoding="utf-8"))


MODULOS = {"vigilancia", "vigilancia.visor", "vigilancia.zonas", "vigilancia.demo"}


if __name__ == "__main__":
    _reparar_salida()
    if sys.argv[1:] == ["--borrar-configuracion"]:
        from vigilancia.desinstalar import main as borrar_configuracion
        borrar_configuracion()
    elif len(sys.argv) > 2 and sys.argv[1] == "--modulo":
        modulo = sys.argv[2]
        if modulo not in MODULOS:
            raise SystemExit(f"Módulo desconocido: {modulo}")
        sys.argv = [sys.argv[0], *sys.argv[3:]]
        runpy.run_module(modulo, run_name="__main__", alter_sys=True)
    else:
        from vigilancia.interfaz import main
        main()
