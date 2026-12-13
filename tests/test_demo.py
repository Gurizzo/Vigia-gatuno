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


def test_persona_de_la_demo_empieza_afuera_y_entra_al_patio():
    from vigilancia.demo_casa_sola import ZONAS_CASA_SOLA, posicion_persona
    from vigilancia.personas import en_zona
    assert not en_zona(posicion_persona(1), ZONAS_CASA_SOLA.personas)   # vereda
    assert en_zona(posicion_persona(6), ZONAS_CASA_SOLA.personas)       # patio


@pytest.mark.skipif(not hay_modelo, reason="falta modelos/yolox_s.onnx (ver modelos/LEEME.md)")
def test_demo_casa_sola_avisa_una_vez_cuando_la_persona_entra():
    from vigilancia.demo_casa_sola import correr_demo_casa_sola

    class Reloj:
        ahora = 0.0

    reloj = Reloj()

    def avanzar(segundos):
        reloj.ahora += segundos

    fotos = []
    avisos = correr_demo_casa_sola(mostrar=False, reloj=lambda: reloj.ahora, al_esperar=avanzar,
                                   fotos=fotos)
    # una sola vez, después de entrar por el portón (en la vereda no avisa)
    assert [tipo for _, tipo in avisos] == ["persona"] and 3.5 <= avisos[0][0] <= 7
    assert len(fotos) == 1


@pytest.mark.skipif(not hay_modelo, reason="falta modelos/yolox_s.onnx (ver modelos/LEEME.md)")
def test_detecciones_del_modelo_real_son_float_de_python():
    """Si quedan como numpy.float32, el motor se cae al publicar el estado en JSON."""
    import json
    from vigilancia.demo import Pintor, cargar_detector
    from vigilancia.estado import normalizar
    detector, _ = cargar_detector()
    detecciones = detector.detectar(Pintor().cuadro(2.0))
    assert detecciones
    assert all(type(v) is float for d in detecciones for v in (d.x1, d.y1, d.x2, d.y2, d.confianza))
    json.dumps(normalizar(detecciones, 1280, 720))


@pytest.mark.skipif(not hay_modelo, reason="falta modelos/yolox_s.onnx")
def test_demo_del_porton_avisa_gato_libre_y_duda_y_no_el_auto_que_pasa():
    """Con el modelo real y escenas inventadas: 4 autos (uno pasa de largo) y la cámara del
    riel que se cae al final."""
    from vigilancia.demo_porton import correr_demo_porton

    class Reloj:
        ahora = 1000.0

        def __call__(self):
            return self.ahora

    reloj = Reloj()

    def esperar(segundos):
        reloj.ahora += max(segundos, 0.01)

    # a 2 imágenes por segundo, para que la prueba no tarde tanto
    avisos = correr_demo_porton(mostrar=False, reloj=reloj, al_esperar=esperar,
                                imagenes_por_segundo=2)
    assert avisos == [
        "🚗 Llegó un auto — ⚠️ ¡el gato está sobre el riel!",
        "🚗 Llegó un auto — ✅ el riel está libre",
        "🚗 Llegó un auto — ❓ no puedo confirmar si el riel está libre "
        "(la cámara del riel no manda imagen)",
    ]
