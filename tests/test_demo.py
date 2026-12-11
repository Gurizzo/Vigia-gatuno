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


def test_escena_espejada_tiene_el_porton_del_otro_lado():
    from vigilancia.demo import espejar
    espejadas = espejar(ZONAS_DEMO)
    for segundo in (0, 3, 9):
        x, y = posicion_en(segundo)
        assert espejadas.clasificar((1 - x, y)) == ZONAS_DEMO.clasificar((x, y))


@pytest.mark.skipif(not hay_modelo, reason="falta modelos/yolox_s.onnx (ver modelos/LEEME.md)")
def test_demo_con_dos_camaras_avisa_cada_cruce_en_su_camara():
    from vigilancia.demo import NOMBRES_DEMO, correr_demo_varias

    class Reloj:
        ahora = 0.0

    reloj = Reloj()

    def avanzar(segundos):
        reloj.ahora += segundos

    eventos = correr_demo_varias(2, mostrar=False, reloj=lambda: reloj.ahora, al_esperar=avanzar)
    assert eventos == [(NOMBRES_DEMO[0], "cruzo_porton"), (NOMBRES_DEMO[1], "cruzo_porton")]
