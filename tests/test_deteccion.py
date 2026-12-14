"""Mosaico, unión de cajas y filtro de personas falsas del detector (sin el modelo: la red se
reemplaza por anclas inventadas). Y el filtro de «personas» quietas del modo casa sola."""

import numpy as np
import pytest

from vigilancia.configuracion import RAIZ
from vigilancia.detector import (BGR, CLASE_GATO, CLASE_PERRO, CLASE_PERSONA, Deteccion,
                                 DetectorGatos, descartar_personas_sobre_animales,
                                 desde_configuracion, recortes_mosaico, unir_cajas)
from vigilancia.personas import ParametrosPersonas, VigiaPersonas

hay_modelo = (RAIZ / "modelos" / "yolox_s.onnx").exists()


# --- recortes del mosaico ---------------------------------------------------------------------
def cubre(recortes, ancho, alto):
    tapado = np.zeros((alto, ancho), bool)
    for x, y, w, h in recortes:
        assert 0 <= x and 0 <= y and x + w <= ancho and y + h <= alto
        tapado[y:y + h, x:x + w] = True
    return tapado.all()


def test_una_pieza_es_la_imagen_entera():
    assert recortes_mosaico(2304, 1296, 1) == [(0, 0, 2304, 1296)]
    assert recortes_mosaico(2304, 1296, 0) == [(0, 0, 2304, 1296)]


def test_dos_piezas_en_imagen_apaisada_son_dos_columnas_superpuestas():
    recortes = recortes_mosaico(2304, 1296, 2)
    assert len(recortes) == 2 and cubre(recortes, 2304, 1296)
    (x1, _, w1, h1), (x2, _, _, _) = recortes
    assert h1 == 1296 and x1 == 0
    assert x2 < w1                      # se superponen
    assert 1100 < w1 < 1400             # casi cuadrados (el modelo es cuadrado)


def test_una_imagen_chica_no_se_parte():
    # la demo (1280×720) y el flujo liviano de la cámara: partirlas corta personas y autos
    assert recortes_mosaico(1280, 720, 2) == [(0, 0, 1280, 720)]
    assert recortes_mosaico(800, 448, 4) == [(0, 0, 800, 448)]
    assert len(recortes_mosaico(3840, 2160, 6)) == 4   # 4K: hasta 4 (recortes de 960 o más)


@pytest.mark.parametrize("piezas", [3, 4, 6])
def test_el_mosaico_cubre_toda_la_imagen_con_recortes_casi_cuadrados(piezas):
    recortes = recortes_mosaico(6000, 3400, piezas)
    assert len(recortes) == piezas and cubre(recortes, 6000, 3400)
    for _, _, w, h in recortes:
        assert 0.5 < w / h < 2


# --- unión de cajas de varios recortes --------------------------------------------------------
def test_la_misma_caja_vista_en_dos_recortes_queda_una_sola():
    cajas = np.array([[100, 100, 200, 180], [104, 98, 203, 182]], np.float32)
    assert unir_cajas(cajas, np.array([0.6, 0.8])) == [1]


def test_medio_gato_en_el_borde_de_un_recorte_se_descarta():
    entero = [100, 100, 200, 180]
    medio = [150, 105, 199, 178]       # adentro del entero, IoU bajo
    cajas = np.array([entero, medio], np.float32)
    assert unir_cajas(cajas, np.array([0.7, 0.5])) == [0]


def test_dos_gatos_separados_quedan_los_dos():
    cajas = np.array([[0, 0, 50, 50], [300, 300, 360, 350], [10, 5, 55, 52]], np.float32)
    assert sorted(unir_cajas(cajas, np.array([0.9, 0.5, 0.4]))) == [0, 1]


def test_persona_tapada_por_un_gato_se_descarta():
    gato = Deteccion(100, 100, 200, 180, 0.4, CLASE_GATO)
    sobre_el_gato = Deteccion(110, 90, 190, 185, 0.7, CLASE_PERSONA)
    lejos = Deteccion(400, 50, 460, 250, 0.7, CLASE_PERSONA)
    assert descartar_personas_sobre_animales([sobre_el_gato, lejos], [gato]) == [lejos]


# --- detector con una red inventada -----------------------------------------------------------
def anclas(*filas):
    """(caja x1, y1, x2, y2, {clase: puntaje}) → lo que devuelve _pasada."""
    cajas = np.array([f[0] for f in filas], np.float32)
    puntajes = np.zeros((len(filas), 80), np.float32)
    for i, (_, clases) in enumerate(filas):
        for clase, valor in clases.items():
            puntajes[i, clase] = valor
    return cajas, puntajes


