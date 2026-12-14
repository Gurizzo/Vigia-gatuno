"""Borrar la configuración al desinstalar (sólo si la persona dice que sí): carpeta de datos y
credenciales de la app, con un almacén de credenciales simulado."""

from vigilancia.desinstalar import borrar_configuracion, es_carpeta_de_la_app, es_de_la_app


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
    assert len(hecho) == 4


def test_no_borra_una_carpeta_que_no_es_de_la_app(tmp_path):
    ajena = tmp_path / "Documentos"
    ajena.mkdir()
    (ajena / "tesis.docx").write_text("x", encoding="utf-8")
    assert not es_carpeta_de_la_app(ajena)
    borrar_configuracion(ajena, "Vigilancia", lambda: [], lambda _n: None)
    assert (ajena / "tesis.docx").exists()
    assert not es_carpeta_de_la_app(tmp_path / "no_existe")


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
