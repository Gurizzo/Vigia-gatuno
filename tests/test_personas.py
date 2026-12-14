"""Modo casa sola: aviso de personas. Detecciones, reloj y Telegram simulados (sin modelo ni red)."""

import re

import numpy as np
import pytest

from vigilancia import alertas
from vigilancia.alertas import Avisador, AvisoTelegram, leyenda_persona
from vigilancia.comandos import EscuchaComandos
from vigilancia.configuracion import Almacen
from vigilancia.detector import Deteccion
from vigilancia.estado import leer_estado
from vigilancia.motor import CamaraVigilada, MotorVarias
from vigilancia.personas import (APAGAR, CONSULTAR, ENCENDER, PERSONA, TODA_LA_IMAGEN,
                                 ParametrosPersonas,
                                 VigiaPersonas, comandos_del_chat, en_zona, interpretar_comando)
from vigilancia.seguimiento import MonitorGato, ParametrosSeguimiento, Zonas
from tests.test_alertas import TOKEN, telegram  # noqa: F401 - fixture
from tests.test_configuracion import llavero  # noqa: F401 - fixture

ANCHO, ALTO = 1000, 500
# Zona de personas: la mitad de abajo (el patio). Afuera = la vereda, arriba.
PATIO = [(0.0, 0.5), (1.0, 0.5), (1.0, 1.0), (0.0, 1.0)]
ACTIVO = ParametrosPersonas(activo=True, confianza_minima=0.5, cuadros_seguidos=3,
                            minutos_entre_avisos=10, movimiento_minimo=0)


def persona(x, y_pies, confianza=0.8, alto=200):
    """Una persona con los pies en (x, y_pies), normalizados, en una imagen de ANCHO×ALTO."""
    px, py = x * ANCHO, y_pies * ALTO
    return Deteccion(px - 30, py - alto, px + 30, py, confianza, 0)


def pasar(vigia, momentos, detecciones, parametros=ACTIVO):
    """Avisos (momento) al ver las mismas detecciones en cada uno de esos momentos."""
    avisos = []
    for momento in momentos:
        if vigia.actualizar(momento, detecciones, ANCHO, ALTO, parametros):
            avisos.append(momento)
    return avisos


# --- filtro de cuadros seguidos ---------------------------------------------------------------
def test_avisa_recien_al_tercer_cuadro_seguido():
    vigia = VigiaPersonas(PATIO)
    assert pasar(vigia, [0, 0.3], [persona(0.5, 0.8)]) == []
    assert pasar(vigia, [0.6], [persona(0.5, 0.8)]) == [0.6]


def test_un_cuadro_sin_persona_reinicia_la_cuenta():
    vigia = VigiaPersonas(PATIO)
    pasar(vigia, [0, 0.3], [persona(0.5, 0.8)])
    pasar(vigia, [0.6], [])
    assert pasar(vigia, [0.9, 1.2], [persona(0.5, 0.8)]) == []
    assert pasar(vigia, [1.5], [persona(0.5, 0.8)]) == [1.5]


def test_una_deteccion_suelta_no_avisa():
    """Un falso positivo de un cuadro (sombra, reflejo) no alcanza."""
    vigia = VigiaPersonas(PATIO)
    for momento in range(20):
        detecciones = [persona(0.5, 0.8)] if momento % 2 == 0 else []
        assert not vigia.actualizar(momento, detecciones, ANCHO, ALTO, ACTIVO)


def test_confianza_menor_a_la_minima_no_cuenta():
    vigia = VigiaPersonas(PATIO)
    assert pasar(vigia, range(10), [persona(0.5, 0.8, confianza=0.45)]) == []
    estricto = ParametrosPersonas(activo=True, confianza_minima=0.4, cuadros_seguidos=3,
                                  movimiento_minimo=0)
    assert pasar(VigiaPersonas(PATIO), range(3), [persona(0.5, 0.8, 0.45)], estricto) == [2]


def test_con_un_solo_cuadro_configurado_avisa_enseguida():
    rapido = ParametrosPersonas(activo=True, cuadros_seguidos=1, movimiento_minimo=0)
    assert pasar(VigiaPersonas(PATIO), [0], [persona(0.5, 0.8)], rapido) == [0]


