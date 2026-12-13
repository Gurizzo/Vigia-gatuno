import time

import pytest

from vigilancia.configuracion import RUTA_XMEYE_PRINCIPAL, RUTA_XMEYE_SECUNDARIO, Camara, ruta_secundaria
from vigilancia.detector import Deteccion
from vigilancia.estado import EstadoMotor, escribir_estado, leer_estado, normalizar


def test_estado_ida_y_vuelta(tmp_path):
    archivo = tmp_path / "estado" / "cam.json"
    estado = EstadoMotor(123.5, "adentro", True, [(0.1, 0.2, 0.3, 0.4, 0.9)], "cruzó", 120.0)
    escribir_estado(archivo, estado)
    assert leer_estado(archivo) == estado
    assert not archivo.with_suffix(".tmp").exists()


def test_estado_roto_o_inexistente_da_none(tmp_path):
    assert leer_estado(tmp_path / "no-existe.json") is None
    roto = tmp_path / "roto.json"
    roto.write_text("{a medias", encoding="utf-8")
    assert leer_estado(roto) is None


def test_vigencia_del_estado():
    ahora = time.time()
    estado = EstadoMotor(ahora - 1, detecciones=[(0, 0, 1, 1, 0.5)])
    assert estado.vigente(ahora) and estado.detecciones_vigentes(ahora)
    viejo = EstadoMotor(ahora - 3, detecciones=[(0, 0, 1, 1, 0.5)])
    assert viejo.vigente(ahora) and viejo.detecciones_vigentes(ahora) == []
    assert not EstadoMotor(ahora - 10).vigente(ahora)


def test_normalizar_detecciones():
    assert normalizar([Deteccion(100, 50, 300, 250, 0.8)], 400, 500) == [(0.25, 0.1, 0.75, 0.5, 0.8)]


def test_ruta_secundaria():
    assert ruta_secundaria(RUTA_XMEYE_PRINCIPAL) == RUTA_XMEYE_SECUNDARIO
    assert ruta_secundaria("/Streaming/Channels/101") == "/Streaming/Channels/102"
    assert ruta_secundaria("/cam/realmonitor?channel=1&subtype=0") == "/cam/realmonitor?channel=1&subtype=1"
    assert ruta_secundaria("/stream1") == "/stream1"


def test_url_liviana_usa_el_flujo_secundario():
    camara = Camara("c", "Cámara Patio", "192.0.2.10", usuario="u")
    assert "stream=1.sdp" in camara.url_rtsp("x", liviano=True)
    assert "stream=0.sdp" in camara.url_rtsp("x")


def test_estado_con_valores_de_numpy_se_escribe(tmp_path):
    """El detector real trabaja con numpy.float32: el JSON de estado tiene que aceptarlo
    (antes el motor se caía la primera vez que veía al gato)."""
    import numpy as np
    d = Deteccion(*np.array([10, 20, 30, 50], np.float32), np.float32(0.8))
    archivo = tmp_path / "estado.json"
    escribir_estado(archivo, EstadoMotor(time.time(), detecciones=normalizar([d], 100, 100),
                                         personas=normalizar([d], 100, 100)))
    estado = leer_estado(archivo)
    assert estado.detecciones[0][:2] == pytest.approx((0.1, 0.2))
    assert abs(estado.personas[0][4] - 0.8) < 1e-6


def test_texto_gatos_dice_cuantos_ve_y_no_confunde_con_armado():
    from vigilancia.estado import texto_gatos
    assert texto_gatos(3, "adentro", True) == "3 gatos a la vista"
    assert texto_gatos(1, "adentro") == "1 gato a la vista"
    assert texto_gatos(2, "afuera", True) == "2 gatos a la vista - uno AFUERA del portón"
    assert texto_gatos(0, "", True) == "ningún gato a la vista (avisa si sigue así)"
    assert texto_gatos(0, "", False) == "ningún gato a la vista"
