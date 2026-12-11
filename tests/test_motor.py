"""Motor de varias cámaras con cámaras, detector y reloj simulados (sin modelo ni red)."""

import numpy as np
import pytest

from vigilancia.camara import ESPERA_MAXIMA, siguiente_espera
from vigilancia.configuracion import Almacen, Camara, camaras_a_vigilar
from vigilancia.detector import Deteccion
from vigilancia.estado import leer_estado
from vigilancia.motor import CAMARA_CAIDA, CAMARA_VOLVIO, CamaraVigilada, MotorVarias
from tests.test_configuracion import llavero  # noqa: F401 - fixture
from vigilancia.seguimiento import AUSENTE, CRUZO_PORTON, MonitorGato, ParametrosSeguimiento, Zonas

ZONAS = Zonas(patio=[(0.02, 0.55), (0.98, 0.55), (0.98, 0.98), (0.02, 0.98)],
              porton=((0.55, 0.55), (0.95, 0.55)), signo_afuera=-1)
ADENTRO, AFUERA = (0.75, 0.75), (0.78, 0.40)


class Reloj:
    def __init__(self):
        self.ahora = 1000.0

    def __call__(self):
        return self.ahora


class Escena:
    """Cámaras y detector simulados: el detector «ve» el punto que se le puso a cada imagen."""

    def __init__(self, reloj):
        self.reloj = reloj
        self.puntos = {}       # id(imagen) -> punto del gato o None
        self.llamadas = []     # qué cámara analizó el detector, en orden
        self.lectores = {}

    def lector(self, nombre):
        escena = self

        class Lector:
            def __init__(self):
                self.imagen, self.momento = None, 0.0

            def poner(self, punto):
                self.imagen = np.zeros((100, 100, 3), np.uint8)
                escena.puntos[id(self.imagen)] = (nombre, punto)
                self.momento = escena.reloj()

            def cortar(self):
                self.imagen = None

            def ultima_imagen(self):
                return self.imagen, self.momento

        self.lectores[nombre] = Lector()
        return self.lectores[nombre]

    def detectar(self, imagen):
        nombre, punto = self.puntos[id(imagen)]
        self.llamadas.append(nombre)
        if punto is None:
            return []
        x, y = punto[0] * 100, punto[1] * 100
        return [Deteccion(x - 5, y - 10, x + 5, y, 0.9)]


def armar(tmp_path, nombres=("patio", "fondo"), minutos_caida=5.0, ips=3):
    reloj = Reloj()
    escena = Escena(reloj)
    avisos = []
    parametros = ParametrosSeguimiento(segundos_ausencia=60, confirmaciones=2,
                                       espera_entre_alertas=120)
    camaras = []
    for nombre in nombres:
        camaras.append(CamaraVigilada(
            nombre, f"Cámara {nombre}", escena.lector(nombre), ZONAS, MonitorGato(ZONAS, parametros),
            (lambda texto, imagen, tipo, n=nombre: avisos.append((n, tipo, imagen is not None))),
            tmp_path / "estado" / f"{nombre}.json"))
    motor = MotorVarias(camaras, escena, ips, minutos_aviso_caida=minutos_caida, reloj=reloj,
                        registrar=lambda _texto: None)
    return motor, escena, reloj, avisos


def avanzar(motor, escena, reloj, segundos, puntos, paso=0.1):
    """Simula `segundos` de video: cada cámara manda una imagen por paso."""
    fin = reloj.ahora + segundos
    while reloj.ahora < fin:
        for nombre, punto in puntos.items():
            if punto != "cortada":
                escena.lectores[nombre].poner(punto)
            else:
                escena.lectores[nombre].cortar()
        while motor.vuelta():
            pass
        reloj.ahora += paso


def test_un_solo_detector_analiza_todas_las_camaras_por_turnos(tmp_path):
    motor, escena, reloj, _ = armar(tmp_path, ("a", "b", "c", "d"), ips=2)
    avanzar(motor, escena, reloj, 10, {n: ADENTRO for n in "abcd"})
    cuentas = {n: escena.llamadas.count(n) for n in "abcd"}
    # 2 imágenes por segundo de cada cámara durante 10 s, todas por igual
    assert all(19 <= c <= 21 for c in cuentas.values()), cuentas


def test_el_cruce_se_avisa_solo_en_su_camara(tmp_path):
    motor, escena, reloj, avisos = armar(tmp_path)
    avanzar(motor, escena, reloj, 3, {"patio": ADENTRO, "fondo": ADENTRO})
    avanzar(motor, escena, reloj, 3, {"patio": ADENTRO, "fondo": AFUERA})
    assert avisos == [("fondo", CRUZO_PORTON, True)]
    patio, fondo = (leer_estado(c.archivo_estado) for c in motor.camaras)
    assert patio.lado == "adentro" and patio.ultimo_aviso == ""
    assert fondo.lado == "afuera" and "portón" in fondo.ultimo_aviso