# --- intervalo entre avisos -------------------------------------------------------------------
def test_no_repite_el_aviso_antes_de_los_minutos_configurados():
    vigia = VigiaPersonas(PATIO)
    momentos = [i * 0.5 for i in range(1300)]  # casi 11 minutos con la persona en el patio
    avisos = pasar(vigia, momentos, [persona(0.5, 0.8)])
    assert avisos[0] == 1.0
    assert avisos[1] - avisos[0] >= 600 and len(avisos) == 2


def test_cada_camara_tiene_su_propio_intervalo():
    patio, fondo = VigiaPersonas(PATIO), VigiaPersonas(PATIO)
    assert pasar(patio, [0, 1, 2], [persona(0.5, 0.8)]) == [2]
    assert pasar(fondo, [3, 4, 5], [persona(0.5, 0.8)]) == [5]  # el aviso del patio no la frena


def test_intervalo_cero_avisa_en_cada_racha():
    sin_espera = ParametrosPersonas(activo=True, cuadros_seguidos=2, minutos_entre_avisos=0,
                                    movimiento_minimo=0)
    vigia = VigiaPersonas(PATIO)
    assert pasar(vigia, [0, 1], [persona(0.5, 0.8)], sin_espera) == [1]
    pasar(vigia, [2], [], sin_espera)
    assert pasar(vigia, [3, 4], [persona(0.5, 0.8)], sin_espera) == [4]


# --- zona -----------------------------------------------------------------------------------
def test_persona_fuera_de_la_zona_no_avisa():
    """Del otro lado de la reja (en la vereda) no avisa, aunque el cuerpo entre en la imagen."""
    vigia = VigiaPersonas(PATIO)
    assert pasar(vigia, range(10), [persona(0.5, 0.45)]) == []


def test_cuentan_los_pies_no_el_cuerpo():
    vigia = VigiaPersonas(PATIO)
    # pies en el patio, cabeza arriba de la línea: está adentro
    assert pasar(vigia, range(3), [persona(0.5, 0.6, alto=300)]) == [2]


def test_sin_zona_se_vigila_toda_la_imagen():
    assert pasar(VigiaPersonas([]), range(3), [persona(0.5, 0.1)]) == [2]
    assert pasar(VigiaPersonas(None), range(3), [persona(0.9, 0.3)]) == [2]
    assert en_zona((0.1, 0.1), []) and not en_zona((0.1, 0.1), PATIO)


def test_entrar_a_la_zona_cuenta_desde_que_esta_adentro():
    vigia = VigiaPersonas(PATIO)
    assert pasar(vigia, range(5), [persona(0.5, 0.4)]) == []      # afuera
    assert pasar(vigia, [5, 6], [persona(0.5, 0.7)]) == []        # adentro, 2 cuadros
    assert pasar(vigia, [7], [persona(0.5, 0.7)]) == [7]


# --- interruptor ----------------------------------------------------------------------------
def test_con_el_interruptor_apagado_no_avisa():
    apagado = ParametrosPersonas(activo=False, cuadros_seguidos=1, minutos_entre_avisos=0)
    assert pasar(VigiaPersonas(PATIO), range(20), [persona(0.5, 0.8, 0.99)], apagado) == []


def test_apagar_en_medio_de_la_racha_la_reinicia():
    vigia = VigiaPersonas(PATIO)
    pasar(vigia, [0, 1], [persona(0.5, 0.8)])
    pasar(vigia, [2], [persona(0.5, 0.8)], ParametrosPersonas(activo=False))
    assert pasar(vigia, [3, 4], [persona(0.5, 0.8)]) == []
    assert pasar(vigia, [5], [persona(0.5, 0.8)]) == [5]


def test_parametros_por_defecto_apagado_y_con_limites():
    assert ParametrosPersonas().activo is False
    assert ParametrosPersonas.desde_dict(None) == ParametrosPersonas()
    raros = ParametrosPersonas.desde_dict({"activo": True, "confianza_minima": 5,
                                           "cuadros_seguidos": 0, "minutos_entre_avisos": -3})
    assert raros == ParametrosPersonas(True, 0.95, 1, 0.0)
    assert ParametrosPersonas.desde_dict({"cuadros_seguidos": "x"}) == ParametrosPersonas()


