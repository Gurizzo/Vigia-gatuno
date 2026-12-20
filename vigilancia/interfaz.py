"""Ventana de Vigilancia: cargar cámaras, probar la conexión, dibujar zonas y vigilar.

Uso:  python -m vigilancia.interfaz   (o doble clic en Vigilancia.bat)

Se eligió Tkinter porque viene con Python (no hay que instalar nada más) y no abre ningún
puerto de red, a diferencia de una web local. La vigilancia corre en un proceso aparte
(python -m vigilancia), que mira todas las cámaras marcadas con un solo detector; así la
ventana nunca se traba. La ventana lee el estado que publica ese proceso (estado.py) para
mostrar qué ve en cada cámara.
"""

from __future__ import annotations

import base64
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from datetime import date
from tkinter import messagebox, ttk

import cv2

from . import actualizaciones, version
from .acerca import BarraVersionNueva, VentanaAcercaDe, etiqueta_enlace
from .alertas import AvisoTelegram, armar_leyenda, guardar_evidencia, imagen_de_prueba
from .camara import capturar_una_imagen
from .dibujo import dibujar_zonas
from .descubrimiento import CamaraEncontrada, ErrorOnvif, buscar_camaras, obtener_url_stream
from .estado import escribir_movida, leer_estado, leer_movida, texto_gatos
from .ptz import ControlPTZ
from .pantallas import area_de_trabajo
from .icono import identificar_proceso, poner_icono
from .personas import CONTINUO, HORARIO, ParametrosPersonas, hora_valida
from .division import MODOS_DIVISION, ROTULOS
from .porton import FOTOS_LLEGADA, SENSIBILIDADES
from .vista import limitar_a_area
from .configuracion import (CONGELADO, RAIZ, RUTA_XMEYE_PRINCIPAL, RUTAS_PREDEFINIDAS, Almacen,
                            AjustesIlegibles, Camara, cargar_configuracion, ids_de_vista,
                            validar_camara)

SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
AYUDA_TELEGRAM = (
    "1. En Telegram, hablale a @BotFather y mandale /newbot. Elegí un nombre.\n"
    "   Te da un TOKEN: pegalo en el campo Token.\n"
    "2. Mandale cualquier mensaje a tu bot nuevo.\n"
    "3. Pegá el token acá y tocá «Detectar chat ID»: se completa solo.\n"
    "4. Probar aviso."
)


def en_segundo_plano(widget: tk.Misc, funcion, al_terminar) -> None:
    """Corre funcion() en un hilo y llama al_terminar(resultado) en el hilo de la ventana."""
    resultado: dict = {}

    def trabajo():
        try:
            resultado["valor"] = funcion()
        except Exception as error:  # noqa: BLE001 - se muestra en la ventana
            resultado["error"] = error

    hilo = threading.Thread(target=trabajo, daemon=True)
    hilo.start()

    def revisar():
        if hilo.is_alive():
            widget.after(200, revisar)
        else:
            al_terminar(resultado.get("valor"), resultado.get("error"))

    widget.after(200, revisar)


def mostrar_imagen(padre: tk.Misc, imagen_bgr, titulo: str) -> None:
    alto, ancho = imagen_bgr.shape[:2]
    escala = min(1.0, 900 / ancho, 600 / alto)
    if escala < 1:
        imagen_bgr = cv2.resize(imagen_bgr, (int(ancho * escala), int(alto * escala)))
    ok, png = cv2.imencode(".png", imagen_bgr)
    if not ok:
        return
    ventana = tk.Toplevel(padre)
    ventana.title(titulo)
    foto = tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode())
    etiqueta = ttk.Label(ventana, image=foto)
    etiqueta.image = foto  # mantener la referencia
    etiqueta.pack(padx=8, pady=8)
    ttk.Button(ventana, text="Cerrar", command=ventana.destroy).pack(pady=(0, 8))


class ProcesoMotor:
    """Un proceso hijo (vigilancia o zonas) cuya salida se lee en un hilo."""

    def __init__(self, argumentos: list[str], salida: queue.Queue, etiqueta: str) -> None:
        entorno = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        if CONGELADO and argumentos[:1] == ["-m"]:
            argumentos = ["--modulo", *argumentos[1:]]  # el ejecutable no entiende "-m"
        self.proceso = subprocess.Popen(
            [sys.executable, *argumentos], cwd=RAIZ, env=entorno, text=True,
            encoding="utf-8", errors="replace", stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, creationflags=SIN_VENTANA)
        threading.Thread(target=self._leer, args=(salida, etiqueta), daemon=True).start()

    def _leer(self, salida: queue.Queue, etiqueta: str) -> None:
        for linea in self.proceso.stdout:
            if linea.startswith(("[ WARN:", "[ INFO:")):
                continue  # avisos internos de OpenCV (p. ej. el tiempo máximo de conexión)
            salida.put(f"[{etiqueta}] {linea.rstrip()}")
        salida.put(None)  # avisa que terminó, para refrescar la lista

    @property
    def activo(self) -> bool:
        return self.proceso.poll() is None

    def detener(self) -> None:
        if self.activo:
            self.proceso.terminate()


def _ids_vistas(id_camara: str, dividir: str) -> list[str]:
    """Ids con los que se ve una cámara: el suyo, o los de sus dos mitades."""
    if dividir not in ROTULOS:
        return [id_camara]
    return [ids_de_vista(id_camara, 0), ids_de_vista(id_camara, 1)]