def detector_falso(respuestas, mosaico=1, perro_es_gato=True):
    """DetectorGatos sin modelo: cada pasada devuelve la siguiente respuesta (y anota el tamaño
    del recorte que recibió)."""
    detector = DetectorGatos.__new__(DetectorGatos)
    detector.confianza_minima = 0.35
    detector.mosaico = mosaico
    detector.perro_es_gato = perro_es_gato
    detector.colores = BGR
    detector.recibidos = []
    pendientes = list(respuestas)

    def pasada(imagen):
        detector.recibidos.append(imagen.shape[:2])
        return pendientes.pop(0)
    detector._pasada = pasada
    return detector


IMAGEN = np.zeros((1296, 2304, 3), np.uint8)


def test_el_mosaico_corre_el_modelo_en_cada_recorte_y_vuelve_a_coordenadas_de_la_imagen():
    vacio = anclas(([0, 0, 1, 1], {}))
    # El mismo gato visto en el borde derecho del primer recorte y el izquierdo del segundo.
    x2 = recortes_mosaico(2304, 1296, 2)[1][0]
    en_primero = anclas(([1100, 600, 1200, 680], {CLASE_GATO: 0.5}))
    en_segundo = anclas(([1100 - x2, 602, 1201 - x2, 681], {CLASE_GATO: 0.7}))
    detector = detector_falso([en_primero, en_segundo], mosaico=2)
    gatos = detector.detectar_escena(IMAGEN, {CLASE_GATO: 0.35})[CLASE_GATO]
    assert len(detector.recibidos) == 2
    assert len(gatos) == 1 and gatos[0].confianza == pytest.approx(0.7)
    assert gatos[0].x1 == pytest.approx(1100, abs=1)
    # detectar_clases (el riel) siempre es una sola pasada
    detector = detector_falso([vacio], mosaico=2)
    detector.detectar_clases(IMAGEN, {CLASE_GATO: 0.35})
    assert detector.recibidos == [(1296, 2304)]


def test_perro_cuenta_como_gato_salvo_que_se_apague():
    perro = anclas(([100, 100, 200, 180], {CLASE_PERRO: 0.6, CLASE_GATO: 0.1}))
    assert detector_falso([perro]).detectar(IMAGEN)[0].confianza == pytest.approx(0.6)
    assert detector_falso([perro], perro_es_gato=False).detectar(IMAGEN) == []


def test_persona_solo_si_le_gana_a_gato_y_perro():
    respuesta = anclas(
        ([100, 100, 200, 180], {CLASE_PERSONA: 0.55, CLASE_PERRO: 0.6}),   # gato visto «perro»
        ([800, 100, 860, 300], {CLASE_PERSONA: 0.8, CLASE_GATO: 0.05}),    # persona de verdad
    )
    resultado = detector_falso([respuesta]).detectar_escena(
        IMAGEN, {CLASE_GATO: 0.35, CLASE_PERSONA: 0.5})
    assert [(p.x1, p.confianza) for p in resultado[CLASE_PERSONA]] == [(800, pytest.approx(0.8))]
    assert len(resultado[CLASE_GATO]) == 1


def test_persona_encima_de_un_gato_detectado_aparte_se_descarta():
    respuesta = anclas(
        ([100, 100, 200, 180], {CLASE_GATO: 0.3}),                          # gato con poca confianza
        ([105, 95, 195, 185], {CLASE_PERSONA: 0.6, CLASE_GATO: 0.1}),       # «persona» encima
    )
    resultado = detector_falso([respuesta]).detectar_escena(IMAGEN, {CLASE_PERSONA: 0.5})
    assert resultado[CLASE_PERSONA] == []


@pytest.mark.skipif(not hay_modelo, reason="falta modelos/yolox_s.onnx (ver modelos/LEEME.md)")
def test_config_vieja_sin_las_claves_nuevas_usa_los_valores_por_defecto():
    detector = desde_configuracion(RAIZ, {"modelo": "modelos/yolox_s.onnx",
                                          "confianza_minima": 0.4})
    assert (detector.mosaico, detector.perro_es_gato, detector.colores) == (1, True, BGR)
    assert detector.confianza_minima == 0.4
    raro = desde_configuracion(RAIZ, {"modelo": "modelos/yolox_s.onnx", "mosaico": "x",
                                      "perro_es_gato": False, "colores": "RGB"})
    assert (raro.mosaico, raro.perro_es_gato, raro.colores) == (1, False, "rgb")


# --- personas quietas (modo casa sola) --------------------------------------------------------
ANCHO, ALTO = 1000, 500
ACTIVO = ParametrosPersonas(activo=True, cuadros_seguidos=3, minutos_entre_avisos=10)


def persona(x, y, alto=80, confianza=0.8):
    return Deteccion(x - 15, y - alto, x + 15, y, confianza, CLASE_PERSONA)


