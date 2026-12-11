"""Ventana de Vigilancia: cargar cámaras, probar la conexión, dibujar zonas y vigilar.

Uso:  python -m vigilancia.interfaz   (o doble clic en Vigilancia.bat)

Se eligió Tkinter porque viene con Python (no hay que instalar nada más) y no abre ningún
puerto de red, a diferencia de una web local. Cada cámara se vigila en un proceso aparte
(python -m vigilancia --camara ID), así una cámara que se cuelga no traba la ventana.
"""

from __future__ import annotations

import base64
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import cv2

from .alertas import AvisoTelegram, armar_leyenda, guardar_evidencia, imagen_de_prueba
from .camara import capturar_una_imagen
from .dibujo import dibujar_zonas
from .descubrimiento import CamaraEncontrada, ErrorOnvif, buscar_camaras, obtener_url_stream
from .configuracion import (CONGELADO, RAIZ, RUTA_XMEYE_PRINCIPAL, RUTAS_PREDEFINIDAS, Almacen, Camara,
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
            salida.put(f"[{etiqueta}] {linea.rstrip()}")
        salida.put(None)  # avisa que terminó, para refrescar la lista

    @property
    def activo(self) -> bool:
        return self.proceso.poll() is None

    def detener(self) -> None:
        if self.activo:
            self.proceso.terminate()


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

        botones = ttk.Frame(marco)
        botones.grid(row=9, column=0, columnspan=2, pady=(12, 0), sticky="e")
        self.boton_onvif = ttk.Button(botones, text="Detectar ruta (ONVIF)", command=self._detectar_ruta)
        if s and s.onvif:
            self.boton_onvif.pack(side="left", padx=4)
        self.boton_probar = ttk.Button(botones, text="Probar conexión", command=self._probar)
        self.boton_probar.pack(side="left", padx=4)
        ttk.Button(botones, text="Guardar", command=self._guardar).pack(side="left", padx=4)
        ttk.Button(botones, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        self.estado = ttk.Label(marco, text="")
        self.estado.grid(row=10, column=0, columnspan=2, sticky="w", pady=(8, 0))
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
                        ruta=valores["ruta"] or "/")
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
        self.almacen = Almacen()
        self.salida: queue.Queue = queue.Queue()
        self.vigilancias: dict[str, ProcesoMotor] = {}
        self.proceso_zonas: ProcesoMotor | None = None
        self.visores: list[ProcesoMotor] = []

        marco = ttk.Frame(self, padding=10)
        marco.pack(fill="both", expand=True)

        # --- cámaras ---
        cuadro = ttk.LabelFrame(marco, text="Cámaras", padding=8)
        cuadro.pack(fill="both", expand=True)
        self.lista = ttk.Treeview(cuadro, columns=("ip", "zonas", "estado"), height=5,
                                  selectmode="browse")
        self.lista.heading("#0", text="Nombre")
        self.lista.heading("ip", text="IP")
        self.lista.heading("zonas", text="Zonas")
        self.lista.heading("estado", text="Estado")
        self.lista.column("#0", width=180)
        self.lista.column("ip", width=120)
        self.lista.column("zonas", width=80, anchor="center")
        self.lista.column("estado", width=110, anchor="center")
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
        ttk.Button(fila2, text="Ver en vivo", command=self._ver_en_vivo).pack(side="left", padx=(8, 0))
        ttk.Button(fila2, text="Ver todas", command=self._ver_todas).pack(side="left", padx=4)
        ttk.Button(fila2, text="Abrir evidencias", command=self._abrir_evidencias).pack(side="right")
        ttk.Button(fila2, text="Probar con cámara simulada", command=self._demo).pack(side="right", padx=4)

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

        # --- registro ---
        registro = ttk.LabelFrame(marco, text="Registro", padding=8)
        registro.pack(fill="both", expand=True, pady=(10, 0))
        self.texto = tk.Text(registro, height=8, wrap="word", state="disabled")
        self.texto.pack(fill="both", expand=True)

        self._refrescar_lista()
        self.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.after(300, self._leer_salida)
        if not self.almacen.listar():
            self._registrar("No hay cámaras todavía: tocá «Buscar cámaras…» para encontrarlas en la red.")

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

    def _refrescar_lista(self) -> None:
        seleccion = self.lista.selection()
        self.lista.delete(*self.lista.get_children())
        for camara in self.almacen.listar():
            proceso = self.vigilancias.get(camara.id)
            estado = "Vigilando" if proceso and proceso.activo else "Detenida"
            zonas = "Sí" if self.almacen.tiene_zonas(camara.id) else "Faltan"
            nombre = camara.nombre + (" (.env)" if camara.origen == "env" else "")
            self.lista.insert("", "end", iid=camara.id, text=nombre,
                              values=(camara.ip, zonas, estado))
        if seleccion and self.lista.exists(seleccion[0]):
            self.lista.selection_set(seleccion[0])
        elif self.lista.get_children():
            self.lista.selection_set(self.lista.get_children()[0])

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
        dialogo = DialogoCamara(self, camara)
        self.wait_window(dialogo)
        if dialogo.guardada:
            self._refrescar_lista()

    def _borrar(self) -> None:
        camara = self._seleccionada()
        if not camara or camara.origen == "env":
            return
        if messagebox.askyesno("Borrar cámara", f"¿Borrar «{camara.nombre}», su contraseña "
                               "guardada y sus zonas?", parent=self):
            self._detener_camara(camara.id)
            self.almacen.borrar_camara(camara.id)
            self._refrescar_lista()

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

    def _vigilar(self) -> None:
        camara = self._seleccionada()
        if not camara:
            return
        if not self.almacen.tiene_zonas(camara.id):
            messagebox.showwarning("Vigilancia", "Primero dibujá las zonas de esta cámara.", parent=self)
            return
        actual = self.vigilancias.get(camara.id)
        if actual and actual.activo:
            return
        argumentos = ["-m", "vigilancia", "--camara", camara.id]
        self.vigilancias[camara.id] = ProcesoMotor(argumentos, self.salida, camara.nombre)
        self._refrescar_lista()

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

    def _detener_camara(self, id_camara: str) -> None:
        proceso = self.vigilancias.pop(id_camara, None)
        if proceso:
            proceso.detener()

    def _detener(self) -> None:
        camara = self._seleccionada()
        if camara:
            self._detener_camara(camara.id)
            self._registrar(f"Vigilancia de «{camara.nombre}» detenida.")
            self.after(500, self._refrescar_lista)

    def _demo(self) -> None:
        """Demo con una escena inventada: no usa la cámara ni manda nada a Telegram."""
        self._registrar("Abriendo el modo demo (escena inventada, sin cámara).")
        ProcesoMotor(["-m", "vigilancia.demo"], self.salida, "demo")

    def _abrir_evidencias(self) -> None:
        carpeta = self.almacen.carpeta / "evidencias"
        carpeta.mkdir(parents=True, exist_ok=True)
        os.startfile(carpeta)  # noqa: S606 - abre el Explorador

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
                                "bot, tocá «Iniciar» o mandale «hola», y volvé a tocar «Detectar chat ID».")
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
        activas = [p for p in self.vigilancias.values() if p.activo]
        if activas and not messagebox.askyesno(
                "Salir", "Hay cámaras vigilando. Si cerrás, se detienen. ¿Salir igual?", parent=self):
            return
        for proceso in self.vigilancias.values():
            proceso.detener()
        if self.proceso_zonas:
            self.proceso_zonas.detener()
        for visor in self.visores:
            visor.detener()
        self.destroy()


def main() -> None:
    VentanaPrincipal().mainloop()


if __name__ == "__main__":
    main()
