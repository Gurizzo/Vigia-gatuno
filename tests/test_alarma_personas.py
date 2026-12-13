"""Alarma de personas por cámara (dentro del modo casa sola) y configuración vieja que carga igual."""

import yaml

from vigilancia.configuracion import Almacen, Camara
from vigilancia.motor import CamaraVigilada, MotorVarias
from vigilancia.personas import CLASE_PERSONA, PERSONA, ParametrosPersonas, VigiaPersonas
from vigilancia.seguimiento import MonitorGato, ParametrosSeguimiento, Zonas
from tests.test_configuracion import llavero  # noqa: F401 - fixture
from tests.test_personas import (ACTIVO, PATIO, DetectorFalso, Lector, armar_motor, pasar,
                                 persona)


# --- ajustes ----------------------------------------------------------------------------------
def test_por_defecto_la_alarma_vale_para_todas_las_camaras():
    assert ParametrosPersonas().camaras_sin_alarma == []
    assert ACTIVO.vigila("patio") and ACTIVO.vigila("frente")
    assert not ParametrosPersonas(activo=False).vigila("patio")  # el interruptor general manda


def test_apagar_y_prender_la_alarma_de_una_camara():
    sin_frente = ACTIVO.con_alarma("frente", False)
    assert not sin_frente.vigila("frente") and sin_frente.vigila("patio")
    assert sin_frente.con_alarma("frente", False).camaras_sin_alarma == ["frente"]  # sin repetir
    assert sin_frente.con_alarma("frente", True).vigila("frente")
    assert ACTIVO.camaras_sin_alarma == []  # con_alarma devuelve una copia


def test_lista_de_camaras_rara_cuenta_como_vacia():
    assert ParametrosPersonas.desde_dict({"camaras_sin_alarma": "frente"}).camaras_sin_alarma == []
    assert ParametrosPersonas.desde_dict({"camaras_sin_alarma": None}).camaras_sin_alarma == []
    assert ParametrosPersonas.desde_dict(
        {"camaras_sin_alarma": ["b", " a ", "", "b"]}).camaras_sin_alarma == ["a", "b"]


def test_ajustes_viejos_sin_la_clave_nueva_cargan_igual(tmp_path, llavero):  # noqa: F811
    """Un ajustes.yaml de antes (sin camaras_sin_alarma) se lee igual y no pide reconfigurar."""
    (tmp_path / "ajustes.yaml").write_text(yaml.safe_dump({
        "telegram_chat_id": "42",
        "casa_sola": {"activo": True, "confianza_minima": 0.6, "cuadros_seguidos": 4,
                      "minutos_entre_avisos": 15}}), encoding="utf-8")
    almacen = Almacen(tmp_path, usar_env=False)
    assert almacen.casa_sola() == ParametrosPersonas(True, 0.6, 4, 15, [])
    assert almacen.casa_sola().vigila("cualquiera")
    assert almacen.chat_telegram() == "42"


def test_ajustes_sin_casa_sola_cargan_con_la_alarma_apagada(tmp_path, llavero):  # noqa: F811
    (tmp_path / "ajustes.yaml").write_text(yaml.safe_dump({"telegram_chat_id": "42"}),
                                           encoding="utf-8")
    assert Almacen(tmp_path, usar_env=False).casa_sola() == ParametrosPersonas()


def test_cambiar_la_alarma_de_una_camara_no_pisa_lo_demas(tmp_path, llavero):  # noqa: F811
    almacen = Almacen(tmp_path, usar_env=False)
    almacen.guardar_telegram("42", None)
    almacen.guardar_casa_sola(ParametrosPersonas(True, 0.6, 4, 15))
    almacen.cambiar_alarma_camara("frente", False)
    otro = Almacen(tmp_path, usar_env=False)
    assert otro.casa_sola() == ParametrosPersonas(True, 0.6, 4, 15, ["frente"])
    assert otro.chat_telegram() == "42"
    # Prender o apagar el modo desde Telegram conserva las cámaras sin alarma.
    assert otro.cambiar_casa_sola(False).camaras_sin_alarma == ["frente"]
    assert otro.cambiar_alarma_camara("frente", True).camaras_sin_alarma == []


