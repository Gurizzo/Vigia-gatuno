"""Aviso al llegar en auto: estado del riel, llegada de vehículos y su paso por el motor.

Escenas simuladas (sin modelo ni red): auto que llega, auto que pasa, gato en el riel y
cámara del riel caída.
"""

import numpy as np
import pytest

from vigilancia.configuracion import Almacen
from vigilancia.detector import Deteccion
from vigilancia.motor import CamaraVigilada, MotorVarias
from vigilancia.porton import (DUDA, GATO, LIBRE, LLEGADA, DetectorLlegada, ObservadorRiel,
                               ParametrosPorton, VigiaPorton, caja_de_zona, calidad_imagen,
                               texto_aviso)
from vigilancia.seguimiento import MonitorGato, ParametrosSeguimiento, Zonas
from tests.test_configuracion import llavero  # noqa: F401 - fixture

RIEL = [(0.50, 0.50), (0.95, 0.50), (0.95, 0.58), (0.50, 0.58)]
LLEGADA_ZONA = [(0.0, 0.05), (0.60, 0.05), (0.60, 0.45), (0.0, 0.45)]


# --- estado del riel ------------------------------------------------------------------------
def test_riel_libre_solo_despues_de_varias_imagenes_claras():
    riel = ObservadorRiel(ParametrosPorton())
    assert riel.estado(0)[0] == DUDA          # todavía no vio nada
    riel.registrar(1, [])
    riel.registrar(2, [])
    assert riel.estado(2)[0] == DUDA
    riel.registrar(3, [])
    assert riel.estado(3) == (LIBRE, "")


def test_gato_en_el_riel_y_se_recuerda_un_rato():
    riel = ObservadorRiel(ParametrosPorton(segundos_memoria_riel=20))
    for t in range(1, 5):
        riel.registrar(t, [])
    riel.registrar(5, [0.6])
    assert riel.estado(5)[0] == GATO
    for t in range(6, 20):                    # acostado, el detector a veces no lo ve
        riel.registrar(t, [])
    assert riel.estado(19)[0] == GATO
    for t in range(20, 30):
        riel.registrar(t, [])
    assert riel.estado(29)[0] == LIBRE


def test_sensibilidad_cambia_el_umbral_y_lo_dudoso_nunca_es_libre():
    alta = ObservadorRiel(ParametrosPorton(sensibilidad="alta"))     # 0,20
    baja = ObservadorRiel(ParametrosPorton(sensibilidad="baja"))     # 0,45
    for riel in (alta, baja):
        for t in range(1, 5):
            riel.registrar(t, [])
        riel.registrar(5, [0.3])
    assert alta.estado(5)[0] == GATO
    estado, motivo = baja.estado(5)
    assert estado == DUDA and "podría ser el gato" in motivo


def test_camara_del_riel_caida_o_imagen_vieja_es_duda():
    riel = ObservadorRiel(ParametrosPorton(segundos_riel_viejo=10))
    for t in range(1, 5):
        riel.registrar(t, [])
    assert riel.estado(5, camara_con_imagen=False) == (DUDA, "la cámara del riel no manda imagen")
    assert riel.estado(30)[0] == DUDA         # hace 26 s que no se analiza


def test_imagen_mala_es_duda():
    riel = ObservadorRiel(ParametrosPorton())
    for t in range(1, 5):
        riel.registrar(t, [], "la imagen del riel está muy oscura")
    assert riel.estado(5) == (DUDA, "la imagen del riel está muy oscura")


def test_calidad_de_imagen():
    p = ParametrosPorton()
    oscura = np.full((50, 80, 3), 10, np.uint8)
    lisa = np.full((50, 80, 3), 128, np.uint8)
    buena = np.random.default_rng(1).integers(40, 220, (50, 80, 3)).astype(np.uint8)
    assert "oscura" in calidad_imagen(oscura, p.brillo_minimo, p.contraste_minimo)
    assert "contraste" in calidad_imagen(lisa, p.brillo_minimo, p.contraste_minimo)
    assert calidad_imagen(buena, p.brillo_minimo, p.contraste_minimo) == ""


# --- llegada ---------------------------------------------------------------------------------
def auto_en(x, y=0.30, ancho=0.2, alto=0.12):
    return ("auto", (x - ancho / 2, y - alto / 2, x + ancho / 2, y + alto / 2))


def recorrer(detector, posiciones, desde=0.0, paso=0.5):
    """posiciones: lista de x (o None = no hay auto). Devuelve los momentos con aviso."""
    avisos = []
    for i, x in enumerate(posiciones):
        t = desde + i * paso
        if detector.actualizar(t, [] if x is None else [auto_en(x)]):
            avisos.append(t)
    return avisos


