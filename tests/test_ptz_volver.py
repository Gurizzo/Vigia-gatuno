"""Guardar la posición antes de mover, volver a vigilancia y el aviso de cámara movida.

Todo con el cliente ONVIF simulado de test_ptz.py y una carpeta temporal: ninguna cámara real."""
from vigilancia.configuracion import Almacen, Camara
from vigilancia.descubrimiento import ErrorOnvif
from vigilancia.estado import escribir_movida, leer_movida
from vigilancia.ptz import MENSAJE_BLOQUEADO, PRESET_VIGILANCIA, ControlPTZ
from vigilancia.visor import Fuente, Visor

from .test_ptz import ClienteFalso, Reloj, abrir


def orden(cliente, palabra):
    """Posición en la lista de envíos del primer SOAP que contiene `palabra` (-1 si no hay)."""
    for i, (_, cuerpo) in enumerate(cliente.enviados):
        if palabra in cuerpo:
            return i
    return -1


def test_primer_movimiento_guarda_la_posicion_antes_de_moverse():
    cliente = ClienteFalso(presets=[])
    control = abrir(cliente)
    control.mover(0.5)
    assert orden(cliente, "SetPreset") < orden(cliente, "ContinuousMove")
    assert PRESET_VIGILANCIA in cliente.cuerpos("SetPreset")[0]


def test_no_pisa_un_preset_de_vigilancia_que_ya_existe():
    cliente = ClienteFalso(presets=[(PRESET_VIGILANCIA, "7")])
    control = abrir(cliente)
    control.mover(0.5)
    control.mover(-0.5)
    assert not cliente.cuerpos("SetPreset")
    assert cliente.cuerpos("ContinuousMove")


def test_guardar_una_sola_vez_por_sesion():
    cliente = ClienteFalso(presets=[])
    control = abrir(cliente)
    control.mover(0.5)
    control.mover(0.5)
    assert len(cliente.cuerpos("SetPreset")) == 1


def test_si_setpreset_falla_no_se_mueve_y_avisa_el_bloqueo():
    cliente = ClienteFalso(presets=[])
    control = abrir(cliente)
    cliente.error = ErrorOnvif("No respondió (Timeout).")
    try:
        control.mover(0.5)
        assert False, "debía fallar"
    except ErrorOnvif as error:
        assert str(error) == MENSAJE_BLOQUEADO
    assert not cliente.cuerpos("ContinuousMove")
    assert control.movida is False


def test_tras_un_fallo_se_reintenta_en_la_proxima_tecla():
    cliente = ClienteFalso(presets=[])
    control = abrir(cliente)
    cliente.error = ErrorOnvif("Timeout")
    try:
        control.mover(0.5)
    except ErrorOnvif:
        pass
    cliente.error = None
    control.mover(0.5)
    assert cliente.cuerpos("SetPreset") and cliente.cuerpos("ContinuousMove")


def test_sin_guardar_la_posicion_no_se_manda_setpreset():
    cliente = ClienteFalso(presets=[])
    control = ControlPTZ.abrir("192.0.2.10", "usuario", "clave", enviar=cliente,
                               reloj=Reloj(), guardar_antes=False)
    control.mover(0.5)
    assert not cliente.cuerpos("SetPreset")
    assert cliente.cuerpos("ContinuousMove")


def test_volver_a_vigilancia_frena_antes_y_va_al_preset():
    cliente = ClienteFalso(presets=[(PRESET_VIGILANCIA, "7")])
    control = abrir(cliente)
    control.mover(0.5)
    assert control.ir_a_vigilancia() is True
    assert orden(cliente, "<tptz:Stop") < orden(cliente, "GotoPreset")
    assert control.movida is False


def test_preguntar_al_cerrar_solo_si_la_camara_quedo_movida(tmp_path):
    cliente = ClienteFalso(presets=[(PRESET_VIGILANCIA, "7")])
    control = abrir(cliente)
    almacen = Almacen(tmp_path, usar_env=False)
    visor = Visor([Fuente("Patio", None, control=control, id_fisica="patio")], "prueba", almacen)

    preguntas = []
    visor.preguntar_al_cerrar(preguntar=lambda nombres: preguntas.append(nombres) or True)
    assert preguntas == []                      # sin movimiento no pregunta

    control.mover(0.5)
    visor.preguntar_al_cerrar(preguntar=lambda nombres: preguntas.append(nombres) or False)
    assert preguntas == [["Patio"]]
    assert not cliente.cuerpos("GotoPreset")    # dijo que no: queda como está

    visor.preguntar_al_cerrar(preguntar=lambda nombres: True)
    assert cliente.cuerpos("GotoPreset")        # dijo que sí: vuelve
    assert control.movida is False


