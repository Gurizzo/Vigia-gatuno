"""Detector de gatos con YOLOX (Apache-2.0): YOLOX-M de Megvii y, de respaldo, YOLOX-S.

Ambos son modelos ONNX (ver `modelos/LEEME.md`): YOLOX-M sale de los Releases de
Megvii-BaseDetection/YOLOX y YOLOX-S, del OpenCV Model Zoo.

Corre local, en el procesador, con el módulo DNN de OpenCV. Clase COCO 15 = "cat".

Para la escena entera de una cámara (`detectar_escena`) la imagen se puede partir en un
mosaico de recortes superpuestos: el modelo trabaja a 640 px y una imagen de 2304 px reducida
a 640 deja al gato, visto desde arriba, en unos pocos píxeles. Las cajas de todos los recortes
se unen con NMS (ver `unir_cajas`). Ahí también se filtran las personas falsas: una caja es
persona sólo si «persona» le gana a gato y a perro, y no se solapa con un animal.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

CLASE_PERSONA = 0
CLASE_GATO = 15
CLASE_PERRO = 16
# Vehículos de COCO (para el aviso de llegada al portón): ver porton.CLASES_VEHICULO.
from .porton import CLASES_VEHICULO  # noqa: E402,F401
TAMANIO_ENTRADA = 640
ESTRIDES = (8, 16, 32)
# Orden de los colores que espera el modelo. YOLOX se entrenó con imágenes BGR (como las lee
# OpenCV); medido en la cámara real, con RGB el gato sacaba puntajes mucho más bajos.
BGR, RGB = "bgr", "rgb"
SOLAPE_MOSAICO = 0.2      # fracción de cada recorte que se repite con el vecino
# El mosaico sólo parte imágenes grandes: cada recorte tiene que medir al menos esto de largo.
# Una de 2304 px se parte en 2; una de 1280 (la demo) o el flujo liviano, no: ahí el modelo ya
# ve bastante grande al gato y partirla sólo corta personas y autos por la mitad.
LADO_MINIMO_RECORTE = 960
UMBRAL_ANIMAL = 0.25      # un animal con este puntaje ya anula una «persona» encima suyo
SOLAPE_PERSONA_ANIMAL = 0.3  # parte de la caja de la persona tapada por el animal


@dataclass
class Deteccion:
    x1: float
    y1: float
    x2: float
    y2: float
    confianza: float
    clase: int = CLASE_GATO

    def punto_de_apoyo(self, ancho: int, alto: int) -> tuple[float, float]:
        """Centro del borde de abajo del recuadro (donde apoya las patas), normalizado 0-1."""
        return ((self.x1 + self.x2) / 2 / ancho, self.y2 / alto)


def recortes_mosaico(ancho: int, alto: int, piezas: int,
                     solape: float = SOLAPE_MOSAICO) -> list[tuple[int, int, int, int]]:
    """Recortes (x, y, ancho, alto) en píxeles que cubren la imagen con hasta `piezas` pedazos
    (menos si la imagen es chica, ver LADO_MINIMO_RECORTE).

    Se elige la grilla (columnas × filas = piezas) que deja los recortes más cuadrados, porque
    el modelo trabaja con una entrada cuadrada. Cada recorte se superpone `solape` con el
    vecino, así un gato justo en el borde entra entero en alguno.
    """
    piezas = max(1, min(int(piezas), round(max(ancho, alto) / LADO_MINIMO_RECORTE)))
    if piezas == 1:
        return [(0, 0, ancho, alto)]

    def medidas(columnas: int, filas: int) -> tuple[int, int]:
        return (int(round(ancho / (columnas - (columnas - 1) * solape))),
                int(round(alto / (filas - (filas - 1) * solape))))

    grillas = [(c, piezas // c) for c in range(1, piezas + 1) if piezas % c == 0]
    columnas, filas = min(grillas, key=lambda g: abs(np.log(medidas(*g)[0] / medidas(*g)[1])))
    ancho_recorte, alto_recorte = medidas(columnas, filas)
    xs = np.linspace(0, ancho - ancho_recorte, columnas).round().astype(int) if columnas > 1 else [0]
    ys = np.linspace(0, alto - alto_recorte, filas).round().astype(int) if filas > 1 else [0]
    return [(int(x), int(y), min(ancho_recorte, ancho - int(x)), min(alto_recorte, alto - int(y)))
            for y in ys for x in xs]


def _area(caja) -> float:
    return max(0.0, caja[2] - caja[0]) * max(0.0, caja[3] - caja[1])


def _interseccion(a, b) -> float:
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def unir_cajas(cajas: np.ndarray, puntajes: np.ndarray, umbral_iou: float = 0.45,
               contenida: float = 0.7) -> list[int]:
    """Índices de las cajas que quedan (de mayor a menor puntaje) al unir los recortes.

    NMS común (se descarta la que se solapa más de `umbral_iou` con una mejor) y además se
    descarta la caja que queda adentro de otra mejor en más de `contenida` de su área: en el
    borde de un recorte el modelo ve medio gato y da una caja chica dentro de la del gato
    entero que vio el recorte vecino.
    """
    orden = np.argsort(-np.asarray(puntajes, dtype=float), kind="stable")
    quedan: list[int] = []
    for i in orden:
        caja = cajas[i]
        area = _area(caja)
        repetida = False
        for j in quedan:
            comun = _interseccion(caja, cajas[j])
            union = area + _area(cajas[j]) - comun
            if (union > 0 and comun / union > umbral_iou) or (area > 0 and comun / area > contenida):
                repetida = True
                break
        if not repetida:
            quedan.append(int(i))
    return quedan


def descartar_personas_sobre_animales(personas: list["Deteccion"], animales: list["Deteccion"],
                                      solape: float = SOLAPE_PERSONA_ANIMAL) -> list["Deteccion"]:
    """Saca las personas cuya caja está tapada (más de `solape` de su área) por un gato o perro:
    visto desde arriba, un gato caminando a veces le da «persona» al modelo."""
    def tapada(persona: Deteccion) -> bool:
        caja = (persona.x1, persona.y1, persona.x2, persona.y2)
        area = _area(caja)
        return area > 0 and any(
            _interseccion(caja, (a.x1, a.y1, a.x2, a.y2)) / area > solape for a in animales)
    return [p for p in personas if not tapada(p)]


class DetectorGatos:
    def __init__(self, ruta_modelo: str | Path, confianza_minima: float = 0.35,
                 mosaico: int = 1, perro_es_gato: bool = True, colores: str = BGR) -> None:
        ruta_modelo = Path(ruta_modelo)
        if not ruta_modelo.exists():
            raise SystemExit(f"No está el modelo {ruta_modelo}. Ver modelos/LEEME.md para bajarlo.")
        self._red = cv2.dnn.readNet(str(ruta_modelo))
        self.confianza_minima = confianza_minima
        # Recortes por imagen en detectar_escena (1 = la imagen entera, como antes).
        self.mosaico = max(1, int(mosaico))
        # Un gato visto desde arriba muchas veces sale «perro»: se cuentan juntos como animal.
        # Un perro de verdad también cuenta como gato (al usuario no le molesta); lo que
        # importa es que ninguno de los dos salga como persona.
        self.perro_es_gato = bool(perro_es_gato)
        self.colores = RGB if str(colores).lower() == RGB else BGR
        self._grillas, self._estrides = self._armar_grillas()

    @property
    def pasadas_por_imagen(self) -> int:
        """Cuántas veces corre el modelo por cada imagen de una cámara (para los hilos)."""
        return self.mosaico

    @staticmethod
    def _armar_grillas() -> tuple[np.ndarray, np.ndarray]:
        grillas, estrides = [], []
        for estride in ESTRIDES:
            lado = TAMANIO_ENTRADA // estride
            xs, ys = np.meshgrid(np.arange(lado), np.arange(lado))
            grillas.append(np.stack((xs, ys), 2).reshape(-1, 2))
            estrides.append(np.full((lado * lado, 1), estride))
        return (np.concatenate(grillas).astype(np.float32),
                np.concatenate(estrides).astype(np.float32))

    def medir(self, veces: int = 2) -> float:
        """Segundos que tarda una detección (con una imagen inventada del tamaño de la cámara)."""
        imagen = np.full((1296, 2304, 3), 114, np.uint8)
        self.detectar_escena(imagen, {CLASE_GATO: self.confianza_minima})  # la primera tarda más
        inicio = time.perf_counter()
        for _ in range(veces):
            self.detectar_escena(imagen, {CLASE_GATO: self.confianza_minima})
        return (time.perf_counter() - inicio) / veces

    def ajustar_hilos(self, detecciones_por_segundo: float, hilos: int = 0,
                      ocupacion: float = 0.6) -> tuple[int, float]:
        """Elige cuántos hilos usa el detector. Devuelve (hilos, segundos por imagen).

        `detecciones_por_segundo` son imágenes por segundo (con el mosaico, cada una son
        varias pasadas del modelo: `medir` ya las incluye).

        Más hilos detectan más rápido pero gastan más procesador en total (medido en una PC
        de 16 hilos: 1 hilo = 317 ms y 0,33 s de CPU; 16 hilos = 51 ms y 0,72 s de CPU). Por eso
        se usan los menos hilos que alcanzan para analizar todas las cámaras a su ritmo,
        dejando el detector ocupado como mucho `ocupacion` del tiempo. hilos > 0 lo fija a mano.
        """
        if hilos > 0:
            cv2.setNumThreads(hilos)
            return hilos, self.medir(1)
        maximo = os.cpu_count() or 4
        candidatos = sorted({h for h in (2, 4, 6, 8, 12, 16) if h < maximo} | {maximo})
        for candidato in candidatos:
            cv2.setNumThreads(candidato)
            segundos = self.medir()
            if segundos * detecciones_por_segundo <= ocupacion:
                return candidato, segundos
        return candidatos[-1], segundos

    def detectar(self, imagen_bgr: np.ndarray) -> list[Deteccion]:
        """Gatos de la escena (con el mosaico) con la confianza mínima configurada."""
        return self.detectar_escena(imagen_bgr, {CLASE_GATO: self.confianza_minima})[CLASE_GATO]

    def detectar_clases(self, imagen_bgr: np.ndarray,
                        minimos: dict[int, float]) -> dict[int, list[Deteccion]]:
        """Una sola pasada del modelo para varias clases, cada una con su confianza mínima.

        Devuelve {clase: detecciones}. Sirve para buscar gatos y vehículos en la misma imagen
        sin pagar dos veces el detector. La usa el riel del portón, que ya recorta la imagen.
        """
        return self._detectar(imagen_bgr, minimos, 1)

    def detectar_escena(self, imagen_bgr: np.ndarray,
                        minimos: dict[int, float]) -> dict[int, list[Deteccion]]:
        """Como detectar_clases, para la imagen entera de una cámara: con el mosaico
        configurado. Lo usa el motor en cada imagen."""
        return self._detectar(imagen_bgr, minimos, self.mosaico)

    def _detectar(self, imagen_bgr: np.ndarray, minimos: dict[int, float],
                  piezas: int) -> dict[int, list[Deteccion]]:
        """Corre el modelo en cada recorte, une las cajas y aplica perro como gato y el filtro
        de personas falsas."""
        alto, ancho = imagen_bgr.shape[:2]
        partes = []
        for x, y, w, h in recortes_mosaico(ancho, alto, piezas):
            cajas, probabilidades = self._pasada(imagen_bgr[y:y + h, x:x + w])
            partes.append((cajas + np.array([x, y, x, y], np.float32), probabilidades))
        cajas = np.concatenate([p[0] for p in partes])
        probabilidades = np.concatenate([p[1] for p in partes])

        gato = probabilidades[:, CLASE_GATO]
        perro = probabilidades[:, CLASE_PERRO]
        if self.perro_es_gato:
            gato = np.maximum(gato, perro)
        resultado = {}
        for clase, minimo in minimos.items():
            if clase == CLASE_GATO:
                puntajes = gato
            elif clase == CLASE_PERSONA:
                # Persona sólo donde «persona» es la clase más alta frente a gato y perro.
                persona = probabilidades[:, CLASE_PERSONA]
                puntajes = np.where(persona >= np.maximum(gato, perro), persona, 0.0)
            else:
                puntajes = probabilidades[:, clase]
            resultado[clase] = self._de_clase(cajas, puntajes, minimo, clase)
        if resultado.get(CLASE_PERSONA):
            animales = self._de_clase(cajas, np.maximum(gato, perro), UMBRAL_ANIMAL, CLASE_GATO)
            resultado[CLASE_PERSONA] = descartar_personas_sobre_animales(
                resultado[CLASE_PERSONA], animales)
        return resultado

    def _pasada(self, imagen_bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Una pasada del modelo: (cajas x1, y1, x2, y2 en píxeles de la imagen, puntajes por
        clase = objeto × clase). Sólo las anclas con algún puntaje que pueda servir."""
        alto, ancho = imagen_bgr.shape[:2]
        escala = min(TAMANIO_ENTRADA / alto, TAMANIO_ENTRADA / ancho)
        nuevo_alto, nuevo_ancho = int(alto * escala), int(ancho * escala)
        lienzo = np.full((TAMANIO_ENTRADA, TAMANIO_ENTRADA, 3), 114, dtype=np.uint8)
        lienzo[:nuevo_alto, :nuevo_ancho] = cv2.resize(imagen_bgr, (nuevo_ancho, nuevo_alto))
        if self.colores == RGB:
            lienzo = cv2.cvtColor(lienzo, cv2.COLOR_BGR2RGB)
        entrada = lienzo.transpose(2, 0, 1)[None].astype(np.float32)

        self._red.setInput(entrada)
        salida = self._red.forward()[0]
        probabilidades = salida[:, 5:] * salida[:, 4:5]
        utiles = probabilidades.max(axis=1) >= 0.05
        filas = salida[utiles]
        centros = (filas[:, :2] + self._grillas[utiles]) * self._estrides[utiles]
        medidas = np.exp(filas[:, 2:4]) * self._estrides[utiles]
        cajas = np.concatenate((centros - medidas / 2, centros + medidas / 2), axis=1) / escala
        cajas[:, [0, 2]] = cajas[:, [0, 2]].clip(0, ancho)
        cajas[:, [1, 3]] = cajas[:, [1, 3]].clip(0, alto)
        return cajas.astype(np.float32), probabilidades[utiles]

    @staticmethod
    def _de_clase(cajas: np.ndarray, puntajes: np.ndarray, minimo: float,
                  clase: int) -> list[Deteccion]:
        candidatos = puntajes >= minimo
        if not np.any(candidatos):
            return []
        cajas, puntajes = cajas[candidatos], puntajes[candidatos]
        # float() de Python: con numpy.float32 el JSON de estado (estado.py) fallaba.
        return [Deteccion(float(cajas[i][0]), float(cajas[i][1]), float(cajas[i][2]),
                          float(cajas[i][3]), float(puntajes[i]), clase)
                for i in unir_cajas(cajas, puntajes)]


