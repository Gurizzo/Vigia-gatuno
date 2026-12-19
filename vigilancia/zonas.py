"""Herramienta para dibujar el patio y el portón sobre una imagen de la cámara.

Uso:  python -m vigilancia.zonas [--camara ID]                (saca una imagen de la cámara)
      python -m vigilancia.zonas --camara ID --imagen foto.jpg  (usa una imagen guardada)
      python -m vigilancia.zonas --camara ID --personas         (zona del modo casa sola)
      python -m vigilancia.zonas --camara ID --porton           (sólo riel y llegada)

Pasos en la ventana:
  1. Clic izquierdo para marcar los vértices del PATIO. Enter para cerrar el polígono.
  2. Dos clics para la LÍNEA DEL PORTÓN.
  3. Un clic del lado de AFUERA del portón.
  Z deshace el último punto, Esc sale sin guardar. Se guarda en %APPDATA%\\Vigilancia\\zonas.

Con --personas se dibuja sólo la zona donde avisar si entra una persona (encima de las zonas
que ya estaban): clics y Enter; N = toda la imagen. Sin esta zona se usa la del patio.

Con --porton (aviso de llegada, ver porton.py) se dibujan, sobre las zonas que ya hay:
  4. La franja del RIEL del portón corredizo (polígono; N la saltea).
  5. La zona de LLEGADA: tu entrada frente al portón, mejor no la calle (polígono; N la saltea).
"""

from __future__ import annotations

import argparse
import sys

import cv2

from .camara import capturar_una_imagen
from .configuracion import Almacen, elegir_camara
from .division import recortar
from .dibujo import (AMARILLO, CELESTE, MAGENTA, NARANJA, ROJO, VERDE, dibujar_texto,
                     dibujar_zona_personas, dibujar_zonas)
from .geometria import lado_de_linea
from .personas import TODA_LA_IMAGEN
from .seguimiento import Zonas