def test_camaras_viejas_y_con_campos_de_mas_cargan(tmp_path, llavero):  # noqa: F811
    """camaras.yaml de antes (sin «vigilar») y de una versión más nueva (con campos de más)."""
    (tmp_path / "camaras.yaml").write_text(yaml.safe_dump({"camaras": [
        {"id": "patio", "nombre": "Patio", "ip": "192.0.2.10"},
        {"id": "frente", "nombre": "Frente", "ip": "192.0.2.11", "vigilar": False,
         "campo_del_futuro": 3}]}), encoding="utf-8")
    camaras = Almacen(tmp_path, usar_env=False).listar()
    assert [c.id for c in camaras] == ["patio", "frente"]
    assert camaras[0] == Camara("patio", "Patio", "192.0.2.10") and camaras[0].vigilar
    assert camaras[1].vigilar is False


# --- confirmación y tiempo entre avisos (propios del aviso de personas) -----------------------
def test_confirmacion_en_varios_cuadros_y_espera_entre_avisos():
    vigia = VigiaPersonas(PATIO)
    gente = [persona(0.5, 0.8)]
    # 3 cuadros seguidos para confirmar; después, 10 minutos sin repetir.
    assert pasar(vigia, [0, 1, 2, 3, 60, 599], gente) == [2]
    assert pasar(vigia, [602], gente) == [602]


# --- motor ------------------------------------------------------------------------------------
def test_motor_no_busca_personas_en_la_camara_con_la_alarma_apagada(tmp_path):
    motor, detector, avisos, _, avanzar = armar_motor(tmp_path, ACTIVO.con_alarma("patio", False))
    detector.personas = [persona(0.5, 0.8, 0.99)]
    avanzar(5)
    assert avisos == [] and detector.minimos is None  # sólo gatos: ni la clase persona pide


def test_motor_toma_la_alarma_de_la_camara_sin_reiniciar(tmp_path):
    motor, detector, avisos, _, avanzar = armar_motor(tmp_path, ACTIVO.con_alarma("patio", False))
    detector.personas = [persona(0.5, 0.8)]
    avanzar(3)
    motor.cambiar_casa_sola(ACTIVO)
    avanzar(3)
    assert [tipo for _, tipo, _ in avisos] == [PERSONA]


def test_con_dos_camaras_solo_avisa_la_que_tiene_la_alarma(tmp_path):
    reloj = [1000.0]
    detector = DetectorFalso()
    detector.personas = [persona(0.5, 0.8)]
    avisos, lectores, camaras = [], [], []
    for id_camara in ("patio", "frente"):
        lector = Lector(lambda: reloj[0])
        zonas = Zonas(patio=PATIO, porton=((0.2, 0.5), (0.8, 0.5)), signo_afuera=-1)
        camaras.append(CamaraVigilada(
            id_camara, id_camara, lector, zonas, MonitorGato(zonas, ParametrosSeguimiento()),
            lambda texto, imagen, tipo, c=id_camara: avisos.append((c, tipo))))
        lectores.append(lector)
    registro = []
    motor = MotorVarias(camaras, detector, 2, reloj=lambda: reloj[0], registrar=registro.append,
                        casa_sola=ACTIVO)
    motor.cambiar_casa_sola(ACTIVO.con_alarma("frente", False))
    assert registro == ["Alarma de personas en «frente»: apagada."]
    for _ in range(20):
        for lector in lectores:
            lector.poner()
        motor.vuelta()
        reloj[0] += 0.25
    assert avisos == [("patio", PERSONA)]
    assert CLASE_PERSONA == 0  # COCO "person"
