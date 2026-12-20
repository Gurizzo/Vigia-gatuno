"""Visor en vivo: la imagen de una o varias cámaras, siempre del tamaño de la ventana.

  python -m vigilancia.visor --camara ID        una cámara
  python -m vigilancia.visor --todas            todas en mosaico
  python -m vigilancia.visor --calidad alta     flujo principal en vez del liviano

Teclas: A ajustar a la ventana · 1 tamaño real (100 %) · F11, F o doble clic pantalla completa
· M mosaico · Tab o flechas otra cámara · H ayuda · Esc sale de pantalla completa o cierra.
En el mosaico, un clic en una cámara la muestra sola. En 100 %, el mouse elige qué parte se ve.

El visor no detecta: muestra el flujo liviano y dibuja lo que publica el motor de vigilancia
(ver estado.py). Si la cámara no se está vigilando, muestra sólo el video y las zonas.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import cv2
import numpy as np

from .camara import LectorCamara
from .configuracion import Almacen, elegir_camara
from .descubrimiento import ErrorOnvif
from .division import lector_para
from .dibujo import (ROJO, dibujar_detecciones_en_vista, dibujar_personas_en_vista,
                     dibujar_zonas_en_vista, sin_tildes, texto_con_borde)
from .estado import EstadoMotor, escribir_movida, leer_estado, leer_movida, texto_gatos
from .pantallas import (activar_dpi, area_de_trabajo, area_para_imagen, bordes_de_ventana,
                        maximizada)
from .ptz import VELOCIDAD, ControlPTZ
from .seguimiento import Zonas
from .vista import Rect, ajustar, celdas, componer, limitar_a_area, tamanio_100, tamanio_inicial

FONDO = (20, 20, 20)
TECLA_F11 = 0x7A0000
FLECHA_IZQUIERDA, FLECHA_DERECHA = 0x250000, 0x270000
AYUDA_PTZ = ("I/J/K/L mover | U/O zoom | P volver a vigilancia | N inicio | "
             "G (dos veces) guardar vigilancia | T/Y (dos veces) luz on/off")
AVISO_MOVIDA = "La cámara se movió: las zonas pueden no coincidir. P: volver a vigilancia"
TECLAS_PTZ = "ijklnopgtuy"
CONFIRMAR_PTZ = {"g": "guardar esta posición como la de vigilancia",
                 "n": "ir a la posición de inicio",
                 "t": "encender la luz o sirena", "y": "apagar la luz o sirena"}
SEGUNDOS_ENTRE_LECTURAS_MOVIDA = 1.0  # cada cuánto se relee si la ventana volvió a vigilancia
AYUDA = "A ajustar | 1 tamano real | F11 pantalla completa | M mosaico | Tab otra camara | Esc salir"


@dataclass
class Fuente:
    """Una cámara para el visor: de dónde sale la imagen y de dónde el estado del motor."""
    nombre: str
    lector: object                                # cualquier cosa con ultima_imagen()
    zonas: Zonas | None = None
    obtener_estado: Callable[[], EstadoMotor | None] = lambda: None
    al_cerrar: Callable[[], None] = lambda: None
    control: ControlPTZ | None = None   # PTZ de la cámara física (None si no tiene)
    id_fisica: str = ""                 # id de la cámara física (para el aviso en la ventana)
    _momentos: deque = field(default_factory=lambda: deque(maxlen=60))

    def imagen(self) -> np.ndarray | None:
        imagen, momento = self.lector.ultima_imagen()
        if imagen is not None and (not self._momentos or momento != self._momentos[-1]):
            self._momentos.append(momento)
        return imagen

    def cuadros_por_segundo(self) -> float:
        recientes = [m for m in self._momentos if m > self._momentos[-1] - 2] if self._momentos else []
        if len(recientes) < 2:
            return 0.0
        return (len(recientes) - 1) / max(recientes[-1] - recientes[0], 1e-6)


class CuadroSuelto:
    """Fuente para imágenes que no vienen de una cámara (un video grabado, la demo)."""

    def __init__(self) -> None:
        self._imagen, self._momento = None, 0.0

    def poner(self, imagen: np.ndarray) -> None:
        self._imagen, self._momento = imagen, time.time()

    def ultima_imagen(self):
        return self._imagen, self._momento


def esperar(visor: "Visor | None", segundos: float) -> bool:
    """Espera atendiendo la ventana (si hay). Devuelve False si el usuario la cerró."""
    if not visor:
        time.sleep(segundos)
        return True
    limite = time.time() + segundos
    while True:
        if not visor.paso(espera_ms=10):
            return False
        if time.time() >= limite:
            return True


def estado_desde_archivo(almacen: Almacen, id_camara: str) -> Callable[[], EstadoMotor | None]:
    """Lee el JSON del motor como mucho 5 veces por segundo."""
    archivo = almacen.archivo_estado(id_camara)
    cache = {"momento": 0.0, "estado": None}

    def obtener() -> EstadoMotor | None:
        if time.time() - cache["momento"] > 0.2:
            cache["estado"], cache["momento"] = leer_estado(archivo), time.time()
        return cache["estado"]
    return obtener


class Visor:
    def __init__(self, fuentes: list[Fuente], titulo: str = "Vigilancia - en vivo",
                 almacen: Almacen | None = None, mosaico: bool = False) -> None:
        self.fuentes = fuentes
        self.titulo = sin_tildes(titulo)  # el título de la ventana tampoco admite tildes
        self.almacen = almacen              # para recordar tamaño y posición
        self.indice = 0
        self.mosaico = mosaico and len(fuentes) > 1
        self.modo = "ajustar"               # o "100"
        self.pantalla_completa = False
        self.centro = (0.5, 0.5)            # en 100 %: qué parte de la imagen se ve
        self.ayuda_hasta = time.time() + 6
        self.ultimo_rect: Rect | None = None
        self._revisado = 0.0
        self._celdas: list[Rect] = []
        self._clic: tuple[int, int] | None = None
        self._doble_clic = False
        self._abierta = False
        self._aviso_ptz: tuple[str, float] = ("", 0.0)
        self._movida_escrita: dict[str, bool] = {}
        self._confirmar, self._confirmar_hasta = "", 0.0

    # --- ventana ------------------------------------------------------------------------
    def abrir(self, ancho_imagen: int = 1280, alto_imagen: int = 720) -> None:
        activar_dpi()
        # FREERATIO: el visor arma él mismo la imagen del tamaño exacto de la ventana.
        cv2.namedWindow(self.titulo, cv2.WINDOW_NORMAL | cv2.WINDOW_FREERATIO | cv2.WINDOW_GUI_NORMAL)
        cv2.imshow(self.titulo, np.full((alto_imagen // 4, ancho_imagen // 4, 3), FONDO, np.uint8))
        cv2.waitKey(1)  # que exista la ventana, para medir su marco
        guardado = self.almacen.ventana_visor() if self.almacen else None
        if guardado:
            centro = (guardado[0] + guardado[2] // 2, guardado[1] + guardado[3] // 2)
            rect = limitar_a_area(guardado, self._area(centro))
        else:
            rect = tamanio_inicial(ancho_imagen, alto_imagen, self._area(None))
        self._colocar(rect)
        cv2.setMouseCallback(self.titulo, self._mouse)
        self._abierta = True

    def _colocar(self, rect: Rect) -> None:
        """Ubica el área de la imagen en `rect` (moveWindow mueve el marco, no el área)."""
        x, y, ancho, alto = rect
        cv2.resizeWindow(self.titulo, ancho, alto)
        cv2.moveWindow(self.titulo, x, y)
        cv2.imshow(self.titulo, np.full((alto, ancho, 3), FONDO, np.uint8))
        cv2.waitKey(1)
        actual = self._rect()
        if actual and (actual[0], actual[1]) != (x, y):
            cv2.moveWindow(self.titulo, 2 * x - actual[0], 2 * y - actual[1])
            cv2.waitKey(1)
        self.ultimo_rect = self._rect() or rect

    def _area(self, punto: tuple[int, int] | None) -> Rect:
        """Donde puede ir la imagen en el monitor del punto: área de trabajo menos el marco."""
        return area_para_imagen(area_de_trabajo(punto), bordes_de_ventana(self.titulo))

    def _rect(self) -> Rect | None:
        try:
            x, y, ancho, alto = cv2.getWindowImageRect(self.titulo)
        except cv2.error:
            return None
        return (x, y, ancho, alto) if ancho > 0 and alto > 0 else None

    def _vigilar_tamanio(self) -> None:
        """Una vez por segundo: que la ventana no sea más grande que su pantalla."""
        if self.pantalla_completa or time.time() - self._revisado < 1:
            return
        self._revisado = time.time()
        rect = self._rect()
        if not rect or maximizada(self.titulo):
            return
        area = self._area((rect[0] + rect[2] // 2, rect[1] + rect[3] // 2))
        if rect[2] > area[2] or rect[3] > area[3] or rect[1] < area[1]:
            self._colocar(limitar_a_area(rect, area))
            rect = self.ultimo_rect
        self.ultimo_rect = rect

    def _alternar_pantalla_completa(self) -> None:
        self.pantalla_completa = not self.pantalla_completa
        cv2.setWindowProperty(self.titulo, cv2.WND_PROP_FULLSCREEN,
                              cv2.WINDOW_FULLSCREEN if self.pantalla_completa else cv2.WINDOW_NORMAL)
        self._revisado = time.time()

    def _mouse(self, evento, x, y, _banderas, _param) -> None:
        if evento == cv2.EVENT_LBUTTONDBLCLK:
            self._doble_clic = True
        elif evento == cv2.EVENT_LBUTTONUP:
            self._clic = (x, y)
        elif evento == cv2.EVENT_MOUSEMOVE and self.modo == "100":
            rect = self._rect()
            if rect:
                self.centro = (min(1, max(0, x / rect[2])), min(1, max(0, y / rect[3])))

    def cerrar(self) -> None:
        try:
            if self.almacen and self.ultimo_rect:
                self.almacen.guardar_ventana_visor(self.ultimo_rect)
            if self._abierta:
                # Si la cerró la X, OpenCV ya la destruyó: destroyWindow lanzaría cv2.error.
                try:
                    cv2.destroyWindow(self.titulo)
                except cv2.error:
                    pass
        finally:
            self._abierta = False
            for fuente in self.fuentes:
                fuente.al_cerrar()

    # --- dibujo -------------------------------------------------------------------------
    def _dibujar_camara(self, fuente: Fuente, ancho: int, alto: int, chico: bool) -> np.ndarray:
        imagen = fuente.imagen()
        if imagen is None:
            lienzo = np.full((alto, ancho, 3), FONDO, np.uint8)
            estado = fuente.obtener_estado()
            caida = estado and estado.vigente() and not estado.conectada
            texto_con_borde(lienzo, f"{fuente.nombre}: "
                            f"{'sin imagen (reconectando)' if caida else 'conectando...'}", (10, 30))
            return lienzo
        alto_img, ancho_img = imagen.shape[:2]
        if self.modo == "100" and not chico:
            t = tamanio_100(ancho_img, alto_img, ancho, alto, self.centro)
        else:
            t = ajustar(ancho_img, alto_img, ancho, alto)
        lienzo = componer(imagen, t, ancho, alto, FONDO)
        if fuente.zonas:
            dibujar_zonas_en_vista(lienzo, t, fuente.zonas)
        estado = fuente.obtener_estado()
        ahora = time.time()
        if estado and estado.vigente(ahora):
            dibujar_detecciones_en_vista(lienzo, t, estado.detecciones_vigentes(ahora))
            linea = sin_tildes(texto_gatos(len(estado.detecciones_vigentes(ahora)), estado.lado,
                                            estado.armado))
            if estado.casa_sola:
                dibujar_personas_en_vista(lienzo, t, estado.personas_vigentes(ahora),
                                          fuente.zonas.zona_personas if fuente.zonas else ())
                linea += " - casa sola"
            if not estado.conectada:
                linea = "vigilancia sin imagen de esta camara (reconectando)"
            if estado.ultimo_aviso and ahora - estado.momento_aviso < 8:
                cv2.rectangle(lienzo, (0, alto - 40), (ancho, alto), ROJO, -1)
                texto_con_borde(lienzo, estado.ultimo_aviso, (10, alto - 13), 0.7)
        else:
            linea = "sin vigilar (solo video)"
        franja = lienzo[:36]
        franja[:] = (franja * 0.45).astype(np.uint8)  # fondo oscuro para que se lea el texto
        texto_con_borde(lienzo, f"{fuente.nombre} - {linea}", (10, 25), 0.55 if chico else 0.65)
        fps = f"{fuente.cuadros_por_segundo():.0f} fps"
        if not chico:
            fps += f" | {'100 %' if self.modo == '100' else f'{t.escala:.0%}'}"
        (ancho_texto, _), _ = cv2.getTextSize(fps, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        texto_con_borde(lienzo, fps, (ancho - ancho_texto - 10, 25), 0.55)
        return lienzo

    def _componer(self, ancho: int, alto: int) -> np.ndarray:
        if not self.mosaico:
            actual = self.fuentes[self.indice]
            lienzo = self._dibujar_camara(actual, ancho, alto, chico=False)
            if actual.control and actual.control.movida:
                cv2.rectangle(lienzo, (0, 36), (ancho, 66), ROJO, -1)
                texto_con_borde(lienzo, AVISO_MOVIDA, (10, 58), 0.55)
            if actual.control and time.time() < self.ayuda_hasta:
                texto_con_borde(lienzo, AYUDA_PTZ, (10, alto - 28), 0.5)
            texto, hasta = self._aviso_ptz
            if texto and time.time() < hasta:
                texto_con_borde(lienzo, texto, (10, alto - 70 if alto > 150 else alto - 10), 0.55)
        else:
            lienzo = np.full((alto, ancho, 3), FONDO, np.uint8)
            self._celdas = celdas(ancho, alto, len(self.fuentes))
            for fuente, (x, y, w, h) in zip(self.fuentes, self._celdas):
                lienzo[y:y + h, x:x + w] = self._dibujar_camara(fuente, w, h, chico=True)
        if time.time() < self.ayuda_hasta:
            texto_con_borde(lienzo, AYUDA, (10, alto - 50 if alto > 120 else alto - 10), 0.5)
        return lienzo

    # --- bucle --------------------------------------------------------------------------
    def paso(self, espera_ms: int = 15) -> bool:
        """Dibuja un cuadro y atiende teclado y mouse. Devuelve False cuando hay que cerrar."""
        if not self._abierta:
            primera = next((f.imagen() for f in self.fuentes if f.imagen() is not None), None)
            self.abrir(*(primera.shape[1::-1] if primera is not None else (1280, 720)))
        try:
            visible = cv2.getWindowProperty(self.titulo, cv2.WND_PROP_VISIBLE)
        except cv2.error:
            return False  # la X ya destruyó la ventana: salir limpio, sin cartel
        if visible < 1:
            return False
        self._vigilar_tamanio()
        self._revisar_ptz()
        rect = self._rect() or self.ultimo_rect
        imagen = self._componer(rect[2], rect[3])
        try:
            cv2.imshow(self.titulo, imagen)
        except cv2.error:
            return False  # se cerró entre dos cuadros

        if self._doble_clic:
            self._doble_clic, self._clic = False, None
            self._alternar_pantalla_completa()
        if self._clic and self.mosaico:
            x, y = self._clic
            for i, (cx, cy, w, h) in enumerate(self._celdas):
                if cx <= x < cx + w and cy <= y < cy + h:
                    self.indice, self.mosaico = i, False
        self._clic = None

        tecla = cv2.waitKeyEx(espera_ms)
        if tecla == -1:
            return True
        letra = chr(tecla).lower() if 0 <= tecla < 256 else ""
        if tecla == 27:
            if self.pantalla_completa:
                self._alternar_pantalla_completa()
            else:
                return False
        elif letra == "q":
            return False
        elif tecla == TECLA_F11 or letra == "f":
            self._alternar_pantalla_completa()
        elif letra == "a":
            self.modo = "ajustar"
        elif letra == "1":
            self.modo = "100"
        elif letra == "m" and len(self.fuentes) > 1:
            self.mosaico = not self.mosaico
        elif tecla in (9, FLECHA_DERECHA) and len(self.fuentes) > 1:
            self.indice, self.mosaico = (self.indice + 1) % len(self.fuentes), False
        elif tecla == FLECHA_IZQUIERDA and len(self.fuentes) > 1:
            self.indice, self.mosaico = (self.indice - 1) % len(self.fuentes), False
        elif letra == "h":
            self.ayuda_hasta = time.time() + 6
        elif letra in TECLAS_PTZ:
            self._tecla_ptz(letra)
        return True

    # --- PTZ (cámaras que lo tienen por ONVIF) -------------------------------------------------
    def _revisar_ptz(self) -> None:
        for fuente in self.fuentes:
            if fuente.control:
                self._ejecutar_ptz(fuente.control.revisar_parada)
        self._sincronizar_movidas()

    def _sincronizar_movidas(self) -> None:
        """Relee cada segundo el archivo: si el botón «Volver a vigilancia» de la ventana principal
        dejó la cámara en vigilancia, el visor deja de avisar y no vuelve a preguntar."""
        if time.time() < getattr(self, "_proxima_lectura_movida", 0.0):
            return
        self._proxima_lectura_movida = time.time() + SEGUNDOS_ENTRE_LECTURAS_MOVIDA
        if self.almacen is None:
            return
        for fuente in self.fuentes:
            if fuente.control is not None and fuente.control.movida and fuente.id_fisica:
                if not leer_movida(self.almacen.archivo_ptz(fuente.id_fisica)):
                    fuente.control.movida = False
                    self._movida_escrita[fuente.id_fisica] = False

    def _ejecutar_ptz(self, accion) -> None:
        try:
            accion()
        except ErrorOnvif as error:
            self._aviso(f"PTZ: {error}")
        self._publicar_movidas()

    def _publicar_movidas(self) -> None:
        """Deja en un archivo si cada cámara está fuera de vigilancia (la ventana principal lo muestra)."""
        if self.almacen is None:
            return
        for fuente in self.fuentes:
            if fuente.control is None or not fuente.id_fisica:
                continue
            if self._movida_escrita.get(fuente.id_fisica) != fuente.control.movida:
                # Si el disco falla, se reintenta en la próxima vuelta; nunca corta el visor.
                if escribir_movida(self.almacen.archivo_ptz(fuente.id_fisica), fuente.control.movida):
                    self._movida_escrita[fuente.id_fisica] = fuente.control.movida

    def preguntar_al_cerrar(self, preguntar=None) -> None:
        """Si alguna cámara quedó fuera de vigilancia, pregunta si vuelve antes de cerrar."""
        movidas = [f for f in self.fuentes if f.control is not None and f.control.movida]
        if not movidas:
            return
        preguntar = preguntar or _preguntar_volver
        if not preguntar([f.nombre for f in movidas]):
            return
        for fuente in movidas:
            try:
                if not fuente.control.ir_a_vigilancia():
                    print(f"No hay posición de vigilancia guardada en «{fuente.nombre}».", flush=True)
            except ErrorOnvif as error:
                print(f"No se pudo volver a vigilancia de «{fuente.nombre}» ({error}).", flush=True)
        self._publicar_movidas()

    def _aviso(self, texto: str) -> None:
        self._aviso_ptz = (sin_tildes(texto), time.time() + 4)

    def _tecla_ptz(self, letra: str) -> None:
        """Atiende una tecla PTZ de la cámara que se ve (si no tiene PTZ, no pasa nada)."""
        control = self.fuentes[self.indice].control
        if control is None:
            return
        if self.mosaico:
            self._aviso("PTZ: elegí una cámara (Tab) para moverla")
            return
        acciones = {
            "i": lambda: control.mover(0, VELOCIDAD), "k": lambda: control.mover(0, -VELOCIDAD),
            "j": lambda: control.mover(-VELOCIDAD, 0), "l": lambda: control.mover(VELOCIDAD, 0),
            "u": lambda: control.mover(0, 0, VELOCIDAD), "o": lambda: control.mover(0, 0, -VELOCIDAD),
            "n": control.ir_a_inicio,
            "p": lambda: self._aviso("" if control.ir_a_vigilancia() else
                                     "No hay posición de vigilancia: movela y apretá G"),
            "g": lambda: (control.guardar_vigilancia(), self._aviso("Posición de vigilancia guardada")),
            "t": lambda: control.luz(True),
            "y": lambda: control.luz(False),
        }
        if letra in CONFIRMAR_PTZ:
            # Acciones que cambian la cámara o prenden algo: hay que apretar la tecla dos veces.
            if self._confirmar == letra and time.time() < self._confirmar_hasta:
                self._confirmar = ""
            else:
                self._confirmar, self._confirmar_hasta = letra, time.time() + 4
                self._aviso(f"Apretá {letra.upper()} otra vez para {CONFIRMAR_PTZ[letra]}")
                return
        else:
            self._confirmar = ""
        self._ejecutar_ptz(acciones[letra])


def _preguntar_volver(nombres: list[str]) -> bool:
    """Pregunta antes de cerrar si vuelve a vigilancia (ventana chica de Tk, sin ventana principal)."""
    from tkinter import Tk, messagebox
    raiz = Tk()
    raiz.withdraw()
    try:
        return messagebox.askyesno(
            "Vigilancia", "La cámara quedó fuera de la posición de vigilancia y las zonas pueden "
            "no coincidir.\n\n¿Volver a vigilancia antes de cerrar?", parent=raiz)
    finally:
        raiz.destroy()


def _abrir_ptz(almacen: Almacen, camara) -> ControlPTZ | None:
    """PTZ por ONVIF de la cámara física. Si no tiene o no responde, la vista sigue sin PTZ."""
    fisica = almacen.obtener_fisica(camara)
    try:
        return ControlPTZ.abrir(fisica.ip, fisica.usuario, almacen.clave(fisica),
                                guardar_antes=fisica.guardar_posicion,
                                movida=leer_movida(almacen.archivo_ptz(fisica.id)))
    except Exception as error:  # nunca tumbar la vista por el PTZ; sin detalles (credenciales)
        print(f"PTZ no disponible para «{fisica.nombre}» ({type(error).__name__}).", flush=True)
        return None


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    analizador = argparse.ArgumentParser(prog="vigilancia.visor", description=__doc__,
                                         formatter_class=argparse.RawDescriptionHelpFormatter)
    analizador.add_argument("--camara", help="id de la cámara (si hay una sola, no hace falta)")
    analizador.add_argument("--todas", action="store_true", help="todas las cámaras en mosaico")
    analizador.add_argument("--calidad", choices=("liviana", "alta"), default="liviana",
                            help="liviana: flujo secundario, más fluido (predeterminado)")
    argumentos = analizador.parse_args()
    almacen = Almacen()
    camaras = almacen.vistas() if argumentos.todas else [elegir_camara(almacen, argumentos.camara)]
    if not camaras:
        raise SystemExit("No hay cámaras cargadas.")
    liviano = argumentos.calidad == "liviana"
    compartidos: dict = {}  # una conexión por cámara física (las dos mitades comparten)
    controles: dict = {}    # PTZ por cámara física: None si no lo tiene
    fuentes = []
    for camara in camaras:
        lector = lector_para(camara, compartidos, lambda c: LectorCamara(
            almacen.url_rtsp(c, liviano), c.transporte, f"visor {c.nombre}").iniciar())
        if camara.id_credencial not in controles:
            controles[camara.id_credencial] = _abrir_ptz(almacen, camara)
        fuentes.append(Fuente(camara.nombre, lector, almacen.cargar_zonas(camara.id),
                              estado_desde_archivo(almacen, camara.id), lambda: None,
                              control=controles[camara.id_credencial],
                              id_fisica=camara.id_credencial))
    print(f"Visor abierto ({len(fuentes)} cámara(s), calidad {argumentos.calidad}).")
    titulo = "Vigilancia - todas las camaras" if argumentos.todas else f"Vigilancia - {camaras[0].nombre}"
    visor = Visor(fuentes, titulo, almacen, mosaico=argumentos.todas)
    try:
        while visor.paso():
            pass
    except KeyboardInterrupt:
        pass
    except cv2.error as error:  # un error de OpenCV no esperado: al log, y se cierra limpio
        print(f"Error de OpenCV en el visor: {error}", flush=True)
    finally:
        try:
            visor.preguntar_al_cerrar()
        finally:
            # Pase lo que pase con la pregunta, siempre se cierra la ventana y se sueltan las cámaras.
            visor.cerrar()
            for lector in compartidos.values():
                lector.detener()
        print("Visor cerrado.")


if __name__ == "__main__":
    main()
