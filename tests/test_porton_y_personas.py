"""El aviso de llegada (portón) junto con el modo casa sola y la alarma de personas.

1. Una carpeta de datos armada como la deja la rama `feat/porton-riel` (cámaras, zonas del
   portón y ajustes del aviso de llegada) carga igual con este código y no se pierde nada al
   guardar los ajustes nuevos.
2. En la cámara de llegada, con la alarma de personas prendida, una sola pasada del modelo da
   gatos, personas y vehículos, y los dos avisos funcionan a la vez.

Datos inventados (IPs de documentación); keyring en memoria y carpeta temporal.
"""

from __future__ import annotations

import numpy as np

from vigilancia.__main__ import preparar_porton
from vigilancia.configuracion import Almacen
from vigilancia.detector import Deteccion
from vigilancia.motor import CamaraVigilada
from vigilancia.personas import CLASE_PERSONA, PERSONA, ParametrosPersonas
from vigilancia.porton import LLEGADA, ParametrosPorton
from vigilancia.seguimiento import Zonas
from tests.test_configuracion import llavero  # noqa: F401 - fixture
from tests.test_porton import Escena, armar, correr, llega

# --- 1. carpeta de datos de feat/porton-riel ----------------------------------------------------
# Así escribe esa rama los archivos (Almacen._escribir_camaras, guardar_zonas, guardar_porton,
# guardar_chat_telegram y guardar_ventana_visor): sin las claves de la casa sola.
CAMARAS_PORTON_RIEL = """\
# Cámaras de Vigilancia. Las claves NO están acá: están en el Administrador de credenciales de Windows.
camaras:
- id: patio
  nombre: Patio
  ip: 192.0.2.10
  puerto: 554
  usuario: admin
  ruta: /user={usuario}&password={clave}&channel=1&stream=0.sdp?
  transporte: tcp
  vigilar: true
- id: calle
  nombre: Calle
  ip: 192.0.2.11
  puerto: 554
  usuario: admin
  ruta: /user={usuario}&password={clave}&channel=1&stream=0.sdp?
  transporte: tcp
  vigilar: true
"""

ZONAS_PATIO = """\
# Zonas dibujadas con la herramienta de zonas (coordenadas 0-1)
zonas:
  patio:
  - [0.0, 0.6]
  - [1.0, 0.6]
  - [1.0, 1.0]
  - [0.0, 1.0]
  porton:
  - [0.5, 0.6]
  - [0.95, 0.6]
  signo_afuera: -1
  riel:
  - [0.5, 0.55]
  - [0.95, 0.55]
  - [0.95, 0.65]
  - [0.5, 0.65]
"""

ZONAS_CALLE = """\
# Zonas dibujadas con la herramienta de zonas (coordenadas 0-1)
zonas:
  patio:
  - [0.0, 0.5]
  - [1.0, 0.5]
  - [1.0, 1.0]
  - [0.0, 1.0]
  porton:
  - [0.1, 0.5]
  - [0.9, 0.5]
  signo_afuera: -1
  llegada:
  - [0.0, 0.0]
  - [1.0, 0.0]
  - [1.0, 0.45]
  - [0.0, 0.45]
"""

AJUSTES_PORTON_RIEL = """\
porton:
  activo: true
  camara_llegada: calle
  camara_riel: patio
  minutos_entre_avisos: 5.0
  segundos_llegada: 6.0
  sensibilidad: alta
telegram_chat_id: '123456789'
ventana_visor: [10, 20, 800, 450]
"""


def carpeta_porton_riel(tmp_path) -> Almacen:
    (tmp_path / "zonas").mkdir()
    (tmp_path / "camaras.yaml").write_text(CAMARAS_PORTON_RIEL, encoding="utf-8")
    (tmp_path / "zonas" / "patio.yaml").write_text(ZONAS_PATIO, encoding="utf-8")
    (tmp_path / "zonas" / "calle.yaml").write_text(ZONAS_CALLE, encoding="utf-8")
    (tmp_path / "ajustes.yaml").write_text(AJUSTES_PORTON_RIEL, encoding="utf-8")
    return Almacen(tmp_path, usar_env=False)


