"""Aviso de versión nueva: sin red real (la consulta se simula)."""

import io
import json
import urllib.error
from datetime import date

import pytest

from vigilancia import actualizaciones as act
from vigilancia.version import VERSION

HOY = date(2026, 12, 13)


def respuesta(etiqueta="v1.2.0", draft=False, prerelease=False, **extra) -> bytes:
    datos = {"tag_name": etiqueta, "draft": draft, "prerelease": prerelease,
             "html_url": "https://github.com/Gurizzo/Vigia-gatuno/releases/tag/" + str(etiqueta)}
    datos.update(extra)
    return json.dumps(datos).encode()


# --- versiones ---
@pytest.mark.parametrize("etiqueta, esperado", [
    ("v1.1.0", (1, 1, 0, 0)), ("1.10", (1, 10, 0, 0)), ("V2.0.0.3", (2, 0, 0, 3))])
def test_lee_versiones(etiqueta, esperado):
    assert act.leer_version(etiqueta) == esperado


@pytest.mark.parametrize("etiqueta", [
    "sin-ia", "v1.2.0-beta", "v1", "1.2.3.4.5", "", "v1.2.0\n", " v1.2.0", "latest",
    "v1.2.x", "1..2", None, 12, "v１.２.０"])
def test_ignora_etiquetas_que_no_son_de_version(etiqueta):
    assert act.leer_version(etiqueta) is None


def test_compara_por_numero():
    assert act.hay_que_avisar("v1.10.0", "1.9.0", None)
    assert act.hay_que_avisar("v1.2", "1.1.0", None)
    assert not act.hay_que_avisar("v1.1", "1.1.0", None)  # misma versión
    assert not act.hay_que_avisar("v1.0.9", "1.1.0", None)  # más vieja
    assert not act.hay_que_avisar("sin-ia", "1.1.0", None)


def test_ahora_no_solo_tapa_esa_version():
    assert not act.hay_que_avisar("v1.2.0", "1.1.0", "v1.2.0")
    assert act.hay_que_avisar("v1.3.0", "1.1.0", "v1.2.0")


def test_la_version_de_la_app_es_valida():
    assert act.leer_version(VERSION) is not None


# --- respuesta de la API ---
def test_arma_el_enlace_con_la_etiqueta_validada():
    aviso = act.leer_respuesta(respuesta("v1.2.0", html_url="https://malo.example/x"))
    assert aviso == act.AvisoDeVersion(
        "v1.2.0", "https://github.com/Gurizzo/Vigia-gatuno/releases/tag/v1.2.0")


@pytest.mark.parametrize("texto", [
    respuesta(draft=True), respuesta(prerelease=True), respuesta("sin-ia"),
    respuesta("v1.2.0/../../otro"), respuesta(draft=None),
    json.dumps({"tag_name": "v1.2.0"}).encode(),  # sin draft ni prerelease
    b"[]", b"no es json", b"", b"\xff\xfe", b"null", b'{"tag_name": 5, "draft": false}',
    b"[" * 100000, None])
def test_respuesta_invalida_no_avisa(texto):
    assert act.leer_respuesta(texto) is None


# --- una vez por día y «Ahora no» ---
def test_consulta_una_sola_vez_por_dia(tmp_path):
    archivo = tmp_path / "actualizaciones.json"
    llamadas = []

    def consultar():
        llamadas.append(1)
        return respuesta("v9.0.0")

    assert act.buscar("1.1.0", HOY, archivo, consultar).etiqueta == "v9.0.0"
    assert act.buscar("1.1.0", HOY, archivo, consultar) is None
    assert len(llamadas) == 1
    assert act.buscar("1.1.0", date(2026, 12, 14), archivo, consultar) is not None
    assert len(llamadas) == 2


def test_un_intento_fallido_tambien_cuenta(tmp_path):
    archivo = tmp_path / "actualizaciones.json"
    llamadas = []

    def sin_red():
        llamadas.append(1)
        return None

    assert act.buscar("1.1.0", HOY, archivo, sin_red) is None
    assert act.buscar("1.1.0", HOY, archivo, sin_red) is None
    assert len(llamadas) == 1


