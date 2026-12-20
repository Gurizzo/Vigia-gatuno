"""Versión de la app y datos del apartado «Acerca de», en un solo lugar.

La usan la ventana (Acerca de y aviso de versión nueva) y empaquetado/armar_release.py
(nombre del .zip y LEEME). Para un Release nuevo se cambia sólo VERSION.
"""

from __future__ import annotations

from dataclasses import dataclass

NOMBRE_APP = "Vigía gatuno"
VERSION = "1.4.0"
AUTOR = "Gurizzo"
URL_PORTFOLIO = "https://gurizzo.github.io/Portfolio/"
URL_REPO = "https://github.com/Gurizzo/Vigia-gatuno"


@dataclass(frozen=True)
class Credito:
    nombre: str
    uso: str
    autor: str
    licencia: str
    enlace: str


# Tiene que coincidir con «Licencias de terceros» del README (lo revisa tests/test_acerca.py)
# y con lo que armar_release.py copia a la carpeta «licencias» del .zip.
CREDITOS: tuple[Credito, ...] = (
    Credito("YOLOX", "modelo que reconoce gatos y personas (YOLOX-M de Megvii; YOLOX-S del "
            "OpenCV Model Zoo de respaldo)", "Megvii y OpenCV", "Apache-2.0",
            "https://github.com/Megvii-BaseDetection/YOLOX"),
    Credito("OpenCV", "lectura de las cámaras, imágenes y detector", "OpenCV team",
            "Apache-2.0", "https://opencv.org/"),
    Credito("FFmpeg", "lectura del video de las cámaras (va dentro de las DLL de OpenCV)",
            "FFmpeg developers", "LGPL-2.1", "https://ffmpeg.org/"),
    Credito("NumPy", "cálculo con imágenes", "NumPy Developers", "BSD-3-Clause",
            "https://numpy.org/"),
    Credito("PyYAML", "archivos de configuración", "Kirill Simonov e Ingy döt Net", "MIT",
            "https://github.com/yaml/pyyaml"),
    Credito("python-dotenv", "archivo .env opcional", "Saurabh Kumar y colaboradores",
            "BSD-3-Clause", "https://github.com/theskumar/python-dotenv"),
    Credito("requests", "Telegram y consultas ONVIF", "Kenneth Reitz y colaboradores",
            "Apache-2.0", "https://github.com/psf/requests"),
    Credito("certifi", "certificados raíz para las conexiones seguras",
            "Kenneth Reitz y colaboradores", "MPL-2.0", "https://github.com/certifi/python-certifi"),
    Credito("tzdata", "zona horaria", "Python Software Foundation", "Apache-2.0",
            "https://github.com/python/tzdata"),
    Credito("keyring", "contraseñas en el Administrador de credenciales", "Jason R. Coombs",
            "MIT", "https://github.com/jaraco/keyring"),
    Credito("Python y Tkinter", "lenguaje y ventana", "Python Software Foundation", "PSF",
            "https://www.python.org/"),
    Credito("Chelsea", "foto del gato de la primera cámara de la demo (datos de ejemplo de "
            "scikit-image)", "Stefan van der Walt", "CC0",
            "https://github.com/scikit-image/scikit-image"),
    Credito("PyInstaller", "arma el ejecutable de Windows (sólo en el .zip)",
            "PyInstaller Development Team", "GPL con excepción para distribuir",
            "https://pyinstaller.org/"),
)

PROPIOS = ("El gato de la segunda cámara de la demo es el gato del autor, usado con su permiso. "
           "El logo y el ícono son propios. Los dos van con la licencia MIT de la app.")