def test_auto_que_llega_y_se_queda_avisa_una_vez():
    detector = DetectorLlegada(LLEGADA_ZONA, ParametrosPorton(segundos_llegada=4))
    # entra frenando y queda parado frente al portón 20 s
    posiciones = [None, 0.05, 0.12, 0.18, 0.22, 0.25] + [0.26] * 40
    avisos = recorrer(detector, posiciones)
    assert len(avisos) == 1
    assert 4 <= avisos[0] <= 7


def test_auto_que_pasa_de_largo_no_avisa():
    detector = DetectorLlegada(LLEGADA_ZONA, ParametrosPorton(segundos_llegada=4))
    # cruza la zona entera (0 a 0,6) en 6 s, a velocidad constante
    posiciones = [None] + [i * 0.05 for i in range(13)] + [None] * 10
    assert recorrer(detector, posiciones) == []


def test_auto_que_pasa_despacio_tampoco_avisa():
    detector = DetectorLlegada(LLEGADA_ZONA, ParametrosPorton(segundos_llegada=4))
    posiciones = [None] + [i * 0.02 for i in range(31)] + [None] * 10   # 15 s, a paso de hombre
    assert recorrer(detector, posiciones) == []


def test_auto_que_se_acerca_de_frente_avisa():
    detector = DetectorLlegada(LLEGADA_ZONA, ParametrosPorton(segundos_llegada=4))
    detector.actualizar(-0.5, [])  # al arrancar no había nadie
    avisos = []
    for i in range(20):  # viene de frente: casi no se corre, pero se agranda
        tam = 0.08 + i * 0.01
        caja = (0.30 - tam / 2 + i * 0.005, 0.30 - tam / 2, 0.30 + tam / 2 + i * 0.005, 0.30 + tam / 2)
        if detector.actualizar(i * 0.5, [("auto", caja)]):
            avisos.append(i * 0.5)
    assert len(avisos) == 1


def test_auto_que_ya_estaba_al_arrancar_no_avisa():
    detector = DetectorLlegada(LLEGADA_ZONA, ParametrosPorton(segundos_llegada=4))
    assert recorrer(detector, [0.3] * 40) == []


def test_no_repite_antes_de_los_minutos_elegidos():
    detector = DetectorLlegada(LLEGADA_ZONA, ParametrosPorton(segundos_llegada=4,
                                                              minutos_entre_avisos=5))
    llega = [None, 0.1, 0.2, 0.25] + [0.26] * 20 + [None] * 10
    assert len(recorrer(detector, llega, desde=0)) == 1
    assert recorrer(detector, llega, desde=60) == []         # al minuto: el mismo auto u otro
    assert len(recorrer(detector, llega, desde=400)) == 1    # pasados los 5 min, sí


def test_auto_fuera_de_la_zona_no_cuenta():
    detector = DetectorLlegada(LLEGADA_ZONA, ParametrosPorton(segundos_llegada=4))
    estacionado_en_el_patio = ("auto", (0.0, 0.6, 0.3, 0.95))
    for i in range(40):
        assert detector.actualizar(i * 0.5, [estacionado_en_el_patio]) is None


def test_textos_del_aviso():
    assert texto_aviso("auto", LIBRE) == "🚗 Llegó un auto — ✅ el riel está libre"
    assert texto_aviso("auto", GATO) == "🚗 Llegó un auto — ⚠️ ¡el gato está sobre el riel!"
    assert texto_aviso("camion", DUDA, "la cámara del riel no manda imagen") == (
        "🚗 Llegó un camión — ❓ no puedo confirmar si el riel está libre "
        "(la cámara del riel no manda imagen)")
    assert texto_aviso("moto", LIBRE).startswith("🏍️ Llegó una moto")


def test_caja_de_zona_con_margen_y_dentro_de_la_imagen():
    x1, y1, x2, y2 = caja_de_zona(RIEL, 2304, 1296)
    assert 0 <= x1 < 0.50 * 2304 and 0.95 * 2304 < x2 <= 2304
    assert y1 < 0.50 * 1296 and y2 > 0.58 * 1296


