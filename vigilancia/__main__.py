"""Motor de vigilancia: mira todas las cámaras a la vez, sigue al gato y avisa.

Lo normal es usar la ventana (python -m vigilancia.interfaz), que lanza este motor.
Uso directo:
  python -m vigilancia                               vigilar todas las cámaras marcadas
  python -m vigilancia --camara ID                   vigilar una sola
  python -m vigilancia --mostrar                     vigilar mostrando la imagen (mosaico)
  python -m vigilancia --camara ID --captura         guardar una imagen con detecciones y salir
  python -m vigilancia --video x.mp4 --camara ID     usar un video grabado (con las zonas de ID)
  python -m vigilancia --probar-aviso                mandar un aviso de prueba y salir

Un solo proceso y un solo detector para todas las cámaras (ver motor.py): cada cámara tiene
su lector, sus zonas y su estado; si una se cae, las demás siguen.
"""

from __future__ import annotations

import argparse
import sys
import time

import cv2

from .alertas import Avisador, AvisoTelegram, borrar_evidencias_viejas, imagen_de_prueba
from .camara import LectorCamara
from .configuracion import (RAIZ, Almacen, Camara, Configuracion, cargar_configuracion,
                            camaras_a_vigilar, elegir_camara)
from .detector import DetectorGatos, desde_configuracion
from .comandos import EscuchaComandos
from .estado import texto_gatos
from .dibujo import (AMARILLO, ROJO, VERDE, dibujar_detecciones, dibujar_personas, dibujar_texto,
                     dibujar_zona_personas, dibujar_zonas, sin_tildes)
from .division import lector_para
from .motor import CamaraVigilada, MotorVarias
from .porton import GATO, LIBRE, ParametrosPorton, VigiaPorton
from .seguimiento import MonitorGato
from .visor import CuadroSuelto, Fuente, Visor, esperar


def leer_argumentos() -> argparse.Namespace:
    analizador = argparse.ArgumentParser(prog="vigilancia", description=__doc__,
                                         formatter_class=argparse.RawDescriptionHelpFormatter)
    analizador.add_argument("--camara", help="id de una cámara (sin esto: todas las marcadas)")
    analizador.add_argument("--mostrar", action="store_true", help="mostrar la ventana con la imagen")
    analizador.add_argument("--video", help="archivo de video en vez de la cámara (con --camara)")
    analizador.add_argument("--probar-aviso", action="store_true", help="mandar un aviso de prueba")
    analizador.add_argument("--captura", action="store_true",
                            help="guardar una imagen con detecciones y salir")
    return analizador.parse_args()


def dibujar_evidencia(camara: CamaraVigilada, imagen, detecciones):
    """La foto del aviso: zonas, recuadros y de qué cámara es."""
    vista = imagen.copy()
    dibujar_zonas(vista, camara.zonas)
    dibujar_detecciones(vista, detecciones)
    monitor = camara.monitor
    dibujar_texto(vista, sin_tildes(f"{camara.nombre} - "
                                    + texto_gatos(len(detecciones), monitor.lado, monitor.armado)))
    return vista


def dibujar_evidencia_personas(camara: CamaraVigilada, imagen, personas):
    """La foto del aviso del modo casa sola: la zona y cada persona recuadrada."""
    vista = imagen.copy()
    dibujar_zona_personas(vista, camara.zonas.zona_personas)
    dibujar_personas(vista, personas)
    dibujar_texto(vista, sin_tildes(f"{camara.nombre} - persona en el patio"))
    return vista


class LimpiezaEvidencias:
    """Con `dias_evidencias` > 0 (ajustes.yaml o config.yaml), borra las fotos viejas al arrancar y cada hora."""

    def __init__(self, almacen: Almacen, dias: float) -> None:
        self.carpeta, self.dias, self.proxima = almacen.carpeta / "evidencias", dias, 0.0

    def revisar(self) -> None:
        if self.dias <= 0 or time.monotonic() < self.proxima:
            return
        self.proxima = time.monotonic() + 3600
        borradas = borrar_evidencias_viejas(self.carpeta, self.dias)
        if borradas:
            print(f"Borré {borradas} foto(s) de evidencia de más de {self.dias:g} días.", flush=True)


class RecargaCasaSola:
    """Lleva al motor los cambios del modo casa sola (ventana o Telegram) sin reiniciarlo."""

    def __init__(self, almacen: Almacen, motor: MotorVarias) -> None:
        self.almacen, self.motor = almacen, motor
        self.momento = almacen.momento_ajustes()
        self.proxima = 0.0

    def revisar(self) -> None:
        ahora = time.monotonic()
        if ahora < self.proxima:
            return
        self.proxima = ahora + 1
        momento = self.almacen.momento_ajustes()
        if momento != self.momento:
            self.momento = momento
            self.motor.cambiar_casa_sola(self.almacen.casa_sola())