def test_algo_fijo_que_parece_persona_nunca_avisa():
    vigia = VigiaPersonas()
    for segundo in range(300):
        # el recuadro tiembla un par de píxeles, como en la cámara real
        temblor = (segundo % 3) - 1
        assert vigia.actualizar(segundo / 3, [persona(150 + temblor, 150 + temblor, 40)],
                                ANCHO, ALTO, ACTIVO) == []


def test_una_persona_que_camina_por_el_patio_avisa():
    vigia = VigiaPersonas()
    avisos = [i for i in range(10)
              if vigia.actualizar(i / 3, [persona(100 + 30 * i, 400)], ANCHO, ALTO, ACTIVO)]
    assert len(avisos) == 1 and avisos[0] <= 5


def test_si_entra_caminando_y_despues_se_queda_quieta_igual_avisa():
    vigia = VigiaPersonas()
    quietos = ParametrosPersonas(activo=True, cuadros_seguidos=4, minutos_entre_avisos=10)
    pasos = [persona(100, 400), persona(160, 400)] + [persona(200, 400)] * 6
    avisos = [i for i, p in enumerate(pasos) if vigia.actualizar(i / 3, [p], ANCHO, ALTO, quietos)]
    assert avisos == [4]


def test_persona_caminando_junto_al_contador_avisa():
    vigia = VigiaPersonas()
    avisos = [i for i in range(10)
              if vigia.actualizar(i / 3, [persona(150, 150, 40), persona(500 + 30 * i, 450)],
                                  ANCHO, ALTO, ACTIVO)]
    assert avisos


def test_movimiento_minimo_cero_avisa_aunque_este_quieta():
    vigia = VigiaPersonas()
    sin_exigir = ParametrosPersonas(activo=True, cuadros_seguidos=3, movimiento_minimo=0)
    avisos = [i for i in range(5)
              if vigia.actualizar(i, [persona(150, 150, 40)], ANCHO, ALTO, sin_exigir)]
    assert avisos == [2]


def test_movimiento_minimo_se_lee_de_ajustes_y_falta_en_los_viejos():
    assert ParametrosPersonas.desde_dict({"activo": True}).movimiento_minimo == 0.5
    assert ParametrosPersonas.desde_dict({"movimiento_minimo": 0}).movimiento_minimo == 0
    assert ParametrosPersonas.desde_dict({"movimiento_minimo": 9}).movimiento_minimo == 3


# --- modelo configurado y de respaldo ---------------------------------------------------------
def test_si_falta_el_modelo_configurado_usa_el_de_respaldo_con_aviso(tmp_path):
    from vigilancia.detector import elegir_modelo
    (tmp_path / "modelos").mkdir()
    (tmp_path / "modelos" / "yolox_s.onnx").write_bytes(b"x")
    datos = {"modelo": "modelos/yolox_m.onnx", "modelo_respaldo": "modelos/yolox_s.onnx"}
    ruta, aviso = elegir_modelo(tmp_path, datos)
    assert ruta == tmp_path / "modelos" / "yolox_s.onnx"
    assert "modelos/yolox_m.onnx" in aviso and "LEEME" in aviso
    # sin la clave (config.yaml viejo) el respaldo es YOLOX-S igual
    assert elegir_modelo(tmp_path, {"modelo": "modelos/yolox_m.onnx"})[0] == ruta
    # con el modelo configurado bajado, ése y sin aviso
    (tmp_path / "modelos" / "yolox_m.onnx").write_bytes(b"x")
    assert elegir_modelo(tmp_path, datos) == (tmp_path / "modelos" / "yolox_m.onnx", "")


def test_sin_ningun_modelo_frena_explicando_como_bajarlo(tmp_path):
    with pytest.raises(SystemExit, match="LEEME"):
        desde_configuracion(tmp_path, {"modelo": "modelos/yolox_m.onnx"}, avisar=lambda _: None)


def test_config_del_repo_usa_yolox_m_con_mosaico_y_un_cuadro_por_segundo():
    from vigilancia.configuracion import cargar_configuracion
    detector = cargar_configuracion().detector
    assert detector["modelo"] == "modelos/yolox_m.onnx"
    assert detector["modelo_respaldo"] == "modelos/yolox_s.onnx"
    assert (detector["mosaico"], detector["imagenes_por_segundo"]) == (2, 1)
    assert detector["perro_es_gato"] is True


def test_la_demo_usa_el_modelo_liviano_si_esta(tmp_path):
    from vigilancia.detector import datos_para_demo
    datos = {"modelo": "modelos/yolox_m.onnx", "mosaico": 2}
    assert datos_para_demo(tmp_path, datos) == datos             # sin YOLOX-S, el configurado
    (tmp_path / "modelos").mkdir()
    (tmp_path / "modelos" / "yolox_s.onnx").write_bytes(b"x")
    assert datos_para_demo(tmp_path, datos)["modelo"] == "modelos/yolox_s.onnx"