MODELO_RESPALDO = "modelos/yolox_s.onnx"


def elegir_modelo(raiz: Path, datos: dict) -> tuple[Path, str]:
    """(ruta del modelo, aviso). Si falta el modelo configurado y está el de respaldo
    (`modelo_respaldo`, YOLOX-S), se usa ése con un aviso: la app sigue andando, viendo peor
    a los gatos, hasta que se baje el otro (ver modelos/LEEME.md)."""
    raiz = Path(raiz)
    modelo = raiz / datos["modelo"]
    if modelo.exists():
        return modelo, ""
    respaldo = raiz / str(datos.get("modelo_respaldo") or MODELO_RESPALDO)
    if respaldo.exists():
        return respaldo, (f"AVISO: no está {datos['modelo']}; uso {respaldo.relative_to(raiz).as_posix()}, "
                          "que reconoce bastante peor a los gatos vistos desde arriba. "
                          "Para bajarlo, ver modelos/LEEME.md.")
    return modelo, ""  # DetectorGatos frena con el mensaje de cómo bajarlo


def datos_para_demo(raiz: Path, datos: dict) -> dict:
    """La demo corre en tiempo real a 5 imágenes por segundo por cámara: con YOLOX-M (~130 ms
    por imagen) el procesador no alcanza y se pierden los avisos. Usa el modelo liviano
    (`modelo_respaldo`, YOLOX-S) si está; las escenas inventadas se ven bien con él."""
    respaldo = str(datos.get("modelo_respaldo") or MODELO_RESPALDO)
    if (Path(raiz) / respaldo).exists():
        return {**datos, "modelo": respaldo}
    return datos


def desde_configuracion(raiz: Path, datos: dict, avisar=print) -> DetectorGatos:
    """El detector según la sección `detector` de config.yaml. Las claves nuevas (mosaico,
    perro_es_gato, colores, modelo_respaldo) son opcionales: un config.yaml viejo se lee igual."""
    try:
        mosaico = int(datos.get("mosaico", 1) or 1)
    except (TypeError, ValueError):
        mosaico = 1
    modelo, aviso = elegir_modelo(raiz, datos)
    if aviso:
        avisar(aviso)
    return DetectorGatos(modelo, float(datos.get("confianza_minima", 0.35)),
                         mosaico=min(8, max(1, mosaico)),
                         perro_es_gato=datos.get("perro_es_gato", True) is not False,
                         colores=datos.get("colores", BGR))
