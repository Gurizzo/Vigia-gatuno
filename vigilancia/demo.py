"""Modo demo: muestra cómo funciona Vigilancia sin cámara, con una escena inventada.

Uso:  python -m vigilancia.demo                    (abre una ventana con la demo)
      python -m vigilancia.demo --grabar demo.mp4  (graba la demo en un video, sin ventana)

La escena (patio, muro y portón) se dibuja con OpenCV y el gato es una foto CC0 ("Chelsea",
de Stefan van der Walt, incluida en scikit-image). Pasa por el mismo detector y la misma
lógica de seguimiento que con una cámara real; no se manda nada a Telegram.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from .configuracion import RAIZ, cargar_configuracion
from .detector import DetectorGatos
from .dibujo import ROJO, dibujar_detecciones, dibujar_texto, dibujar_zonas, escala, sin_tildes
from .estado import EstadoMotor, normalizar
from .seguimiento import ParametrosSeguimiento, MonitorGato, Zonas
from .visor import CuadroSuelto, Fuente, Visor, esperar

ANCHO, ALTO = 1280, 720
CUADROS_POR_SEGUNDO = 5
FOTO_GATO = Path(__file__).parent / "recursos" / "gato_cc0.png"

# Zonas de la escena inventada (coordenadas 0-1).
ZONAS_DEMO = Zonas(
    patio=[(0.02, 0.55), (0.98, 0.55), (0.98, 0.98), (0.02, 0.98)],
    porton=((0.55, 0.55), (0.95, 0.55)),
    signo_afuera=-1,  # afuera = arriba de la línea (la vereda)
)

# Recorrido del gato: (segundo, x, y) del punto de apoyo; None = no se ve.
RECORRIDO = [
    (0.0, 0.25, 0.85), (2.0, 0.35, 0.80), (3.5, 0.50, 0.75), (5.0, 0.68, 0.68),
    (6.0, 0.74, 0.58), (6.6, 0.76, 0.50), (7.6, 0.80, 0.40), (9.0, 0.82, 0.36),
]
DURACION = 12.0


def dibujar_escena() -> np.ndarray:
    """Patio de adoquines, muro, vereda y un portón de rejas (todo inventado)."""
    escena = np.zeros((ALTO, ANCHO, 3), np.uint8)
    limite = int(ALTO * 0.55)
    escena[:limite] = (175, 180, 178)                       # vereda
    cv2.rectangle(escena, (0, 0), (ANCHO, int(ALTO * 0.12)), (120, 125, 120), -1)  # calle
    escena[limite:] = (110, 115, 120)                       # patio
    for y in range(limite, ALTO, 28):                       # adoquines
        desplazamiento = 0 if (y // 28) % 2 else 30
        cv2.line(escena, (0, y), (ANCHO, y), (90, 95, 100), 2)
        for x in range(-desplazamiento, ANCHO, 60):
            cv2.line(escena, (x, y), (x, min(ALTO, y + 28)), (90, 95, 100), 2)
    cv2.rectangle(escena, (0, int(ALTO * 0.2)), (int(ANCHO * 0.55), limite), (200, 200, 195), -1)  # muro
    for x in range(int(ANCHO * 0.55), int(ANCHO * 0.95), 22):  # rejas del portón
        cv2.line(escena, (x, int(ALTO * 0.15)), (x, limite), (70, 70, 70), 4)
    cv2.line(escena, (int(ANCHO * 0.55), int(ALTO * 0.15)), (int(ANCHO * 0.95), int(ALTO * 0.15)),
             (70, 70, 70), 6)
    cv2.line(escena, (int(ANCHO * 0.55), limite - 4), (int(ANCHO * 0.95), limite - 4), (70, 70, 70), 8)
    cv2.putText(escena, "Escena inventada - modo demo", (20, ALTO - 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (230, 230, 230), 2)
    return escena


def posicion_en(segundo: float) -> tuple[float, float] | None:
    if segundo > RECORRIDO[-1][0]:
        return None
    for (t0, x0, y0), (t1, x1, y1) in zip(RECORRIDO, RECORRIDO[1:]):
        if t0 <= segundo <= t1:
            k = (segundo - t0) / (t1 - t0)
            return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k
    return RECORRIDO[0][1:]


def generar_cuadros():
    """(segundo, imagen) de la escena con el gato pegado en su recorrido."""
    escena = dibujar_escena()
    gato = cv2.imread(str(FOTO_GATO))
    gato = cv2.resize(gato, (210, 140))
    alto_gato, ancho_gato = gato.shape[:2]
    generador = np.random.default_rng(7)
    for i in range(int(DURACION * CUADROS_POR_SEGUNDO)):
        segundo = i / CUADROS_POR_SEGUNDO
        cuadro = escena.copy()
        posicion = posicion_en(segundo)
        if posicion:
            x = int(posicion[0] * ANCHO) - ancho_gato // 2
            y = int(posicion[1] * ALTO) - alto_gato
            cuadro[y:y + alto_gato, x:x + ancho_gato] = gato
        ruido = generador.normal(0, 4, cuadro.shape)  # un poco de ruido, como una cámara
        yield segundo, np.clip(cuadro + ruido, 0, 255).astype(np.uint8)


def dibujar_alerta(imagen: np.ndarray, texto: str) -> None:
    k = escala(imagen)
    cv2.rectangle(imagen, (0, int(ALTO * 0.88)), (ANCHO, ALTO), ROJO, -1)
    cv2.putText(imagen, texto, (int(20 * k), ALTO - int(30 * k)), cv2.FONT_HERSHEY_SIMPLEX,
                0.9 * k, (255, 255, 255), 2)


def correr_demo(grabar: str | None = None, mostrar: bool = True) -> list[str]:
    """Corre la demo. Devuelve los tipos de evento que se dispararon."""
    configuracion = cargar_configuracion()
    detector = DetectorGatos(RAIZ / configuracion.detector["modelo"],
                             configuracion.detector["confianza_minima"])
    parametros = configuracion.parametros_seguimiento()
    monitor = MonitorGato(ZONAS_DEMO, ParametrosSeguimiento(
        segundos_ausencia=parametros.segundos_ausencia, confirmaciones=parametros.confirmaciones,
        espera_entre_alertas=parametros.espera_entre_alertas,
        avisar_regreso=parametros.avisar_regreso, largo_suavizado=parametros.largo_suavizado))
    escritor = None
    if grabar:
        escritor = cv2.VideoWriter(grabar, cv2.VideoWriter_fourcc(*"mp4v"), CUADROS_POR_SEGUNDO,
                                   (ANCHO, ALTO))
    alerta, alerta_hasta, tipos = "", -1.0, []
    visor, cuadro_visor, estado = None, CuadroSuelto(), EstadoMotor()
    if mostrar:
        # Misma ventana que con una cámara real: se ajusta a la pantalla.
        visor = Visor([Fuente("Camara simulada (demo)", cuadro_visor, ZONAS_DEMO, lambda: estado)],
                      "Vigilancia - modo demo")
    print("Modo demo: escena inventada, sin cámara. Esc o q para salir.")
    try:
        for segundo, cuadro in generar_cuadros():
            detecciones = detector.detectar(cuadro)
            puntos = [d.punto_de_apoyo(ANCHO, ALTO) for d in detecciones]
            for evento in monitor.actualizar(segundo, puntos):
                tipos.append(evento.tipo)
                alerta, alerta_hasta = f"ALERTA: {evento.mensaje}", segundo + 3
                print(f"🐱 {evento.mensaje} (demo, segundo {segundo:.1f})", flush=True)
                estado.ultimo_aviso, estado.momento_aviso = alerta, time.time()
            if visor:
                estado = EstadoMotor(time.time(), monitor.lado or "", monitor.armado,
                                     normalizar(detecciones, ANCHO, ALTO),
                                     estado.ultimo_aviso, estado.momento_aviso)
                cuadro_visor.poner(cuadro)
                if not esperar(visor, 1 / CUADROS_POR_SEGUNDO):
                    break
                continue
            vista = cuadro.copy()
            dibujar_zonas(vista, ZONAS_DEMO)
            dibujar_detecciones(vista, detecciones)
            dibujar_texto(vista, f"gato: {monitor.lado or 'sin ver'}")
            if segundo <= alerta_hasta:
                dibujar_alerta(vista, sin_tildes(alerta))
            if escritor:
                escritor.write(vista)
    finally:
        if visor:
            visor.cerrar()
        if escritor:
            escritor.release()
        cv2.destroyAllWindows()
    return tipos


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    analizador = argparse.ArgumentParser(prog="vigilancia.demo", description=__doc__,
                                         formatter_class=argparse.RawDescriptionHelpFormatter)
    analizador.add_argument("--grabar", help="grabar la demo en este archivo .mp4 (sin ventana)")
    argumentos = analizador.parse_args()
    tipos = correr_demo(argumentos.grabar, mostrar=not argumentos.grabar)
    print(f"Fin de la demo. Avisos: {', '.join(tipos) or 'ninguno'}.")


if __name__ == "__main__":
    main()
