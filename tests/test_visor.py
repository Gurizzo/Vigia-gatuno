"""Cierre del visor: la X de la ventana (OpenCV ya la destruyó) no debe dar error."""
import cv2
import numpy as np
import pytest

from vigilancia import visor as modulo
from vigilancia.visor import CuadroSuelto, Fuente, Visor


class AlmacenFalso:
    def __init__(self):
        self.guardado = None

    def guardar_ventana_visor(self, rect):
        self.guardado = rect


def _visor_abierto(almacen=None, al_cerrar=lambda: None):
    cuadro = CuadroSuelto()
    cuadro.poner(np.zeros((10, 10, 3), np.uint8))
    visor = Visor([Fuente("prueba", cuadro, al_cerrar=al_cerrar)], "prueba", almacen)
    visor._abierta = True
    visor.ultimo_rect = (1, 2, 300, 200)
    return visor


def _error_de_opencv(*_):
    raise cv2.error("NULL window")


def test_cerrar_no_falla_si_la_x_ya_destruyo_la_ventana(monkeypatch):
    monkeypatch.setattr(cv2, "destroyWindow", _error_de_opencv)
    almacen = AlmacenFalso()
    llamadas = []
    visor = _visor_abierto(almacen, al_cerrar=lambda: llamadas.append("camara"))

    visor.cerrar()  # no debe lanzar

    assert almacen.guardado == (1, 2, 300, 200)  # guarda la posición igual
    assert llamadas == ["camara"]                # y suelta las cámaras
    assert visor._abierta is False


def test_cerrar_suelta_las_camaras_aunque_falle_guardar(monkeypatch):
    monkeypatch.setattr(cv2, "destroyWindow", lambda titulo: None)

    class AlmacenRoto:
        def guardar_ventana_visor(self, rect):
            raise OSError("disco lleno")

    llamadas = []
    visor = _visor_abierto(AlmacenRoto(), al_cerrar=lambda: llamadas.append("camara"))
    with pytest.raises(OSError):
        visor.cerrar()
    assert llamadas == ["camara"]


def test_paso_sale_sin_error_cuando_la_ventana_ya_no_existe(monkeypatch):
    visor = _visor_abierto()
    monkeypatch.setattr(cv2, "getWindowProperty", _error_de_opencv)
    assert visor.paso() is False


def test_error_de_opencv_al_leer_teclas_no_se_traga(monkeypatch):
    # Sólo getWindowProperty e imshow están protegidos; otro cv2.error llega a main() y va al log.
    visor = _visor_abierto()
    monkeypatch.setattr(cv2, "getWindowProperty", lambda *_: 1.0)
    monkeypatch.setattr(visor, "_vigilar_tamanio", lambda: None)
    monkeypatch.setattr(visor, "_rect", lambda: (0, 0, 320, 240))
    monkeypatch.setattr(visor, "_componer", lambda *_: np.zeros((240, 320, 3), np.uint8))
    monkeypatch.setattr(cv2, "imshow", lambda *_: None)
    monkeypatch.setattr(cv2, "waitKeyEx", _error_de_opencv)
    with pytest.raises(cv2.error):
        visor.paso()


def test_esc_cierra_el_visor(monkeypatch):
    visor = _visor_abierto()
    monkeypatch.setattr(cv2, "getWindowProperty", lambda *_: 1.0)
    monkeypatch.setattr(visor, "_vigilar_tamanio", lambda: None)
    monkeypatch.setattr(visor, "_rect", lambda: (0, 0, 320, 240))
    monkeypatch.setattr(visor, "_componer", lambda *_: np.zeros((240, 320, 3), np.uint8))
    monkeypatch.setattr(cv2, "imshow", lambda *_: None)
    monkeypatch.setattr(cv2, "waitKeyEx", lambda *_: 27)
    assert visor.paso() is False
