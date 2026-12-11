import numpy as np
import pytest

from vigilancia.vista import (ajustar, celdas, componer, grilla, limitar_a_area, tamanio_100,
                              tamanio_inicial)


def test_ajustar_imagen_ancha_en_caja_mas_alta_deja_bandas_arriba_y_abajo():
    t = ajustar(2304, 1296, 1152, 1000)
    assert t.escala == pytest.approx(0.5)
    assert t.dx == pytest.approx(0)
    assert t.dy == pytest.approx((1000 - 648) / 2)


def test_ajustar_imagen_alta_deja_bandas_a_los_costados():
    t = ajustar(800, 1600, 1000, 800)
    assert t.escala == pytest.approx(0.5)
    assert t.dx == pytest.approx(300)
    assert t.dy == pytest.approx(0)


def test_ajustar_agranda_si_la_imagen_es_chica():
    assert ajustar(800, 448, 1600, 896).escala == pytest.approx(2)


def test_puntos_normalizados_van_a_la_vista_con_bandas():
    t = ajustar(2304, 1296, 1152, 1000)
    assert t.punto(0, 0) == (0, 176)
    assert t.punto(1, 1) == (1152, 176 + 648)
    assert t.punto(0.5, 0.5) == (576, 500)


def test_tamanio_100_centra_si_entra():
    t = tamanio_100(800, 448, 1000, 600)
    assert (t.escala, t.dx, t.dy) == (1.0, 100, 76)


def test_tamanio_100_recorta_sin_salirse_de_la_imagen():
    centro = tamanio_100(2304, 1296, 1000, 600)
    assert centro.dx == pytest.approx(500 - 1152)
    esquina = tamanio_100(2304, 1296, 1000, 600, centro=(0, 0))
    assert (esquina.dx, esquina.dy) == (0, 0)
    otra = tamanio_100(2304, 1296, 1000, 600, centro=(1, 1))
    assert (otra.dx, otra.dy) == (1000 - 2304, 600 - 1296)


def test_componer_da_el_tamanio_pedido_y_bandas_del_color_de_fondo():
    imagen = np.full((100, 200, 3), 255, np.uint8)
    lienzo = componer(imagen, ajustar(200, 100, 300, 300), 300, 300, fondo=(0, 0, 0))
    assert lienzo.shape == (300, 300, 3)
    assert lienzo[10, 150].tolist() == [0, 0, 0]       # banda de arriba
    assert lienzo[150, 150].tolist() == [255, 255, 255]  # imagen


@pytest.mark.parametrize("cantidad, esperado", [(0, (0, 0)), (1, (1, 1)), (2, (1, 2)),
                                                (3, (2, 2)), (4, (2, 2)), (5, (2, 3)),
                                                (9, (3, 3))])
def test_grilla(cantidad, esperado):
    assert grilla(cantidad) == esperado


def test_celdas_no_se_salen_ni_se_pisan():
    rects = celdas(1000, 600, 3)
    assert len(rects) == 3
    for x, y, w, h in rects:
        assert 0 <= x and x + w <= 1000 and 0 <= y and y + h <= 600
    (x0, y0, w0, _), (x1, y1, _, _) = rects[0], rects[1]
    assert y0 == y1 and x0 + w0 < x1


def test_tamanio_inicial_entra_en_el_monitor_chico():
    # Monitor de 1280×1024 a la izquierda del principal (área de trabajo sin barra de tareas).
    area = (-1280, 0, 1280, 976)
    x, y, w, h = tamanio_inicial(2304, 1296, area)
    assert w <= 1280 * 0.8 and h <= 976 * 0.8
    assert w / h == pytest.approx(2304 / 1296, rel=0.01)
    assert -1280 <= x and x + w <= 0 and 0 <= y and y + h <= 976


def test_tamanio_inicial_no_agranda_una_imagen_chica():
    assert tamanio_inicial(640, 360, (0, 0, 1920, 1032))[2:] == (640, 360)


def test_limitar_achica_y_mete_la_ventana_en_el_area():
    area = (0, 0, 1920, 1032)
    assert limitar_a_area((100, 100, 2304, 1296), area) == (0, 0, 1920, 1032)
    assert limitar_a_area((1800, 900, 400, 300), area) == (1520, 732, 400, 300)
    assert limitar_a_area((-50, -20, 400, 300), area) == (0, 0, 400, 300)


def test_limitar_respeta_un_minimo_razonable():
    assert limitar_a_area((10, 10, 20, 20), (0, 0, 1920, 1032))[2:] == (200, 200)
