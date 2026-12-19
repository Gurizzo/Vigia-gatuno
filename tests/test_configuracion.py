"""Pruebas de la configuración de cámaras, sin credenciales reales.

Se usa un keyring en memoria y una carpeta temporal: no se toca el Administrador de
credenciales ni %APPDATA%.
"""

import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from vigilancia.configuracion import (RUTA_XMEYE_SECUNDARIO, Almacen, Camara, construir_url,
                                      generar_id, validar_camara)
from vigilancia.secretos import enmascarar
from vigilancia.seguimiento import Zonas


class KeyringEnMemoria(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.datos = {}

    def set_password(self, servicio, usuario, clave):
        self.datos[(servicio, usuario)] = clave

    def get_password(self, servicio, usuario):
        return self.datos.get((servicio, usuario))

    def delete_password(self, servicio, usuario):
        if (servicio, usuario) not in self.datos:
            raise PasswordDeleteError(usuario)
        del self.datos[(servicio, usuario)]


@pytest.fixture
def llavero(monkeypatch):
    anterior = keyring.get_keyring()
    memoria = KeyringEnMemoria()
    keyring.set_keyring(memoria)
    for variable in ("CAMARA_IP", "CAMARA_USUARIO", "CAMARA_CLAVE", "TELEGRAM_TOKEN",
                     "TELEGRAM_CHAT_ID"):
        monkeypatch.delenv(variable, raising=False)
    yield memoria
    keyring.set_keyring(anterior)


@pytest.fixture
def almacen(tmp_path, llavero):
    return Almacen(tmp_path, usar_env=False)


def camara_ejemplo(**cambios) -> Camara:
    datos = dict(id="patio", nombre="Patio", ip="10.0.0.5", usuario="admin")
    datos.update(cambios)
    return Camara(**datos)


# --- URL ----------------------------------------------------------------------------------
def test_url_xmeye_lleva_usuario_y_clave_en_la_ruta():
    url = construir_url("10.0.0.5", 554, "admin", "cl@ve 1", RUTA_XMEYE_SECUNDARIO)
    assert url == ("rtsp://10.0.0.5:554/user=admin&password=cl%40ve%201"
                   "&channel=1&stream=1.sdp?real_stream")


def test_url_generica_lleva_credenciales_en_la_direccion():
    assert construir_url("10.0.0.5", 8554, "yo", "a:b", "stream1") == "rtsp://yo:a%3Ab@10.0.0.5:8554/stream1"
    assert construir_url("10.0.0.5", 554, "", "", "/live") == "rtsp://10.0.0.5:554/live"


def test_url_con_usuario_y_clave_vacia_no_rompe_la_direccion():
    # Cámara con admin sin clave: la URL lleva «admin:@» (sin clave, sin error).
    assert construir_url("10.0.0.5", 554, "admin", "", "/live") == "rtsp://admin:@10.0.0.5:554/live"
    assert construir_url("10.0.0.5", 554, "admin", "", RUTA_XMEYE_SECUNDARIO).startswith(
        "rtsp://10.0.0.5:554/user=admin&password=&")


def test_url_enmascarada_no_muestra_la_clave():
    camara = camara_ejemplo()
    assert "secreta" not in camara.url_enmascarada()
    assert "***" in camara.url_enmascarada()


def test_enmascarar_tapa_la_clave_tal_cual_y_codificada():
    texto = "error en rtsp://x/user=a&password=cl%40ve y también cl@ve"
    assert enmascarar(texto, ["cl@ve", None, ""]) == "error en rtsp://x/user=a&password=*** y también ***"


# --- validación e ids ---------------------------------------------------------------------
def test_validar_camara():
    assert validar_camara("Patio", "192.0.2.10", "554") == []
    assert validar_camara("Patio", "camara-patio.local", 554) == []
    errores = validar_camara("", "999.1", "70000")
    assert len(errores) == 3


def test_generar_id_sin_tildes_y_unico():
    assert generar_id("Cámara del Patio", set()) == "camara-del-patio"
    assert generar_id("Patio", {"patio"}) == "patio-2"
    assert generar_id("¡¡!!", set()) == "camara"
    assert generar_id("env", set()) == "camara-env"


# --- almacén ------------------------------------------------------------------------------
def test_guardar_y_listar_varias_camaras(almacen):
    almacen.guardar_camara(camara_ejemplo(), "secreta")
    almacen.guardar_camara(camara_ejemplo(id="fondo", nombre="Fondo", ip="10.0.0.6"), "otra")
    assert [c.id for c in almacen.listar()] == ["patio", "fondo"]
    assert almacen.clave(almacen.obtener("fondo")) == "otra"


def test_la_clave_no_queda_en_ningun_archivo(almacen, tmp_path, llavero):
    almacen.guardar_camara(camara_ejemplo(), "SuperSecreta123")
    almacen.guardar_telegram("12345", "TOKEN-MUY-SECRETO")
    for archivo in tmp_path.rglob("*"):
        if archivo.is_file():
            contenido = archivo.read_text(encoding="utf-8")
            assert "SuperSecreta123" not in contenido
            assert "TOKEN-MUY-SECRETO" not in contenido
    assert ("Vigilancia", "camara:patio") in llavero.datos


def test_editar_sin_clave_mantiene_la_guardada(almacen):
    almacen.guardar_camara(camara_ejemplo(), "secreta")
    almacen.guardar_camara(camara_ejemplo(ip="10.0.0.9"), None)
    camara = almacen.obtener("patio")
    assert camara.ip == "10.0.0.9"
    assert almacen.clave(camara) == "secreta"
    assert len(almacen.listar()) == 1


def test_borrar_camara_borra_clave_y_zonas(almacen, llavero):
    almacen.guardar_camara(camara_ejemplo(), "secreta")
    almacen.guardar_zonas("patio", Zonas([(0, 0), (1, 0), (1, 1)], ((0, 0.5), (1, 0.5)), 1))
    almacen.borrar_camara("patio")
    assert almacen.listar() == []
    assert not almacen.tiene_zonas("patio")
    assert llavero.datos == {}


def test_zonas_por_camara_ida_y_vuelta(almacen):
    zonas = Zonas([(0.1, 0.1), (0.5, 0.1), (0.5, 0.9)], ((0.5, 0.3), (0.5, 0.7)), -1)
    almacen.guardar_zonas("patio", zonas)
    assert almacen.cargar_zonas("patio") == zonas
    assert almacen.cargar_zonas("fondo") is None


def test_url_rtsp_usa_la_clave_del_llavero(almacen):
    almacen.guardar_camara(camara_ejemplo(), "secreta")
    assert "password=secreta" in almacen.url_rtsp(almacen.obtener("patio"))


def test_enmascarar_del_almacen_tapa_clave_y_token(almacen):
    almacen.guardar_camara(camara_ejemplo(), "secreta")
    almacen.guardar_telegram("1", "tok123")
    camara = almacen.obtener("patio")
    assert almacen.enmascarar("secreta tok123", camara) == "*** ***"


def test_telegram_token_vacio_mantiene_el_anterior(almacen):
    almacen.guardar_telegram("111", "tok")
    almacen.guardar_telegram("222", None)
    assert almacen.chat_telegram() == "222"
    assert almacen.token_telegram() == "tok"


def test_camara_desde_env_como_opcion_avanzada(tmp_path, llavero, monkeypatch):
    monkeypatch.setenv("CAMARA_IP", "10.0.0.7")
    monkeypatch.setenv("CAMARA_USUARIO", "admin")
    monkeypatch.setenv("CAMARA_CLAVE", "deenv")
    almacen = Almacen(tmp_path, usar_env=True)
    camara = almacen.obtener("env")
    assert camara.origen == "env"
    assert almacen.clave(camara) == "deenv"
    with pytest.raises(ValueError):
        almacen.guardar_camara(camara, "x")


# --- Telegram ------------------------------------------------------------------------------
def test_elegir_chat_toma_el_mensaje_mas_nuevo():
    from vigilancia.alertas import elegir_chat
    datos = {"ok": True, "result": [
        {"update_id": 1, "message": {"chat": {"id": 111, "first_name": "Viejo"}}},
        {"update_id": 2, "message": {"chat": {"id": 222, "first_name": "Ejemplo"}}},
    ]}
    assert elegir_chat(datos) == ("222", "Ejemplo")


def test_elegir_chat_sin_mensajes():
    from vigilancia.alertas import elegir_chat
    assert elegir_chat({"ok": True, "result": []}) is None
