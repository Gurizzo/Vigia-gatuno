"""Motor de vigilancia de una cámara: la mira, sigue al gato y avisa.

Lo normal es usar la ventana (python -m vigilancia.interfaz), que lanza este motor.
Uso directo:
  python -m vigilancia [--camara ID]                 vigilar (sin ventana)
  python -m vigilancia --camara ID --mostrar         vigilar mostrando la imagen
  python -m vigilancia --camara ID --captura         guardar una imagen con detecciones y salir
  python -m vigilancia --video x.mp4 --camara ID     usar un video grabado (con las zonas de ID)
  python -m vigilancia --probar-aviso                mandar un aviso de prueba y salir
"""

from __future__ import annotations

import argparse
import sys
import time

import cv2

from .alertas import Avisador, AvisoTelegram, imagen_de_prueba
from .camara import LectorCamara
from .configuracion import RAIZ, Almacen, cargar_configuracion, elegir_camara
from .detector import DetectorGatos
from .dibujo import dibujar_detecciones, dibujar_texto, dibujar_zonas
from .estado import EstadoMotor, escribir_estado, normalizar
from .seguimiento import MonitorGato
from .visor import CuadroSuelto, Fuente, Visor, esperar


def leer_argumentos() -> argparse.Namespace:
    analizador = argparse.ArgumentParser(prog="vigilancia", description=__doc__,
                                         formatter_class=argparse.RawDescriptionHelpFormatter)
    analizador.add_argument("--camara", help="id de la cámara (si hay una sola, no hace falta)")
    analizador.add_argument("--mostrar", action="store_true", help="mostrar la ventana con la imagen")
    analizador.add_argument("--video", help="archivo de video en vez de la cámara")
    analizador.add_argument("--probar-aviso", action="store_true", help="mandar un aviso de prueba")
    analizador.add_argument("--captura", action="store_true",
                            help="guardar una imagen con detecciones y salir")
    return analizador.parse_args()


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

    camara = elegir_camara(almacen, argumentos.camara)
    # Con un video grabado, los avisos salen marcados para no confundirlos con uno real.
    origen = f"{camara.nombre}, PRUEBA con video" if argumentos.video else camara.nombre
    avisador = Avisador(configuracion.alertas, telegram, almacen.carpeta_evidencias(camara.id),
                        origen)
    detector = DetectorGatos(RAIZ / configuracion.detector["modelo"],
                             configuracion.detector["confianza_minima"])
    zonas = almacen.cargar_zonas(camara.id)
    if zonas is None and not argumentos.captura:
        raise SystemExit(f"La cámara '{camara.nombre}' no tiene zonas. Dibujarlas primero.")
    monitor = MonitorGato(zonas, configuracion.parametros_seguimiento()) if zonas else None

    if argumentos.video:
        fuente = cv2.VideoCapture(argumentos.video)
        lector = None
    else:
        fuente = None
        lector = LectorCamara(almacen.url_rtsp(camara), camara.transporte).iniciar()
        print(f"Conectando con '{camara.nombre}' ({camara.ip})…")
        if lector.esperar_imagen(20) is None:
            lector.detener()
            raise SystemExit("No llegó imagen de la cámara. Revisar la IP, el usuario y la clave.")

    if argumentos.captura:
        if lector:
            imagen, _ = lector.ultima_imagen()
        else:
            _, imagen = fuente.read()
        try:
            detecciones = detector.detectar(imagen)
            vista = imagen.copy()
            if zonas:
                dibujar_zonas(vista, zonas)
            dibujar_detecciones(vista, detecciones)
            carpeta = almacen.carpeta_capturas()
            carpeta.mkdir(parents=True, exist_ok=True)
            ruta = carpeta / time.strftime(f"{camara.id}_%Y-%m-%d_%H-%M-%S.jpg")
            cv2.imwrite(str(ruta), vista)
            print(f"{len(detecciones)} gato(s) detectado(s). Imagen en {ruta}")
        finally:
            if lector:
                lector.detener()
        return

    intervalo = 1 / configuracion.detector["imagenes_por_segundo"]
    momento_anterior = 0.0
    archivo_estado = almacen.archivo_estado(camara.id)
    estado = EstadoMotor()
    visor = None
    if argumentos.mostrar:
        # La imagen se muestra del tamaño de la ventana, a todos los cuadros que manda la cámara;
        # la detección sigue a su ritmo (imagenes_por_segundo).
        fuente_visor = lector or CuadroSuelto()
        visor = Visor([Fuente(camara.nombre, fuente_visor, zonas, lambda: estado)],
                      f"Vigilancia - {camara.nombre}", almacen)
    print(f"Vigilando '{camara.nombre}'.")
    try:
        while True:
            if lector:
                imagen, momento = lector.ultima_imagen()
                if imagen is None or momento == momento_anterior:
                    if not esperar(visor, 0.05):
                        break
                    continue
                if time.time() - momento > 10:
                    if not esperar(visor, 0.5):  # la imagen está vieja: la cámara se cortó
                        break
                    continue
                momento_anterior = momento
            else:
                ok, imagen = fuente.read()
                if not ok:
                    break
                momento = fuente.get(cv2.CAP_PROP_POS_MSEC) / 1000
                if visor:
                    fuente_visor.poner(imagen)

            inicio = time.time()
            alto, ancho = imagen.shape[:2]
            detecciones = detector.detectar(imagen)
            puntos = [d.punto_de_apoyo(ancho, alto) for d in detecciones]
            eventos = monitor.actualizar(momento, puntos)

            estado = EstadoMotor(time.time(), monitor.lado or "", monitor.armado,
                                 normalizar(detecciones, ancho, alto),
                                 estado.ultimo_aviso, estado.momento_aviso)
            if eventos:
                vista = imagen.copy()
                dibujar_zonas(vista, zonas)
                dibujar_detecciones(vista, detecciones)
                estado_texto = monitor.lado or "sin ver"
                dibujar_texto(vista, f"gato: {estado_texto}{' (armado)' if monitor.armado else ''}")
                for evento in eventos:
                    avisador.avisar(evento.mensaje, vista, evento.tipo)
                estado.ultimo_aviso, estado.momento_aviso = eventos[-1].mensaje, time.time()
            escribir_estado(archivo_estado, estado)

            restante = intervalo - (time.time() - inicio) if lector else 0.0
            if not esperar(visor, max(0.0, restante)):
                break
    except KeyboardInterrupt:
        pass
    finally:
        if visor:
            visor.cerrar()
        if lector:
            lector.detener()
        archivo_estado.unlink(missing_ok=True)
        cv2.destroyAllWindows()
        print(f"Fin de la vigilancia de '{camara.nombre}'.")


if __name__ == "__main__":
    main()
