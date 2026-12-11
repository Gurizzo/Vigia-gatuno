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

**Descarga para Windows (64 bits):**
[`VigiaGatuno-v1.0.0-win64.zip`](https://github.com/Gurizzo/Vigia-gatuno/releases/latest/download/VigiaGatuno-v1.0.0-win64.zip)
(~100 MB, [todos los Releases](../../releases)). Trae un ejecutable autocontenido: **no hace
falta instalar Python**. Descomprimirlo en cualquier carpeta y:

- **Probarla sin cámara:** doble clic en **`Probar con camara simulada.bat`**, o abrir
  `VigiaGatuno.exe` y tocar **Probar con cámara simulada**. No usa cámara ni Telegram.
- **Usarla con tu cámara:** abrir `VigiaGatuno.exe` y seguir los pasos de
  [Instalación y uso](#instalación-y-uso-sin-terminal). El zip no trae ninguna configuración:
  las cámaras, contraseñas y el bot se cargan en la ventana.

Windows SmartScreen puede avisar porque el ejecutable no está firmado: "Más información" >
"Ejecutar de todas formas". Desde el código fuente, la demo es
`.venv\Scripts\python -m vigilancia.demo`.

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

Con el **ejecutable del Release** no hace falta Python: abrir `VigiaGatuno.exe` y seguir desde
el paso 2. Desde el código fuente hace falta Windows con
[Python 3.11](https://www.python.org/downloads/) o más nuevo.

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
5. **▶ Vigilar** empieza a vigilar esa cámara (sin ventana: avisa aunque no la mires).
   **Abrir evidencias** muestra las fotos de cada aviso.
6. **Ver en vivo** abre la imagen de la cámara elegida y **Ver todas**, un mosaico con todas.
   Ver la sección siguiente.

### Vista en vivo

La imagen se ajusta a la ventana sin deformarse y **nunca queda más grande que la pantalla**
donde está la ventana (tiene en cuenta la barra de tareas y el escalado de Windows). Se puede
agrandar, achicar, maximizar o pasar a otro monitor; al cerrarla se recuerdan el tamaño y la
posición.

| Tecla o mouse | Qué hace |
|---|---|
| `A` | Ajustar a la ventana (lo normal) |
| `1` | Tamaño real (100 %): el mouse elige qué parte de la imagen se ve |
| `F11`, `F` o doble clic | Pantalla completa en el monitor donde está la ventana |
| `M` | Mosaico de todas las cámaras (un clic en una la muestra sola) |
| `Tab` o flechas | Otra cámara |
| `H` | Mostrar la ayuda |
| `Esc` | Sale de pantalla completa; si no está en pantalla completa, cierra |

- Arriba se ve el estado del gato (adentro, afuera, armado) y los **fps** del video; si la
  cámara no se está vigilando dice "sin vigilar (solo video)".
- El visor usa el **flujo liviano** de la cámara (`stream=1` en XMEye, 800×448), que es más
  fluido. La detección **sigue usando el flujo principal**, porque con el liviano el gato
  daba muy poca confianza de noche; por eso el motor y el visor son procesos separados:
  abrir o cerrar el visor no corta la vigilancia. Para ver el principal:
  `python -m vigilancia.visor --camara ID --calidad alta`.
- Los recuadros que dibuja el visor son los del motor (unas 3 detecciones por segundo), así
  que pueden ir un poco atrás del video.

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
.venv\Scripts\python -m vigilancia --camara ID             # vigilar (sin ventana)
.venv\Scripts\python -m vigilancia --camara ID --mostrar    # vigilar viendo la imagen
.venv\Scripts\python -m vigilancia.visor --camara ID        # sólo mirar (flujo liviano)
.venv\Scripts\python -m vigilancia.visor --todas            # mosaico de todas
.venv\Scripts\python -m vigilancia --probar-aviso
```

## Cámaras compatibles

Probada con una cámara **XiongMai (XMEye)**. En "Tipo de cámara" hay rutas listas para XMEye,
Hikvision y Dahua/Imou; para otra marca se elige "Otra" y se escribe la ruta del video. Si la
ruta tiene `{usuario}` y `{clave}` se reemplazan ahí; si no, van en la URL
(`rtsp://usuario:clave@ip:puerto/ruta`).

### Armar el ejecutable (Release)

```powershell
.venv\Scripts\python -m pip install -r empaquetado\requirements.txt
.venv\Scripts\python empaquetado\armar_release.py 1.0.0
```

Deja `dist\VigiaGatuno-v1.0.0-win64.zip`, armado con PyInstaller (carpeta con
`VigiaGatuno.exe`, sin consola). Incluye el modelo YOLOX, `config.yaml`, la foto CC0, el
`.bat` de la demo, un `LEEME.txt` y la carpeta `licencias` con las licencias de cada
componente. No incluye nada de `%APPDATA%\Vigilancia` ni del `.env`.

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