def comprobar_porton(almacen: Almacen) -> None:
    p = almacen.porton()
    assert (p.activo, p.camara_riel, p.camara_llegada, p.segundos_llegada, p.sensibilidad,
            p.minutos_entre_avisos) == (True, "patio", "calle", 6.0, "alta", 5.0)
    assert len(almacen.cargar_zonas("patio").riel) == 4
    assert len(almacen.cargar_zonas("calle").llegada) == 4
    assert almacen.chat_telegram() == "123456789"


def test_carpeta_de_feat_porton_riel_carga_con_todo(tmp_path, llavero):
    almacen = carpeta_porton_riel(tmp_path)
    camaras = almacen.listar()
    assert [(c.id, c.nombre, c.ip, c.vigilar) for c in camaras] == [
        ("patio", "Patio", "192.0.2.10", True), ("calle", "Calle", "192.0.2.11", True)]
    comprobar_porton(almacen)
    patio = almacen.cargar_zonas("patio")
    assert patio.riel[0] == (0.5, 0.55) and patio.llegada == []
    assert patio.zona_personas == patio.patio   # sin zona de personas: la del patio
    assert almacen.cargar_zonas("calle").riel == []
    # La casa sola arranca apagada y en todas las cámaras.
    casa = almacen.casa_sola()
    assert casa.activo is False and casa.vigila("patio") is False
    assert casa.camaras_sin_alarma == []


def test_carpeta_de_feat_porton_riel_arma_el_aviso_de_llegada(tmp_path, llavero):
    almacen = carpeta_porton_riel(tmp_path)
    vigiladas = [CamaraVigilada(c.id, c.nombre, None, almacen.cargar_zonas(c.id), None,
                                lambda *_: None) for c in almacen.listar()]
    porton = preparar_porton(almacen.porton(), almacen, vigiladas)
    assert porton is not None
    assert porton.parametros.camara_riel == "patio"
    assert porton.parametros.camara_llegada == "calle"


def test_ajustes_nuevos_no_pisan_los_del_porton_ni_al_reves(tmp_path, llavero):
    almacen = carpeta_porton_riel(tmp_path)
    almacen.guardar_casa_sola(ParametrosPersonas(activo=True, camaras_sin_alarma=["calle"]))
    almacen.cambiar_casa_sola(False)
    comprobar_porton(almacen)
    p = almacen.porton()
    p.minutos_entre_avisos = 7
    almacen.guardar_porton(p)
    casa = almacen.casa_sola()
    assert casa.activo is False and casa.camaras_sin_alarma == ["calle"]
    assert almacen.porton().minutos_entre_avisos == 7


def test_zona_de_personas_no_borra_las_del_porton(tmp_path, llavero):
    almacen = carpeta_porton_riel(tmp_path)
    zonas = almacen.cargar_zonas("patio")
    zonas.personas = [(0.1, 0.7), (0.9, 0.7), (0.9, 1.0)]
    almacen.guardar_zonas("patio", zonas)
    cargada = almacen.cargar_zonas("patio")
    assert cargada.personas == zonas.personas
    assert cargada.riel == zonas.riel and len(cargada.riel) == 4
    # Y al revés: el riel nuevo conserva la zona de personas.
    cargada.riel = [(0.4, 0.5), (0.9, 0.5), (0.9, 0.7)]
    almacen.guardar_zonas("patio", cargada)
    final = almacen.cargar_zonas("patio")
    assert final.personas == zonas.personas and len(final.riel) == 3


def test_zonas_sin_porton_ni_personas_siguen_andando(tmp_path, llavero):
    almacen = Almacen(tmp_path, usar_env=False)
    almacen.guardar_zonas("cam", Zonas(patio=[(0, 0.5), (1, 0.5), (1, 1)],
                                       porton=((0, 0.5), (1, 0.5)), signo_afuera=1))
    texto = almacen.archivo_zonas("cam").read_text(encoding="utf-8")
    assert "riel" not in texto and "llegada" not in texto and "personas" not in texto
    zonas = almacen.cargar_zonas("cam")
    assert zonas.riel == zonas.llegada == zonas.personas == []


