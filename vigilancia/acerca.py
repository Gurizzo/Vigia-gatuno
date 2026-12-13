"""Ventana «Acerca de» y barra de aviso de versión nueva (Tkinter).

Los textos salen de version.py; la lógica del aviso, de actualizaciones.py.
"""

from __future__ import annotations

import tkinter as tk
import webbrowser
from tkinter import font as tkfont
from tkinter import ttk

from . import version
from .actualizaciones import AvisoDeVersion
from .configuracion import CONGELADO, RAIZ

ANCHO_TEXTO = 440  # px; los textos largos bajan de línea (nada de scroll horizontal)


def abrir_enlace(url: str) -> None:
    """Abre en el navegador sólo enlaces https fijos de la app (nunca uno que venga de la red)."""
    if url.startswith("https://"):
        webbrowser.open(url)


def etiqueta_enlace(padre: tk.Misc, texto: str, url: str = "", accion=None) -> ttk.Label:
    """Un texto azul subrayado que abre url (o corre accion); también con Tab y Enter."""
    accion = accion or (lambda: abrir_enlace(url))
    fuente = tkfont.nametofont("TkDefaultFont").copy()
    fuente.configure(underline=True)
    etiqueta = ttk.Label(padre, text=texto, foreground="#0a58ca", cursor="hand2", font=fuente,
                         takefocus=True)
    etiqueta.fuente = fuente  # mantener la referencia
    etiqueta.bind("<Button-1>", lambda _e: accion())
    etiqueta.bind("<Return>", lambda _e: accion())
    return etiqueta


class VentanaAcercaDe(tk.Toplevel):
    """Nombre, versión, autor, enlaces y créditos de terceros."""

    def __init__(self, padre: tk.Misc) -> None:
        super().__init__(padre)
        self.title(f"Acerca de {version.NOMBRE_APP}")
        self.transient(padre)
        self.resizable(False, False)

        marco = ttk.Frame(self, padding=16)
        marco.pack(fill="both", expand=True)

        cabecera = ttk.Frame(marco)
        cabecera.pack(fill="x")
        logo = RAIZ / "vigilancia" / "recursos" / "logo.png"
        if logo.exists():
            imagen = tk.PhotoImage(file=str(logo))
            lado = max(imagen.width(), imagen.height())
            if lado > 64:
                imagen = imagen.subsample(max(1, lado // 64))
            self._logo = imagen  # mantener la referencia
            ttk.Label(cabecera, image=imagen).pack(side="left", padx=(0, 12))
        textos = ttk.Frame(cabecera)
        textos.pack(side="left", fill="x")
        ttk.Label(textos, text=version.NOMBRE_APP, font=("Segoe UI", 15, "bold")).pack(anchor="w")
        ttk.Label(textos, text=f"Versión {version.VERSION}", foreground="gray").pack(anchor="w")

        ttk.Label(marco, wraplength=ANCHO_TEXTO, justify="left",
                  text="Avisa por Telegram cuando el gato sale del patio, mirando las cámaras IP "
                       "de la red local. La detección corre en la PC.").pack(anchor="w", pady=(12, 8))

        autor = ttk.Frame(marco)
        autor.pack(anchor="w")
        ttk.Label(autor, text=f"Hecha por {version.AUTOR} ·").pack(side="left")
        etiqueta_enlace(autor, "Portfolio", version.URL_PORTFOLIO).pack(side="left", padx=4)
        ttk.Label(autor, text="·").pack(side="left")
        etiqueta_enlace(autor, "Código en GitHub", version.URL_REPO).pack(side="left", padx=4)
        ttk.Label(marco, text="Licencia MIT.", foreground="gray").pack(anchor="w", pady=(2, 10))

        ttk.Label(marco, text="Créditos", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        # Lista con scroll vertical: entra entera aun en pantallas bajas (nada de horizontal).
        caja = ttk.Frame(marco)
        caja.pack(fill="both", expand=True, pady=(4, 0))
        alto_lineas = 14 if self.winfo_screenheight() >= 800 else 8
        texto = tk.Text(caja, width=56, height=alto_lineas, wrap="word", relief="flat",
                        background=self.cget("background"), font="TkDefaultFont",
                        cursor="arrow", padx=0, spacing1=2, spacing3=4)
        barra = ttk.Scrollbar(caja, orient="vertical", command=texto.yview)
        texto.configure(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        texto.pack(side="left", fill="both", expand=True)
        texto.tag_configure("gris", foreground="#555555")
        for numero, credito in enumerate(version.CREDITOS):
            marca = f"enlace{numero}"
            texto.tag_configure(marca, foreground="#0a58ca", underline=True)
            texto.tag_bind(marca, "<Button-1>", lambda _e, url=credito.enlace: abrir_enlace(url))
            texto.tag_bind(marca, "<Enter>", lambda _e: texto.configure(cursor="hand2"))
            texto.tag_bind(marca, "<Leave>", lambda _e: texto.configure(cursor="arrow"))
            texto.insert("end", credito.nombre, marca)
            texto.insert("end", f" — {credito.uso}. {credito.autor}. Licencia {credito.licencia}.\n",
                         "gris")
        donde = ("la carpeta «licencias» junto a VigiaGatuno.exe" if CONGELADO
                 else "el README y en la carpeta «licencias» del .zip del Release")
        texto.insert("end", f"\n{version.PROPIOS}\n\nLos textos completos de las licencias "
                            f"están en {donde}.", "gris")
        texto.configure(state="disabled")
        self.texto_creditos = texto

        boton = ttk.Button(marco, text="Cerrar", command=self.destroy)
        boton.pack(anchor="e", pady=(12, 0))
        boton.focus_set()
        self.bind("<Escape>", lambda _e: self.destroy())


class BarraVersionNueva(ttk.Frame):
    """Aviso que no bloquea: «Hay una versión nueva» con Descargar y Ahora no."""

    def __init__(self, padre: tk.Misc, aviso: AvisoDeVersion, al_descartar) -> None:
        super().__init__(padre, padding=(8, 6), relief="solid", borderwidth=1)
        self.aviso = aviso
        self.al_descartar = al_descartar
        ttk.Button(self, text="Ahora no", command=self._ahora_no).pack(side="right")
        ttk.Button(self, text="Descargar", command=self._descargar).pack(side="right", padx=4)
        self.texto = ttk.Label(
            self, justify="left",
            text=f"Hay una versión nueva de {version.NOMBRE_APP}: {aviso.etiqueta} "
                 f"(tenés la {version.VERSION}). Se descarga desde GitHub; nada se instala solo.")
        self.texto.pack(side="left", fill="x", expand=True)
        # El texto baja de línea según el ancho disponible, sin empujar los botones.
        self.bind("<Configure>", lambda e: self.texto.configure(wraplength=max(150, e.width - 220)))

    def _descargar(self) -> None:
        abrir_enlace(self.aviso.pagina)

    def _ahora_no(self) -> None:
        self.al_descartar(self.aviso)
        self.destroy()