VENTANA = "Vigilancia - dibujar zonas"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    analizador = argparse.ArgumentParser(prog="vigilancia.zonas")
    analizador.add_argument("--camara", help="id de la cámara")
    analizador.add_argument("--imagen", help="usar una imagen guardada en vez de la cámara")
    analizador.add_argument("--personas", action="store_true",
                            help="dibujar la zona del modo casa sola (aviso de personas)")
    analizador.add_argument("--porton", action="store_true",
                            help="dibujar sólo el riel y la zona de llegada (aviso de llegada)")
    argumentos = analizador.parse_args()
    almacen = Almacen()
    camara = elegir_camara(almacen, argumentos.camara)
    zonas_previas = almacen.cargar_zonas(camara.id)
    if argumentos.personas and zonas_previas is None:
        raise SystemExit(f"«{camara.nombre}» no tiene zonas: dibujar primero el patio y el portón.")
    if argumentos.imagen:
        imagen = cv2.imread(argumentos.imagen)
        if imagen is None:
            raise SystemExit(f"No se pudo leer {argumentos.imagen}")
    else:
        print(f"Sacando una imagen de '{camara.nombre}'…")
        imagen = capturar_una_imagen(almacen.url_rtsp(camara), camara.transporte)
        if imagen is None:
            raise SystemExit("No llegó imagen de la cámara. Revisar la IP, el usuario y la clave.")

    if camara.id != camara.id_credencial:  # una mitad de una cámara dividida: sólo su parte
        imagen = recortar(imagen, camara.dividir, camara.parte)

    if argumentos.personas:
        dibujar_personas_zona(imagen, almacen, camara, zonas_previas)
        cv2.destroyAllWindows()
        return

    if argumentos.porton:
        dibujar_porton(almacen, camara, imagen)
        return

    alto, ancho = imagen.shape[:2]
    patio: list[tuple[float, float]] = []
    porton: list[tuple[float, float]] = []
    afuera: list[tuple[float, float]] = []
    etapa = ["patio"]

    def al_hacer_clic(evento, x, y, _banderas, _param):
        if evento != cv2.EVENT_LBUTTONDOWN:
            return
        punto = (x / ancho, y / alto)
        if etapa[0] == "patio":
            patio.append(punto)
        elif etapa[0] == "porton":
            porton.append(punto)
            if len(porton) == 2:
                etapa[0] = "afuera"
        elif etapa[0] == "afuera":
            afuera.append(punto)
            etapa[0] = "listo"

    cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(VENTANA, min(ancho, 1280), min(alto, 720))
    cv2.setMouseCallback(VENTANA, al_hacer_clic)
    instrucciones = {
        "patio": "1) Clic en los vertices del PATIO. Enter para cerrar. Z deshace.",
        "porton": "2) Dos clics: extremos de la LINEA DEL PORTON.",
        "afuera": "3) Un clic del lado de AFUERA del porton.",
        "listo": "Listo. Enter guarda, Z rehace el ultimo paso, Esc sale.",
    }

    while True:
        vista = imagen.copy()
        px = [(int(x * ancho), int(y * alto)) for x, y in patio]
        for i, p in enumerate(px):
            cv2.circle(vista, p, 5, VERDE, -1)
            if i:
                cv2.line(vista, px[i - 1], p, VERDE, 2)
        if etapa[0] != "patio" and len(px) > 2:
            cv2.line(vista, px[-1], px[0], VERDE, 2)
        for p in porton:
            cv2.circle(vista, (int(p[0] * ancho), int(p[1] * alto)), 6, ROJO, -1)
        if len(porton) == 2:
            cv2.line(vista, *[(int(p[0] * ancho), int(p[1] * alto)) for p in porton], ROJO, 3)
        for p in afuera:
            cv2.putText(vista, "AFUERA", (int(p[0] * ancho), int(p[1] * alto)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, AMARILLO, 2)
        dibujar_texto(vista, instrucciones[etapa[0]])
        cv2.imshow(VENTANA, vista)

        tecla = cv2.waitKey(30) & 0xFF
        if tecla == 27 or cv2.getWindowProperty(VENTANA, cv2.WND_PROP_VISIBLE) < 1:
            print("Salí sin guardar.")
            break
        if tecla in (ord("z"), ord("Z")):
            if etapa[0] == "patio" and patio:
                patio.pop()
            elif etapa[0] == "porton":
                if porton:
                    porton.pop()
                else:
                    etapa[0] = "patio"
            elif etapa[0] in ("afuera", "listo"):
                afuera.clear()
                porton.pop()
                etapa[0] = "porton"
        if tecla in (13, 10):
            if etapa[0] == "patio" and len(patio) >= 3:
                etapa[0] = "porton"
            elif etapa[0] == "listo":
                a, b = porton
                signo = 1 if lado_de_linea(afuera[0], a, b) > 0 else -1
                # Las zonas de personas, del riel y de llegada no cambian al redibujar el patio.
                zonas = Zonas(patio=patio, porton=(a, b), signo_afuera=signo,
                              personas=zonas_previas.personas if zonas_previas else [],
                              riel=zonas_previas.riel if zonas_previas else [],
                              llegada=zonas_previas.llegada if zonas_previas else [])
                almacen.guardar_zonas(camara.id, zonas)
                resultado = imagen.copy()
                dibujar_zonas(resultado, zonas)
                vista_previa = almacen.archivo_zonas(camara.id).with_suffix(".jpg")
                cv2.imwrite(str(vista_previa), resultado)
                print(f"Zonas de '{camara.nombre}' guardadas.")
                break
    cv2.destroyAllWindows()


def dibujar_personas_zona(imagen, almacen: Almacen, camara, zonas: Zonas) -> None:
    """Polígono del modo casa sola sobre las zonas que ya hay. Enter guarda, N = toda la imagen."""
    alto, ancho = imagen.shape[:2]
    fondo = imagen.copy()
    dibujar_zonas(fondo, zonas)
    puntos: list[tuple[float, float]] = []

    def al_hacer_clic(evento, x, y, _banderas, _param):
        if evento == cv2.EVENT_LBUTTONDOWN:
            puntos.append((x / ancho, y / alto))

    cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(VENTANA, min(ancho, 1280), min(alto, 720))
    cv2.setMouseCallback(VENTANA, al_hacer_clic)
    while True:
        vista = fondo.copy()
        px = [(int(x * ancho), int(y * alto)) for x, y in puntos]
        for i, p in enumerate(px):
            cv2.circle(vista, p, 5, MAGENTA, -1)
            if i:
                cv2.line(vista, px[i - 1], p, MAGENTA, 2)
        if len(px) > 2:
            cv2.line(vista, px[-1], px[0], MAGENTA, 1)
        dibujar_texto(vista, "Clics: zona donde avisar si entra una PERSONA. Enter guarda.")
        dibujar_texto(vista, "Z deshace. N = toda la imagen (incluye la calle). Esc sale.", 1)
        cv2.imshow(VENTANA, vista)
        tecla = cv2.waitKey(30) & 0xFF
        if tecla == 27 or cv2.getWindowProperty(VENTANA, cv2.WND_PROP_VISIBLE) < 1:
            print("Salí sin guardar.")
            return
        if tecla in (ord("z"), ord("Z")) and puntos:
            puntos.pop()
        if tecla in (ord("n"), ord("N")):
            puntos[:] = TODA_LA_IMAGEN
        if tecla in (13, 10, ord("n"), ord("N")) and len(puntos) >= 3:
            zonas.personas = list(puntos)
            almacen.guardar_zonas(camara.id, zonas)
            resultado = imagen.copy()
            dibujar_zonas(resultado, zonas)
            dibujar_zona_personas(resultado, zonas.personas)
            cv2.imwrite(str(almacen.archivo_zonas(camara.id).with_suffix(".jpg")), resultado)
            print(f"Zona de personas de '{camara.nombre}' guardada"
                  + (": toda la imagen." if zonas.personas == TODA_LA_IMAGEN else "."))
            return


def dibujar_poligono(imagen, base: Zonas | None, instruccion: str, color) -> list | None:
    """Polígono con clics (Enter cierra, Z deshace, N saltea = devuelve []). Esc = None."""
    alto, ancho = imagen.shape[:2]
    puntos: list[tuple[float, float]] = []

    def al_hacer_clic(evento, x, y, _banderas, _param):
        if evento == cv2.EVENT_LBUTTONDOWN:
            puntos.append((x / ancho, y / alto))

    cv2.setMouseCallback(VENTANA, al_hacer_clic)
    while True:
        vista = imagen.copy()
        if base:
            dibujar_zonas(vista, base)
        px = [(int(x * ancho), int(y * alto)) for x, y in puntos]
        for i, p in enumerate(px):
            cv2.circle(vista, p, 6, color, -1)
            if i:
                cv2.line(vista, px[i - 1], p, color, 3)
        if len(px) > 2:
            cv2.line(vista, px[-1], px[0], color, 2)
        dibujar_texto(vista, instruccion)
        cv2.imshow(VENTANA, vista)
        tecla = cv2.waitKey(30) & 0xFF
        if tecla == 27 or cv2.getWindowProperty(VENTANA, cv2.WND_PROP_VISIBLE) < 1:
            return None
        if tecla in (ord("z"), ord("Z")) and puntos:
            puntos.pop()
        if tecla in (ord("n"), ord("N")):
            return []
        if tecla in (13, 10) and len(puntos) >= 3:
            return puntos


def dibujar_porton(almacen: Almacen, camara, imagen) -> None:
    """Riel y llegada sobre las zonas que ya tiene la cámara (hace falta el patio antes)."""
    zonas = almacen.cargar_zonas(camara.id)
    if zonas is None:
        raise SystemExit(f"'{camara.nombre}' no tiene zonas: dibujar primero el patio y el portón.")
    alto, ancho = imagen.shape[:2]
    cv2.namedWindow(VENTANA, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(VENTANA, min(ancho, 1280), min(alto, 720))
    riel = dibujar_poligono(imagen, zonas, "4) Franja del RIEL del porton: clics y Enter. "
                            "N = esta camara no ve el riel. Z deshace.", NARANJA)
    if riel is None:
        print("Salí sin guardar.")
        cv2.destroyAllWindows()
        return
    zonas.riel = riel
    llegada = dibujar_poligono(imagen, zonas, "5) Zona de LLEGADA: tu entrada frente al porton "
                               "(no la calle). Clics y Enter. N = no ve la llegada.", CELESTE)
    cv2.destroyAllWindows()
    if llegada is None:
        print("Salí sin guardar.")
        return
    zonas.llegada = llegada
    almacen.guardar_zonas(camara.id, zonas)
    resultado = imagen.copy()
    dibujar_zonas(resultado, zonas)
    cv2.imwrite(str(almacen.archivo_zonas(camara.id).with_suffix(".jpg")), resultado)
    partes = [n for n, p in (("riel", riel), ("llegada", llegada)) if p]
    print(f"Zonas del portón de '{camara.nombre}' guardadas: {', '.join(partes) or 'ninguna'}.")


if __name__ == "__main__":
    main()