# --- 2. una sola pasada del modelo en el motor ---------------------------------------------------
class EscenaConPersona(Escena):
    """La escena del portón, más una persona en el patio de la cámara de llegada. Anota qué
    clases se pidieron en cada imagen entera (las pasadas sobre el recorte del riel no cuentan)."""

    def __init__(self, reloj):
        super().__init__(reloj)
        self.persona = False
        self.pedidos: list[tuple[int, ...]] = []

    def detectar_clases(self, imagen, minimos):
        resultado = super().detectar_clases(imagen, minimos)
        if imagen.shape[:2] == (100, 200):
            self.pedidos.append(tuple(sorted(minimos)))
            if self.persona and CLASE_PERSONA in minimos:
                resultado[CLASE_PERSONA] = [Deteccion(90, 60, 110, 95, 0.9, CLASE_PERSONA)]
        return resultado


def armar_con_personas(casa_sola: ParametrosPersonas):
    motor, reloj, avisos, lectores = armar()
    escena = EscenaConPersona(reloj)
    # Los lectores de armar() anotan en su escena: se pasa esa memoria a la nueva.
    escena.datos = motor.detector.datos
    motor.detector = escena
    motor.cambiar_casa_sola(casa_sola)
    return motor, reloj, avisos, lectores, escena


def test_una_sola_pasada_con_gato_persona_y_vehiculos(tmp_path):
    motor, reloj, avisos, lectores, escena = armar_con_personas(ParametrosPersonas(activo=True))
    correr(motor, reloj, lectores, 2)
    # Cámara de llegada («patio»): gatos, personas y vehículos juntos; la otra, gatos y personas.
    assert (0, 2, 3, 5, 7, 15) in escena.pedidos
    assert (0, 15) in escena.pedidos
    assert all(p in ((0, 2, 3, 5, 7, 15), (0, 15)) for p in escena.pedidos)


def test_sin_alarma_la_camara_de_llegada_no_pide_personas(tmp_path):
    motor, reloj, avisos, lectores, escena = armar_con_personas(ParametrosPersonas(activo=False))
    correr(motor, reloj, lectores, 2)
    assert set(escena.pedidos) == {(2, 3, 5, 7, 15)}   # la otra cámara usa detectar()


def test_aviso_de_llegada_y_de_persona_a_la_vez(tmp_path):
    motor, reloj, avisos, lectores, escena = armar_con_personas(
        ParametrosPersonas(activo=True, cuadros_seguidos=2, movimiento_minimo=0))
    correr(motor, reloj, lectores, 5)                         # riel vacío, sin autos
    escena.persona = True
    correr(motor, reloj, lectores, 15, gato=0.5, auto=llega)
    llegadas = [a for a in avisos if a[2] == LLEGADA]
    personas = [a for a in avisos if a[2] == PERSONA]
    assert len(llegadas) == 1 and "¡el gato está sobre el riel!" in llegadas[0][1]
    # La persona simulada aparece en las dos cámaras: un aviso en cada una.
    assert sorted(a[0] for a in personas) == ["costado", "patio"]
    assert all(isinstance(a[3], np.ndarray) for a in personas)


def test_alarma_apagada_en_la_camara_de_llegada_sigue_avisando_la_llegada(tmp_path):
    motor, reloj, avisos, lectores, escena = armar_con_personas(
        ParametrosPersonas(activo=True, camaras_sin_alarma=["patio"], movimiento_minimo=0))
    correr(motor, reloj, lectores, 5)
    escena.persona = True
    correr(motor, reloj, lectores, 15, gato=0.5, auto=llega)
    assert len([a for a in avisos if a[2] == LLEGADA]) == 1
    # Sólo avisa la cámara con la alarma prendida («costado»).
    assert [a[0] for a in avisos if a[2] == PERSONA] == ["costado"]
    assert (2, 3, 5, 7, 15) in escena.pedidos              # en «patio», sin personas


