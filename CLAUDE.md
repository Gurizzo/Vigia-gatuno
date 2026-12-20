# Vigía gatuno (app Vigilancia)

Repo: `Gurizzo/Vigia-gatuno` (público, licencia MIT). CI en GitHub Actions (`ci.yml`: pytest en
Windows con Python 3.11, baja y verifica el modelo). Dependabot semanal para `pip` y `github-actions`.

App en Python que mira las cámaras IP de la red local (todas a la vez, en un solo proceso) y
avisa por Telegram (y notificación de Windows) cuando el gato cruza la línea del portón hacia
afuera o deja de verse en el patio.

## Comandos
- Ventana (lo normal para el usuario): doble clic en `Vigilancia.bat` o `.venv\Scripts\python -m vigilancia.interfaz`
- Entorno: `python -m venv .venv` y `.venv\Scripts\python -m pip install -r requirements.txt`
- Modelos: ver `modelos/LEEME.md` (YOLOX-M de Megvii, el que se usa, y YOLOX-S de respaldo y para
  las pruebas/CI; ONNX, no van al repo).
- Pruebas: `.venv\Scripts\python -m pytest`
- Dibujar zonas: `.venv\Scripts\python -m vigilancia.zonas --camara ID`
- Captura con detecciones: `.venv\Scripts\python -m vigilancia --camara ID --captura`
- Vigilar todas las marcadas: `.venv\Scripts\python -m vigilancia [--mostrar]`; una sola: `--camara ID`; video grabado: `--camara ID --video archivo`
- Visor en vivo: `.venv\Scripts\python -m vigilancia.visor --camara ID` o `--todas` (mosaico); `--calidad alta` usa el flujo principal.
- Aviso de prueba: `.venv\Scripts\python -m vigilancia --probar-aviso`
- Probar el aviso de versión nueva sin tocar los datos reales: `VIGILANCIA_DATOS` en una carpeta
  temporal (vacía) y, antes de importar `vigilancia.interfaz`, poner `vigilancia.version.VERSION =
  "1.0.0"` para simular una versión vieja (avisa de la última publicada); la versión real no
  avisa; con `HTTPS_PROXY=http://127.0.0.1:1` se simula estar sin conexión. Borrar
  `actualizaciones.json` entre pruebas (una consulta por día).
- Modo demo (sin cámara): `.venv\Scripts\python -m vigilancia.demo` (2 cámaras simuladas; `--camaras 1..4`; `--casa-sola` = aviso de personas; `--porton` = aviso de llegada)
- Zona del modo casa sola: `.venv\Scripts\python -m vigilancia.zonas --camara ID --personas`
- Zonas del portón (riel y llegada): `.venv\Scripts\python -m vigilancia.zonas --camara ID --porton`
- Regenerar `docs/casa_sola.gif`: `.venv\Scripts\python -m vigilancia.demo --casa-sola --grabar casa.mp4` y el mismo
  `ffmpeg` de abajo con `scale=640:-1`. Revisar todos los cuadros.
- Regenerar `docs/demo.gif` (mosaico de 2 cámaras, en tiempo real, ~17 s): `.venv\Scripts\python -m vigilancia.demo --grabar demo.mp4` y después
  `ffmpeg -i demo.mp4 -vf "fps=5,scale=800:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer" docs/demo.gif`.
  Revisar todos los cuadros antes de commitear.

## Estructura
- `vigilancia/geometria.py`: punto en polígono, lado de la línea, cruce de segmentos (puro).
- `vigilancia/seguimiento.py`: `MonitorGato`, la lógica de cruce, ausencia y regreso (pura, probada en `tests/`).
- `vigilancia/detector.py`: YOLOX por OpenCV DNN, clase COCO 15 (`cat`). `detectar_escena` (lo usa
  el motor): mosaico (`recortes_mosaico`, `unir_cajas`), perro como gato y filtro de personas
  (`descartar_personas_sobre_animales`). `detectar_clases` (riel): una sola pasada.
  `desde_configuracion`/`elegir_modelo`: modelo de `config.yaml` o el de respaldo con aviso.
  Probado sin modelo (red inventada) en `tests/test_deteccion.py`.