def test_el_visor_publica_si_la_camara_esta_movida(tmp_path):
    cliente = ClienteFalso(presets=[(PRESET_VIGILANCIA, "7")])
    control = abrir(cliente)
    almacen = Almacen(tmp_path, usar_env=False)
    visor = Visor([Fuente("Patio", None, control=control, id_fisica="patio")], "prueba", almacen)
    archivo = almacen.archivo_ptz("patio")

    visor._publicar_movidas()
    assert leer_movida(archivo) is False
    visor.fuentes[0].control.mover(0.5)
    visor._publicar_movidas()
    assert leer_movida(archivo) is True
    control.ir_a_vigilancia()
    visor._publicar_movidas()
    assert leer_movida(archivo) is False


def test_el_banner_de_movida_dice_que_las_zonas_pueden_no_coincidir():
    from vigilancia.visor import AVISO_MOVIDA
    assert "pueden no coincidir" in AVISO_MOVIDA
    assert "volver a vigilancia" in AVISO_MOVIDA.lower()


def test_guardar_posicion_se_guarda_por_camara_y_por_defecto_es_si(tmp_path):
    almacen = Almacen(tmp_path, usar_env=False)
    almacen.guardar_camara(Camara("patio", "Patio", "192.0.2.10", guardar_posicion=False), "")
    assert Almacen(tmp_path, usar_env=False).obtener("patio").guardar_posicion is False
    almacen.guardar_camara(Camara("frente", "Frente", "192.0.2.11"), "")
    assert Almacen(tmp_path, usar_env=False).obtener("frente").guardar_posicion is True


def test_n_pide_dos_pulsaciones_guarda_antes_y_queda_movida(tmp_path):
    cliente = ClienteFalso(presets=[])
    control = abrir(cliente)
    almacen = Almacen(tmp_path, usar_env=False)
    visor = Visor([Fuente("Patio", None, control=control, id_fisica="patio")], "prueba", almacen)

    visor._tecla_ptz("n")                       # una sola vez: todavía no va a inicio
    assert not cliente.cuerpos("GotoHomePosition")
    visor._tecla_ptz("n")                       # dos veces: recién ahora
    assert orden(cliente, "SetPreset") < orden(cliente, "GotoHomePosition")
    assert control.movida is True


def test_la_ventana_principal_puede_devolver_la_camara_a_vigilancia(tmp_path):
    from vigilancia import visor as modulo_visor
    cliente = ClienteFalso(presets=[(PRESET_VIGILANCIA, "7")])
    control = abrir(cliente)
    almacen = Almacen(tmp_path, usar_env=False)
    visor = Visor([Fuente("Patio", None, control=control, id_fisica="patio")], "prueba", almacen)
    control.mover(0.5)
    visor._publicar_movidas()
    assert leer_movida(almacen.archivo_ptz("patio")) is True

    escribir_movida(almacen.archivo_ptz("patio"), False)   # lo hizo el botón de la ventana principal
    visor._proxima_lectura_movida = 0.0
    visor._sincronizar_movidas()
    assert control.movida is False              # el visor deja de avisar
    preguntas = []
    visor.preguntar_al_cerrar(preguntar=lambda n: preguntas.append(n) or True)
    assert preguntas == []                      # y no vuelve a preguntar al cerrar
    assert modulo_visor.SEGUNDOS_ENTRE_LECTURAS_MOVIDA == 1.0


def test_un_error_de_disco_no_corta_el_visor(tmp_path, monkeypatch):
    from pathlib import Path
    from vigilancia.estado import escribir_movida as escribir

    def falla(self, *args, **kwargs):
        raise OSError("disco lleno")
    monkeypatch.setattr(Path, "write_text", falla)
    assert escribir(tmp_path / "patio-ptz.json", True) is False   # no levanta OSError

    cliente = ClienteFalso(presets=[(PRESET_VIGILANCIA, "7")])
    control = abrir(cliente)
    almacen = Almacen(tmp_path, usar_env=False)
    visor = Visor([Fuente("Patio", None, control=control, id_fisica="patio")], "prueba", almacen)
    control.mover(0.5)
    visor._publicar_movidas()                   # sin excepción: se reintenta en la próxima vuelta
    assert visor._movida_escrita.get("patio") is None
