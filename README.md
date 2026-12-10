# Vigía gatuno 🐱

[![CI](https://github.com/Gurizzo/Vigia-gatuno/actions/workflows/ci.yml/badge.svg)](https://github.com/Gurizzo/Vigia-gatuno/actions/workflows/ci.yml)

**Vigilancia** es una app en Python que mira una cámara IP de la red local y **avisa al celular cuando el gato sale
del patio**: cuando cruza la línea del portón hacia afuera o cuando hace un rato que no se lo ve.

- Detección **local**, sin nube: YOLOX con OpenCV, en el procesador (no necesita placa de video).
- Aviso gratis por **Telegram** con la **foto del momento** (recuadro del gato, patio y línea del
  portón dibujados) y una leyenda con la alerta, la cámara, la fecha y la hora. Si la foto no
  sale, llega igual el aviso de texto. También notificación de Windows.
- Guarda una **foto de evidencia** de cada aviso.
- Costo: **$0**. Todo es gratuito y de código abierto.

## Demo

![Demo de Vigilancia: el gato cruza el portón y salta la alerta](docs/demo.gif)

*Escena inventada (dibujada con OpenCV) y foto de gato CC0: la demo no muestra ninguna cámara real.*

**Descarga:** el `.zip` del [último Release](../../releases/latest). Descomprimirlo y hacer doble
clic en `Vigilancia.bat` (requiere [Python 3.11](https://www.python.org/downloads/) o más nuevo).

**Probarla sin cámara:** en la ventana, botón **Modo demo**, o desde la terminal:

```powershell
.venv\Scripts\python -m vigilancia.demo
```

El modo demo es una **cámara simulada**: el video se genera por código (patio de adoquines, muro y
portón de rejas dibujados con OpenCV) y el gato es una foto CC0 que recorre el patio y cruza el
portón. **El detector corre de verdad** sobre esa escena (no se inyectan detecciones simuladas)
y pasa por la misma lógica de seguimiento que con una cámara real. No usa ninguna cámara ni
manda nada a Telegram.

> **Privacidad:** el repo no tiene ninguna imagen de una cámara real (ni capturas, ni recortes,
> ni versiones difuminadas). Las únicas imágenes son `docs/demo.gif` (cámara simulada) y la foto
> CC0 del gato; una prueba automática falla si se agrega otra.

## Cómo funciona

1. Lee el video de la cámara por RTSP.
2. Analiza unas 3 imágenes por segundo y busca gatos (clase `cat` de COCO).
3. Sigue el punto donde apoya el gato (el centro de abajo de su recuadro) contra dos zonas que
   dibujás una vez: el **patio** (un polígono) y la **línea del portón**.
4. Avisa si:
   - **cruza el portón** de adentro hacia afuera (lo confirma con 2 detecciones seguidas), o
   - estaba en el patio y **no se lo ve durante N segundos** (60 por defecto).
   - Opcional: avisa también cuando **vuelve**.

## Instalación y uso (sin terminal)

Requiere Windows con [Python 3.11](https://www.python.org/downloads/) o más nuevo.

1. Doble clic en **`Vigilancia.bat`**. La primera vez prepara todo (instala las librerías y baja
   el modelo de ~35 MB); después abre la ventana directo.
2. **Buscar cámaras…** encuentra solas las cámaras de la red (ver abajo). Elegí una, tocá
   **Agregar seleccionada…**, cargá usuario y contraseña y, si tiene ONVIF, **Detectar ruta
   (ONVIF)** completa la ruta del video. **Probar conexión** muestra una imagen si conecta.
   También se puede cargar a mano con **Agregar…**. Se pueden cargar varias cámaras.
3. **Dibujar zonas**: se abre una imagen de la cámara. Clics en los vértices del **patio** y
   Enter; dos clics para la **línea del portón**; un clic del lado de **afuera**; Enter guarda.
   `Z` deshace y `Esc` sale. Cada cámara tiene sus propias zonas.
4. Cargar el **bot de Telegram** (token y chat ID) y tocar **Probar aviso**.
5. **▶ Vigilar**. Con "Ver la imagen en vivo" se abre una ventana con las detecciones.
   **Abrir evidencias** muestra las fotos de cada aviso.

### Búsqueda automática de cámaras

Como un VMS, **Buscar cámaras…** hace dos cosas:

1. **ONVIF WS-Discovery**: manda una consulta por multicast (`239.255.255.250:3702`) y las
   cámaras ONVIF contestan con su dirección. Después se les pide marca y modelo.
2. **Escaneo de respaldo** de la red del propio equipo (la /24 de su IP) en los puertos típicos
   de cámaras: 554 (RTSP), 80, 8000, 8080, 8899 (ONVIF), 34567 (XMEye) y 37777 (Dahua). A los
   equipos que no contestaron el multicast (pasa en Wi-Fi) se les consulta ONVIF directo.

La búsqueda **nunca prueba contraseñas**: sólo pide datos públicos (marca y modelo). La ruta del
video se pide por ONVIF (`GetProfiles` + `GetStreamUri`) recién cuando cargás usuario y
contraseña, y se elige el perfil de mayor calidad de hasta 2560 de ancho (de noche detecta
mucho mejor que el liviano).

> En Windows, la primera vez el Firewall puede preguntar si Python puede usar la red: hay que
> permitirlo en **redes privadas** para que lleguen las respuestas del multicast. Si no, igual
> funciona el escaneo de respaldo.

### Crear el bot de Telegram (gratis, 2 minutos)

1. En Telegram, hablarle a **@BotFather** → `/newbot` → elegir nombre. Te da el **token**.
2. Abrir el chat con tu bot nuevo, tocar **Iniciar** o mandarle "hola". Hasta que no le escribís,
   Telegram no informa el chat ID.
3. Pegar el token en la ventana y tocar **Detectar chat ID**: se completa solo.
4. **Probar aviso**: manda una foto actual de la cámara elegida en la lista (o una imagen de
   prueba si no hay ninguna).

El token es un secreto: pegalo sólo en la ventana (queda en el Administrador de credenciales).
Si se compartió, en @BotFather `/revoke` genera uno nuevo.

### Dónde se guarda cada cosa

| Qué | Dónde |
|---|---|
| Contraseñas de las cámaras y token de Telegram | Administrador de credenciales de Windows (servicio `Vigilancia`), con `keyring` |
| Cámaras (sin contraseña), zonas, chat ID | `%APPDATA%\Vigilancia\` |
| Fotos de evidencia y capturas | `%APPDATA%\Vigilancia\evidencias\` y `capturas\` |
| Parámetros (tiempo de ausencia, confianza…) | `config.yaml` del repo |

Nada de eso queda en la carpeta del repo. La contraseña nunca se muestra: en la ventana y en
los registros la URL aparece como `password=***`.

### Opción avanzada: archivo `.env`

Si preferís un archivo, copiá `.env.example` como `.env` y completalo: la cámara aparece en la
ventana como "Cámara del .env". Ojo: ahí la contraseña queda en texto plano (el `.env` está
ignorado por git).

### Desde la terminal

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m vigilancia.interfaz                 # la ventana
.venv\Scripts\python -m vigilancia.zonas --camara ID        # dibujar zonas
.venv\Scripts\python -m vigilancia --camara ID --captura    # imagen con detecciones
.venv\Scripts\python -m vigilancia --camara ID --mostrar    # vigilar
.venv\Scripts\python -m vigilancia --probar-aviso
```

## Cámaras compatibles

Probada con una cámara **XiongMai (XMEye)**. En "Tipo de cámara" hay rutas listas para XMEye,
Hikvision y Dahua/Imou; para otra marca se elige "Otra" y se escribe la ruta del video. Si la
ruta tiene `{usuario}` y `{clave}` se reemplazan ahí; si no, van en la URL
(`rtsp://usuario:clave@ip:puerto/ruta`).

## Pruebas

```powershell
.venv\Scripts\python -m pytest
```

Prueban la lógica de cruce y ausencia con recorridos de gato inventados, la configuración de
cámaras con un llavero en memoria y el descubrimiento con respuestas ONVIF simuladas: no usan
la cámara, la red ni credenciales reales.

## Privacidad

Las imágenes de la cámara, las zonas y las cámaras se guardan en `%APPDATA%\Vigilancia`, fuera
del repo; las contraseñas, en el Administrador de credenciales. Las fotos sólo salen de la PC
hacia tu propio chat de Telegram.

## Licencias de terceros

- [OpenCV](https://opencv.org/): Apache-2.0.
- Modelo [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) del
  [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo): Apache-2.0.
- Foto del gato de la demo (`vigilancia/recursos/gato_cc0.png`): "Chelsea", de Stefan van der
  Walt, **CC0** (sin restricciones), tomada de los datos de ejemplo de
  [scikit-image](https://github.com/scikit-image/scikit-image).
- NumPy (BSD), PyYAML (MIT), python-dotenv (BSD), requests (Apache-2.0), tzdata (Apache-2.0),
  keyring (MIT). Tkinter viene con Python.

## Licencia

[MIT](LICENSE).