# --- 3. privacidad: sin imagen del riel, el aviso de llegada va sin foto -------------------------
def test_aviso_de_llegada_sin_riel_no_manda_ni_guarda_la_foto_de_la_calle(tmp_path, monkeypatch):
    from vigilancia import alertas
    from vigilancia.alertas import Avisador, AvisoTelegram
    llamadas = []

    class Respuesta:
        ok, status_code = True, 200

        def json(self):
            return {"ok": True}

    def post(url, data=None, files=None, timeout=None):
        llamadas.append((url.rsplit("/", 1)[-1], files))
        return Respuesta()

    monkeypatch.setattr(alertas.requests, "post", post)
    motor, reloj, avisos, lectores = armar(camara_riel="costado", foto_llegada="riel")
    carpeta = tmp_path / "evidencias"
    avisador = Avisador({"telegram": True, "windows": False}, AvisoTelegram("1:x", "42"), carpeta,
                        "Calle")
    reales = []
    for camara in motor.camaras:
        anterior = camara.avisar

        def avisar(texto, imagen, tipo, anterior=anterior):
            anterior(texto, imagen, tipo)
            if tipo == LLEGADA:
                reales.append(avisador.avisar(texto, imagen, tipo))
        camara.avisar = avisar
    correr(motor, reloj, lectores, 5)
    correr(motor, reloj, lectores, 15, auto=llega, costado_cortado=True)
    assert len(reales) == 1 and reales[0] is None           # sin foto de evidencia
    assert not carpeta.exists() or not any(carpeta.iterdir())
    assert [m for m, _ in llamadas] == ["sendMessage"]      # sólo texto a Telegram


# --- 4. ajustes.yaml: escrituras atómicas y nunca sobre un archivo roto ----------------------------
def test_todas_las_escrituras_de_ajustes_conservan_las_demas_secciones(tmp_path, llavero):
    almacen = carpeta_porton_riel(tmp_path)
    almacen.guardar_casa_sola(ParametrosPersonas(activo=True))
    almacen.guardar_telegram("987", None)
    almacen.guardar_ventana_visor((1, 2, 300, 200))
    comprobar = almacen.porton()
    assert comprobar.camara_riel == "patio" and almacen.casa_sola().activo
    assert almacen.chat_telegram() == "987" and almacen.ventana_visor() == (1, 2, 300, 200)
    assert not list(tmp_path.glob("ajustes.yaml.*.tmp"))  # no quedan temporales


def test_codigo_sin_escrituras_directas_de_ajustes():
    """Todas pasan por _escribir_ajustes (archivo .tmp + os.replace)."""
    from pathlib import Path
    texto = (Path(__file__).parents[1] / "vigilancia" / "configuracion.py").read_text(encoding="utf-8")
    assert 'open(self._archivo_ajustes, "w"' not in texto


ROTO = "porton:\n  activo: true\n  camara_riel: [patio\n"   # YAML a medio escribir


def test_archivo_de_ajustes_roto_no_se_pisa(tmp_path, llavero, monkeypatch):
    import pytest
    from vigilancia import configuracion
    from vigilancia.configuracion import AjustesIlegibles
    monkeypatch.setattr(configuracion.time, "sleep", lambda _s: None)
    almacen = carpeta_porton_riel(tmp_path)
    archivo = tmp_path / "ajustes.yaml"
    archivo.write_text(ROTO, encoding="utf-8")
    # Leer no rompe: valores por defecto.
    assert almacen.porton().activo is False and almacen.casa_sola().activo is False
    for guardar in (lambda: almacen.guardar_porton(ParametrosPorton(activo=True)),
                    lambda: almacen.guardar_casa_sola(ParametrosPersonas(activo=True)),
                    lambda: almacen.cambiar_casa_sola(True),
                    lambda: almacen.guardar_telegram("1", None)):
        with pytest.raises(AjustesIlegibles):
            guardar()
        assert archivo.read_text(encoding="utf-8") == ROTO
    almacen.guardar_ventana_visor((1, 2, 3, 4))           # no corta el cierre del visor
    assert archivo.read_text(encoding="utf-8") == ROTO


def test_archivo_a_medio_escribir_se_reintenta(tmp_path, llavero, monkeypatch):
    from vigilancia import configuracion
    almacen = carpeta_porton_riel(tmp_path)
    archivo = tmp_path / "ajustes.yaml"
    archivo.write_text(ROTO, encoding="utf-8")
    # Mientras la escritura espera, el otro programa termina de escribir.
    monkeypatch.setattr(configuracion.time, "sleep",
                        lambda _s: archivo.write_text(AJUSTES_PORTON_RIEL, encoding="utf-8"))
    almacen.guardar_casa_sola(ParametrosPersonas(activo=True))
    comprobar_porton(almacen)
    assert almacen.casa_sola().activo
