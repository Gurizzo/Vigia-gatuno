"""Borrar la configuración al desinstalar (sólo si la persona dice que sí): carpeta de datos y
credenciales de la app, con un almacén de credenciales simulado."""

from vigilancia.desinstalar import (borrar_carpeta_de_datos, borrar_configuracion,
                                    es_carpeta_de_la_app, es_de_la_app)


def carpeta_con_datos(tmp_path):
    carpeta = tmp_path / "Vigilancia"
    (carpeta / "zonas").mkdir(parents=True)
    (carpeta / "camaras.yaml").write_text("camaras: []", encoding="utf-8")
    (carpeta / "ajustes.yaml").write_text("{}", encoding="utf-8")
    return carpeta


def test_borra_la_carpeta_y_solo_las_credenciales_de_la_app(tmp_path):
    carpeta = carpeta_con_datos(tmp_path)
    boveda = {"Vigilancia", "camara:patio@Vigilancia", "telegram@Vigilancia",
              "git:https://github.com", "OtraApp", "algo@OtraVigilancia"}
    borradas = []
    hecho = borrar_configuracion(carpeta, "Vigilancia", lambda: sorted(boveda),
                                 lambda nombre: (borradas.append(nombre), boveda.discard(nombre)))
    assert not carpeta.exists()
    assert sorted(borradas) == ["Vigilancia", "camara:patio@Vigilancia", "telegram@Vigilancia"]
    assert boveda == {"git:https://github.com", "OtraApp", "algo@OtraVigilancia"}
    # camaras.yaml, ajustes.yaml, zonas, la carpeta vacía y las 3 credenciales
    assert len(hecho) == 7 and str(carpeta) in hecho


def test_no_borra_una_carpeta_que_no_es_de_la_app(tmp_path):
    ajena = tmp_path / "Documentos"
    ajena.mkdir()
    (ajena / "tesis.docx").write_text("x", encoding="utf-8")
    assert not es_carpeta_de_la_app(ajena)
    borrar_configuracion(ajena, "Vigilancia", lambda: [], lambda _n: None)
    assert (ajena / "tesis.docx").exists()
    assert not es_carpeta_de_la_app(tmp_path / "no_existe")


def test_sin_camaras_ni_ajustes_no_es_la_carpeta_de_la_app(tmp_path):
    """Nombres genéricos como «zonas» o «estado» solos no alcanzan para borrar nada."""
    otra = tmp_path / "Proyecto"
    (otra / "zonas").mkdir(parents=True)
    (otra / "estado").mkdir()
    (otra / "zonas" / "plano.dwg").write_text("x", encoding="utf-8")
    assert not es_carpeta_de_la_app(otra)
    assert borrar_carpeta_de_datos(otra) == []
    assert (otra / "zonas" / "plano.dwg").exists()


def test_deja_los_archivos_ajenos_y_la_carpeta(tmp_path):
    carpeta = carpeta_con_datos(tmp_path)
    (carpeta / "evidencias" / "patio").mkdir(parents=True)
    (carpeta / "evidencias" / "patio" / "foto.jpg").write_bytes(b"x")
    (carpeta / "actualizaciones.json").write_text("{}", encoding="utf-8")
    (carpeta / "ajustes.yaml.123.456.tmp").write_text("{}", encoding="utf-8")
    (carpeta / "mis notas.txt").write_text("de la persona", encoding="utf-8")
    (carpeta / "respaldo").mkdir()
    (carpeta / "respaldo" / "algo.yaml").write_text("x", encoding="utf-8")
    borrar_configuracion(carpeta, "Vigilancia", lambda: [], lambda _n: None)
    assert carpeta.is_dir()
    assert sorted(p.name for p in carpeta.iterdir()) == ["mis notas.txt", "respaldo"]
    assert (carpeta / "respaldo" / "algo.yaml").exists()


def test_reconoce_los_nombres_que_usa_keyring():
    assert es_de_la_app("Vigilancia", "Vigilancia")
    assert es_de_la_app("camara:x@Vigilancia", "Vigilancia")
    assert not es_de_la_app("Vigilancia2", "Vigilancia")
    assert not es_de_la_app("x@VigilanciaPrueba", "Vigilancia")


def test_el_servicio_de_credenciales_se_cambia_para_probar(monkeypatch):
    import importlib
    from vigilancia import secretos
    monkeypatch.setenv("VIGILANCIA_CREDENCIALES", "VigilanciaPrueba")
    assert importlib.reload(secretos).SERVICIO == "VigilanciaPrueba"
    monkeypatch.delenv("VIGILANCIA_CREDENCIALES")
    assert importlib.reload(secretos).SERVICIO == "Vigilancia"


def test_el_lanzador_acepta_borrar_configuracion():
    from vigilancia.configuracion import RAIZ
    texto = (RAIZ / "lanzador.py").read_text(encoding="utf-8")
    assert '"--borrar-configuracion"' in texto