def escuchar_telegram(configuracion: Configuracion, almacen: Almacen,
                      telegram: AvisoTelegram) -> EscuchaComandos | None:
    """/casasola on|off desde el chat configurado (sólo si Telegram está configurado)."""
    if not configuracion.alertas.get("telegram") or not telegram.configurado:
        return None
    if not configuracion.alertas.get("comandos_telegram", True):
        return None
    print("Telegram: se puede prender o apagar el modo casa sola con /casasola on | off "
          "(sólo desde tu chat).", flush=True)
    return EscuchaComandos(telegram, almacen.chat_telegram(), almacen.cambiar_casa_sola,
                           almacen.casa_sola).iniciar()


def dibujar_riel(recorte, cajas, estado: str):
    """Foto del aviso de llegada: el recorte del riel con el gato marcado y el estado."""
    vista = recorte.copy()
    color = {GATO: ROJO, LIBRE: VERDE}.get(estado, AMARILLO)
    k = max(1.0, vista.shape[1] / 900)
    for x1, y1, x2, y2, confianza in cajas:
        cv2.rectangle(vista, (int(x1), int(y1)), (int(x2), int(y2)), color, int(2 * k))
        cv2.putText(vista, f"gato {confianza:.0%}", (int(x1), max(int(15 * k), int(y1 - 6 * k))),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6 * k, color, int(2 * k))
    cv2.rectangle(vista, (0, 0), (vista.shape[1] - 1, vista.shape[0] - 1), color, int(4 * k))
    return vista


def preparar_porton(parametros: ParametrosPorton, almacen: Almacen,
                    vigiladas: list[CamaraVigilada]) -> VigiaPorton | None:
    """El aviso de llegada, si está activado y sus dos cámaras se vigilan y tienen sus zonas."""
    if not parametros.activo:
        return None
    ids = {c.id: c for c in vigiladas}
    riel, llegada = ids.get(parametros.camara_riel), ids.get(parametros.camara_llegada)
    problema = None
    if riel is None or llegada is None:
        problema = "la cámara del riel y la de llegada tienen que estar marcadas para vigilar"
    elif len(riel.zonas.riel) < 3:
        problema = f"falta dibujar la zona del riel en «{riel.nombre}»"
    elif len(llegada.zonas.llegada) < 3:
        problema = f"falta dibujar la zona de llegada en «{llegada.nombre}»"
    if problema:
        print(f"Aviso de llegada desactivado: {problema}.", flush=True)
        return None
    print(f"Aviso de llegada: riel en «{riel.nombre}», llegada en «{llegada.nombre}».", flush=True)
    return VigiaPorton(parametros, riel.zonas.riel, llegada.zonas.llegada, dibujar_riel)


def preparar_camara(camara: Camara, lector, configuracion: Configuracion, almacen: Almacen,
                    telegram: AvisoTelegram, prueba: bool = False) -> CamaraVigilada:
    zonas = almacen.cargar_zonas(camara.id)
    if zonas is None:
        raise SystemExit(f"La cámara '{camara.nombre}' no tiene zonas. Dibujarlas primero.")
    # Con un video grabado, los avisos salen marcados para no confundirlos con uno real.
    origen = f"{camara.nombre}, PRUEBA con video" if prueba else camara.nombre
    avisador = Avisador(configuracion.alertas, telegram, almacen.carpeta_evidencias(camara.id),
                        origen)
    return CamaraVigilada(camara.id, camara.nombre, lector, zonas,
                          MonitorGato(zonas, configuracion.parametros_seguimiento()),
                          avisador.avisar, almacen.archivo_estado(camara.id), dibujar_evidencia,
                          dibujar_personas=dibujar_evidencia_personas)


def guardar_captura(camara: Camara, almacen: Almacen, detector: DetectorGatos,
                    video: str | None) -> None:
    if video:
        _, imagen = cv2.VideoCapture(video).read()
    else:
        lector = LectorCamara(almacen.url_rtsp(camara), camara.transporte, camara.nombre).iniciar()
        print(f"Conectando con '{camara.nombre}' ({camara.ip})…")
        try:
            imagen = lector.esperar_imagen(20)
        finally:
            lector.detener()
    if imagen is None:
        raise SystemExit("No llegó imagen de la cámara. Revisar la IP, el usuario y la clave.")
    detecciones = detector.detectar(imagen)
    vista = imagen.copy()
    zonas = almacen.cargar_zonas(camara.id)
    if zonas:
        dibujar_zonas(vista, zonas)
    dibujar_detecciones(vista, detecciones)
    carpeta = almacen.carpeta_capturas()
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / time.strftime(f"{camara.id}_%Y-%m-%d_%H-%M-%S.jpg")
    cv2.imwrite(str(ruta), vista)
    print(f"{len(detecciones)} gato(s) detectado(s). Imagen en {ruta}")