- `vigilancia/camara.py`: lectura RTSP en un hilo, con reconexión y espera creciente (`siguiente_espera`), topes de apertura/lectura y 2 hilos de decodificación.
- `vigilancia/motor.py`: `MotorVarias`, varias cámaras con un solo detector por turnos, caídas (aviso único tras `minutos_camara_caida`, `descontar_pausa` en el seguimiento) y estado por cámara. Sin OpenCV ni Telegram: probado con simulaciones en `tests/test_motor.py`.
- `vigilancia/personas.py`: modo casa sola. `VigiaPersonas` (por cámara: imágenes seguidas, confianza
  mínima, zona por los pies, minutos entre avisos), `ParametrosPersonas` (ventana → `ajustes.yaml`,
  clave `casa_sola`) y el comando `/casasola` (`interpretar_comando`, `comandos_del_chat`). Puro,
  probado en `tests/test_personas.py`. `MotorVarias(casa_sola=...)` y `cambiar_casa_sola()`.
  Alarma por cámara: `camaras_sin_alarma` (ids) en los mismos ajustes, `vigila(id)` y
  `con_alarma(id, sí/no)`; casilla en «Editar cámara». Modo `continuo` u `horario` (`desde`/`hasta`
  "HH:MM", hora de Montevideo, `en_rango` cruza la medianoche; iguales = todo el día). El motor
  calcula la hora con su `reloj` (`_alarma_activa`) y anota en el registro cuando entra o sale
  del horario. Probado en `tests/test_alarma_personas.py`.
- `vigilancia/icono.py`: ícono del gato en la barra de tareas (`identificar_proceso()` pone el
  AppUserModelID `Gurizzo.VigiaGatuno` antes de crear la ventana; `poner_icono()` hace
  `iconbitmap(default=.ico)` + `iconphoto`). El `.ico` está en `vigilancia/recursos/` (viaja con
  el código y el `.spec` lo usa para el ejecutable y lo copia como dato).
- `vigilancia/comandos.py`: `EscuchaComandos`, hilo del motor que lee `getUpdates` (espera larga) y
  sólo obedece al chat configurado.
- `vigilancia/demo_casa_sola.py`: demo con una persona dibujada (formas con degradé: planas no las
  detecta) que pasa por la vereda y entra al patio.
- `vigilancia/porton.py`: aviso al llegar en auto. `ObservadorRiel` (LIBRE/GATO/DUDA),
  `DetectorLlegada` (vehículos seguidos en la zona de llegada: quieto o acercándose N s = llegó),
  `VigiaPorton` (une los dos dentro del motor) y `ParametrosPorton` (ventana → `ajustes.yaml`, clave `porton`).
  Puro (sólo numpy), probado en `tests/test_porton.py`. `MotorVarias(porton=...)` lo llama en `analizar`.
- `vigilancia/demo_porton.py`: demo del aviso (patio con el gato en el riel + calle con autos dibujados, sin matrícula).
- `vigilancia/alertas.py`: foto de evidencia, Telegram (`sendPhoto` con leyenda; si falla, `sendMessage`) y notificación de Windows. Probado con Telegram simulado en `tests/test_alertas.py`.
- `vigilancia/zonas.py`: herramienta para dibujar el patio y el portón.
- `vigilancia/configuracion.py`: `config.yaml` (parámetros) y `Almacen`: cámaras, zonas y Telegram en `%APPDATA%\Vigilancia` (o `VIGILANCIA_DATOS`), más la cámara opcional del `.env`.
- `vigilancia/secretos.py`: claves y token en el Administrador de credenciales (keyring) y `enmascarar()`.
- `vigilancia/descubrimiento.py`: búsqueda de cámaras (WS-Discovery multicast, escaneo de la /24 propia, ONVIF directo) y `obtener_url_stream()` (GetProfiles/GetStreamUri con WS-Security digest).
- `vigilancia/vista.py`: escalado puro de la vista (ajustar con bandas, 100 %, mosaico, tamaño inicial, limitar a la pantalla). Probado en `tests/test_vista.py`.
- `vigilancia/division.py`: cámara dividida (dual). `recortar` (arriba-abajo o izquierda-derecha),
  `VistaParte` (la mitad, sobre el lector compartido) y `lector_para` (una conexión por cámara física).
  Las mitades son ids `<id>_1` y `<id>_2` (con «_», que `generar_id` nunca usa) (`Almacen.vistas()`, `CamaraDividida`; la clave es la de la física).
  Probado en `tests/test_division.py`.
- `vigilancia/ptz.py`: `ControlPTZ`, control PTZ por ONVIF (mover, zoom, presets, inicio, relé luz/sirena).
  Cliente inyectable (`enviar`), probado con uno simulado en `tests/test_ptz.py` y `tests/test_ptz_volver.py`. `abrir` devuelve None si no hay PTZ.
