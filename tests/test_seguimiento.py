"""Pruebas de la lógica de cruce y ausencia con recorridos inventados (sin cámara)."""

from vigilancia.geometria import lado_de_linea, punto_en_poligono, segmentos_se_cruzan
from vigilancia.seguimiento import (AUSENTE, CRUZO_PORTON, VOLVIO, MonitorGato,
                                    ParametrosSeguimiento, Zonas)

# Escena inventada: el patio ocupa la mitad izquierda; el portón es una línea vertical
# en x=0.5 entre y=0.3 y y=0.7. Afuera queda a la derecha (x > 0.5).
PATIO = [(0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0)]
PORTON = ((0.5, 0.3), (0.5, 0.7))
SIGNO_AFUERA = 1 if lado_de_linea((0.9, 0.5), *PORTON) > 0 else -1


def nuevo_monitor(**kwargs) -> MonitorGato:
    parametros = ParametrosSeguimiento(**{"segundos_ausencia": 30, "confirmaciones": 2,
                                          "espera_entre_alertas": 100, "largo_suavizado": 1,
                                          **kwargs})
    return MonitorGato(Zonas(PATIO, PORTON, SIGNO_AFUERA), parametros)


def recorrer(monitor: MonitorGato, pasos):
    """pasos: lista de (tiempo, puntos). Devuelve todos los eventos en orden."""
    eventos = []
    for tiempo, puntos in pasos:
        eventos += monitor.actualizar(tiempo, puntos)
    return eventos


def tipos(eventos):
    return [e.tipo for e in eventos]


# --- geometría --------------------------------------------------------------------------
def test_punto_en_poligono():
    assert punto_en_poligono((0.2, 0.5), PATIO)
    assert not punto_en_poligono((0.8, 0.5), PATIO)


def test_segmentos_se_cruzan():
    assert segmentos_se_cruzan((0.4, 0.5), (0.6, 0.5), *PORTON)
    assert not segmentos_se_cruzan((0.4, 0.9), (0.6, 0.9), *PORTON)  # pasa por debajo


# --- cruce del portón ------------------------------------------------------------------
def test_cruza_el_porton_hacia_afuera_avisa_una_vez():
    monitor = nuevo_monitor()
    eventos = recorrer(monitor, [
        (0, [(0.2, 0.5)]), (1, [(0.3, 0.5)]), (2, [(0.45, 0.5)]),
        (3, [(0.6, 0.5)]), (4, [(0.7, 0.5)]), (5, [(0.8, 0.5)]),
    ])
    assert tipos(eventos) == [CRUZO_PORTON]
    assert eventos[0].tiempo == 4  # se confirma con la segunda detección afuera


def test_un_solo_cuadro_afuera_no_alcanza():
    """Un falso positivo aislado del otro lado no dispara alerta."""
    monitor = nuevo_monitor()
    eventos = recorrer(monitor, [
        (0, [(0.4, 0.5)]), (1, [(0.4, 0.5)]), (2, [(0.6, 0.5)]),
        (3, [(0.4, 0.5)]), (4, [(0.4, 0.5)]),
    ])
    assert eventos == []


def test_salir_por_fuera_del_porton_no_es_cruce():
    """Pasa al lado de afuera por donde no está el portón (por debajo): no es cruce."""
    monitor = nuevo_monitor(segundos_ausencia=1000)
    eventos = recorrer(monitor, [
        (0, [(0.4, 0.9)]), (1, [(0.45, 0.9)]), (2, [(0.6, 0.9)]), (3, [(0.7, 0.9)]),
    ])
    assert CRUZO_PORTON not in tipos(eventos)


def test_entrar_desde_afuera_no_avisa():
    monitor = nuevo_monitor()
    eventos = recorrer(monitor, [
        (0, [(0.8, 0.5)]), (1, [(0.7, 0.5)]), (2, [(0.4, 0.5)]), (3, [(0.3, 0.5)]),
    ])
    assert eventos == []