def test_ahora_no_se_recuerda(tmp_path):
    archivo = tmp_path / "actualizaciones.json"
    aviso = act.buscar("1.1.0", HOY, archivo, lambda: respuesta("v1.2.0"))
    act.descartar(aviso, archivo)
    assert act.buscar("1.1.0", date(2026, 12, 14), archivo, lambda: respuesta("v1.2.0")) is None
    assert act.buscar("1.1.0", date(2026, 12, 15), archivo, lambda: respuesta("v1.3.0")) is not None


def test_misma_version_no_avisa(tmp_path):
    assert act.buscar("1.1.0", HOY, tmp_path / "a.json", lambda: respuesta("v1.1.0")) is None


def test_estado_danado_se_reinicia(tmp_path):
    archivo = tmp_path / "actualizaciones.json"
    archivo.write_text("{roto", encoding="utf-8")
    assert act.buscar("1.1.0", HOY, archivo, lambda: respuesta("v1.2.0")) is not None


def test_si_no_puede_guardar_no_consulta(tmp_path):
    carpeta_ocupada = tmp_path / "archivo"
    carpeta_ocupada.write_text("x")
    llamadas = []
    aviso = act.buscar("1.1.0", HOY, carpeta_ocupada / "a.json",
                       lambda: llamadas.append(1) or respuesta("v9.0.0"))
    assert aviso is None and not llamadas


def test_nunca_lanza(tmp_path):
    def explota():
        raise RuntimeError("falla")
    assert act.buscar("1.1.0", HOY, tmp_path / "a.json", explota) is None


# --- consulta HTTP (simulada) ---
class Respuesta(io.BytesIO):
    def __init__(self, datos: bytes, url=act.URL_ULTIMA_VERSION, status=200):
        super().__init__(datos)
        self._url, self.status = url, status

    def geturl(self):
        return self._url


def test_consulta_sin_claves_ni_datos():
    pedidos = []

    def abrir(pedido, timeout):
        pedidos.append((pedido, timeout))
        return Respuesta(respuesta())

    assert act.consultar(abrir) == respuesta()
    pedido, espera = pedidos[0]
    assert pedido.full_url == act.URL_ULTIMA_VERSION
    assert pedido.get_method() == "GET" and pedido.data is None
    assert {k.lower() for k in pedido.headers} == {"accept", "user-agent"}
    assert pedido.get_header("User-agent") == "VigiaGatuno"
    assert 0 < espera <= 5


def test_respuesta_enorme_se_descarta():
    enorme = b" " * (act.TAMANIO_MAXIMO_BYTES + 1)
    assert act.consultar(lambda p, timeout: Respuesta(enorme)) is None


def test_redireccion_a_otro_sitio_se_descarta():
    assert act.consultar(lambda p, timeout: Respuesta(respuesta(), url="https://malo.example/")) is None


def test_tope_de_tiempo_total():
    """Un servidor que responde de a poco (cada lectura dentro de su espera) no estira la consulta."""
    import time

    class Lenta(Respuesta):
        def read(self, *_):
            time.sleep(3)
            return respuesta()

    inicio = time.monotonic()
    assert act.consultar(lambda p, timeout: Lenta(b""), tope_total=0.5) is None
    assert time.monotonic() - inicio < 2


def test_dentro_del_tope_total_responde():
    assert act.consultar(lambda p, timeout: Respuesta(respuesta()), tope_total=5) == respuesta()


def test_tope_total_por_defecto():
    assert act.ESPERA_MAXIMA_SEGUNDOS < act.TOPE_TOTAL_SEGUNDOS <= 15


def test_estado_http_no_200_se_descarta():
    assert act.consultar(lambda p, timeout: Respuesta(respuesta(), status=203)) is None


@pytest.mark.parametrize("error", [
    urllib.error.URLError("sin conexión"), TimeoutError(), OSError("red caída"),
    urllib.error.HTTPError(act.URL_ULTIMA_VERSION, 403, "límite", {}, None)])
def test_sin_conexion_no_pasa_nada(error):
    def abrir(pedido, timeout):
        raise error
    assert act.consultar(abrir) is None


