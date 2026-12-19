"""Cámara dividida (dual): dos vistas apiladas en una imagen, una sola conexión."""
import numpy as np
import pytest

from tests.test_configuracion import almacen, camara_ejemplo, llavero  # noqa: F401 - fixtures
from vigilancia.configuracion import CamaraDividida
from vigilancia.division import VistaParte, lector_para, recortar


def imagen_apilada():
    """Arriba todo 10, abajo todo 200 (dos vistas de 300×200 apiladas: 400 de alto)."""
    arriba = np.full((200, 300, 3), 10, np.uint8)
    abajo = np.full((200, 300, 3), 200, np.uint8)
    return np.vstack([arriba, abajo])


def test_arriba_abajo_parte_cada_mitad_sin_mezclar():
    imagen = imagen_apilada()
    arriba, abajo = recortar(imagen, "arriba-abajo", 0), recortar(imagen, "arriba-abajo", 1)
    assert arriba.shape == (200, 300, 3) and abajo.shape == (200, 300, 3)
    assert arriba.max() == 10 and abajo.min() == 200


def test_izquierda_derecha_parte_por_columnas_y_queda_contigua():
    imagen = np.hstack([np.full((50, 100, 3), 30, np.uint8), np.full((50, 100, 3), 220, np.uint8)])
    derecha = recortar(imagen, "izquierda-derecha", 1)
    assert derecha.shape == (50, 100, 3) and derecha.min() == 220
    assert derecha.flags["C_CONTIGUOUS"]  # el detector no acepta columnas sueltas


def test_sin_division_la_imagen_queda_igual():
    imagen = imagen_apilada()
    assert recortar(imagen, "no", 0) is imagen


def test_imagen_de_altura_impar_no_pierde_una_linea_de_mas():
    imagen = np.zeros((401, 300, 3), np.uint8)
    arriba, abajo = recortar(imagen, "arriba-abajo", 0), recortar(imagen, "arriba-abajo", 1)
    assert arriba.shape[0] + abajo.shape[0] == 401


class LectorFalso:
    def __init__(self, imagen):
        self.imagen, self.momento = imagen, 5.0

    def ultima_imagen(self):
        return self.imagen, self.momento


def test_vista_parte_pide_al_lector_y_entrega_su_mitad():
    vista = VistaParte(LectorFalso(imagen_apilada()), "arriba-abajo", 1)
    imagen, momento = vista.ultima_imagen()
    assert imagen.min() == 200 and momento == 5.0


def test_vista_parte_sin_imagen_devuelve_none():
    vista = VistaParte(LectorFalso(None), "arriba-abajo", 0)
    assert vista.ultima_imagen() == (None, 5.0)


def test_una_sola_conexion_para_las_dos_mitades(almacen):
    almacen.guardar_camara(camara_ejemplo(id="dual", nombre="Dual", dividir="arriba-abajo"), "clave")
    vistas = almacen.vistas()
    assert [v.id for v in vistas] == ["dual_1", "dual_2"]
    assert [v.nombre for v in vistas] == ["Dual (arriba)", "Dual (abajo)"]
    assert all(isinstance(v, CamaraDividida) and v.id_credencial == "dual" for v in vistas)

    creadas = []
    compartidos = {}

    def crear(camara):
        creadas.append(camara.id)
        return LectorFalso(imagen_apilada())

    lectores = [lector_para(v, compartidos, crear) for v in vistas]
    assert creadas == ["dual_1"]                       # una sola apertura de la cámara física
    assert all(isinstance(l, VistaParte) for l in lectores)
    assert lectores[0].lector is lectores[1].lector


def test_la_clave_de_las_mitades_es_la_de_la_camara_fisica(almacen):
    almacen.guardar_camara(camara_ejemplo(id="dual", dividir="arriba-abajo"), "clave-secreta")
    vista = almacen.vistas()[0]
    assert almacen.clave(vista) == "clave-secreta"
    assert almacen.url_rtsp(vista).count("clave-secreta") == 1


def test_camara_sin_division_sigue_igual(almacen):
    almacen.guardar_camara(camara_ejemplo(id="patio"), "x")
    vistas = almacen.vistas()
    assert [v.id for v in vistas] == ["patio"] and not isinstance(vistas[0], CamaraDividida)
    assert almacen.obtener_fisica(vistas[0]).id == "patio"


def test_obtener_y_fisica_de_una_mitad(almacen):
    almacen.guardar_camara(camara_ejemplo(id="dual", nombre="Dual", dividir="izquierda-derecha"), "x")
    mitad = almacen.obtener("dual_2")
    assert mitad.parte == 1 and mitad.nombre == "Dual (derecha)"
    assert almacen.obtener_fisica(mitad).dividir == "izquierda-derecha"
    with pytest.raises(KeyError):
        almacen.obtener("dual")  # la física no es una vista: no se ve como cámara


def test_el_recorte_es_una_copia_y_no_comparte_memoria():
    imagen = imagen_apilada()
    recorte = recortar(imagen, "arriba-abajo", 0)
    recorte[:] = 0
    assert imagen.max() == 200  # la imagen original no se tocó


def test_nuevo_id_no_choca_con_las_mitades(almacen):
    almacen.guardar_camara(camara_ejemplo(id="dual", nombre="Dual", dividir="arriba-abajo"), "x")
    ids = {v.id for v in almacen.vistas()}
    nuevo = almacen.nuevo_id("Dual 1")
    assert nuevo not in ids and "_" not in nuevo


def test_dividir_no_choca_con_una_camara_que_ya_tiene_id_con_guion(almacen):
    # Antes, «x-1» (de la cámara «X 1») chocaba con la primera mitad de «x».
    almacen.guardar_camara(camara_ejemplo(id="x-1", nombre="X 1"), "a")
    almacen.guardar_camara(camara_ejemplo(id="x", nombre="X", dividir="arriba-abajo"), "b")
    ids = [v.id for v in almacen.vistas()]
    assert len(ids) == len(set(ids)) == 3 and "x-1" in ids


def test_borrar_camara_limpia_zonas_y_alarma_de_las_mitades(almacen):
    from vigilancia.seguimiento import Zonas
    almacen.guardar_camara(camara_ejemplo(id="dual", nombre="Dual", dividir="arriba-abajo"), "x")
    zonas = Zonas(patio=[(0, 0.5), (1, 0.5), (1, 1)], porton=((0, 0.5), (1, 0.5)), signo_afuera=1)
    almacen.guardar_zonas("dual_1", zonas)
    almacen.cambiar_alarma_camara("dual_1", False)
    almacen.borrar_camara("dual")
    assert not almacen.tiene_zonas("dual_1")
    assert "dual_1" not in almacen.casa_sola().camaras_sin_alarma


def test_dejar_de_dividir_limpia_las_zonas_de_las_mitades(almacen):
    from vigilancia.seguimiento import Zonas
    almacen.guardar_camara(camara_ejemplo(id="dual", nombre="Dual", dividir="arriba-abajo"), "x")
    zonas = Zonas(patio=[(0, 0.5), (1, 0.5), (1, 1)], porton=((0, 0.5), (1, 0.5)), signo_afuera=1)
    almacen.guardar_zonas("dual_2", zonas)
    almacen.guardar_camara(camara_ejemplo(id="dual", nombre="Dual", dividir="no"), None)
    assert not almacen.tiene_zonas("dual_2")
    assert [v.id for v in almacen.vistas()] == ["dual"]