def test_espera_entre_alertas_evita_repetir():
    monitor = nuevo_monitor(segundos_ausencia=1000, avisar_regreso=False)
    ida = [(0.4, 0.5), (0.4, 0.5), (0.7, 0.5), (0.7, 0.5)]
    pasos = [(t, [p]) for t, p in enumerate(ida + ida)]
    assert tipos(recorrer(monitor, pasos)) == [CRUZO_PORTON]


# --- ausencia ---------------------------------------------------------------------------
def test_deja_de_verse_en_el_patio_avisa_ausencia():
    monitor = nuevo_monitor()
    pasos = [(0, [(0.2, 0.5)]), (1, [(0.2, 0.5)])] + [(t, []) for t in range(2, 40)]
    eventos = recorrer(monitor, pasos)
    assert tipos(eventos) == [AUSENTE]
    assert eventos[0].tiempo == 31  # 30 s después de la última vez que se lo vio


def test_ausencia_no_se_dispara_si_sigue_viendose():
    monitor = nuevo_monitor()
    pasos = [(t, [(0.2, 0.5)] if t % 10 == 0 else []) for t in range(0, 100)]
    # Se lo ve cada 10 s, menos que los 30 s de ausencia.
    pasos[1] = (1, [(0.2, 0.5)])
    assert recorrer(monitor, pasos) == []


def test_falso_positivo_aislado_no_arma_la_ausencia():
    """Un solo cuadro con 'gato' no alcanza para empezar a contar la ausencia."""
    monitor = nuevo_monitor()
    pasos = [(0, [(0.2, 0.5)])] + [(t, []) for t in range(1, 100)]
    assert recorrer(monitor, pasos) == []


def test_avisa_cuando_vuelve_despues_de_la_ausencia():
    monitor = nuevo_monitor()
    pasos = ([(0, [(0.2, 0.5)]), (1, [(0.2, 0.5)])] + [(t, []) for t in range(2, 40)]
             + [(40, [(0.2, 0.5)])])
    assert tipos(recorrer(monitor, pasos)) == [AUSENTE, VOLVIO]


def test_despues_de_cruzar_no_avisa_tambien_ausencia():
    monitor = nuevo_monitor()
    pasos = ([(0, [(0.4, 0.5)]), (1, [(0.4, 0.5)]), (2, [(0.7, 0.5)]), (3, [(0.7, 0.5)])]
             + [(t, []) for t in range(4, 100)])
    assert tipos(recorrer(monitor, pasos)) == [CRUZO_PORTON]


def test_avisa_aunque_otro_gato_quede_quieto_en_el_patio():
    """Caso real: un gato (o algo parecido) quieto en el patio no debe tapar al que sale."""
    monitor = nuevo_monitor(segundos_ausencia=1000)
    quieto = (0.2, 0.5)
    recorrido = [(0.4, 0.5), (0.42, 0.5), (0.6, 0.5), (0.7, 0.5), (0.8, 0.5)]
    pasos = [(t, [quieto, p] if t % 2 else [p, quieto]) for t, p in enumerate(recorrido)]
    assert tipos(recorrer(monitor, pasos)) == [CRUZO_PORTON]


def test_avisa_cuando_vuelve_a_entrar_por_el_porton():
    monitor = nuevo_monitor(segundos_ausencia=1000)
    ida_y_vuelta = [(0.4, 0.5), (0.4, 0.5), (0.7, 0.5), (0.7, 0.5), (0.4, 0.5), (0.4, 0.5)]
    assert tipos(recorrer(monitor, [(t, [p]) for t, p in enumerate(ida_y_vuelta)])) == \
        [CRUZO_PORTON, VOLVIO]


def test_gato_quieto_afuera_no_avisa():
    monitor = nuevo_monitor(segundos_ausencia=1000)
    pasos = [(t, [(0.3, 0.5), (0.9, 0.1)]) for t in range(10)]
    assert recorrer(monitor, pasos) == []
    assert monitor.lado == "afuera"  # hay un gato confirmado afuera (sin cruzar el portón)


def test_pista_que_no_se_ve_se_olvida():
    monitor = nuevo_monitor(segundos_ausencia=1000)
    recorrer(monitor, [(0, [(0.3, 0.5)]), (1, [(0.3, 0.5)])])
    recorrer(monitor, [(t, []) for t in range(2, 10)])
    assert monitor.posicion is None
