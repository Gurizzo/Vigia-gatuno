"""Ícono del gato en la barra de tareas: el .ico viaja con el código y no rompe fuera de Windows."""

from pathlib import Path

from vigilancia import icono

RAIZ = Path(__file__).resolve().parent.parent


def test_el_ico_y_el_png_viajan_con_el_codigo():
    assert icono.RUTA_ICO.exists() and icono.RUTA_ICO.read_bytes()[:4] == b"\x00\x00\x01\x00"
    assert icono.RUTA_PNG.exists()


def test_el_ejecutable_lleva_el_ico():
    spec = (RAIZ / "empaquetado" / "VigiaGatuno.spec").read_text(encoding="utf-8")
    assert spec.count('"vigia_gatuno.ico"') == 2  # ícono del .exe y dato para la ventana


def test_fuera_de_windows_no_hace_nada():
    assert icono.identificar_proceso("linux") is False
    assert icono.identificar_proceso("darwin") is False


def test_identificador_propio():
    assert icono.ID_APLICACION == "Gurizzo.VigiaGatuno"
