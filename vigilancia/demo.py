"""Modo demo: muestra cómo funciona Vigilancia sin cámara, con una escena inventada.

Uso:  python -m vigilancia.demo                    (ventana con 2 cámaras simuladas, en mosaico)
      python -m vigilancia.demo --camaras 1        (una sola cámara)
      python -m vigilancia.demo --grabar demo.mp4  (graba la demo en un video, sin ventana)
      python -m vigilancia.demo --casa-sola        (modo casa sola: una persona entra al patio)

La escena (patio, muro y portón) se dibuja con OpenCV. El gato de la primera cámara es una foto
CC0 ("Chelsea", de Stefan van der Walt, incluida en scikit-image); el de la segunda es el gato del
autor, recortado sin fondo y usado con su permiso. Pasa por el mismo detector y la misma
lógica de seguimiento que con una cámara real; no se manda nada a Telegram. Con 2 cámaras
usa el mismo motor que la vigilancia real (motor.py): un solo detector, por turnos; la segunda
cámara es la escena espejada y el gato cruza unos segundos después.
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
from .motor import CamaraVigilada, MotorVarias
from .seguimiento import ParametrosSeguimiento, MonitorGato, Zonas
from .visor import CuadroSuelto, Fuente, Visor, esperar

ANCHO, ALTO = 1280, 720
CUADROS_POR_SEGUNDO = 5
FOTO_GATO = Path(__file__).parent / "recursos" / "gato_cc0.png"
FOTO_GATO_AUTOR = Path(__file__).parent / "recursos" / "gato_autor.png"  # con transparencia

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
DESFASE_SEGUNDA = 6.0  # la segunda cámara simulada repite el recorrido este tiempo después
NOMBRES_DEMO = ("Patio (camara simulada)", "Fondo (camara simulada)")
ANCHO_GRABACION_VARIAS = (1284, 400)  # mosaico de 2 cámaras de 16:9 con la franja de texto


def espejar(zonas: Zonas) -> Zonas:
    """Las zonas de la escena espejada (izquierda-derecha): el lado de afuera cambia de signo."""
    return Zonas(patio=[(1 - x, y) for x, y in zonas.patio],
                 porton=tuple((1 - x, y) for x, y in zonas.porton),
                 signo_afuera=-zonas.signo_afuera)


def dibujar_escena(espejada: bool = False) -> np.ndarray:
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
    if espejada:
        escena = cv2.flip(escena, 1)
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


class Pintor:
    """Arma el cuadro de un segundo dado: la escena con el gato pegado en su recorrido."""

    def __init__(self, espejada: bool = False, semilla: int = 7, gato_del_autor: bool = False) -> None:
        self.espejada = espejada
        self.escena = dibujar_escena(espejada)
        if gato_del_autor:
            foto = cv2.imread(str(FOTO_GATO_AUTOR), cv2.IMREAD_UNCHANGED)
            alto = 190
            foto = cv2.resize(foto, (round(foto.shape[1] * alto / foto.shape[0]), alto),
                              interpolation=cv2.INTER_AREA)
            gato, self.alfa = foto[..., :3], foto[..., 3:] / 255
        else:
            gato = cv2.resize(cv2.imread(str(FOTO_GATO)), (210, 140))
            self.alfa = None
        # Sólo se espeja a Chelsea: el gato del autor espejado bajaba mucho la confianza del
        # detector (de 73-89 % a nada en algunas posiciones) y su pose no importa.
        self.gato = cv2.flip(gato, 1) if espejada and not gato_del_autor else gato
        self.generador = np.random.default_rng(semilla)

    def cuadro(self, segundo: float) -> np.ndarray:
        cuadro = self.escena.copy()
        posicion = posicion_en(segundo) if segundo >= 0 else RECORRIDO[0][1:]
        if posicion:
            alto_gato, ancho_gato = self.gato.shape[:2]
            px = 1 - posicion[0] if self.espejada else posicion[0]
            x = int(px * ANCHO) - ancho_gato // 2
            y = int(posicion[1] * ALTO) - alto_gato
            if self.alfa is None:
                cuadro[y:y + alto_gato, x:x + ancho_gato] = self.gato
            else:
                zona = cuadro[y:y + alto_gato, x:x + ancho_gato]
                cuadro[y:y + alto_gato, x:x + ancho_gato] = (
                    self.gato * self.alfa + zona * (1 - self.alfa)).astype(np.uint8)
        ruido = self.generador.normal(0, 4, cuadro.shape)  # un poco de ruido, como una cámara
        return np.clip(cuadro + ruido, 0, 255).astype(np.uint8)


def generar_cuadros():
    """(segundo, imagen) de la escena con el gato pegado en su recorrido."""
    pintor = Pintor()
    for i in range(int(DURACION * CUADROS_POR_SEGUNDO)):
        segundo = i / CUADROS_POR_SEGUNDO
        yield segundo, pintor.cuadro(segundo)


class CamaraSimulada:
    """Se comporta como LectorCamara: ultima_imagen() da el cuadro del momento actual."""

    def __init__(self, pintor: Pintor, desfase: float, reloj, inicio: float) -> None:
        self.pintor, self.desfase, self.reloj, self.inicio = pintor, desfase, reloj, inicio
        self._indice, self._imagen, self._momento = -1, None, 0.0

    def ultima_imagen(self):
        indice = int((self.reloj() - self.inicio) * CUADROS_POR_SEGUNDO)
        if indice != self._indice:
            self._indice = indice
            self._imagen = self.pintor.cuadro(indice / CUADROS_POR_SEGUNDO - self.desfase)
            self._momento = self.inicio + indice / CUADROS_POR_SEGUNDO
        return self._imagen, self._momento


def dibujar_alerta(imagen: np.ndarray, texto: str) -> None:
    k = escala(imagen)
    cv2.rectangle(imagen, (0, int(ALTO * 0.88)), (ANCHO, ALTO), ROJO, -1)
    cv2.putText(imagen, texto, (int(20 * k), ALTO - int(30 * k)), cv2.FONT_HERSHEY_SIMPLEX,
                0.9 * k, (255, 255, 255), 2)


def cargar_detector() -> tuple[DetectorGatos, ParametrosSeguimiento]:
    configuracion = cargar_configuracion()
    detector = DetectorGatos(RAIZ / configuracion.detector["modelo"],
                             configuracion.detector["confianza_minima"])
    return detector, configuracion.parametros_seguimiento()


def correr_demo_varias(cantidad: int = 2, mostrar: bool = True, reloj=time.time,
                       al_esperar=None, grabar: str | None = None) -> list[tuple[str, str]]:
    """Demo con varias cámaras simuladas y el motor real. Devuelve (cámara, tipo) de cada aviso.

    `reloj` y `al_esperar` permiten correrla sin esperar el tiempo real (pruebas). `grabar`
    guarda el mosaico (como lo dibuja el visor) en un video, en tiempo real y sin ventana.
    """
    detector, parametros = cargar_detector()
    inicio = reloj()
    eventos: list[tuple[str, str]] = []
    camaras = []
    for i in range(cantidad):
        espejada = i % 2 == 1
        zonas = espejar(ZONAS_DEMO) if espejada else ZONAS_DEMO
        nombre = NOMBRES_DEMO[i] if i < len(NOMBRES_DEMO) else f"Camara simulada {i + 1}"

        def avisar(texto, _imagen, tipo, nombre=nombre):
            eventos.append((nombre, tipo))
            print(f"🐱 {texto} — 📷 {nombre} (demo)", flush=True)

        camaras.append(CamaraVigilada(
            f"demo-{i + 1}", nombre,
            CamaraSimulada(Pintor(espejada, semilla=7 + i, gato_del_autor=espejada),
                           DESFASE_SEGUNDA * i, reloj, inicio),
            zonas, MonitorGato(zonas, parametros), avisar))
    motor = MotorVarias(camaras, detector, CUADROS_POR_SEGUNDO, reloj=reloj,
                        registrar=lambda texto: None)
    motor.ajustar_detector()
    visor = None
    fuentes = [Fuente(c.nombre, c.lector, c.zonas, (lambda c=c: c.estado)) for c in camaras]
    if mostrar:
        visor = Visor(fuentes, "Vigilancia - modo demo", mosaico=len(fuentes) > 1)
    escritor, grabador, proximo_cuadro = None, None, inicio
    if grabar:
        # El visor sin ventana: sólo se usa para componer el mosaico igual que en pantalla.
        grabador = Visor(fuentes, mosaico=True)
        grabador.ayuda_hasta = 0
        escritor = cv2.VideoWriter(grabar, cv2.VideoWriter_fourcc(*"mp4v"), CUADROS_POR_SEGUNDO,
                                   ANCHO_GRABACION_VARIAS)
    # termina unos segundos después de que el último gato salió por el portón
    fin = inicio + RECORRIDO[-1][0] + DESFASE_SEGUNDA * (cantidad - 1) + 3
    print(f"Modo demo: {cantidad} cámaras simuladas (escenas inventadas), un solo detector. "
          "Esc o q para salir.", flush=True)
    try:
        while reloj() < fin:
            # se graba desde que todas las cámaras tienen su primera imagen analizada
            if escritor and reloj() >= proximo_cuadro and all(c.analizadas for c in camaras):
                escritor.write(grabador._componer(*ANCHO_GRABACION_VARIAS))
                proximo_cuadro = max(proximo_cuadro + 1 / CUADROS_POR_SEGUNDO, reloj())
            if motor.vuelta() is None:
                if al_esperar:
                    al_esperar(motor.espera_sugerida())
                elif not esperar(visor, motor.espera_sugerida()):
                    break
            elif visor and not visor.paso(espera_ms=1):
                break
    finally:
        if visor:
            visor.cerrar()
        if escritor:
            escritor.release()
        cv2.destroyAllWindows()
    return eventos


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
    analizador.add_argument("--camaras", type=int, choices=(1, 2, 3, 4), default=2,
                            help="cuántas cámaras simular (predeterminado: 2)")
    analizador.add_argument("--casa-sola", action="store_true",
                            help="demo del modo casa sola (aviso si entra una persona)")
    analizador.add_argument("--porton", action="store_true",
                            help="demo del aviso al llegar en auto (gato sobre el riel)")
    argumentos = analizador.parse_args()
    if argumentos.casa_sola:
        from .demo_casa_sola import correr_demo_casa_sola
        avisos = correr_demo_casa_sola(mostrar=not argumentos.grabar, grabar=argumentos.grabar)
        print(f"Fin de la demo. Avisos: {', '.join(f'{t} (segundo {s:g})' for s, t in avisos) or 'ninguno'}.")
        return
    if argumentos.porton:
        from .demo_porton import correr_demo_porton
        avisos = correr_demo_porton()
        print(f"Fin de la demo. Avisos de llegada: {len(avisos)}.")
        return
    if argumentos.camaras == 1:
        tipos = correr_demo(argumentos.grabar, mostrar=not argumentos.grabar)
    else:
        tipos = [f"{tipo} ({nombre})" for nombre, tipo in correr_demo_varias(
            argumentos.camaras, mostrar=not argumentos.grabar, grabar=argumentos.grabar)]
    print(f"Fin de la demo. Avisos: {', '.join(tipos) or 'ninguno'}.")


if __name__ == "__main__":
    main()