class DialogoCamara(tk.Toplevel):
    """Formulario para agregar o editar una cámara."""

    def __init__(self, padre: "VentanaPrincipal", camara: Camara | None,
                 sugerida: CamaraEncontrada | None = None) -> None:
        super().__init__(padre)
        self.padre = padre
        self.almacen = padre.almacen
        self.camara = camara
        self.sugerida = sugerida
        self.guardada = False
        self.title("Editar cámara" if camara else "Agregar cámara")
        self.resizable(False, False)
        self.transient(padre)

        marco = ttk.Frame(self, padding=12)
        marco.pack(fill="both", expand=True)
        self.campos: dict[str, tk.StringVar] = {}

        def fila(n, texto, clave, valor="", **opciones):
            ttk.Label(marco, text=texto).grid(row=n, column=0, sticky="w", pady=3)
            variable = tk.StringVar(value=valor)
            entrada = ttk.Entry(marco, textvariable=variable, width=42, **opciones)
            entrada.grid(row=n, column=1, sticky="we", pady=3)
            self.campos[clave] = variable
            return entrada

        c = camara
        s = sugerida
        fila(0, "Nombre", "nombre", c.nombre if c else (f"Cámara {s.ip}" if s else "")).focus_set()
        fila(1, "IP", "ip", c.ip if c else (s.ip if s else ""))
        fila(2, "Puerto RTSP", "puerto", str(c.puerto) if c else "554")
        fila(3, "Usuario", "usuario", c.usuario if c else "admin")
        fila(4, "Contraseña", "clave", show="•")
        if c and self.almacen.clave(c):
            ttk.Label(marco, text="Dejala vacía para mantener la que está guardada.",
                      foreground="gray").grid(row=5, column=1, sticky="w")

        ttk.Label(marco, text="Tipo de cámara").grid(row=6, column=0, sticky="w", pady=3)
        ruta_actual = c.ruta if c else RUTA_XMEYE_PRINCIPAL
        if s and s.onvif and 34567 not in s.puertos:
            ruta_actual = "/"  # se completa con «Detectar ruta (ONVIF)»
        tipo_actual = next((k for k, v in RUTAS_PREDEFINIDAS.items() if v == ruta_actual), "Otra")
        self.tipo = tk.StringVar(value=tipo_actual)
        combo = ttk.Combobox(marco, textvariable=self.tipo, state="readonly", width=40,
                             values=[*RUTAS_PREDEFINIDAS, "Otra"])
        combo.grid(row=6, column=1, sticky="we", pady=3)
        combo.bind("<<ComboboxSelected>>", self._cambio_tipo)
        fila(7, "Ruta del video", "ruta", ruta_actual)
        ttk.Label(marco, text="{usuario} y {clave} se reemplazan solos; si no están, van en la URL.",
                  foreground="gray").grid(row=8, column=1, sticky="w")
        self.dividir = tk.StringVar(value=c.dividir if c else "no")
        ttk.Label(marco, text="Dividir la imagen").grid(row=9, column=0, sticky="w", pady=3)
        ttk.Combobox(marco, textvariable=self.dividir, state="readonly", width=40,
                     values=list(MODOS_DIVISION)).grid(row=9, column=1, sticky="we", pady=3)
        ttk.Label(marco, text="«arriba-abajo» o «izquierda-derecha» para una cámara con dos vistas "
                              "en la misma imagen: se vigilan y ven como dos cámaras.",
                  foreground="gray", wraplength=360).grid(row=10, column=1, sticky="w")
        self.vigilar = tk.BooleanVar(value=c.vigilar if c else True)
        ttk.Checkbutton(marco, text="Vigilar esta cámara (entra en «▶ Vigilar»)",
                        variable=self.vigilar).grid(row=11, column=1, sticky="w", pady=(6, 0))
        # Alarma de personas por vista (una casilla por mitad si está dividida). Se guarda con el
        # modo casa sola (ajustes.yaml), así se toma sin reiniciar la vigilancia.
        self.alarmas = []  # (id de la vista, casilla)
        ocultas = self.almacen.casa_sola().camaras_sin_alarma
        for i, clave in enumerate(_ids_vistas(c.id if c else "nueva", self.dividir.get())):
            texto = "Alarma de personas en esta cámara (con el modo casa sola)"
            if self.dividir.get() != "no":
                texto = f"Alarma de personas: {ROTULOS[self.dividir.get()][i]}"
            var = tk.BooleanVar(value=clave not in ocultas)
            ttk.Checkbutton(marco, text=texto, variable=var).grid(row=12 + i, column=1, sticky="w")
            self.alarmas.append((clave, var))

        self.guardar_posicion = tk.BooleanVar(value=c.guardar_posicion if c else True)
        ttk.Checkbutton(marco, text="PTZ: guardar la posición de vigilancia antes de mover la cámara",
                        variable=self.guardar_posicion).grid(row=14, column=1, sticky="w", pady=(6, 0))

        botones = ttk.Frame(marco)
        botones.grid(row=15, column=0, columnspan=2, pady=(12, 0), sticky="e")
        self.boton_onvif = ttk.Button(botones, text="Detectar ruta (ONVIF)", command=self._detectar_ruta)
        if s and s.onvif:
            self.boton_onvif.pack(side="left", padx=4)
        self.boton_probar = ttk.Button(botones, text="Probar conexión", command=self._probar)
        self.boton_probar.pack(side="left", padx=4)
        ttk.Button(botones, text="Guardar", command=self._guardar).pack(side="left", padx=4)
        ttk.Button(botones, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        self.estado = ttk.Label(marco, text="")
        self.estado.grid(row=16, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.grab_set()

    def _cambio_tipo(self, _evento=None) -> None:
        if self.tipo.get() in RUTAS_PREDEFINIDAS:
            self.campos["ruta"].set(RUTAS_PREDEFINIDAS[self.tipo.get()])

    def _armar_camara(self) -> tuple[Camara, str | None] | None:
        valores = {k: v.get().strip() for k, v in self.campos.items()}
        errores = validar_camara(valores["nombre"], valores["ip"], valores["puerto"])
        if errores:
            messagebox.showerror("Revisar los datos", "\n".join(errores), parent=self)
            return None
        id_camara = self.camara.id if self.camara else self.almacen.nuevo_id(valores["nombre"])
        camara = Camara(id=id_camara, nombre=valores["nombre"], ip=valores["ip"],
                        puerto=int(valores["puerto"]), usuario=valores["usuario"],
                        ruta=valores["ruta"] or "/", vigilar=self.vigilar.get(),
                        dividir=self.dividir.get(), guardar_posicion=self.guardar_posicion.get())
        clave = self.campos["clave"].get()  # sin strip: la clave puede tener espacios
        return camara, (clave if clave else None)

    def _probar(self) -> None:
        armado = self._armar_camara()
        if not armado:
            return
        camara, clave = armado
        if clave is None and self.camara:
            clave = self.almacen.clave(self.camara)
        url = camara.url_rtsp(clave or "")
        self.boton_probar.state(["disabled"])
        self.estado.config(text=f"Conectando con {camara.url_enmascarada()} …")

        def al_terminar(imagen, error):
            if not self.winfo_exists():
                return
            self.boton_probar.state(["!disabled"])
            if imagen is not None:
                alto, ancho = imagen.shape[:2]
                self.estado.config(text=f"¡Conectó! Imagen de {ancho}×{alto}.")
                mostrar_imagen(self, imagen, f"Prueba: {camara.nombre}")
            else:
                detalle = f" ({type(error).__name__})" if error else ""
                self.estado.config(text="No conectó: revisar IP, usuario, contraseña y tipo de "
                                        f"cámara{detalle}.")

        en_segundo_plano(self, lambda: capturar_una_imagen(url, camara.transporte), al_terminar)

    def _detectar_ruta(self) -> None:
        """Pide la URL del video a la cámara por ONVIF con el usuario y la clave cargados."""
        usuario = self.campos["usuario"].get().strip()
        clave = self.campos["clave"].get()
        if not clave and self.camara:
            clave = self.almacen.clave(self.camara)
        self.boton_onvif.state(["disabled"])
        self.estado.config(text="Pidiendo la ruta del video a la cámara por ONVIF…")

        def al_terminar(resultado, error):
            if not self.winfo_exists():
                return
            self.boton_onvif.state(["!disabled"])
            if error:
                motivo = str(error) if isinstance(error, ErrorOnvif) else type(error).__name__
                self.estado.config(text=f"No se pudo detectar la ruta: {motivo}")
                return
            puerto, ruta, resolucion = resultado
            self.campos["puerto"].set(str(puerto))
            self.campos["ruta"].set(ruta)
            self.tipo.set(next((k for k, v in RUTAS_PREDEFINIDAS.items() if v == ruta), "Otra"))
            extra = f" ({resolucion})" if resolucion else ""
            self.estado.config(text=f"Ruta detectada{extra}. Probá la conexión.")

        en_segundo_plano(self, lambda: obtener_url_stream(self.sugerida.xaddr, usuario, clave),
                         al_terminar)

    def _guardar(self) -> None:
        armado = self._armar_camara()
        if not armado:
            return
        camara, clave = armado
        if clave is None and not self.camara:
            clave = ""  # cámara nueva sin clave
        self.almacen.guardar_camara(camara, clave)
        ocultas = self.almacen.casa_sola().camaras_sin_alarma
        nuevas = _ids_vistas(camara.id, camara.dividir)
        for i, clave_vista in enumerate(nuevas):
            # Si cambió la división, cada vista nueva toma la casilla de la misma posición.
            casilla = self.alarmas[min(i, len(self.alarmas) - 1)][1] if self.alarmas else None
            activa = casilla.get() if casilla else True
            if activa != (clave_vista not in ocultas):
                self.almacen.cambiar_alarma_camara(clave_vista, activa)
                self.padre._registrar(f"Alarma de personas en «{camara.nombre}»: "
                                      f"{'prendida' if activa else 'apagada'}.")
        self.guardada = True
        self.destroy()


class DialogoBusqueda(tk.Toplevel):
    """Busca cámaras en la red local (ONVIF y escaneo de puertos) y permite agregarlas."""

    def __init__(self, padre: "VentanaPrincipal") -> None:
        super().__init__(padre)
        self.padre = padre
        self.title("Buscar cámaras en la red")
        self.transient(padre)
        self.encontradas: dict[str, CamaraEncontrada] = {}
        marco = ttk.Frame(self, padding=10)
        marco.pack(fill="both", expand=True)
        self.lista = ttk.Treeview(marco, columns=("camara", "onvif", "estado"), height=8,
                                  selectmode="browse")
        for columna, texto, ancho in (("#0", "IP", 120), ("camara", "Cámara", 250),
                                      ("onvif", "ONVIF", 60), ("estado", "", 110)):
            self.lista.heading(columna, text=texto)
            self.lista.column(columna, width=ancho, anchor="w" if columna in ("#0", "camara") else "center")
        self.lista.pack(fill="both", expand=True)
        self.lista.bind("<Double-1>", lambda _e: self._agregar())
        botones = ttk.Frame(marco)
        botones.pack(fill="x", pady=(8, 0))
        self.boton_buscar = ttk.Button(botones, text="Buscar de nuevo", command=self._buscar)
        self.boton_buscar.pack(side="left")
        ttk.Button(botones, text="Agregar seleccionada…", command=self._agregar).pack(side="left", padx=4)
        ttk.Button(botones, text="Cerrar", command=self.destroy).pack(side="right")
        self.estado = ttk.Label(marco, text="")
        self.estado.pack(fill="x", pady=(6, 0))
        self._buscar()

    def _buscar(self) -> None:
        self.boton_buscar.state(["disabled"])
        self.estado.config(text="Buscando cámaras en la red… (unos 10 segundos)")

        def al_terminar(encontradas, error):
            if not self.winfo_exists():
                return
            self.boton_buscar.state(["!disabled"])
            if error:
                self.estado.config(text=f"Error al buscar ({type(error).__name__}).")
                return
            self.encontradas = {c.ip: c for c in encontradas}
            self._mostrar()
            self.estado.config(text=f"Se encontraron {len(encontradas)} cámara(s). "
                                    "Elegí una y tocá «Agregar seleccionada…».")

        en_segundo_plano(self, buscar_camaras, al_terminar)

    def _mostrar(self) -> None:
        agregadas = {c.ip for c in self.padre.almacen.listar()}
        self.lista.delete(*self.lista.get_children())
        for ip, camara in self.encontradas.items():
            self.lista.insert("", "end", iid=ip, text=ip, values=(
                camara.descripcion, "Sí" if camara.onvif else "No",
                "Ya agregada" if ip in agregadas else ""))

    def _agregar(self) -> None:
        seleccion = self.lista.selection()
        if not seleccion:
            return
        dialogo = DialogoCamara(self.padre, None, self.encontradas[seleccion[0]])
        self.wait_window(dialogo)
        if dialogo.guardada:
            self.padre._refrescar_lista()
            self.padre._registrar("Cámara guardada. Siguiente paso: «Dibujar zonas».")
            if self.winfo_exists():
                self._mostrar()


class VentanaPrincipal(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Vigilancia")
        self.minsize(640, 520)
        self._logo = poner_icono(self)  # se guarda para que no se borre
        self.almacen = Almacen()
        self.salida: queue.Queue = queue.Queue()
        self.vigilancia: ProcesoMotor | None = None   # un solo proceso para todas las cámaras
        self.vigiladas: set[str] = set()               # ids que está mirando ese proceso
        self.proceso_zonas: ProcesoMotor | None = None
        self.visores: list[ProcesoMotor] = []

        menu = tk.Menu(self)
        ayuda = tk.Menu(menu, tearoff=False)
        ayuda.add_command(label=f"Acerca de {version.NOMBRE_APP}", command=self._acerca_de)
        menu.add_cascade(label="Ayuda", menu=ayuda)
        self.config(menu=menu)

        marco = ttk.Frame(self, padding=10)
        marco.pack(fill="both", expand=True)
        self.marco = marco
        # Pie con la versión y «Acerca de»: se empaqueta abajo antes que todo lo demás
        # para que siga a la vista aunque la ventana sea chica.
        pie = ttk.Frame(marco)
        pie.pack(side="bottom", fill="x", pady=(6, 0))
        etiqueta_enlace(pie, "Acerca de", accion=self._acerca_de).pack(side="right")
        ttk.Label(pie, text=f"{version.NOMBRE_APP} {version.VERSION} ·", foreground="gray"
                  ).pack(side="right", padx=(0, 4))

        # --- cámaras ---
        cuadro = ttk.LabelFrame(marco, text="Cámaras", padding=8)
        cuadro.pack(fill="both", expand=True)
        self.cuadro_camaras = cuadro
        self.lista = ttk.Treeview(cuadro, columns=("ip", "zonas", "vigilar", "estado", "gato"),
                                  height=5, selectmode="browse")
        for columna, texto, ancho in (("#0", "Nombre", 170), ("ip", "IP", 110),
                                      ("zonas", "Zonas", 60), ("vigilar", "Vigilar", 60),
                                      ("estado", "Estado", 100),
                                      ("gato", "Gatos (un perro también cuenta)", 220)):
            self.lista.heading(columna, text=texto)
            self.lista.column(columna, width=ancho, anchor="w" if columna in ("#0", "ip") else "center")
        self.lista.pack(fill="both", expand=True)
        self.lista.bind("<Double-1>", lambda _e: self._editar())

        fila1 = ttk.Frame(cuadro)
        fila1.pack(fill="x", pady=(6, 0))
        ttk.Button(fila1, text="Buscar cámaras…", command=lambda: DialogoBusqueda(self)).pack(side="left")
        ttk.Button(fila1, text="Agregar…", command=self._agregar).pack(side="left", padx=4)
        ttk.Button(fila1, text="Editar…", command=self._editar).pack(side="left", padx=4)
        ttk.Button(fila1, text="Borrar", command=self._borrar).pack(side="left")
        ttk.Button(fila1, text="Probar conexión", command=self._probar).pack(side="left", padx=4)
        ttk.Button(fila1, text="Dibujar zonas", command=self._dibujar_zonas).pack(side="left")
        fila2 = ttk.Frame(cuadro)
        fila2.pack(fill="x", pady=(6, 0))
        ttk.Button(fila2, text="▶ Vigilar", command=self._vigilar).pack(side="left")
        ttk.Button(fila2, text="■ Detener", command=self._detener).pack(side="left", padx=4)
        ttk.Button(fila2, text="Vigilar sí/no", command=self._alternar_vigilar).pack(side="left")
        ttk.Button(fila2, text="Ver en vivo", command=self._ver_en_vivo).pack(side="left", padx=(8, 0))
        ttk.Button(fila2, text="Volver a vigilancia", command=self._volver_a_vigilancia).pack(side="left", padx=4)
        ttk.Button(fila2, text="Ver todas", command=self._ver_todas).pack(side="left", padx=4)
        ttk.Button(fila2, text="Abrir evidencias", command=self._abrir_evidencias).pack(side="right")
        ttk.Button(fila2, text="Probar con cámara simulada", command=self._demo).pack(side="right", padx=4)

        # --- aviso al llegar en auto (portón) ---
        self._armar_porton(marco)

        # --- Telegram ---
        tele = ttk.LabelFrame(marco, text="Aviso por Telegram", padding=8)
        tele.pack(fill="x", pady=(10, 0))
        ttk.Label(tele, text="Token del bot").grid(row=0, column=0, sticky="w")
        self.token = tk.StringVar()
        ttk.Entry(tele, textvariable=self.token, show="•", width=40).grid(row=0, column=1, sticky="we", padx=4)
        self.token_estado = ttk.Label(tele, foreground="gray")
        self.token_estado.grid(row=0, column=2, sticky="w")
        ttk.Label(tele, text="Chat ID").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.chat = tk.StringVar(value=self.almacen.chat_telegram())
        ttk.Entry(tele, textvariable=self.chat, width=40).grid(row=1, column=1, sticky="we", padx=4, pady=(4, 0))
        botones_tele = ttk.Frame(tele)
        botones_tele.grid(row=2, column=1, sticky="w", pady=(6, 0))
        ttk.Button(botones_tele, text="Guardar", command=self._guardar_telegram).pack(side="left")
        ttk.Button(botones_tele, text="Detectar chat ID", command=self._detectar_chat).pack(side="left", padx=4)
        ttk.Button(botones_tele, text="Probar aviso", command=self._probar_aviso).pack(side="left")
        ttk.Button(botones_tele, text="¿Cómo creo el bot?",
                   command=lambda: messagebox.showinfo("Bot de Telegram", AYUDA_TELEGRAM, parent=self)
                   ).pack(side="left")
        tele.columnconfigure(1, weight=1)
        self._refrescar_token()

        self._armar_casa_sola(marco)

        # --- registro ---
        registro = ttk.LabelFrame(marco, text="Registro", padding=8)
        registro.pack(fill="both", expand=True, pady=(10, 0))
        self.texto = tk.Text(registro, height=8, wrap="word", state="disabled")
        self.texto.pack(fill="both", expand=True)

        self._refrescar_lista()
        self.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.after(300, self._leer_salida)
        self.after(1000, self._refrescar_estados)
        self.after(3000, self._buscar_version_nueva)
        self.after(2000, self._preguntar_foto_llegada)
        self.after(200, self._entrar_en_pantalla)  # ya ubicada por Windows
        if not self.almacen.listar():
            self._registrar("No hay cámaras todavía: tocá «Buscar cámaras…» para encontrarlas en la red.")

    def _armar_porton(self, marco: ttk.Frame) -> None:
        """Aviso al llegar en auto: ¿el gato está sobre el riel? La app no mueve el portón."""
        cuadro = ttk.LabelFrame(marco, text="Aviso al llegar en auto (riel del portón)", padding=8)
        cuadro.pack(fill="x", pady=(10, 0))
        p = self.almacen.porton()
        self.porton_activo = tk.BooleanVar(value=p.activo)
        ttk.Checkbutton(cuadro, text="Avisar por Telegram si el gato está sobre el riel cuando llega "
                        "un auto", variable=self.porton_activo).grid(row=0, column=0, columnspan=4,
                                                                    sticky="w")
        self.porton_riel = tk.StringVar()
        self.porton_llegada = tk.StringVar()
        ttk.Label(cuadro, text="Cámara que ve el riel").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.combo_riel = ttk.Combobox(cuadro, textvariable=self.porton_riel, state="readonly", width=24)
        self.combo_riel.grid(row=1, column=1, sticky="w", padx=4, pady=(4, 0))
        ttk.Label(cuadro, text="Cámara que ve la llegada").grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.combo_llegada = ttk.Combobox(cuadro, textvariable=self.porton_llegada, state="readonly",
                                          width=24)
        self.combo_llegada.grid(row=2, column=1, sticky="w", padx=4, pady=(4, 0))
        self.porton_segundos = tk.StringVar(value=f"{p.segundos_llegada:g}")
        ttk.Label(cuadro, text="Segundos quieto para «llegó»").grid(row=1, column=2, sticky="w",
                                                                   padx=(12, 0), pady=(4, 0))
        ttk.Spinbox(cuadro, from_=2, to=30, increment=1, width=5,
                    textvariable=self.porton_segundos).grid(row=1, column=3, sticky="w", pady=(4, 0))
        self.porton_minutos = tk.StringVar(value=f"{p.minutos_entre_avisos:g}")
        ttk.Label(cuadro, text="Minutos sin repetir el aviso").grid(row=2, column=2, sticky="w",
                                                                   padx=(12, 0), pady=(4, 0))
        ttk.Spinbox(cuadro, from_=1, to=60, increment=1, width=5,
                    textvariable=self.porton_minutos).grid(row=2, column=3, sticky="w", pady=(4, 0))
        self.porton_sensibilidad = tk.StringVar(value=p.sensibilidad)
        ttk.Label(cuadro, text="Sensibilidad (gato en el riel)").grid(row=3, column=0, sticky="w",
                                                                     pady=(4, 0))
        ttk.Combobox(cuadro, textvariable=self.porton_sensibilidad, state="readonly", width=8,
                     values=list(SENSIBILIDADES)).grid(row=3, column=1, sticky="w", padx=4, pady=(4, 0))
        self.porton_foto = tk.StringVar(value=p.foto_llegada)
        ttk.Label(cuadro, text="Foto del aviso").grid(row=3, column=2, sticky="w", padx=(12, 0),
                                                     pady=(4, 0))
        combo_foto = ttk.Combobox(cuadro, textvariable=self.porton_foto, state="readonly", width=8,
                                  values=list(FOTOS_LLEGADA))
        combo_foto.grid(row=3, column=3, sticky="w", pady=(4, 0))
        combo_foto.bind("<<ComboboxSelected>>", lambda _e: self._aviso_foto_entera())
        botones = ttk.Frame(cuadro)
        botones.grid(row=4, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Button(botones, text="Guardar", command=self._guardar_porton).pack(side="left")
        ttk.Button(botones, text="Dibujar riel y llegada", command=self._dibujar_porton
                   ).pack(side="left", padx=4)
        ttk.Label(botones, text="La app sólo avisa: no abre ni cierra el portón.",
                  foreground="gray").pack(side="left", padx=8)
        ttk.Label(cuadro, foreground="gray", wraplength=620, justify="left",
                  text="Dibujá la llegada sobre tu entrada, no sobre la calle. Foto «entera»: la imagen "
                       "de la cámara de llegada (muestra qué auto llegó; puede mostrar la calle y "
                       "queda en evidencias). Foto «riel»: sólo el recorte del riel; sin imagen del "
                       "riel, va sin foto."
                  ).grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        self._porton_inicial = p

    def _opciones_porton(self) -> None:
        """Llena las listas de cámaras del aviso de llegada (nombre visible, id guardado)."""
        self._nombres_camaras = {c.nombre: c.id for c in self.almacen.vistas()}
        nombres = list(self._nombres_camaras)
        self.combo_riel.config(values=nombres)
        self.combo_llegada.config(values=nombres)
        por_id = {v: k for k, v in self._nombres_camaras.items()}
        p = self._porton_inicial
        unica = nombres[0] if len(nombres) == 1 else ""
        if not self.porton_riel.get():
            self.porton_riel.set(por_id.get(p.camara_riel, unica))
        if not self.porton_llegada.get():
            self.porton_llegada.set(por_id.get(p.camara_llegada, unica))

    def _preguntar_foto_llegada(self) -> None:
        """Una sola vez: un aviso de llegada activo de antes de la 1.4.0 no tiene foto elegida."""
        if not self.almacen.foto_llegada_sin_elegir():
            return
        riel = messagebox.askyesno(
            "Foto del aviso de llegada",
            "Desde la 1.4.0, la foto del aviso de llegada es la entera: muestra la imagen de la "
            "cámara de llegada (puede mostrar la calle) y queda en evidencias.\n\n"
            "¿Querés volver a mandar sólo el recorte del riel?\n\n"
            "Sí: sólo el riel.  No: la entera.  Esta pregunta no se repite.", parent=self)
        foto = "riel" if riel else "entera"
        try:
            self.almacen.elegir_foto_llegada(foto)
        except (AjustesIlegibles, OSError):  # la ventana sigue; lo elegido vale hasta cerrarla
            messagebox.showwarning("Foto del aviso de llegada",
                                   "No pude guardar tu respuesta en ajustes.yaml. Queda elegida "
                                   "mientras esta ventana esté abierta; para guardarla, tocá "
                                   "«Guardar» en el aviso al llegar en auto.", parent=self)
        self.porton_foto.set(foto)
        if foto == "entera":
            self._aviso_foto_entera()

    def _aviso_foto_entera(self) -> None:
        """La foto entera muestra la calle: sin días de retención, queda sin límite."""
        if self.porton_foto.get() != "entera":
            return
        dias = self.almacen.dias_evidencias(cargar_configuracion().alertas.get("dias_evidencias", 0))
        if dias == 0:
            messagebox.showinfo("Vigilancia", "Con la foto entera, las fotos de la calle se guardan "
                                "sin límite de tiempo. Conviene poner días de retención en "
                                "ajustes.yaml de la carpeta de datos (dias_evidencias).", parent=self)

    def _guardar_porton(self) -> None:
        try:
            segundos = float(self.porton_segundos.get().replace(",", "."))
            minutos = float(self.porton_minutos.get().replace(",", "."))
        except ValueError:
            messagebox.showwarning("Vigilancia", "Segundos y minutos tienen que ser números.", parent=self)
            return
        if not 1 <= segundos <= 60 or not 1 <= minutos <= 240:
            messagebox.showwarning("Vigilancia", "Segundos entre 1 y 60, minutos entre 1 y 240.",
                                   parent=self)
            return
        p = self.almacen.porton()
        p.activo = self.porton_activo.get()
        p.camara_riel = self._nombres_camaras.get(self.porton_riel.get(), "")
        p.camara_llegada = self._nombres_camaras.get(self.porton_llegada.get(), "")
        p.segundos_llegada, p.minutos_entre_avisos = segundos, minutos
        p.sensibilidad = self.porton_sensibilidad.get()
        p.foto_llegada = self.porton_foto.get()
        if p.activo and not (p.camara_riel and p.camara_llegada):
            messagebox.showwarning("Vigilancia", "Elegí qué cámara ve el riel y cuál la llegada.",
                                   parent=self)
            return
        self.almacen.guardar_porton(p)
        self._porton_inicial = p
        self._registrar("Aviso al llegar en auto: " + ("activado." if p.activo else "desactivado."))
        if p.activo:
            for id_camara, que in ((p.camara_riel, "riel"), (p.camara_llegada, "llegada")):
                zonas = self.almacen.cargar_zonas(id_camara)
                if not zonas or len(getattr(zonas, que)) < 3:
                    self._registrar(f"Falta dibujar la zona «{que}»: elegí la cámara y tocá "
                                    "«Dibujar riel y llegada».")
        if self.vigilando:
            self._registrar("Reinicio la vigilancia para tomar el cambio.")
            self._detener_vigilancia()
            self.after(1500, self._vigilar)

    def _dibujar_porton(self) -> None:
        camara = self._seleccionada()
        if not camara:
            return
        if not self.almacen.tiene_zonas(camara.id):
            messagebox.showinfo("Vigilancia", "Primero dibujá el patio y el portón con «Dibujar zonas».",
                                parent=self)
            return
        if self.proceso_zonas and self.proceso_zonas.activo:
            messagebox.showinfo("Vigilancia", "Ya está abierta la herramienta de zonas.", parent=self)
            return
        self._registrar(f"Zonas del portón de «{camara.nombre}»: clics en la franja del riel y Enter; "
                        "después tu entrada frente al portón (llegada; mejor no la calle) y Enter. "
                        "N saltea una zona.")
        self.proceso_zonas = ProcesoMotor(["-m", "vigilancia.zonas", "--camara", camara.id, "--porton"],
                                          self.salida, "zonas")

    def report_callback_exception(self, tipo, valor, rastro) -> None:
        """Si ajustes.yaml está roto, ningún «Guardar» lo pisa (ver Almacen._modificar_ajustes):
        se avisa en vez de mostrar un error de Python."""
        if isinstance(valor, AjustesIlegibles):
            self._registrar(f"No guardé el cambio: no se puede leer {valor}.")
            messagebox.showwarning("Vigilancia", "No guardé el cambio: el archivo de ajustes "
                                   f"no se puede leer ({valor}). Revisalo o probá de nuevo.",
                                   parent=self)
            return
        super().report_callback_exception(tipo, valor, rastro)

    def _entrar_en_pantalla(self) -> None:
        """Con el aviso de llegada y el modo casa sola la ventana pide ~940 px de alto: si no
        entra en el área de trabajo de su monitor (sin la barra de tareas), se sube y se achica.
        Lo que se recorta es el registro; el pie con «Acerca de» queda a la vista."""
        self.update_idletasks()
        izquierda = max(0, self.winfo_rootx() - self.winfo_x())
        arriba = max(0, self.winfo_rooty() - self.winfo_y())  # barra de título y menú
        ancho = self.winfo_width() + 2 * izquierda
        alto = self.winfo_height() + arriba + izquierda
        area = area_de_trabajo((self.winfo_x() + ancho // 2, self.winfo_y() + alto // 2))
        x, y, ancho_final, alto_final = limitar_a_area((self.winfo_x(), self.winfo_y(), ancho, alto),
                                                       area)
        if (x, y, ancho_final, alto_final) != (self.winfo_x(), self.winfo_y(), ancho, alto):
            self.geometry(f"{ancho_final - 2 * izquierda}x{alto_final - arriba - izquierda}+{x}+{y}")

    # --- utilidades ---
    def _registrar(self, linea: str) -> None:
        self.texto.config(state="normal")
        self.texto.insert("end", linea + "\n")
        self.texto.see("end")
        self.texto.config(state="disabled")

    def _leer_salida(self) -> None:
        refrescar = False
        while True:
            try:
                linea = self.salida.get_nowait()
            except queue.Empty:
                break
            if linea is None:
                refrescar = True
            else:
                self._registrar(self.almacen.enmascarar(linea))
        if refrescar:
            self._refrescar_lista()
        self.after(300, self._leer_salida)

    @property
    def vigilando(self) -> bool:
        return bool(self.vigilancia and self.vigilancia.activo)

    def _estado_de(self, id_camara: str) -> tuple[str, str]:
        """(estado, gato) de una cámara, y si el visor la dejó fuera de la posición de vigilancia."""
        estado, gato = self._estado_base(id_camara)
        fisica = self.almacen.obtener(id_camara).id_credencial
        if leer_movida(self.almacen.archivo_ptz(fisica)):
            aviso = "cámara movida: las zonas pueden no coincidir"
            gato = f"{gato} · {aviso}" if gato else aviso
        return estado, gato

    def _estado_base(self, id_camara: str) -> tuple[str, str]:
        if not self.vigilando or id_camara not in self.vigiladas:
            return "Detenida", ""
        estado = leer_estado(self.almacen.archivo_estado(id_camara))
        if not estado or not estado.vigente():
            return "Conectando…", ""
        if not estado.conectada:
            return "Sin imagen", ""
        gato = texto_gatos(len(estado.detecciones), estado.lado, estado.armado)
        if estado.riel:
            gato += f" · riel: {estado.riel}"
        return "Vigilando", gato

    def _refrescar_estados(self) -> None:
        """Cada segundo: estado y lado del gato de cada cámara."""
        for id_camara in self.lista.get_children():
            estado, gato = self._estado_de(id_camara)
            self.lista.set(id_camara, "estado", estado)
            self.lista.set(id_camara, "gato", gato)
        self._sincronizar_casa_sola()
        self.after(1000, self._refrescar_estados)

    def _refrescar_lista(self) -> None:
        seleccion = self.lista.selection()
        self.lista.delete(*self.lista.get_children())
        for camara in self.almacen.vistas():
            zonas = "Sí" if self.almacen.tiene_zonas(camara.id) else "Faltan"
            nombre = camara.nombre + (" (.env)" if camara.origen == "env" else "")
            self.lista.insert("", "end", iid=camara.id, text=nombre,
                              values=(camara.ip, zonas, "Sí" if camara.vigilar else "No",
                                      *self._estado_de(camara.id)))
        if seleccion and self.lista.exists(seleccion[0]):
            self.lista.selection_set(seleccion[0])
        elif self.lista.get_children():
            self.lista.selection_set(self.lista.get_children()[0])
        self._opciones_porton()

    def _seleccionada(self) -> Camara | None:
        seleccion = self.lista.selection()
        if not seleccion:
            messagebox.showinfo("Vigilancia", "Elegí una cámara de la lista.", parent=self)
            return None
        return self.almacen.obtener(seleccion[0])

    # --- acciones de cámaras ---
    def _agregar(self) -> None:
        dialogo = DialogoCamara(self, None)
        self.wait_window(dialogo)
        if dialogo.guardada:
            self._refrescar_lista()
            self._registrar("Cámara guardada. Siguiente paso: «Dibujar zonas».")

    def _editar(self) -> None:
        camara = self._seleccionada()
        if not camara:
            return
        if camara.origen == "env":
            messagebox.showinfo("Vigilancia", "Esta cámara viene del archivo .env: se edita ahí.",
                                parent=self)
            return
        # Se edita la cámara física: las dos mitades de una dividida comparten IP y clave.
        dialogo = DialogoCamara(self, self.almacen.obtener_fisica(camara))
        self.wait_window(dialogo)
        if dialogo.guardada:
            self._refrescar_lista()
            self._reiniciar_si_cambia()

    def _borrar(self) -> None:
        camara = self._seleccionada()
        if not camara or camara.origen == "env":
            return
        fisica = self.almacen.obtener_fisica(camara)
        if messagebox.askyesno("Borrar cámara", f"¿Borrar «{fisica.nombre}», su contraseña "
                               "guardada y sus zonas?", parent=self):
            self.almacen.borrar_camara(fisica.id)
            self._refrescar_lista()
            self._reiniciar_si_cambia()

    def _probar(self) -> None:
        camara = self._seleccionada()
        if not camara:
            return
        self._registrar(f"Probando {camara.url_enmascarada()} …")
        url = self.almacen.url_rtsp(camara)

        def al_terminar(imagen, error):
            if imagen is not None:
                self._registrar(f"«{camara.nombre}» conectó bien.")
                mostrar_imagen(self, imagen, f"Prueba: {camara.nombre}")
            else:
                self._registrar(f"«{camara.nombre}» no conectó"
                                f"{f' ({type(error).__name__})' if error else ''}.")

        en_segundo_plano(self, lambda: capturar_una_imagen(url, camara.transporte), al_terminar)

    def _dibujar_zonas(self) -> None:
        camara = self._seleccionada()
        if not camara:
            return
        if self.proceso_zonas and self.proceso_zonas.activo:
            messagebox.showinfo("Vigilancia", "Ya está abierta la herramienta de zonas.", parent=self)
            return
        self._registrar(f"Abriendo la herramienta de zonas de «{camara.nombre}»: clics para el "
                        "patio y Enter; dos clics para el portón; un clic del lado de afuera; Enter.")
        self.proceso_zonas = ProcesoMotor(["-m", "vigilancia.zonas", "--camara", camara.id],
                                          self.salida, "zonas")

    def _para_vigilar(self) -> list[Camara]:
        return [c for c in self.almacen.vistas() if c.vigilar and self.almacen.tiene_zonas(c.id)]

    def _vigilar(self) -> None:
        """Un solo proceso vigila todas las cámaras marcadas, con un solo detector."""
        if self.vigilando:
            self._registrar("Ya está vigilando. Para cambiar las cámaras, marcalas con «Vigilar sí/no».")
            return
        camaras = self._para_vigilar()
        if not camaras:
            messagebox.showwarning("Vigilancia", "No hay cámaras para vigilar: marcá «Vigilar: Sí» y "
                                   "dibujá sus zonas.", parent=self)
            return
        sin_zonas = [c.nombre for c in self.almacen.vistas()
                     if c.vigilar and not self.almacen.tiene_zonas(c.id)]
        if sin_zonas:
            self._registrar(f"Sin zonas, no se vigilan: {', '.join(sin_zonas)}.")
        self.vigiladas = {c.id for c in camaras}
        self.vigilancia = ProcesoMotor(["-m", "vigilancia"], self.salida, "vigilancia")
        self._registrar(f"Vigilando {len(camaras)} cámara(s): {', '.join(c.nombre for c in camaras)}.")
        self._refrescar_lista()

    def _reiniciar_si_cambia(self) -> None:
        """Si cambió qué cámaras hay que vigilar, reinicia la vigilancia para tomarlo."""
        if self.vigilando and {c.id for c in self._para_vigilar()} != self.vigiladas:
            self._registrar("Cambiaron las cámaras a vigilar: reinicio la vigilancia.")
            self._detener_vigilancia()
            self.after(1500, self._vigilar)

    def _alternar_vigilar(self) -> None:
        camara = self._seleccionada()
        if not camara:
            return
        if camara.origen == "env":
            messagebox.showinfo("Vigilancia", "La cámara del .env siempre se vigila.", parent=self)
            return
        fisica = self.almacen.obtener_fisica(camara)  # las dos mitades se vigilan o no juntas
        fisica.vigilar = not fisica.vigilar
        self.almacen.guardar_camara(fisica)
        self._registrar(f"«{fisica.nombre}»: vigilar {'sí' if fisica.vigilar else 'no'}.")
        self._refrescar_lista()
        self._reiniciar_si_cambia()

    def _volver_a_vigilancia(self) -> None:
        """Va al preset de vigilancia de la cámara seleccionada (con su propia conexión ONVIF)."""
        seleccion = self.lista.selection()
        if not seleccion:
            return
        fisica = self.almacen.obtener_fisica(self.almacen.obtener(seleccion[0]))

        def trabajo():
            control = ControlPTZ.abrir(fisica.ip, fisica.usuario, self.almacen.clave(fisica),
                                       guardar_antes=fisica.guardar_posicion)
            if control is None:
                raise ErrorOnvif("Esta cámara no tiene PTZ o no responde.")
            if not control.ir_a_vigilancia():
                raise ErrorOnvif("Todavía no hay posición de vigilancia guardada.")
            escribir_movida(self.almacen.archivo_ptz(fisica.id), False)
            return True

        def al_terminar(_resultado, error):
            if error:
                motivo = str(error) if isinstance(error, ErrorOnvif) else type(error).__name__
                messagebox.showwarning("Volver a vigilancia", motivo, parent=self)

        en_segundo_plano(self, trabajo, al_terminar)

    def _ver_en_vivo(self) -> None:
        """Visor aparte: se puede abrir y cerrar sin cortar la vigilancia."""
        camara = self._seleccionada()
        if camara:
            self.visores.append(ProcesoMotor(["-m", "vigilancia.visor", "--camara", camara.id],
                                             self.salida, f"visor {camara.nombre}"))

    def _ver_todas(self) -> None:
        if not self.almacen.listar():
            return
        self.visores.append(ProcesoMotor(["-m", "vigilancia.visor", "--todas"], self.salida, "visor"))

    def _detener_vigilancia(self) -> None:
        if self.vigilancia:
            self.vigilancia.detener()
            try:
                self.vigilancia.proceso.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.vigilancia.proceso.kill()
        self.vigilancia = None
        self.vigiladas = set()

    def _detener(self) -> None:
        if self.vigilando:
            self._detener_vigilancia()
            self._registrar("Vigilancia detenida.")
        self.after(500, self._refrescar_lista)

    def _demo(self) -> None:
        """Demo con una escena inventada: no usa la cámara ni manda nada a Telegram."""
        self._registrar("Abriendo el modo demo: 2 cámaras simuladas (escenas inventadas, sin cámara).")
        ProcesoMotor(["-m", "vigilancia.demo"], self.salida, "demo")

    def _abrir_evidencias(self) -> None:
        carpeta = self.almacen.carpeta / "evidencias"
        carpeta.mkdir(parents=True, exist_ok=True)
        os.startfile(carpeta)  # noqa: S606 - abre el Explorador

    # --- Acerca de y aviso de versión nueva ---
    def _acerca_de(self) -> None:
        VentanaAcercaDe(self)

    @property
    def archivo_actualizaciones(self):
        return self.almacen.carpeta / "actualizaciones.json"

    def _buscar_version_nueva(self) -> None:
        """En un hilo y como mucho una vez por día: no frena la ventana ni la vigilancia,
        que corre en otro proceso. Sin conexión o con un error no se muestra nada."""
        def al_terminar(aviso, _error):
            if aviso and self.winfo_exists():
                BarraVersionNueva(self.marco, aviso, self._descartar_version).pack(
                    fill="x", pady=(0, 8), before=self.cuadro_camaras)

        en_segundo_plano(self, lambda: actualizaciones.buscar(
            version.VERSION, date.today(), self.archivo_actualizaciones,
            actualizaciones.consultar, actualizaciones.variante(CONGELADO, sys.executable)),
            al_terminar)

    def _descartar_version(self, aviso) -> None:
        actualizaciones.descartar(aviso, self.archivo_actualizaciones)

    # --- modo casa sola ---
    def _armar_casa_sola(self, marco: ttk.Frame) -> None:
        casa = ttk.LabelFrame(marco, text="Modo casa sola", padding=8)
        casa.pack(fill="x", pady=(10, 0))
        parametros = self.almacen.casa_sola()
        self.casa_sola = tk.BooleanVar(value=parametros.activo)
        ttk.Checkbutton(casa, text="Modo casa sola: avisar si entra una persona",
                        variable=self.casa_sola, command=self._alternar_casa_sola
                        ).grid(row=0, column=0, columnspan=6, sticky="w")
        self.casa_confianza = tk.IntVar(value=round(parametros.confianza_minima * 100))
        self.casa_cuadros = tk.IntVar(value=parametros.cuadros_seguidos)
        self.casa_minutos = tk.IntVar(value=round(parametros.minutos_entre_avisos))
        for columna, (texto, variable, desde, hasta) in enumerate((
                ("Confianza mínima %", self.casa_confianza, 20, 95),
                ("Imágenes seguidas", self.casa_cuadros, 1, 20),
                ("Minutos entre avisos", self.casa_minutos, 0, 240))):
            ttk.Label(casa, text=texto).grid(row=1, column=columna * 2, sticky="w", pady=(4, 0),
                                             padx=(0 if columna == 0 else 10, 4))
            ttk.Spinbox(casa, from_=desde, to=hasta, textvariable=variable, width=5
                        ).grid(row=1, column=columna * 2 + 1, sticky="w", pady=(4, 0))
        # Cuándo: siempre o por horario (hora de Montevideo, 24 h; puede cruzar la medianoche).
        cuando = ttk.Frame(casa)
        cuando.grid(row=2, column=0, columnspan=6, sticky="w", pady=(6, 0))
        self.casa_modo = tk.StringVar(value=parametros.modo)
        self.casa_desde = tk.StringVar(value=parametros.desde)
        self.casa_hasta = tk.StringVar(value=parametros.hasta)
        ttk.Label(cuando, text="Cuándo:").pack(side="left")
        ttk.Radiobutton(cuando, text="Siempre (continuo)", value=CONTINUO,
                        variable=self.casa_modo).pack(side="left", padx=(6, 0))
        ttk.Radiobutton(cuando, text="Por horario, de", value=HORARIO,
                        variable=self.casa_modo).pack(side="left", padx=(10, 4))
        ttk.Entry(cuando, textvariable=self.casa_desde, width=6).pack(side="left")
        ttk.Label(cuando, text="a").pack(side="left", padx=4)
        ttk.Entry(cuando, textvariable=self.casa_hasta, width=6).pack(side="left")
        ttk.Label(cuando, text="(24 h, hora de Montevideo)", foreground="gray"
                  ).pack(side="left", padx=(6, 0))
        botones = ttk.Frame(casa)
        botones.grid(row=3, column=0, columnspan=6, sticky="w", pady=(6, 0))
        ttk.Button(botones, text="Guardar", command=self._guardar_casa_sola).pack(side="left")
        ttk.Button(botones, text="Dibujar zona de personas",
                   command=self._dibujar_zona_personas).pack(side="left", padx=4)
        ttk.Label(casa, foreground="gray", wraplength=600, justify="left", text=(
            "Sin zona de personas se usa la del patio. Para apagarla en una sola cámara: "
            "Editar cámara → «Alarma de personas en esta cámara». Desde Telegram: /casasola on | off "
            "(sólo desde tu chat). Las fotos quedan en esta PC. Apuntá las cámaras sólo a tu "
            "terreno, no a la calle ni a los vecinos (Ley 18.331).")
                  ).grid(row=4, column=0, columnspan=6, sticky="w", pady=(6, 0))
        self._momento_ajustes = self.almacen.momento_ajustes()

    def _leer_casa_sola(self) -> ParametrosPersonas | None:
        desde, hasta = hora_valida(self.casa_desde.get()), hora_valida(self.casa_hasta.get())
        if not desde or not hasta:
            messagebox.showwarning("Modo casa sola", "El horario va en formato 24 h, por ejemplo "
                                   "23:00 a 07:00.", parent=self)
            return None
        try:
            return ParametrosPersonas.desde_dict({
                "activo": self.casa_sola.get(),
                "confianza_minima": self.casa_confianza.get() / 100,
                "cuadros_seguidos": self.casa_cuadros.get(),
                "minutos_entre_avisos": self.casa_minutos.get(),
                "modo": self.casa_modo.get(), "desde": desde, "hasta": hasta})
        except (tk.TclError, ValueError):
            messagebox.showwarning("Modo casa sola", "Revisá los números.", parent=self)
            return None

    def _guardar_casa_sola(self) -> None:
        parametros = self._leer_casa_sola()
        if parametros is None:
            return
        # Sólo las claves de este recuadro: las cámaras sin alarma las cambia «Editar cámara».
        parametros = self.almacen.actualizar_casa_sola(
            activo=parametros.activo, confianza_minima=parametros.confianza_minima,
            cuadros_seguidos=parametros.cuadros_seguidos,
            minutos_entre_avisos=parametros.minutos_entre_avisos, modo=parametros.modo,
            desde=parametros.desde, hasta=parametros.hasta)
        self._momento_ajustes = self.almacen.momento_ajustes()
        # Se muestran como quedaron (fuera de rango se ajustan al límite).
        self.casa_confianza.set(round(parametros.confianza_minima * 100))
        self.casa_cuadros.set(parametros.cuadros_seguidos)
        self.casa_minutos.set(round(parametros.minutos_entre_avisos))
        self.casa_desde.set(parametros.desde)
        self.casa_hasta.set(parametros.hasta)
        self._registrar(
            f"Modo casa sola {'ACTIVADO' if parametros.activo else 'desactivado'} "
            f"({parametros.describir_cuando()}, confianza {parametros.confianza_minima:.0%}, "
            f"{parametros.cuadros_seguidos} "
            f"imágenes seguidas, {parametros.minutos_entre_avisos:g} min entre avisos)."
            + (" La vigilancia lo toma sin reiniciar." if self.vigilando else ""))

    def _alternar_casa_sola(self) -> None:
        self._guardar_casa_sola()
        if self.casa_sola.get() and not self.vigilando:
            self._registrar("Para que avise, la vigilancia tiene que estar corriendo (▶ Vigilar).")

    def _sincronizar_casa_sola(self) -> None:
        """Si se cambió desde Telegram, el interruptor de la ventana lo refleja."""
        momento = self.almacen.momento_ajustes()
        if momento == self._momento_ajustes:
            return
        self._momento_ajustes = momento
        activo = self.almacen.casa_sola().activo
        if activo != self.casa_sola.get():
            self.casa_sola.set(activo)
            self._registrar(f"Modo casa sola {'ACTIVADO' if activo else 'desactivado'} (desde Telegram).")

    def _dibujar_zona_personas(self) -> None:
        camara = self._seleccionada()
        if not camara:
            return
        if not self.almacen.tiene_zonas(camara.id):
            messagebox.showinfo("Vigilancia", "Primero dibujá las zonas de la cámara (patio y portón).",
                                parent=self)
            return
        if self.proceso_zonas and self.proceso_zonas.activo:
            messagebox.showinfo("Vigilancia", "Ya está abierta la herramienta de zonas.", parent=self)
            return
        self._registrar(f"Zona de personas de «{camara.nombre}»: clics y Enter (N = toda la imagen, "
                        "incluida la calle). "
                        "Si está vigilando, se toma al reiniciar la vigilancia.")
        self.proceso_zonas = ProcesoMotor(["-m", "vigilancia.zonas", "--camara", camara.id,
                                           "--personas"], self.salida, "zonas")

    # --- Telegram ---
    def _refrescar_token(self) -> None:
        self.token_estado.config(text="guardado (vacío = mantener)" if self.almacen.token_telegram()
                                 else "sin cargar")

    def _guardar_telegram(self) -> None:
        token = self.token.get().strip()
        self.almacen.guardar_telegram(self.chat.get(), token or None)
        self.token.set("")
        self._refrescar_token()
        self._registrar("Datos de Telegram guardados (el token, en el Administrador de credenciales).")

    def _detectar_chat(self) -> None:
        token = self.token.get().strip() or self.almacen.token_telegram()
        if not token:
            messagebox.showwarning("Telegram", "Primero pegá el token del bot.", parent=self)
            return
        self._registrar("Buscando tu chat en Telegram…")

        def al_terminar(resultado, error):
            if error:
                self._registrar(f"No se pudo detectar el chat: {error}")
            elif resultado is None:
                self._registrar("Telegram todavía no tiene mensajes para el bot: abrí el chat con tu "
                                "bot, tocá «Iniciar» o mandale «hola», y volvé a tocar «Detectar chat ID»."
                                + (" Mientras vigila, la vigilancia lee los mensajes del bot (por "
                                   "/casasola): detenela antes de detectar el chat."
                                   if self.vigilando else ""))
            else:
                id_chat, nombre = resultado
                self.chat.set(id_chat)
                self._guardar_telegram()
                self._registrar(f"Chat detectado{f' ({nombre})' if nombre else ''}. Ahora tocá «Probar aviso».")

        en_segundo_plano(self, lambda: AvisoTelegram.buscar_chat(token), al_terminar)

    def _probar_aviso(self) -> None:
        """Manda un aviso de prueba con una foto actual de la cámara elegida (o una inventada)."""
        self._guardar_telegram()
        aviso = AvisoTelegram(self.almacen.token_telegram(), self.almacen.chat_telegram())
        if not aviso.configurado:
            messagebox.showwarning("Telegram", "Faltan el token o el chat ID.", parent=self)
            return
        seleccion = self.lista.selection()
        camara = self.almacen.obtener(seleccion[0]) if seleccion else None
        url = self.almacen.url_rtsp(camara) if camara else None
        zonas = self.almacen.cargar_zonas(camara.id) if camara else None
        carpeta = self.almacen.carpeta_evidencias(camara.id if camara else "prueba")
        self._registrar("Mandando aviso de prueba"
                        + (f" con una foto de «{camara.nombre}»…" if camara else "…"))

        def trabajo():
            imagen = capturar_una_imagen(url, camara.transporte) if camara else None
            if imagen is not None:
                if zonas:
                    dibujar_zonas(imagen, zonas)
            else:
                imagen = imagen_de_prueba()
            ruta = guardar_evidencia(imagen, carpeta, "prueba")
            leyenda = armar_leyenda("Aviso de prueba de Vigilancia.", camara.nombre if camara else "")
            return aviso.enviar(leyenda, ruta)

        en_segundo_plano(
            self, trabajo,
            lambda ok, error: self._registrar(
                "Aviso enviado: mirá el celular." if ok else
                f"No se pudo mandar el aviso{f' ({type(error).__name__})' if error else ''}: "
                "revisar token y chat ID."))

    def _cerrar(self) -> None:
        if self.vigilando and not messagebox.askyesno(
                "Salir", "Hay cámaras vigilando. Si cerrás, se detienen. ¿Salir igual?", parent=self):
            return
        if self.vigilancia:
            self.vigilancia.detener()
        if self.proceso_zonas:
            self.proceso_zonas.detener()
        for visor in self.visores:
            visor.detener()
        self.destroy()


def main() -> None:
    identificar_proceso()  # antes de la ventana: si no, la barra de tareas muestra el de Python
    VentanaPrincipal().mainloop()


if __name__ == "__main__":
    main()
