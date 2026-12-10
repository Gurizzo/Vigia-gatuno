"""Pruebas de los avisos con Telegram simulado (no se conecta a internet)."""

import numpy as np
import pytest
import requests

from vigilancia import alertas
from vigilancia.alertas import Avisador, AvisoTelegram, armar_leyenda

TOKEN = "123:TOKEN-DE-PRUEBA"


class Respuesta:
    def __init__(self, codigo=200, descripcion=""):
        self.status_code = codigo
        self.ok = codigo == 200
        self._descripcion = descripcion
        self.content = b"{}"

    def json(self):
        return {"ok": self.ok, "description": self._descripcion}


@pytest.fixture
def telegram(monkeypatch):
    """Telegram simulado: guarda cada llamada; respuestas configurables por método."""
    llamadas = []
    respuestas = {}

    def post(url, data=None, files=None, timeout=None):
        metodo = url.rsplit("/", 1)[-1]
        llamadas.append({"metodo": metodo, "datos": data, "con_foto": bool(files)})
        respuesta = respuestas.get(metodo, Respuesta())
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta

    monkeypatch.setattr(alertas.requests, "post", post)
    return llamadas, respuestas


@pytest.fixture
def foto(tmp_path):
    ruta = tmp_path / "evidencia.jpg"
    ruta.write_bytes(b"\xff\xd8\xff\xd9")
    return ruta


def test_manda_la_foto_con_la_leyenda(telegram, foto):
    llamadas, _ = telegram
    assert AvisoTelegram(TOKEN, "42").enviar("hola", foto)
    assert [(l["metodo"], l["con_foto"]) for l in llamadas] == [("sendPhoto", True)]
    assert llamadas[0]["datos"] == {"chat_id": "42", "caption": "hola"}


def test_si_la_foto_falla_manda_el_texto(telegram, foto, capsys):
    llamadas, respuestas = telegram
    respuestas["sendPhoto"] = Respuesta(400, f"Bad Request: photo invalid for bot{TOKEN}")
    assert AvisoTelegram(TOKEN, "42").enviar("hola", foto)
    assert [l["metodo"] for l in llamadas] == ["sendPhoto", "sendMessage"]
    assert llamadas[1]["datos"]["text"] == "hola"
    salida = capsys.readouterr().out
    assert "TOKEN-DE-PRUEBA" not in salida and "400" in salida


def test_si_no_hay_red_no_muestra_el_token(telegram, foto, capsys):
    _, respuestas = telegram
    error = requests.ConnectionError(f"https://api.telegram.org/bot{TOKEN}/sendPhoto")
    respuestas["sendPhoto"] = error
    respuestas["sendMessage"] = error
    assert not AvisoTelegram(TOKEN, "42").enviar("hola", foto)
    assert "TOKEN-DE-PRUEBA" not in capsys.readouterr().out


def test_foto_que_no_existe_manda_texto(telegram, tmp_path):
    llamadas, _ = telegram
    assert AvisoTelegram(TOKEN, "42").enviar("hola", tmp_path / "no-existe.jpg")
    assert [l["metodo"] for l in llamadas] == ["sendMessage"]


def test_sin_configurar_no_llama(telegram):
    llamadas, _ = telegram
    assert not AvisoTelegram("", "").enviar("hola")
    assert llamadas == []


def test_leyenda_con_camara_y_fecha():
    leyenda = armar_leyenda("¡El gato cruzó el portón!", "Patio", "10/12/2026 20:43:05")
    assert leyenda == "🐱 ¡El gato cruzó el portón!\n📷 Patio\n🕒 10/12/2026 20:43:05"


def test_formato_de_fecha_de_montevideo():
    import re
    assert re.fullmatch(r"\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}", alertas.ahora_texto())


def test_avisador_guarda_evidencia_y_manda_foto(telegram, tmp_path):
    llamadas, _ = telegram
    avisador = Avisador({"telegram": True, "windows": False}, AvisoTelegram(TOKEN, "42"),
                        tmp_path / "evidencias", "Patio")
    ruta = avisador.avisar("¡El gato cruzó el portón hacia afuera!",
                           np.zeros((90, 160, 3), np.uint8), "cruzo_porton")
    assert ruta.exists() and ruta.name.endswith("_cruzo_porton.jpg")
    assert llamadas[0]["metodo"] == "sendPhoto"
    assert "📷 Patio" in llamadas[0]["datos"]["caption"]