# --- ajustes y zonas guardados ----------------------------------------------------------------
def test_ajustes_de_casa_sola_se_guardan(tmp_path, llavero):  # noqa: F811
    almacen = Almacen(tmp_path, usar_env=False)
    assert almacen.casa_sola().activo is False
    almacen.guardar_telegram("42", None)
    almacen.guardar_casa_sola(ParametrosPersonas(True, 0.6, 4, 15))
    assert almacen.casa_sola() == ParametrosPersonas(True, 0.6, 4, 15)
    assert almacen.chat_telegram() == "42"  # no pisa lo demás
    assert almacen.cambiar_casa_sola(False) == ParametrosPersonas(False, 0.6, 4, 15)
    assert Almacen(tmp_path, usar_env=False).casa_sola().activo is False


def test_zona_de_personas_opcional_en_el_archivo_de_zonas(tmp_path, llavero):  # noqa: F811
    almacen = Almacen(tmp_path, usar_env=False)
    zonas = Zonas(patio=[(0, 0.5), (1, 0.5), (1, 1)], porton=((0.2, 0.5), (0.8, 0.5)),
                  signo_afuera=-1)
    almacen.guardar_zonas("patio", zonas)
    assert "personas" not in almacen.archivo_zonas("patio").read_text(encoding="utf-8")
    assert almacen.cargar_zonas("patio").personas == []  # archivos viejos siguen andando
    zonas.personas = [(0.1, 0.6), (0.9, 0.6), (0.9, 0.95)]
    almacen.guardar_zonas("patio", zonas)
    assert almacen.cargar_zonas("patio").personas == zonas.personas


# --- comando de Telegram ----------------------------------------------------------------------
@pytest.mark.parametrize("texto, orden", [
    ("/casasola on", ENCENDER), ("/casasola OFF", APAGAR), ("/casasola", CONSULTAR),
    ("/casasola@MiBot on", ENCENDER), ("/casasola sí", ENCENDER), ("/casasola apagar", APAGAR),
    ("/casasola banana", CONSULTAR), ("hola", None), ("/start", None), ("", None),
    ("/casasolaon", None),
])
def test_interpretar_comando(texto, orden):
    assert interpretar_comando(texto) == orden


def actualizacion(numero, chat, texto, fecha=2000, autor=None):
    """Mensaje de Telegram; en un chat privado, quien escribe tiene el mismo id que el chat."""
    return {"update_id": numero, "message": {"chat": {"id": chat}, "from": {"id": autor or chat},
                                             "date": fecha, "text": texto}}


def test_solo_obedece_al_chat_configurado():
    datos = {"result": [actualizacion(10, 99, "/casasola on"),      # otro chat: se ignora
                        actualizacion(11, 42, "/casasola off"),
                        actualizacion(12, 42, "hola")]}
    ordenes, proximo = comandos_del_chat(datos, "42", desde=1000)
    assert ordenes == [APAGAR] and proximo == 13


def test_en_un_grupo_no_obedece_a_nadie():
    """Si el chat configurado es un grupo (id negativo), cualquier integrante podría escribir:
    sólo se acepta cuando quien escribe es el chat configurado, o sea un chat privado."""
    datos = {"result": [actualizacion(1, -100, "/casasola off", autor=42),
                        actualizacion(2, -100, "/casasola off", autor=7)]}
    assert comandos_del_chat(datos, "-100", desde=0) == ([], 3)


def test_mensaje_sin_autor_no_vale():
    datos = {"result": [{"update_id": 1, "message": {"chat": {"id": 42}, "date": 2000,
                                                     "text": "/casasola on"}}]}
    assert comandos_del_chat(datos, "42", desde=0) == ([], 2)


def test_sin_chat_configurado_no_obedece_a_nadie():
    datos = {"result": [actualizacion(1, 42, "/casasola on")]}
    assert comandos_del_chat(datos, "", desde=0) == ([], 2)


def test_ignora_mensajes_de_antes_de_arrancar():
    datos = {"result": [actualizacion(5, 42, "/casasola on", fecha=500)]}
    assert comandos_del_chat(datos, "42", desde=1000) == ([], 6)


class TelegramFalso:
    def __init__(self):
        self.enviados = []

    def enviar(self, texto, ruta_foto=None):
        self.enviados.append(texto)
        return True