def test_una_camara_caida_no_frena_a_las_demas_y_avisa_una_vez(tmp_path):
    motor, escena, reloj, avisos = armar(tmp_path, minutos_caida=2)
    avanzar(motor, escena, reloj, 5, {"patio": ADENTRO, "fondo": ADENTRO})
    antes = escena.llamadas.count("patio")
    avanzar(motor, escena, reloj, 400, {"patio": ADENTRO, "fondo": "cortada"}, paso=0.5)
    assert escena.llamadas.count("patio") > antes + 500  # el patio siguió a su ritmo
    assert avisos == [("fondo", CAMARA_CAIDA, False)]      # una sola vez, sin foto
    estado_fondo = leer_estado(motor.camaras[1].archivo_estado)
    assert estado_fondo.conectada is False and estado_fondo.vigente(reloj.ahora)

    avanzar(motor, escena, reloj, 5, {"patio": ADENTRO, "fondo": ADENTRO})
    assert avisos[1:] == [("fondo", CAMARA_VOLVIO, False)]
    # los 400 s sin imagen no cuentan como «no se ve al gato»
    assert all(tipo != AUSENTE for _, tipo, _ in avisos)
    assert leer_estado(motor.camaras[1].archivo_estado).conectada


def test_caida_corta_no_avisa(tmp_path):
    motor, escena, reloj, avisos = armar(tmp_path)
    avanzar(motor, escena, reloj, 3, {"patio": ADENTRO, "fondo": ADENTRO})
    avanzar(motor, escena, reloj, 60, {"patio": ADENTRO, "fondo": "cortada"}, paso=0.5)
    avanzar(motor, escena, reloj, 3, {"patio": ADENTRO, "fondo": ADENTRO})
    assert avisos == []


def test_imagen_congelada_cuenta_como_caida(tmp_path):
    motor, escena, reloj, avisos = armar(tmp_path, ("patio",), minutos_caida=1)
    avanzar(motor, escena, reloj, 3, {"patio": ADENTRO})
    reloj.ahora += 70  # la cámara deja de mandar imágenes nuevas, sin cortar la conexión
    motor.vuelta()
    reloj.ahora += 1
    motor.vuelta()
    assert avisos == [("patio", CAMARA_CAIDA, False)]


def test_borrar_estados(tmp_path):
    motor, escena, reloj, _ = armar(tmp_path)
    avanzar(motor, escena, reloj, 1, {"patio": ADENTRO, "fondo": ADENTRO})
    assert all(c.archivo_estado.exists() for c in motor.camaras)
    motor.borrar_estados()
    assert not any(c.archivo_estado.exists() for c in motor.camaras)


def test_sin_camaras_no_arranca():
    with pytest.raises(ValueError):
        MotorVarias([], object(), 3)


def test_espera_creciente_entre_reintentos():
    esperas = [1.0]
    for _ in range(8):
        esperas.append(siguiente_espera(esperas[-1]))
    assert esperas[:7] == [1, 2, 4, 8, 16, 32, ESPERA_MAXIMA]
    assert esperas[-1] == ESPERA_MAXIMA


# --- qué cámaras se vigilan -------------------------------------------------------------
@pytest.fixture
def almacen(tmp_path, llavero):
    return Almacen(tmp_path, usar_env=False)


def camara(id_camara, **cambios):
    return Camara(id=id_camara, nombre=f"Cámara {id_camara}", ip="192.0.2.10", **cambios)


def test_vigila_todas_las_marcadas_con_zonas(almacen):
    for id_camara, vigilar in (("patio", True), ("fondo", True), ("garage", False), ("calle", True)):
        almacen.guardar_camara(camara(id_camara, vigilar=vigilar), "")
        if id_camara != "calle":
            almacen.guardar_zonas(id_camara, ZONAS)
    omitidas = []
    elegidas = camaras_a_vigilar(almacen, avisar=omitidas.append)
    assert [c.id for c in elegidas] == ["patio", "fondo"]
    assert len(omitidas) == 1 and "calle" in omitidas[0].lower()
    # --camara elige una sola, aunque no esté marcada
    assert [c.id for c in camaras_a_vigilar(almacen, "garage")] == ["garage"]


def test_ninguna_para_vigilar(almacen):
    almacen.guardar_camara(camara("patio", vigilar=False), "")
    with pytest.raises(SystemExit):
        camaras_a_vigilar(almacen)


def test_vigilar_se_guarda_y_por_defecto_es_si(almacen):
    almacen.guardar_camara(camara("patio", vigilar=False), "")
    assert almacen.obtener("patio").vigilar is False
    # un camaras.yaml de la versión 1.0 no tiene el campo: se vigila
    almacen._archivo_camaras.write_text(
        "camaras:\n- id: vieja\n  nombre: Vieja\n  ip: 192.0.2.11\n", encoding="utf-8")
    assert almacen.obtener("vieja").vigilar is True