# --- configuración ---------------------------------------------------------------------------
def test_zonas_con_riel_y_llegada_se_guardan_y_las_viejas_siguen_andando(tmp_path, llavero):
    almacen = Almacen(tmp_path, usar_env=False)
    vieja = Zonas(patio=[(0, 0.5), (1, 0.5), (1, 1)], porton=((0, 0.5), (1, 0.5)), signo_afuera=1)
    almacen.guardar_zonas("cam", vieja)
    assert "riel" not in almacen.archivo_zonas("cam").read_text(encoding="utf-8")
    assert almacen.cargar_zonas("cam").riel == []
    nueva = Zonas(vieja.patio, vieja.porton, 1, riel=RIEL, llegada=LLEGADA_ZONA)
    almacen.guardar_zonas("cam", nueva)
    cargada = almacen.cargar_zonas("cam")
    assert cargada.riel == RIEL and cargada.llegada == LLEGADA_ZONA


def test_ajustes_del_porton_se_guardan(tmp_path, llavero):
    almacen = Almacen(tmp_path, usar_env=False)
    assert almacen.porton().activo is False
    almacen.guardar_porton(ParametrosPorton(activo=True, camara_riel="a", camara_llegada="b",
                                            segundos_llegada=6, sensibilidad="alta",
                                            minutos_entre_avisos=10))
    p = almacen.porton()
    assert (p.activo, p.camara_riel, p.camara_llegada, p.segundos_llegada, p.sensibilidad,
            p.minutos_entre_avisos) == (True, "a", "b", 6, "alta", 10)
    assert ParametrosPorton.desde_dict({"activo": True, "desconocido": 1}).activo


# --- en el motor -----------------------------------------------------------------------------
class Reloj:
    def __init__(self):
        self.ahora = 1000.0

    def __call__(self):
        return self.ahora


class Escena:
    """Lectores y detector simulados. Cada imagen lleva: gato en el riel (confianza o None) y
    posición x del auto en la calle (o None). El detector «ve» eso, en la imagen o en el recorte."""

    def __init__(self, reloj):
        self.reloj = reloj
        self.datos = {}

    def lector(self):
        escena = self

        class Lector:
            imagen, momento = None, 0.0

            def poner(self, gato=None, auto=None):
                self.imagen = np.random.default_rng(len(escena.datos)).integers(
                    40, 220, (100, 200, 3)).astype(np.uint8)
                escena.datos[id(self.imagen)] = (gato, auto)
                self.momento = escena.reloj()

            def cortar(self):
                self.imagen = None

            def ultima_imagen(self):
                return self.imagen, self.momento

        return Lector()

    def detectar(self, imagen):
        return []

    def detectar_clases(self, imagen, minimos):
        base = imagen.base if imagen.base is not None else imagen
        gato, auto = self.datos.get(id(base), self.datos.get(id(imagen), (None, None)))
        resultado = {clase: [] for clase in minimos}
        recorte = imagen.shape[:2] != (100, 200)
        if recorte and gato is not None and 15 in minimos and gato >= minimos[15]:
            alto, ancho = imagen.shape[:2]
            resultado[15] = [Deteccion(ancho * 0.4, alto * 0.3, ancho * 0.6, alto * 0.7, gato)]
        if not recorte and auto is not None and 2 in minimos:
            x = auto * 200
            resultado[2] = [Deteccion(x - 20, 10, x + 20, 40, 0.9, 2)]
        return resultado


ZONAS_CAMARA = Zonas(patio=[(0.0, 0.6), (1.0, 0.6), (1.0, 1.0), (0.0, 1.0)],
                     porton=((0.5, 0.6), (0.95, 0.6)), signo_afuera=-1,
                     riel=RIEL, llegada=LLEGADA_ZONA)


def armar(camara_riel="patio", foto_llegada="entera"):
    reloj = Reloj()
    escena = Escena(reloj)
    avisos = []
    parametros = ParametrosPorton(activo=True, camara_riel=camara_riel, camara_llegada="patio",
                                  segundos_llegada=4, foto_llegada=foto_llegada)
    camaras = []
    for nombre in ("patio", "costado"):
        camaras.append(CamaraVigilada(
            nombre, nombre, escena.lector(), ZONAS_CAMARA,
            MonitorGato(ZONAS_CAMARA, ParametrosSeguimiento()),
            lambda texto, imagen, tipo, n=nombre: avisos.append((n, texto, tipo, imagen))))
    porton = VigiaPorton(parametros, RIEL, LLEGADA_ZONA)
    motor = MotorVarias(camaras, escena, 2, reloj=reloj, registrar=lambda _t: None, porton=porton)
    return motor, reloj, avisos, {c.id: c.lector for c in camaras}