def test_escucha_prende_apaga_y_contesta(tmp_path, llavero):  # noqa: F811
    almacen = Almacen(tmp_path, usar_env=False)
    telegram = TelegramFalso()
    escucha = EscuchaComandos(telegram, "42", almacen.cambiar_casa_sola, almacen.casa_sola,
                              registrar=lambda _t: None, reloj=lambda: 1000)
    escucha.procesar({"result": [actualizacion(1, 42, "/casasola on")]})
    assert almacen.casa_sola().activo and "ACTIVADO" in telegram.enviados[-1]
    escucha.procesar({"result": [actualizacion(2, 7, "/casasola off")]})   # otro chat
    assert almacen.casa_sola().activo and len(telegram.enviados) == 1
    escucha.procesar({"result": [actualizacion(3, 42, "/casasola")]})
    assert "ACTIVADO" in telegram.enviados[-1]
    escucha.procesar({"result": [actualizacion(4, 42, "/casasola off")]})
    assert not almacen.casa_sola().activo and "desactivado" in telegram.enviados[-1]
    assert escucha.offset == 5


def test_leer_actualizaciones_no_muestra_el_token_si_falla(telegram, capsys):  # noqa: F811
    import requests
    _, respuestas = telegram
    respuestas["getUpdates"] = requests.ConnectionError(f"https://x/bot{TOKEN}/getUpdates")
    assert AvisoTelegram(TOKEN, "42").leer_actualizaciones(None) is None
    assert TOKEN not in capsys.readouterr().out


# --- texto del aviso -------------------------------------------------------------------------
def test_leyenda_del_aviso_de_persona():
    assert (leyenda_persona("Persona en el patio", "Patio", "11/12/2026 21:05")
            == "🚨 Persona en el patio (cámara Patio) 11/12/2026 21:05")
    assert re.fullmatch(r"🚨 Persona en el patio \(cámara Patio\) \d\d/\d\d/\d{4} \d\d:\d\d",
                        leyenda_persona("Persona en el patio", "Patio"))


def test_avisador_manda_la_foto_con_la_leyenda_de_persona(telegram, tmp_path):  # noqa: F811
    llamadas, _ = telegram
    avisador = Avisador({"telegram": True, "windows": False}, AvisoTelegram(TOKEN, "42"),
                        tmp_path / "evidencias", "Patio")
    ruta = avisador.avisar("Persona en el patio", np.zeros((90, 160, 3), np.uint8), PERSONA)
    assert ruta.name.endswith("_persona.jpg")
    assert llamadas[0]["metodo"] == "sendPhoto"
    assert llamadas[0]["datos"]["caption"].startswith("🚨 Persona en el patio (cámara Patio) ")


# --- motor ----------------------------------------------------------------------------------
class DetectorFalso:
    """Devuelve las personas que se le pongan; cuenta cuántas pasadas del modelo hace."""
    confianza_minima = 0.35

    def __init__(self):
        self.personas, self.pasadas, self.minimos = [], 0, None

    def detectar(self, imagen):
        self.pasadas += 1
        return []

    def detectar_clases(self, imagen, minimos):
        self.pasadas += 1
        self.minimos = minimos
        return {15: [], 0: [p for p in self.personas if p.confianza >= minimos[0]]}


class Lector:
    def __init__(self, reloj):
        self.reloj, self.imagen = reloj, None

    def poner(self):
        self.imagen = np.zeros((ALTO, ANCHO, 3), np.uint8)
        self.momento = self.reloj()

    def ultima_imagen(self):
        return self.imagen, getattr(self, "momento", 0.0)


def armar_motor(tmp_path, parametros, personas=PATIO):
    reloj = [1000.0]
    detector = DetectorFalso()
    lector = Lector(lambda: reloj[0])
    avisos, fotos = [], []
    zonas = Zonas(patio=PATIO, porton=((0.2, 0.5), (0.8, 0.5)), signo_afuera=-1,
                  personas=personas)

    def dibujar(camara, imagen, personas):
        fotos.append(len(personas))
        return imagen

    camara = CamaraVigilada("patio", "Patio", lector, zonas,
                            MonitorGato(zonas, ParametrosSeguimiento()),
                            lambda texto, imagen, tipo: avisos.append((texto, tipo, imagen is not None)),
                            tmp_path / "estado.json", dibujar_personas=dibujar)
    motor = MotorVarias([camara], detector, 2, reloj=lambda: reloj[0],
                        registrar=lambda _t: None, casa_sola=parametros)

    def avanzar(segundos):
        for _ in range(int(segundos * 2)):
            lector.poner()
            motor.vuelta()
            reloj[0] += 0.5

    return motor, detector, avisos, fotos, avanzar