def vigilar_video(camara: Camara, video: str, motor: MotorVarias, mostrar: bool,
                  almacen: Almacen) -> None:
    """Un video grabado se analiza cuadro por cuadro, con el tiempo del video."""
    vigilada = motor.camaras[0]
    fuente = cv2.VideoCapture(video)
    cuadro = vigilada.lector
    visor = (Visor([Fuente(camara.nombre, cuadro, vigilada.zonas, lambda: vigilada.estado)],
                   f"Vigilancia - {camara.nombre}", almacen) if mostrar else None)
    try:
        while True:
            ok, imagen = fuente.read()
            if not ok:
                break
            cuadro.poner(imagen)
            motor.analizar(vigilada, imagen, fuente.get(cv2.CAP_PROP_POS_MSEC) / 1000)
            if not esperar(visor, 0.0):
                break
    finally:
        if visor:
            visor.cerrar()


def vigilar_camaras(motor: MotorVarias, lectores: list[LectorCamara], mostrar: bool,
                    almacen: Almacen, dias_evidencias: float = 0) -> None:
    visor = None
    recarga = RecargaCasaSola(almacen, motor)
    limpieza = LimpiezaEvidencias(almacen, dias_evidencias)
    if mostrar:
        # El visor muestra el video a todos los cuadros que manda cada cámara; la detección
        # sigue a su ritmo. Con varias cámaras, mosaico (M o un clic cambian la vista).
        fuentes = [Fuente(c.nombre, c.lector, c.zonas, (lambda c=c: c.estado))
                   for c in motor.camaras]
        titulo = ("Vigilancia - todas las camaras" if len(fuentes) > 1
                  else f"Vigilancia - {fuentes[0].nombre}")
        visor = Visor(fuentes, titulo, almacen, mosaico=len(fuentes) > 1)
    nombres = ", ".join(f"'{c.nombre}'" for c in motor.camaras)
    print(f"Vigilando {len(motor.camaras)} cámara(s): {nombres}.", flush=True)
    try:
        while True:
            recarga.revisar()
            limpieza.revisar()
            if motor.vuelta() is None:
                if not esperar(visor, motor.espera_sugerida()):
                    break
            elif visor and not visor.paso(espera_ms=1):
                break
    finally:
        if visor:
            visor.cerrar()
        for lector in lectores:
            lector.detener()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    argumentos = leer_argumentos()
    configuracion = cargar_configuracion()
    almacen = Almacen()
    telegram = AvisoTelegram(almacen.token_telegram(), almacen.chat_telegram())

    if argumentos.probar_aviso:
        avisador = Avisador(configuracion.alertas, telegram, almacen.carpeta_evidencias("prueba"))
        avisador.avisar("Aviso de prueba de Vigilancia.", imagen_de_prueba(), "prueba")
        return

    detector = desde_configuracion(RAIZ, configuracion.detector)
    if argumentos.captura or argumentos.video:
        camara = elegir_camara(almacen, argumentos.camara)
        if argumentos.captura:
            guardar_captura(camara, almacen, detector, argumentos.video)
            return
        camaras = [camara]
    else:
        camaras = camaras_a_vigilar(almacen, argumentos.camara)

    compartidos: dict = {}  # una conexión por cámara física, aunque tenga dos vistas
    vigiladas = []
    for camara in camaras:
        if argumentos.video:
            lector = CuadroSuelto()
        else:
            lector = lector_para(camara, compartidos, lambda c: LectorCamara(
                almacen.url_rtsp(c), c.transporte, c.nombre))
        vigiladas.append(preparar_camara(camara, lector, configuracion, almacen, telegram,
                                         prueba=bool(argumentos.video)))
    lectores = list(compartidos.values())
    porton = None if argumentos.video else preparar_porton(almacen.porton(), almacen, vigiladas)
    motor = MotorVarias(vigiladas, detector, configuracion.detector["imagenes_por_segundo"],
                        minutos_aviso_caida=configuracion.alertas.get("minutos_camara_caida", 5),
                        casa_sola=almacen.casa_sola(),
                        porton=porton)
    motor.ajustar_detector(int(configuracion.detector.get("hilos", 0) or 0))
    if motor.casa_sola.activo:
        print(f"Modo casa sola ACTIVADO ({motor.casa_sola.describir_cuando()}): aviso si entra "
              "una persona.", flush=True)
    escucha = None if argumentos.video else escuchar_telegram(configuracion, almacen, telegram)
    try:
        if argumentos.video:
            vigilar_video(camaras[0], argumentos.video, motor, argumentos.mostrar, almacen)
        else:
            for lector in lectores:
                print(f"Conectando con {lector.nombre}…", flush=True)
                lector.iniciar()
            vigilar_camaras(motor, lectores, argumentos.mostrar, almacen,
                            almacen.dias_evidencias(float(configuracion.alertas.get("dias_evidencias", 0) or 0)))
    except KeyboardInterrupt:
        pass
    finally:
        if escucha:
            escucha.detener()
        motor.borrar_estados()
        cv2.destroyAllWindows()
        print("Fin de la vigilancia.", flush=True)


if __name__ == "__main__":
    main()
