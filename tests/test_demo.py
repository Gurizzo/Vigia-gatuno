"""La demo con la escena inventada tiene que detectar el cruce del portón (usa el modelo real)."""

import pytest

from vigilancia.configuracion import RAIZ
from vigilancia.demo import ZONAS_DEMO, posicion_en, sin_tildes

hay_modelo = (RAIZ / "modelos" / "yolox_s.onnx").exists()


def test_recorrido_empieza_en_el_patio_y_termina_afuera():
    assert ZONAS_DEMO.clasificar(posicion_en(0)) == "adentro"
    assert ZONAS_DEMO.clasificar(posicion_en(9)) == "afuera"
    assert posicion_en(11) is None


def test_sin_tildes():
    assert sin_tildes("¡El gato cruzó el portón!") == "El gato cruzo el porton!"


@pytest.mark.skipif(not hay_modelo, reason="falta modelos/yolox_s.onnx (ver modelos/LEEME.md)")
def test_demo_completa_avisa_el_cruce(tmp_path):
    from vigilancia.demo import correr_demo
    tipos = correr_demo(grabar=str(tmp_path / "demo.mp4"), mostrar=False)
    assert tipos == ["cruzo_porton"]