def test_motor_avisa_con_foto_y_una_sola_pasada_del_modelo(tmp_path):
    motor, detector, avisos, fotos, avanzar = armar_motor(tmp_path, ACTIVO)
    detector.personas = [persona(0.5, 0.8)]
    avanzar(5)
    assert avisos == [("Persona en el patio", PERSONA, True)] and fotos == [1]
    assert detector.pasadas == 10  # una por imagen: gatos y personas juntos
    assert detector.minimos == {15: 0.35, 0: 0.5}
    estado = leer_estado(tmp_path / "estado.json")
    assert estado.casa_sola and len(estado.personas) == 1


def test_motor_con_el_interruptor_apagado_no_busca_personas(tmp_path):
    motor, detector, avisos, _, avanzar = armar_motor(tmp_path, ParametrosPersonas(activo=False))
    detector.personas = [persona(0.5, 0.8, 0.99)]
    avanzar(5)
    assert avisos == [] and detector.minimos is None  # sólo gatos, como antes
    assert not leer_estado(tmp_path / "estado.json").casa_sola


def test_motor_toma_el_cambio_del_interruptor_sin_reiniciar(tmp_path):
    motor, detector, avisos, _, avanzar = armar_motor(tmp_path, ParametrosPersonas(activo=False))
    detector.personas = [persona(0.5, 0.8)]
    avanzar(3)
    motor.cambiar_casa_sola(ACTIVO)
    avanzar(3)
    assert [tipo for _, tipo, _ in avisos] == [PERSONA]
    motor.cambiar_casa_sola(ParametrosPersonas(activo=False, minutos_entre_avisos=0))
    avanzar(5)
    assert len(avisos) == 1


def test_motor_no_avisa_por_una_persona_fuera_de_la_zona(tmp_path):
    motor, detector, avisos, _, avanzar = armar_motor(tmp_path, ACTIVO)
    detector.personas = [persona(0.5, 0.4)]
    avanzar(10)
    assert avisos == []


def test_motor_sin_detectar_clases_sigue_andando(tmp_path):
    """Un detector viejo (sólo gatos) no rompe el motor aunque el modo esté prendido."""
    class SoloGatos:
        def detectar(self, imagen):
            return []

    motor, _, avisos, _, avanzar = armar_motor(tmp_path, ACTIVO)
    motor.detector = SoloGatos()
    avanzar(3)
    assert avisos == []


def test_sin_zona_de_personas_se_usa_la_del_patio(tmp_path):
    """Si la cámara ve la vereda, un peatón no tiene que disparar el aviso."""
    motor, detector, avisos, _, avanzar = armar_motor(tmp_path, ACTIVO, personas=[])
    detector.personas = [persona(0.5, 0.3)]      # en la vereda
    avanzar(5)
    assert avisos == []
    detector.personas = [persona(0.5, 0.8)]      # en el patio
    avanzar(3)
    assert [tipo for _, tipo, _ in avisos] == [PERSONA]


def test_toda_la_imagen_se_elige_a_proposito(tmp_path):
    motor, detector, avisos, _, avanzar = armar_motor(tmp_path, ACTIVO, personas=TODA_LA_IMAGEN)
    detector.personas = [persona(0.5, 0.3)]
    avanzar(3)
    assert [tipo for _, tipo, _ in avisos] == [PERSONA]


# --- borrado de fotos viejas -------------------------------------------------------------------
def test_borra_solo_las_fotos_de_evidencia_viejas(tmp_path):
    import os
    from vigilancia.alertas import borrar_evidencias_viejas
    ahora = 10_000_000.0
    vieja, nueva, otra = (tmp_path / "patio" / "vieja.jpg", tmp_path / "patio" / "nueva.jpg",
                          tmp_path / "patio" / "notas.txt")
    vieja.parent.mkdir()
    for archivo in (vieja, nueva, otra):
        archivo.write_bytes(b"x")
    os.utime(vieja, (ahora - 31 * 86400,) * 2)
    os.utime(otra, (ahora - 99 * 86400,) * 2)
    os.utime(nueva, (ahora - 29 * 86400,) * 2)
    assert borrar_evidencias_viejas(tmp_path, 0, ahora) == 0      # 0 = no borra nunca
    assert vieja.exists()
    assert borrar_evidencias_viejas(tmp_path, 30, ahora) == 1
    assert not vieja.exists() and nueva.exists() and otra.exists()
    assert borrar_evidencias_viejas(tmp_path / "no-existe", 30, ahora) == 0
