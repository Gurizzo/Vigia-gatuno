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


# --- continuo o por horario (hora de Montevideo) -----------------------------------------------
from datetime import datetime, timezone  # noqa: E402

import pytest  # noqa: E402

from vigilancia.personas import (CONTINUO, HORARIO, ZONA_HORARIA, en_rango,  # noqa: E402
                                 hora_valida, respuesta_comando)


def hora(hh, mm=0):
    return datetime(2026, 12, 13, hh, mm, tzinfo=ZONA_HORARIA)


@pytest.mark.parametrize("hh, mm, adentro", [
    (23, 0, True), (23, 59, True), (0, 0, True), (3, 30, True), (6, 59, True),
    (7, 0, False), (12, 0, False), (22, 59, False)])
def test_rango_que_cruza_la_medianoche(hh, mm, adentro):
    assert en_rango(hora(hh, mm), "23:00", "07:00") is adentro


@pytest.mark.parametrize("hh, adentro", [(8, False), (9, True), (17, True), (18, False)])
def test_rango_dentro_del_mismo_dia(hh, adentro):
    assert en_rango(hora(hh), "09:00", "18:00") is adentro


def test_rango_con_inicio_igual_al_fin_vale_el_dia_entero():
    assert all(en_rango(hora(h), "08:00", "08:00") for h in range(24))


def test_la_hora_es_la_de_montevideo():
    """02:00 UTC = 23:00 del día anterior en Montevideo (UTC-3): dentro de 23:00 a 07:00."""
    noche = ParametrosPersonas(activo=True, modo=HORARIO, desde="23:00", hasta="07:00")
    assert noche.en_horario(datetime(2026, 12, 13, 2, 0, tzinfo=timezone.utc))
    assert not noche.en_horario(datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc))  # 09:00


def test_modo_continuo_vigila_a_cualquier_hora():
    assert all(ACTIVO.vigila("patio", hora(h)) for h in range(24))
    assert ACTIVO.modo == CONTINUO


def test_por_horario_no_vigila_fuera_del_rango_ni_con_el_interruptor_apagado():
    noche = ParametrosPersonas(activo=True, modo=HORARIO, desde="23:00", hasta="07:00")
    assert noche.vigila("patio", hora(1)) and not noche.vigila("patio", hora(15))
    assert not ParametrosPersonas(activo=False, modo=HORARIO).vigila("patio", hora(1))
    assert not noche.con_alarma("patio", False).vigila("patio", hora(1))


@pytest.mark.parametrize("texto, esperado", [
    ("23:00", "23:00"), ("7:00", "07:00"), (" 07:30 ", "07:30"), ("00:00", "00:00"),
    ("24:00", None), ("12:60", None), ("7", None), ("7:5", None), ("", None), (None, None),
    ("siete", None)])
def test_hora_valida(texto, esperado):
    assert hora_valida(texto) == esperado


def test_por_defecto_apagada_y_continua():
    base = ParametrosPersonas()
    assert base.activo is False and base.modo == CONTINUO
    assert (base.desde, base.hasta) == ("23:00", "07:00")


def test_horario_invalido_en_el_archivo_usa_el_de_por_defecto():
    raro = ParametrosPersonas.desde_dict({"modo": "a veces", "desde": "25:00", "hasta": "siete"})
    assert raro.modo == CONTINUO and (raro.desde, raro.hasta) == ("23:00", "07:00")


def test_ajustes_viejos_sin_horario_cargan_en_modo_continuo(tmp_path, llavero):  # noqa: F811
    (tmp_path / "ajustes.yaml").write_text(yaml.safe_dump({"casa_sola": {
        "activo": True, "confianza_minima": 0.6, "cuadros_seguidos": 4,
        "minutos_entre_avisos": 15}}), encoding="utf-8")
    parametros = Almacen(tmp_path, usar_env=False).casa_sola()
    assert parametros.modo == CONTINUO and parametros.vigila("patio", hora(15))


def test_horario_se_guarda_y_se_conserva_al_cambiar_desde_telegram(tmp_path, llavero):  # noqa: F811
    almacen = Almacen(tmp_path, usar_env=False)
    almacen.guardar_casa_sola(ParametrosPersonas(True, modo=HORARIO, desde="22:30", hasta="06:15"))
    almacen.cambiar_casa_sola(False)
    almacen.cambiar_alarma_camara("frente", False)
    guardado = Almacen(tmp_path, usar_env=False).casa_sola()
    assert (guardado.modo, guardado.desde, guardado.hasta) == (HORARIO, "22:30", "06:15")


def test_respuesta_del_comando_dice_el_horario():
    assert "de 23:00 a 07:00" in respuesta_comando(True, "de 23:00 a 07:00 (hora de Montevideo)")
    assert "vigila" not in respuesta_comando(True)


def _reloj_montevideo(hh, mm=0):
    return datetime(2026, 12, 13, hh, mm, tzinfo=ZONA_HORARIA).timestamp()