def correr(motor, reloj, lectores, segundos, gato=None, auto=None, costado_cortado=False):
    """Avanza de a 0,5 s; `auto` puede ser una función del tiempo transcurrido."""
    inicio = reloj.ahora
    while reloj.ahora - inicio < segundos:
        x = auto(reloj.ahora - inicio) if callable(auto) else auto
        lectores["patio"].poner(gato=gato, auto=x)
        if costado_cortado:
            lectores["costado"].cortar()
        else:
            lectores["costado"].poner(gato=gato)
        motor.vuelta()
        motor.vuelta()
        reloj.ahora += 0.5


def llega(t):
    return None if t < 1 else min(0.25, 0.05 + (t - 1) * 0.05)


def test_motor_avisa_gato_en_el_riel_cuando_llega_un_auto():
    motor, reloj, avisos, lectores = armar(foto_llegada="riel")
    correr(motor, reloj, lectores, 5)                       # riel vacío, sin autos
    correr(motor, reloj, lectores, 15, gato=0.5, auto=llega)
    llegadas = [a for a in avisos if a[2] == LLEGADA]
    assert len(llegadas) == 1
    camara, texto, _tipo, foto = llegadas[0]
    assert camara == "patio" and "¡el gato está sobre el riel!" in texto
    assert foto is not None and foto.shape[0] < 100           # con «riel», la foto es el recorte


def test_motor_avisa_riel_libre_y_no_avisa_auto_que_pasa():
    motor, reloj, avisos, lectores = armar()
    correr(motor, reloj, lectores, 5)
    correr(motor, reloj, lectores, 8, auto=lambda t: None if t < 1 else (t - 1) * 0.1)  # pasa
    assert [a for a in avisos if a[2] == LLEGADA] == []
    correr(motor, reloj, lectores, 5)
    correr(motor, reloj, lectores, 15, auto=llega)
    textos = [a[1] for a in avisos if a[2] == LLEGADA]
    assert textos == ["🚗 Llegó un auto — ✅ el riel está libre"]


def test_motor_con_gato_dudoso_no_dice_libre():
    motor, reloj, avisos, lectores = armar()
    correr(motor, reloj, lectores, 5)
    correr(motor, reloj, lectores, 15, gato=0.2, auto=llega)   # 0,2 < 0,30 (sensibilidad media)
    textos = [a[1] for a in avisos if a[2] == LLEGADA]
    assert len(textos) == 1 and "no puedo confirmar" in textos[0] and "libre" in textos[0]
    assert "✅" not in textos[0]


def test_foto_entera_es_la_imagen_de_la_llegada_y_es_el_predeterminado():
    motor, reloj, avisos, lectores = armar()
    correr(motor, reloj, lectores, 5)
    correr(motor, reloj, lectores, 15, gato=0.5, auto=llega)
    foto = next(a for a in avisos if a[2] == LLEGADA)[3]
    assert foto is not None and foto.shape == (100, 200, 3)   # la imagen entera de la llegada
    assert ParametrosPorton.desde_dict({}).foto_llegada == "entera"
    assert ParametrosPorton.desde_dict({"foto_llegada": "otra"}).foto_llegada == "entera"


def test_motor_con_la_camara_del_riel_caida_no_dice_libre():
    motor, reloj, avisos, lectores = armar(camara_riel="costado", foto_llegada="riel")
    correr(motor, reloj, lectores, 5)
    correr(motor, reloj, lectores, 15, auto=llega, costado_cortado=True)
    llegadas = [a for a in avisos if a[2] == LLEGADA]
    assert len(llegadas) == 1
    _camara, texto, _tipo, foto = llegadas[0]
    assert "❓ no puedo confirmar" in texto and "no manda imagen" in texto
    # Con «riel» y sin riel, sin foto: la imagen de la llegada puede mostrar la calle (privacidad).
    assert foto is None


def test_motor_publica_el_estado_del_riel():
    motor, reloj, _avisos, lectores = armar()
    correr(motor, reloj, lectores, 5)
    assert motor.camaras[0].estado.riel == LIBRE
    correr(motor, reloj, lectores, 2, gato=0.8)
    assert motor.camaras[0].estado.riel == GATO


def test_sin_porton_el_motor_no_cambia():
    motor, reloj, avisos, lectores = armar()
    motor.porton = None
    correr(motor, reloj, lectores, 15, gato=0.8, auto=llega)
    assert [a for a in avisos if a[2] == LLEGADA] == []


@pytest.mark.parametrize("sensibilidad", ["baja", "media", "alta"])
def test_sensibilidades_conocidas(sensibilidad):
    assert 0.12 < ParametrosPorton(sensibilidad=sensibilidad).confianza_riel < 0.5
