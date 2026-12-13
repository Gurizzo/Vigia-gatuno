"""El «Acerca de» tiene que coincidir con el README y con el empaquetado."""

import re

from vigilancia import version
from vigilancia.configuracion import RAIZ


def seccion_licencias() -> str:
    readme = (RAIZ / "README.md").read_text(encoding="utf-8")
    return readme.split("## Licencias de terceros", 1)[1].split("\n## ", 1)[0]


def test_cada_credito_esta_en_el_readme_con_su_licencia():
    texto = seccion_licencias()
    for credito in version.CREDITOS:
        assert credito.nombre in texto, credito.nombre
        licencia = credito.licencia.split()[0]  # "GPL con excepción…" → "GPL"
        renglon = next(r for r in re.split(r"\n- ", texto) if credito.nombre in r)
        assert licencia in renglon, (credito.nombre, licencia)
        assert credito.enlace.startswith("https://")


def test_lo_propio_tambien_esta_en_el_readme():
    texto = seccion_licencias()
    assert "gato del autor" in texto and "logo" in texto


def test_enlaces_del_autor_sin_datos_personales():
    assert version.AUTOR == "Gurizzo"
    assert version.URL_PORTFOLIO == "https://gurizzo.github.io/Portfolio/"
    assert version.URL_REPO == "https://github.com/Gurizzo/Vigia-gatuno"
    textos = " ".join([version.PROPIOS] + [f"{c.uso} {c.autor}" for c in version.CREDITOS])
    assert "@" not in textos


def test_el_empaquetado_usa_la_misma_version():
    script = (RAIZ / "empaquetado" / "armar_release.py").read_text(encoding="utf-8")
    assert "from vigilancia.version import" in script
    assert not re.search(r"""["']\d+\.\d+\.\d+["']""", script), "versión escrita a mano"