- `vigilancia/visor.py`: ventana de OpenCV de la vista en vivo (teclas, pantalla completa, mosaico, fps). La usan el proceso `vigilancia.visor`, `vigilancia --mostrar` y la demo.
- `vigilancia/pantallas.py`: monitores de Windows por `ctypes` (área de trabajo, marco de la ventana, DPI por monitor).
- `vigilancia/estado.py`: JSON por cámara en `%APPDATA%\Vigilancia\estado\` con lo que ve el motor (detecciones normalizadas, lado, último aviso), escrito de forma atómica; el visor lo lee.
- `vigilancia/interfaz.py`: ventana Tkinter; lanza `vigilancia` (un proceso para todas las cámaras marcadas), `vigilancia.visor` y `vigilancia.zonas` como procesos hijos; lee los JSON de estado para las columnas Estado y Gato.
- `vigilancia/demo.py`: escena inventada (OpenCV) + fotos de gato en `vigilancia/recursos/` (Chelsea CC0 y el gato del usuario, con transparencia), mismo detector y seguimiento; para el portfolio y para probar sin cámara. Con 2 o más cámaras usa `MotorVarias` con `CamaraSimulada` (la segunda es la escena espejada, con `espejar()` para las zonas); `--grabar` graba el mosaico armado con `Visor._componer` (sin ventana).
- `vigilancia/version.py`: **la versión (un solo lugar)**, autor, enlaces y `CREDITOS` del «Acerca de».
  `armar_release.py` la importa; `tests/test_acerca.py` revisa que los créditos coincidan con
  «Licencias de terceros» del README.
- `vigilancia/actualizaciones.py`: aviso de versión nueva (puro salvo `consultar()`), probado en
  `tests/test_actualizaciones.py`. `vigilancia/acerca.py`: ventana «Acerca de» y la barra del aviso.
- `Vigilancia.bat`: prepara el entorno la primera vez y abre la ventana.
- `lanzador.py`: entrada del ejecutable; sin argumentos abre la ventana y con
  `--modulo X` corre un módulo de la lista permitida (motor, visor, zonas, demo).
- `empaquetado/`: `VigiaGatuno.spec` (PyInstaller, onedir, sin consola; versión, nombre y autor
  en las propiedades del `.exe`), `armar_release.py` (arma el zip con `.bat` de demo, LEEME y
  licencias y, si encuentra Inno Setup 6, el instalador), `VigiaGatuno.iss` (Inno Setup),
  `instalado.txt` (la marca que deja el instalador) y `requirements.txt` (PyInstaller fijado).
- `vigilancia/desinstalar.py`: `VigiaGatuno.exe --borrar-configuracion` (lo llama el
  desinstalador sólo si la persona dice que sí): borra lo que la app dejó en la carpeta de
  datos (la carpeta, sólo si queda vacía) y las credenciales del servicio de la app. Probado en `tests/test_desinstalar.py`.

## Decisiones
- **Cámara dual** (`dividir` en `camaras.yaml`): una sola conexión; las mitades son dos cámaras para el
  motor y el visor. La cámara dual (XiongMai) entrega **un RTSP con las dos vistas apiladas**
  (perfil principal 2304×2592 = dos de 2304×1296), no dos canales. Sus zonas van por mitad.
- **PTZ**: teclas I/J/K/L, U/O, P, G, N, T en el visor (no se usan las letras de la vista para PTZ).
- **PTZ: posición de vigilancia**: antes del primer movimiento de la sesión se guarda como preset «Vigilancia gatuno»
  (`ControlPTZ.preparar`); si ya existe no se pisa, y si no se puede guardar el movimiento queda bloqueado. `P` y el
  botón «Volver a vigilancia» hacen Stop y después GotoPreset (el Stop va antes: uno después podría cancelar la vuelta).
  Una cámara XiongMai devuelve siempre 0 en `GetStatus`: no se usa para saber la posición, sólo el estado de la app (`movida`),
  que el visor deja en `estado/<id>-ptz.json` para la ventana principal.
- **Ventana en Tkinter**: viene con Python y no abre puertos (una web local sí). La vigilancia
  corre en un proceso aparte, así no se traba la ventana.
- **Todas las cámaras en un solo proceso** (desde v1.1.0; antes, un proceso por cámara): un hilo
  lector por cámara y **un solo detector** que analiza por turnos (la cámara con imagen nueva
  que más espera). El modelo se carga una vez y, si el procesador no alcanza, todas bajan el
  ritmo por igual. Cada cámara tiene el campo `vigilar` (por defecto sí; los `camaras.yaml`
  viejos no lo tienen). Cambiar qué cámaras se vigilan reinicia el proceso desde la ventana.
- **Caídas**: una imagen de más de 10 s cuenta como cámara sin imagen (desde la última que
  llegó). Aviso por Telegram una sola vez si sigue así `minutos_camara_caida` (5), y otro al
  volver. El tiempo sin imagen se descuenta del seguimiento para no avisar «no se ve al gato».
- **Hilos del detector** (`detector.hilos: 0` = automático): OpenCV usa todos los núcleos y
  cada imagen cuesta 0,72 s de CPU con 16 hilos contra 0,33 s con 1 (medido). Al arrancar se
  eligen los menos hilos que dejan al detector ocupado como mucho el 60 % del tiempo.
- **Decodificación con 2 hilos** (`CAP_PROP_N_THREADS`): con los 16 por defecto cada flujo
  2304×1296 ocupaba ~405 MB; con 2, ~75 MB al mismo ritmo. La opción `threads` de
  `OPENCV_FFMPEG_CAPTURE_OPTIONS` no tiene efecto. Mediciones completas en el README («Rendimiento»).
- Una cámara XiongMai acepta sólo **2 conexiones simultáneas al flujo principal** (la tercera no abre).
- En OpenCV 5 un grosor de letra mayor también ensancha el texto: el borde de `texto_con_borde`
  se dibuja corriendo el mismo grosor unos píxeles.
- **Contraseñas en el Administrador de credenciales** (`keyring`), nunca en archivos. La
  configuración no secreta va en `%APPDATA%\Vigilancia`, fuera del repo. El `.env` queda
  como opción avanzada.
- **Descubrimiento sin dependencias extra**: SOAP ONVIF armado a mano con `requests` (en vez
  de `onvif-zeep`/`WSDiscovery`, que suman muchas librerías). En la red real el multicast no
  llega a todas las cámaras por Wi-Fi, por eso el escaneo de puertos + consulta ONVIF directa.
  Nunca se prueban contraseñas.
- **Detector YOLOX (Apache-2.0)** y no Ultralytics (AGPL), para no atar la licencia del repo.
  Corre en el procesador (~60 ms por imagen); la PC no tiene placa NVIDIA.
- Las coordenadas de las zonas son **normalizadas (0-1)**, así sirven para cualquier resolución.
- Se usa el **flujo principal** (`stream=0`, 2304×1296 en la cámara de prueba) por defecto. Probado en la
  cámara real de noche: con el secundario (800×448) el gato daba 32 % de confianza (por debajo
  del umbral 0,35); con el principal, 77-79 %. Leerlo cuesta ~11 % de un núcleo. Por ONVIF se
  elige el perfil más grande de hasta 2560 de ancho.
- Se sigue el **punto de apoyo** (centro de abajo del recuadro), no el centro.
- Para evitar falsos avisos: 2 detecciones seguidas para confirmar posición, la ausencia se
  "arma" sólo después de confirmar al gato en el patio, y hay una espera entre avisos.
- Después de avisar un cruce no se avisa además la ausencia.
- **Se sigue a cada gato por separado** (pistas con asociación al más cercano, salto máximo 0,4
  y olvido a los 5 s). Probado con la cámara real: seguir sólo al más cercano quedaba
  "enganchado" a un gato quieto en el patio y no avisaba del que cruzaba.
- "Volvió" se avisa tras una ausencia por tiempo, o cuando un gato entra desde afuera después
  de un cruce (no porque otro gato siga en el patio).
- Con `--video` los avisos salen marcados "PRUEBA con video".
- **Vista en vivo aparte del motor**: el visor muestra el flujo liviano (fluido, 10-11 fps en la
  cámara de prueba) y dibuja lo que publica el motor, que sigue detectando sobre el principal. Así se
  abre y cierra sin cortar la vigilancia, y el mosaico no necesita un motor por celda.
- El visor arma él mismo la imagen del tamaño exacto de la ventana (`WINDOW_FREERATIO` +
  bandas), así las zonas y recuadros se dibujan ya escalados. Cada segundo revisa que la
  ventana (con su marco) entre en el área de trabajo de su monitor; si está maximizada, no la
  toca. Probado en los dos monitores del usuario (1920×1080 y 1280×1024, 96 DPI).

- **Release con PyInstaller** (gratis; su excepción de licencia permite distribuir el
  ejecutable). Modo carpeta (onedir) en vez de un solo .exe: arranca más rápido y no se
  descomprime en Temp cada vez. Los procesos hijos se lanzan con el mismo ejecutable
  (`VigiaGatuno.exe --modulo ...`, ver `ProcesoMotor` y `CONGELADO`); como el ejecutable no tiene
  consola, `lanzador.py` conecta `sys.stdout` a la tubería que pasa la ventana. En el
  ejecutable, `RAIZ` es la carpeta `_internal` (`sys._MEIPASS`).
- v1.1.0: varias cámaras en un proceso; la demo del ejecutable abre 2 cámaras simuladas.
- v1.0.0: zip de ~102 MB (el `cv2.pyd` ocupa 86 MB, FFmpeg 39 MB, el modelo 34 MB). Probado
  descomprimido en una carpeta limpia, sin Python en el PATH y con una carpeta de datos vacía.

- **Aviso de versión nueva** (mismo diseño que `Actualizaciones.cs` de Quita-nodos-3000): sólo la
  ventana consulta `releases/latest`, en un hilo, 3 s después de abrir y como mucho una vez por
  día; el motor no consulta nada. La fecha se anota antes de consultar (un intento fallido cuenta).
  Sólo librería estándar (`urllib`, `json`), con los certificados de `certifi` (ya viene con
  `requests`): con los de Windows, algunos servidores de GitHub fallaban al verificar
  («unable to get issuer certificate», 2 de 5 consultas el 13/12/2026). Tope 5 s por operación, 10 s en total (la consulta corre en un hilo aparte) y 256 KB; si la
  respuesta termina fuera de `api.github.com`, se descarta. El enlace se arma con la etiqueta
  validada, nunca con el `html_url`. Las etiquetas de Release tienen que ser `vX.Y.Z`; borradores,
  previas y otras etiquetas se ignoran. Estado en `%APPDATA%\Vigilancia\actualizaciones.json`.
- La versión vive sólo en `vigilancia/version.py`; `armar_release.py` ya no la recibe por argumento
  (si se le pasa una distinta, frena). La 1.2.0 nunca se publicó: `VERSION` pasó a 1.3.0 con el
  detector nuevo (PR de detección, 13/12/2026) y el README dice que el aviso funciona «desde la
  1.3.0». `VERSION` pasó a 1.4.0 el 20/12/2026 (PTZ: volver a vigilancia). **Release `v1.3.0` publicado el 14/12/2026** con dos archivos: `-setup.exe` (171,4 MB) y
  `-win64.zip` (191,8 MB); los dos llevan YOLOX-M y YOLOX-S. Comprobado contra el Release real:
  desde la 1.1.0 avisa (enlace al setup, al zip o a la página según la variante) y desde la 1.3.0 no.
- **Retención y foto de llegada en `ajustes.yaml`** (1.4.0): `dias_evidencias` se lee de ahí y `config.yaml`
  es sólo el valor de fábrica, porque el instalador reemplaza ese archivo al actualizar. Al actualizar,
  con el aviso de llegada activo y sin `foto_llegada` guardada, la ventana pregunta una vez (`porton`).
- `certifi` está fijado en `requirements.txt` (Dependabot lo actualiza) y figura en los créditos
  (MPL-2.0); `armar_release.py` copia su licencia a la carpeta `licencias`.

## Cámara
- XiongMai (XMEye), placas XiongMai (informan marca "H264"). RTSP en 554 con Digest,
  ONVIF en 8899 (GetDeviceInformation responde sin credenciales), XMEye en 34567.
- La URL RTSP contiene la clave: nunca imprimirla. Para mostrar, `Camara.url_enmascarada()`;
  la salida de los procesos hijos pasa por `Almacen.enmascarar()`; los logs de OpenCV están
  silenciados porque pueden incluir la URL.
- Las pruebas usan un keyring en memoria y una carpeta temporal: no tocan las credenciales reales.

## Privacidad
- **Regla estricta del usuario: ninguna imagen real de la cámara sale de la PC**, en ninguna forma
  (repo, README, GIF, Releases, issues, PR): ni capturas, ni fotogramas, ni recortes, ni versiones
  difuminadas (se ven la casa, el portón, los autos y las matrículas). GIF y capturas de la
  ventana se hacen sólo con la cámara simulada (`vigilancia.demo`) y datos inventados (IPs de
  documentación como 192.0.2.10). `tests/test_privacidad.py` falla si se versiona una imagen
  que no esté en su lista de permitidas.
- Las imágenes reales del patio quedan en `%APPDATA%\Vigilancia`. Igual `.gitignore` excluye
  `capturas/`, `evidencias/`, `zonas/` y `.env` por si se copian al repo. Para el README usar sólo
  imágenes inventadas.

## Publicación
- Historial revisado el 10/12/2026: sin token, IPs reales, número de serie ni imágenes de la
  cámara. El autor de los commits se reescribió al email privado de GitHub (noreply) antes
  del primer push.
- `docs/demo.gif` es 100 % inventado (revisados todos los cuadros): escenas dibujadas, Chelsea (CC0)
  y el recorte del gato del usuario. Rehecho el 11/12/2026 con 2 cámaras (82 cuadros revisados).
- **Gato del usuario** (`vigilancia/recursos/gato_autor.png`): recorte con GrabCut de una foto que
  mandó el usuario, sólo el gato con fondo transparente (sin piso, sillón, pie, zapatilla ni texto
  de la caja), guardado desde los píxeles sin metadatos. La foto original tenía sólo un perfil de
  color ICC (sin EXIF ni GPS) y **no está en el repo**. En la demo no se espeja: espejado, el
  detector casi no lo veía.
- **Logo**: ilustración propia en `docs/logo.svg` (siamés asomado a una caja, de noche),
  renderizada con Edge sin ventana a PNG; el `.ico` (16 a 256 px, PNG adentro) es el ícono del
  ejecutable (`VigiaGatuno.spec`) y `vigilancia/recursos/logo.png` el de la ventana Tkinter.
- `tests/test_privacidad.py` también falla si un PNG del repo tiene trozos de metadatos
  (EXIF, iTXt, iCCP…). Chelsea se volvió a guardar sin ellos (mismos píxeles).

- **numpy fijado en 2.4.x**: numpy 2.5 exige Python 3.12 y la app usa 3.11 (PR #5 de Dependabot
  falló al instalar). `dependabot.yml` ignora `numpy >=2.5`; al pasar a Python 3.12, sacar esa regla.

- **Modo casa sola** (aviso de personas): clase COCO 0 en la misma pasada del modelo que el gato
  (`detectar_clases`); medido con una cámara real, 1,16 núcleos con y sin el modo. Sólo se buscan
  personas con el interruptor prendido. El motor relee `ajustes.yaml` cuando cambia (1 vez por
  segundo como mucho), así la ventana y `/casasola` lo prenden sin reiniciar. **Sin zona de
  personas se usa la del patio**, no la imagen entera: si la cámara ve la vía pública, cada
  peatón dispararía un aviso. `N` en la herramienta = toda la imagen. Cuenta el punto de apoyo
  (pies). El comando sólo vale si el chat **y** quien escribe (`from.id`) son el chat configurado
  (un chat privado: en un grupo no lo acepta de nadie) y para mensajes posteriores al arranque; mientras vigila, el motor consume los mensajes del bot, por eso
  «Detectar chat ID» puede no encontrar nada (la ventana lo avisa).
- **Cómo funciona la alarma** (lo definió el usuario el 13/12/2026): vigila el patio (la zona de
  personas de cada cámara, o la del patio si no se dibujó, y sólo en las cámaras con la alarma
  prendida). Puede funcionar siempre o por horario, se guarda en `ajustes.yaml` y arranca
  apagada.
- **Alarma por cámara en `ajustes.yaml` y no en `camaras.yaml`** (13/12/2026): así se toma sin
  reiniciar la vigilancia (el motor ya relee esos ajustes) y una versión anterior de la app que
  abra la misma carpeta de datos no se rompe. Lista de cámaras *sin* alarma: vacía = todas, que
  es lo que hacía antes. `_leer_camaras` ignora campos que no conoce (antes, `Camara(**c)` fallaba
  con un `camaras.yaml` de una versión más nueva).
- **Ícono en la barra de tareas** (13/12/2026): con `python`/`pythonw` Windows agrupaba la
  ventana con el intérprete y mostraba el ícono de Python (o el de IDLE). Probado con la ventana y
  datos inventados: con el AppUserModelID propio el botón muestra el gato; el texto del botón
  sigue diciendo «Python» (para cambiarlo haría falta un acceso directo con ese AppUserModelID).
  Las ventanas de OpenCV (visor, zonas, demo) siguen con el ícono de Python.
- **Las detecciones son `float` de Python** (`detector._filtrar` y `estado.normalizar`): con
  `numpy.float32` el JSON de estado fallaba y el motor se caía la primera vez que veía algo
  (encontrado al probar el modo casa sola con la cámara real el 11/12/2026).

- **Aviso al llegar en auto** (fase 1, sin hardware nuevo; la app no controla el portón ni lee
  matrículas): zonas `riel` y `llegada` opcionales en el mismo YAML de zonas (las viejas siguen
  andando). El riel se recorta (más alto arriba: un gato sentado sobresale) y se parte en hasta
  3 tramos cuadrados: medido en la cámara real con el recorte del gato, 80 px de alto se ve 5/5
  (con el recorte entero, 100 px se veía 2/5). Se analiza como mucho 1 vez por segundo (2,5
  núcleos en vez de 1,9). **Ante la duda nunca "libre"**: cámara del riel caída, imagen oscura o
  sin contraste, confianza entre 0,12 y la sensibilidad, o menos de 3 imágenes claras → DUDA.
  Los vehículos que ya estaban al arrancar no avisan. En la cámara de llegada una sola pasada
  del detector da gatos y vehículos (`DetectorGatos.detectar_clases`).
- La demo del portón usa autos dibujados con OpenCV y sombreado (planos no los detecta): de
  ~300 px de largo dan 83-89 %.
- **Portón y casa sola juntos**: `MotorVarias._detectar` arma **una sola pasada** del modelo por imagen con las
  clases que hagan falta: gato siempre, persona si la alarma vigila esa cámara en ese momento y
  vehículos en la cámara de llegada. Sin clases extra usa `detectar()` (los detectores simulados
  de las pruebas viejas no tienen `detectar_clases`). Las zonas `personas`, `riel` y `llegada`
  conviven en el mismo YAML y redibujar el patio conserva las tres. `ajustes.yaml` guarda
  `porton` y `casa_sola` con lectura y escritura atómica (`_escribir_ajustes`): guardar una no
  pisa la otra. `tests/test_porton_y_personas.py` carga una carpeta de datos como la deja
  `feat/porton-riel` (además se probó escribiéndola con el código real de esa rama).
- **Foto del aviso de llegada** (`foto_llegada`, 19/12/2026): `entera` (predeterminada) manda la
  imagen de la cámara de llegada para saber qué auto llegó (puede mostrar la calle y queda en
  `evidencias`); `riel` manda sólo el recorte del riel y, sin imagen del riel, va **sin foto**.
  Dibujar la llegada sobre la entrada propia, no sobre la calle.
- **Cierre del visor**: OpenCV destruye la ventana cuando la cierra la X; después `getWindowProperty`,
  `waitKeyEx` o `destroyWindow` lanzan `cv2.error`. El visor sale con `return False` y no vuelve a
  destruir la ventana (probado en `tests/test_visor.py`). La ventana, la herramienta
  de zonas y el README piden dibujar la llegada sobre la entrada propia, no sobre la calle.
- **`ajustes.yaml` nunca se pisa roto**: todas las escrituras pasan por `_modificar_ajustes`
  (relee en modo estricto justo antes, reintenta 5 veces y escribe con `_escribir_ajustes`, .tmp
  + `os.replace`). Si sigue ilegible levanta `AjustesIlegibles` y no escribe; la ventana lo
  muestra con un cartel (`report_callback_exception`) y el visor ignora no poder guardar su
  posición. Para leer valores, un archivo roto cuenta como vacío (el motor no se cae).
- **La ventana entra en la pantalla** (`_entrar_en_pantalla`): con los dos recuadros pide ~940 px
  de alto y en 1920×1080 quedaba tapada por la barra de tareas. Al abrir se sube y, si hace
  falta, se achica al área de trabajo de su monitor; se recorta el registro y el pie con «Acerca
  de» queda a la vista. Si se suman más recuadros, pasar los avisos a pestañas.

- **Detección desde arriba** (13/12/2026, v1.3.0): con la cámara real YOLOX-S a 640 px no veía a
  los gatos («gato: sin ver» con 3 gatos en el patio) y daba «persona» en gatos y en un contador
  de agua. Medido con fotos de la cámara llevadas a 2304×1296 (4 de día con 3 gatos, 8 de noche
  con 1; no están en el repo, quedan en una carpeta privada del usuario): antes 0/12 y 0/8;
  **YOLOX-M + `mosaico: 2` + BGR + perro como gato: 12/12 y 6/8**, 282 ms por imagen con 16
  hilos (5 veces el procesador de antes). YOLOX-S con los arreglos: 4/12 y 0/8; YOLOX-L: 12/12 y
  3/8 con el doble de tiempo. El usuario eligió YOLOX-M a **1 imagen por segundo**. Hallazgos:
  - **Colores**: YOLOX espera **BGR**; la app le pasaba RGB (el Model Zoo convierte, pero el
    modelo se entrenó con imágenes de `cv2.imread`). Con BGR los puntajes suben mucho.
  - **Mosaico** sólo si la imagen es grande (`LADO_MINIMO_RECORTE` 960): en la demo (1280 px)
    partirla cortaba a la persona y al auto por la mitad y fallaban las pruebas.
  - **Perro = gato** (`perro_es_gato`): el usuario aclaró que en el patio hay perros y que no le
    importa que cuenten como gato; lo que importa es que nunca salgan como persona.
  - **Persona**: sólo si «persona» le gana a gato y perro en esa ancla y no está tapada más de
    30 % por un animal (puntaje ≥ 0,25). Además, en `VigiaPersonas`, tiene que **haberse
    movido** `movimiento_minimo` (0,5) altos de su recuadro: el contador nunca se mueve. Las
    pruebas viejas de personas quietas usan `movimiento_minimo=0`.
  - «gato: sin ver (armado)» se refería al patio entero (no al riel): quería decir que esa
    imagen no tenía gatos y que el aviso de ausencia estaba armado. Ahora `estado.texto_gatos`:
    «3 gatos a la vista», «ningún gato a la vista (avisa si sigue así)».
  - Si falta `yolox_m.onnx` se usa `modelo_respaldo` (YOLOX-S) con un aviso en el registro: así
    sigue andando el CI (baja sólo YOLOX-S) y una carpeta vieja sin el modelo nuevo.

- **Instalador** (Inno Setup 6, gratis para uso no comercial; `winget install
  JRSoftware.InnoSetup`, por usuario): por usuario sin administrador (`{autopf}` con
  `PrivilegesRequired=lowest` = `%LOCALAPPDATA%\Programs\Vigia gatuno`), `AppId` fijo (no
  cambiarlo: es lo que permite actualizar encima). Accesos directos con el AppUserModelID
  `Gurizzo.VigiaGatuno` (el mismo que pone `icono.py`). Al desinstalar, `CurUninstallStepChanged
  (usUninstall)` pregunta (No por defecto) y, con Sí, corre `--borrar-configuracion` antes de
  borrar los archivos; con `/SILENT` no pregunta ni borra. La app no guarda nada en
  `%LOCALAPPDATA%`. `VIGILANCIA_CREDENCIALES` cambia el servicio del Administrador de
  credenciales para probar sin tocar las claves reales (junto con `VIGILANCIA_DATOS`).
  Auditoría (13/12/2026): sin `PrivilegesRequiredOverridesAllowed` (instalado o desinstalado
  como administrador, `--borrar-configuracion` podría tocar la carpeta de otra cuenta). Se
  borran sólo las entradas de `PROPIOS` (y temporales de `ajustes.yaml`), y la carpeta sólo si
  queda vacía; si no hay `camaras.yaml` ni `ajustes.yaml`, no se toca nada.
  `Vigilancia.bat` usa YOLOX-M sólo si su SHA-256 coincide.
- **Aviso de versión según la variante** (`actualizaciones.variante`): instalada (hay
  `instalado.txt` junto al `.exe`) → `VigiaGatuno-vX-setup.exe`; portable → `-win64.zip`; desde
  el código → la página. El enlace se arma con el prefijo fijo de descargas, la etiqueta
  validada y el nombre esperado, y sólo si el Release trae un archivo con ese nombre exacto (nunca
  con las URL de la respuesta); si no, la página del Release.

## Pendientes
- Detección: medir con una persona real caminando por el patio (que el filtro de movimiento y el
  de clase no la tapen) y con autos en la llegada cortados entre los dos recortes del mosaico.
- Modo casa sola: medir de día y de noche con una persona real en el patio.
- `dias_evidencias` (ajustes.yaml; si no está, config.yaml; 0 = no borrar) borra las fotos de evidencia viejas al arrancar y cada
  hora (`borrar_evidencias_viejas`); el README recomienda 30 días, el cartel y la Ley 18.331.
- Aviso de llegada: medir con el gato real acostado en el riel, de día y de noche (hasta ahora
  sólo con el recorte pegado). Ver si los autos se detectan a través de las rejas del portón.
- Si hay falsos avisos de noche, evaluar subir `confianza_minima` o usar el flujo principal.