def test_sin_conexion_real_por_proxy_caido(monkeypatch, tmp_path):
    """Sin simular nada de urllib: un proxy que no existe equivale a estar sin conexión."""
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("NO_PROXY", "")
    assert act.consultar(espera=2) is None
    assert act.buscar("1.1.0", HOY, tmp_path / "a.json", act.consultar) is None


# --- qué se descarga: instalador, .zip portable o la página ---
def respuesta_con_archivos(etiqueta, *nombres):
    import json
    return json.dumps({"tag_name": etiqueta, "draft": False, "prerelease": False,
                       "html_url": "https://malo.example/x",
                       "assets": [{"name": n, "browser_download_url": "https://malo.example/" + n}
                                  for n in nombres]})


def test_instalado_descarga_el_setup_y_portable_el_zip():
    texto = respuesta_con_archivos("v1.4.0", "VigiaGatuno-v1.4.0-setup.exe",
                                   "VigiaGatuno-v1.4.0-win64.zip")
    base = "https://github.com/Gurizzo/Vigia-gatuno/releases/download/v1.4.0/"
    assert act.leer_respuesta(texto, act.INSTALADOR).pagina == base + "VigiaGatuno-v1.4.0-setup.exe"
    assert act.leer_respuesta(texto, act.PORTABLE).pagina == base + "VigiaGatuno-v1.4.0-win64.zip"
    # desde el código fuente, la página del Release
    assert act.leer_respuesta(texto).pagina.endswith("/releases/tag/v1.4.0")


def test_si_el_release_no_trae_ese_archivo_va_a_la_pagina():
    solo_zip = respuesta_con_archivos("v1.4.0", "VigiaGatuno-v1.4.0-win64.zip")
    assert act.leer_respuesta(solo_zip, act.INSTALADOR).pagina.endswith("/releases/tag/v1.4.0")
    # un archivo con otro nombre (o de otra versión) no cuenta
    raro = respuesta_con_archivos("v1.4.0", "VigiaGatuno-v1.3.0-setup.exe", "setup.exe")
    assert act.leer_respuesta(raro, act.INSTALADOR).pagina.endswith("/releases/tag/v1.4.0")
    import json
    sin_lista = json.dumps({"tag_name": "v1.4.0", "draft": False, "prerelease": False,
                            "assets": "no"})
    assert act.leer_respuesta(sin_lista, act.INSTALADOR).pagina.endswith("/releases/tag/v1.4.0")


def test_variante_segun_como_corre(tmp_path):
    exe = tmp_path / "VigiaGatuno.exe"
    assert act.variante(False, exe) == act.CODIGO
    assert act.variante(True, exe) == act.PORTABLE
    (tmp_path / act.MARCA_DE_INSTALACION).write_text("x", encoding="utf-8")
    assert act.variante(True, exe) == act.INSTALADOR


def test_buscar_usa_la_variante(tmp_path):
    texto = respuesta_con_archivos("v9.0.0", "VigiaGatuno-v9.0.0-setup.exe")
    aviso = act.buscar("1.3.0", HOY, tmp_path / "a.json", lambda: texto, act.INSTALADOR)
    assert aviso.pagina.endswith("/download/v9.0.0/VigiaGatuno-v9.0.0-setup.exe")


def test_los_nombres_coinciden_con_los_que_arma_el_release():
    from vigilancia.configuracion import RAIZ
    iss = (RAIZ / "empaquetado" / "VigiaGatuno.iss").read_text(encoding="utf-8-sig")
    script = (RAIZ / "empaquetado" / "armar_release.py").read_text(encoding="utf-8")
    assert "OutputBaseFilename=VigiaGatuno-v{#Version}-setup" in iss
    assert act.archivo_de_descarga("v1.4.0", act.INSTALADOR) == "VigiaGatuno-v1.4.0-setup.exe"
    assert 'f"VigiaGatuno-v{version}-win64.zip"' in script
    assert act.archivo_de_descarga("v1.4.0", act.PORTABLE) == "VigiaGatuno-v1.4.0-win64.zip"
    assert 'Source: "instalado.txt"' in iss and act.MARCA_DE_INSTALACION == "instalado.txt"
