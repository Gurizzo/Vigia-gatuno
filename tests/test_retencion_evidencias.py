"""Qué fotos se borran según `dias_evidencias`: sólo valores válidos borran, y ante la duda no."""

import os
import time

import pytest

from vigilancia.alertas import borrar_evidencias_viejas
from vigilancia.configuracion import Almacen, dias_valido

DIA = 86400


def preparar(carpeta, ajustes: str | None):
    """Dos fotos falsas: una de 40 días (la vieja) y una de 2 horas (la nueva)."""
    ahora = time.time()
    fotos = carpeta / "evidencias" / "camara-1"
    fotos.mkdir(parents=True, exist_ok=True)
    for nombre, antes in (("vieja.jpg", 40 * DIA), ("nueva.jpg", 2 * 3600)):
        ruta = fotos / nombre
        ruta.write_bytes(b"foto falsa")
        os.utime(ruta, (ahora - antes, ahora - antes))
    if ajustes is not None:
        (carpeta / "ajustes.yaml").write_text(ajustes, encoding="utf-8")


def fotos_que_quedan(carpeta, ajustes, de_config=0) -> set[str]:
    preparar(carpeta, ajustes)
    dias = Almacen(carpeta=carpeta).dias_evidencias(de_config)
    borrar_evidencias_viejas(carpeta / "evidencias", dias)
    return {p.name for p in (carpeta / "evidencias").rglob("*.jpg")}


TODAS = {"vieja.jpg", "nueva.jpg"}
SOLO_NUEVA = {"nueva.jpg"}


@pytest.mark.parametrize("ajustes, quedan", [
    ("dias_evidencias: 30\n", SOLO_NUEVA),   # válido: borra la de 40 días
    ("dias_evidencias: 1\n", SOLO_NUEVA),    # mínimo válido
    ("dias_evidencias: 2.5\n", SOLO_NUEVA),
    ("dias_evidencias: 45\n", TODAS),        # válido pero la foto vieja es de 40 días
    ("dias_evidencias: 0\n", TODAS),         # 0 = no borrar nunca
])
def test_valores_validos(tmp_path, ajustes, quedan):
    assert fotos_que_quedan(tmp_path, ajustes) == quedan


@pytest.mark.parametrize("ajustes", [
    "dias_evidencias: true\n",
    "dias_evidencias: on\n",
    "dias_evidencias: yes\n",
    "dias_evidencias: false\n",
    "dias_evidencias: 0.001\n",
    "dias_evidencias: 0.5\n",
    "dias_evidencias: treinta\n",
    "dias_evidencias: '30'\n",               # texto aunque parezca número
    "dias_evidencias: -1\n",
    "dias_evidencias: .nan\n",
    "dias_evidencias: [30]\n",
    "dias_evidencias: {a: 30}\n",
    "dias_evidencias:\n",                     # null
])
def test_valores_invalidos_no_borran_nada(tmp_path, ajustes):
    assert fotos_que_quedan(tmp_path, ajustes) == TODAS


def test_clave_ausente_usa_config(tmp_path):
    assert fotos_que_quedan(tmp_path, "porton:\n  activo: false\n", de_config=30) == SOLO_NUEVA


def test_clave_ausente_con_config_en_cero_no_borra(tmp_path):
    assert fotos_que_quedan(tmp_path, "porton:\n  activo: false\n", de_config=0) == TODAS


def test_clave_ausente_con_config_invalida_no_borra(tmp_path):
    assert fotos_que_quedan(tmp_path, None, de_config=True) == TODAS
    assert fotos_que_quedan(tmp_path, None, de_config="treinta") == TODAS


def test_clave_en_ajustes_gana_sobre_config(tmp_path):
    assert fotos_que_quedan(tmp_path, "dias_evidencias: 0\n", de_config=30) == TODAS


@pytest.mark.parametrize("ajustes", [
    "porton: [\n",                           # YAML roto
    "- 1\n- 2\n",                            # no es un diccionario
])
def test_ajustes_ilegibles_no_borran_aunque_config_diga_30(tmp_path, ajustes):
    assert fotos_que_quedan(tmp_path, ajustes, de_config=30) == TODAS


def test_ajustes_que_no_se_puede_abrir_no_borra(tmp_path):
    preparar(tmp_path, None)
    (tmp_path / "ajustes.yaml").mkdir()     # abrirlo falla (es una carpeta)
    assert Almacen(carpeta=tmp_path).dias_evidencias(30) == 0.0


def test_dias_valido_solo_acepta_cero_o_al_menos_uno():
    assert dias_valido(0) == 0.0
    assert dias_valido(1) == 1.0
    assert dias_valido(30) == 30.0
    for malo in (True, False, 0.5, 0.001, -1, float("nan"), float("inf"), "30", None, [30]):
        assert dias_valido(malo) is None, malo