def test_motor_por_horario_avisa_solo_de_noche(tmp_path):
    noche = ParametrosPersonas(True, 0.5, 3, 10, modo=HORARIO, desde="23:00", hasta="07:00",
                               movimiento_minimo=0)
    motor, detector, avisos, _, avanzar = armar_motor(tmp_path, noche)
    registro = []
    motor.registrar = registro.append
    detector.personas = [persona(0.5, 0.8)]
    _poner_hora(motor, _reloj_montevideo(15))      # de tarde: ni busca personas
    avanzar(5)
    assert avisos == [] and detector.minimos is None
    _poner_hora(motor, _reloj_montevideo(23, 30))  # de noche: avisa
    avanzar(3)
    assert [tipo for _, tipo, _ in avisos] == [PERSONA]
    assert "Alarma de personas: empieza el horario, vigilando." in registro


def _poner_hora(motor, segundos):
    """armar_motor usa un reloj en una lista: se cambia la hora sin tocar nada más."""
    celda = next(c for c in motor.reloj.__closure__ if isinstance(c.cell_contents, list))
    celda.cell_contents[0] = segundos


# --- auditoría: ajustes escritos a mano o por dos procesos -----------------------------------
def test_casa_sola_que_no_es_un_dict_carga_con_los_valores_por_defecto(tmp_path, llavero):  # noqa: F811
    for raro in ("prendido", [1, 2], 3, None):
        assert ParametrosPersonas.desde_dict(raro) == ParametrosPersonas()
    (tmp_path / "ajustes.yaml").write_text("casa_sola: prendido\n", encoding="utf-8")
    assert Almacen(tmp_path, usar_env=False).casa_sola() == ParametrosPersonas()


@pytest.mark.parametrize("valor", ["false", "true", "si", 1, 0, None])
def test_activo_solo_vale_si_es_booleano(valor):
    assert ParametrosPersonas.desde_dict({"activo": valor}).activo is False


def test_horas_sin_comillas_en_el_yaml_se_entienden(tmp_path, llavero):  # noqa: F811
    """YAML lee 22:30 (sin comillas) como 1350; 7:00 como 420. «07:00» queda como texto."""
    (tmp_path / "ajustes.yaml").write_text(
        "casa_sola:\n  activo: true\n  modo: horario\n  desde: 22:30\n  hasta: 7:00\n",
        encoding="utf-8")
    almacen = Almacen(tmp_path, usar_env=False)
    parametros = almacen.casa_sola()
    assert (parametros.desde, parametros.hasta) == ("22:30", "07:00")
    almacen.cambiar_casa_sola(True)  # al volver a guardar quedan como texto
    assert "'22:30'" in (tmp_path / "ajustes.yaml").read_text(encoding="utf-8")
    datos = yaml.safe_load((tmp_path / "ajustes.yaml").read_text(encoding="utf-8"))["casa_sola"]
    assert (datos["desde"], datos["hasta"]) == ("22:30", "07:00")


@pytest.mark.parametrize("minutos, esperado", [(0, "00:00"), (1350, "22:30"), (1439, "23:59"),
                                              (1440, None), (-1, None), (True, None)])
def test_hora_en_minutos(minutos, esperado):
    assert hora_valida(minutos) == esperado


def test_un_escritor_no_pisa_la_clave_del_otro(tmp_path, llavero):  # noqa: F811
    """La ventana y el hilo de Telegram tienen cada uno su Almacen: cada uno relee el archivo
    y cambia sólo lo suyo."""
    ventana, telegram = Almacen(tmp_path, usar_env=False), Almacen(tmp_path, usar_env=False)
    ventana.guardar_telegram("42", None)
    ventana.cambiar_alarma_camara("frente", False)      # «Editar cámara»
    telegram.cambiar_casa_sola(True)                    # /casasola on
    ventana.actualizar_casa_sola(activo=True, modo=HORARIO, desde="23:00", hasta="07:00")
    final = Almacen(tmp_path, usar_env=False)
    parametros = final.casa_sola()
    assert parametros.activo and parametros.camaras_sin_alarma == ["frente"]
    assert parametros.modo == HORARIO and final.chat_telegram() == "42"
    with pytest.raises(ValueError):
        ventana.actualizar_casa_sola(clave_inventada=1)


def test_la_escritura_es_atomica_y_no_deja_temporales(tmp_path, llavero, monkeypatch):  # noqa: F811
    import os as os_real

    from vigilancia import configuracion
    almacen = Almacen(tmp_path, usar_env=False)
    reemplazos = []
    original = os_real.replace

    def reemplazar(origen, destino):
        reemplazos.append((str(origen), str(destino)))
        return original(origen, destino)

    monkeypatch.setattr(configuracion.os, "replace", reemplazar)
    almacen.cambiar_casa_sola(True)
    assert len(reemplazos) == 1 and reemplazos[0][0].endswith(".tmp")
    assert reemplazos[0][1].endswith("ajustes.yaml")
    assert not list(tmp_path.glob("*.tmp")) and almacen.casa_sola().activo


def test_borrar_una_camara_le_saca_la_alarma_apagada(tmp_path, llavero):  # noqa: F811
    almacen = Almacen(tmp_path, usar_env=False)
    almacen.guardar_camara(Camara("frente", "Frente", "192.0.2.11"), "")
    almacen.cambiar_alarma_camara("frente", False)
    almacen.cambiar_alarma_camara("patio", False)
    almacen.borrar_camara("frente")
    assert almacen.casa_sola().camaras_sin_alarma == ["patio"]
