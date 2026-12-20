"""Correcciones de la auditoría del PR de la 1.4.0: retención en ajustes.yaml, pregunta única
de la foto del aviso de llegada, cámara movida al reabrir el visor y ONVIF sin redirecciones."""

import pytest

import vigilancia.descubrimiento as d
from vigilancia.configuracion import Almacen, falta_elegir_foto
from vigilancia.descubrimiento import ErrorOnvif
from vigilancia.ptz import ControlPTZ


# 1. Retención de evidencias: ajustes.yaml gana, config.yaml es el valor de fábrica.
def test_dias_sin_ajustes_usa_el_valor_de_config(tmp_path):
    assert Almacen(carpeta=tmp_path).dias_evidencias(7) == 7


def test_dias_en_ajustes_gana_sobre_config(tmp_path):
    (tmp_path / "ajustes.yaml").write_text("dias_evidencias: 30\n", encoding="utf-8")
    assert Almacen(carpeta=tmp_path).dias_evidencias(0) == 30


def test_dias_invalidos_en_ajustes_no_borran_aunque_config_diga_7(tmp_path):
    (tmp_path / "ajustes.yaml").write_text("dias_evidencias: basura\n", encoding="utf-8")
    assert Almacen(carpeta=tmp_path).dias_evidencias(7) == 0


def test_dias_negativos_se_toman_como_cero(tmp_path):
    (tmp_path / "ajustes.yaml").write_text("dias_evidencias: -3\n", encoding="utf-8")
    assert Almacen(carpeta=tmp_path).dias_evidencias(0) == 0


# 2. Foto del aviso de llegada: se pregunta una sola vez a quien ya tenía el aviso activo.
def test_falta_elegir_foto_solo_con_aviso_activo_y_sin_foto():
    assert falta_elegir_foto({"porton": {"activo": True}}) is True
    assert falta_elegir_foto({"porton": {"activo": True, "foto_llegada": "riel"}}) is False
    assert falta_elegir_foto({"porton": {"activo": False}}) is False
    assert falta_elegir_foto({}) is False


def test_elegir_foto_guarda_la_respuesta_y_no_vuelve_a_preguntar(tmp_path):
    almacen = Almacen(carpeta=tmp_path)
    (tmp_path / "ajustes.yaml").write_text("porton:\n  activo: true\n  camara_riel: x\n",
                                           encoding="utf-8")
    assert almacen.foto_llegada_sin_elegir() is True
    almacen.elegir_foto_llegada("riel")
    assert almacen.foto_llegada_sin_elegir() is False
    porton = almacen._leer_ajustes()["porton"]
    assert porton == {"activo": True, "camara_riel": "x", "foto_llegada": "riel"}


# 3. Cámara movida: al reabrir el visor el aviso sigue, sin esperar al próximo movimiento.
def test_control_ptz_arranca_con_la_cámara_movida_guardada():
    control = ControlPTZ(lambda url, cuerpo: None, "http://10.0.0.5/ptz", "", "tok", movida=True)
    assert control.movida is True
    assert ControlPTZ(lambda url, cuerpo: None, "http://10.0.0.5/ptz", "", "tok").movida is False


# 4. ONVIF: no se siguen redirecciones y el servicio Media tiene que ser la misma cámara.
class RespuestaFalsa:
    def __init__(self, codigo: int) -> None:
        self.status_code = codigo
        self.content = b""
        self.text = ""


def test_onvif_no_sigue_redirecciones(monkeypatch):
    pedidos = []

    def post(url, **kwargs):
        pedidos.append(kwargs)
        return RespuestaFalsa(302)

    monkeypatch.setattr(d.requests, "post", post)
    with pytest.raises(ErrorOnvif, match="redirigió"):
        d.llamar_onvif("http://10.0.0.5:8899/onvif/device_service", "<x/>")
    assert pedidos[0]["allow_redirects"] is False


XADDR = "http://10.0.0.5:8899/onvif/device_service"


def _preparar_onvif(monkeypatch, media: str):
    llamadas = []

    def falso(url, cuerpo, usuario="", clave="", segundos=5):
        llamadas.append(url)
        return "raiz"

    monkeypatch.setattr(d, "llamar_onvif", falso)
    monkeypatch.setattr(d, "parsear_media_xaddr", lambda raiz: media)
    monkeypatch.setattr(d, "parsear_perfiles", lambda raiz: [("perfil", 1920, 1080)])
    monkeypatch.setattr(d, "parsear_stream_uri", lambda raiz: "rtsp://10.0.0.5:554/stream")
    return llamadas


def test_media_de_otro_host_no_se_usa(monkeypatch):
    llamadas = _preparar_onvif(monkeypatch, "http://10.66.66.6:8899/onvif/media")
    d.obtener_url_stream(XADDR, "u", "c")
    assert llamadas[0] == XADDR
    assert all(url == XADDR for url in llamadas[1:])


def test_media_del_mismo_host_si_se_usa(monkeypatch):
    llamadas = _preparar_onvif(monkeypatch, "http://10.0.0.5:8899/onvif/media")
    d.obtener_url_stream(XADDR, "u", "c")
    assert llamadas[1] == "http://10.0.0.5:8899/onvif/media"


# La movida guardada llega al control al abrir el visor (si no se lee, el aviso se pierde).
def test_abrir_ptz_pasa_la_cámara_movida_guardada(monkeypatch, tmp_path):
    from vigilancia import visor
    from vigilancia.estado import escribir_movida

    archivo = tmp_path / "ptz.json"
    escribir_movida(archivo, True)
    capturado = {}

    def falso_abrir(ip, usuario, clave, **kwargs):
        capturado.update(kwargs)
        return None

    class Fisica:
        ip, usuario, nombre, id, guardar_posicion = "10.0.0.5", "u", "Patio", "cam-1", True

    class AlmacenFalso:
        def obtener_fisica(self, camara):
            return Fisica()

        def clave(self, fisica):
            return "x"

        def archivo_ptz(self, id_fisica):
            return archivo

    monkeypatch.setattr(visor.ControlPTZ, "abrir", falso_abrir)
    visor._abrir_ptz(AlmacenFalso(), None)
    assert capturado["movida"] is True
