<p align="center"><img src="docs/logo.png" alt="Logo de Vigía gatuno: un gato siamés asomado a una caja" width="128"></p>

# Vigía gatuno 🐱

[![CI](https://github.com/Gurizzo/Vigia-gatuno/actions/workflows/ci.yml/badge.svg)](https://github.com/Gurizzo/Vigia-gatuno/actions/workflows/ci.yml)

**Vigilancia** es una app en Python que mira las cámaras IP de la red local (una o varias a la vez) y
**avisa al celular cuando el gato sale del patio**: cuando cruza la línea del portón hacia afuera o
cuando hace un rato que no se lo ve.

- **Todas las cámaras a la vez** en un solo proceso, con un solo detector compartido. Cada cámara
  tiene sus zonas y su estado; si una se cae, las demás siguen y te avisa si queda caída.
- Detección **local**, sin nube: YOLOX con OpenCV, en el procesador (no necesita placa de video).
  Desde la 1.3.0 usa YOLOX-M y parte la imagen en dos, así reconoce a los gatos vistos desde
  arriba (ver [Detección de gatos y personas](#detección-de-gatos-y-personas)).
- Aviso gratis por **Telegram** con la **foto del momento** (recuadro del gato, patio y línea del
  portón dibujados) y una leyenda con la alerta, **qué cámara fue**, la fecha y la hora. Si la foto no
  sale, llega igual el aviso de texto. También notificación de Windows.
- Guarda una **foto de evidencia** de cada aviso.
- **Aviso al llegar en auto** (opcional): cuando un auto llega al portón, avisa si el gato está
  sobre el riel del portón corredizo. Ver [Aviso al llegar en auto](#aviso-al-llegar-en-auto-riel-del-portón).
- **Modo casa sola** (opcional): avisa con foto si entra una persona al patio, siempre o por
  horario y en las cámaras que elijas. Ver [Modo casa sola](#modo-casa-sola-aviso-si-entra-una-persona).
- Gato, personas y vehículos salen de **una sola pasada del detector** por imagen: prender los
  avisos opcionales no duplica el trabajo del procesador.
- **Avisa cuando hay una versión nueva** (desde la 1.3.0, la siguiente a la 1.1.0; la 1.2.0 no se publicó): al abrir la
  ventana, como mucho una vez por día, muestra arriba «Hay una versión nueva» con **Descargar**
  (abre la página del Release) y **Ahora no** (no vuelve a avisar de esa versión). Nunca descarga
  ni instala nada sola. Ver [Privacidad](#privacidad).
- **Acerca de** (menú **Ayuda** o el enlace abajo a la derecha): versión, autor, enlaces al
  portfolio y al repo, y los créditos de terceros.
- Costo: **$0**. Todo es gratuito y de código abierto.

## Demo

![Demo de Vigilancia: dos cámaras simuladas; en cada una el gato cruza el portón y salta la alerta con el nombre de su cámara](docs/demo.gif)

*Escenas inventadas (dibujadas con OpenCV). Los gatos son una foto CC0 y el gato del autor
(recortado, sin fondo): la demo no muestra ninguna cámara real.*

**Descarga para Windows (64 bits)**, desde la v1.4.0 ([todos los Releases](../../releases)). Las
dos traen un ejecutable autocontenido: **no hace falta instalar Python**.

- **Instalador (lo más cómodo):**
  [`VigiaGatuno-v1.4.0-setup.exe`](https://github.com/Gurizzo/Vigia-gatuno/releases/latest/download/VigiaGatuno-v1.4.0-setup.exe).
  Se instala **sin permisos de administrador**, en la carpeta del usuario
  (`%LOCALAPPDATA%\Programs\Vigia gatuno`), con acceso directo en el **menú Inicio** y, si querés,
  en el **escritorio**, con el ícono del gato (también «Vigía gatuno - probar con cámara
  simulada»). Para actualizar, se instala la versión nueva encima. Se desinstala desde
  **Configuración > Aplicaciones**: pregunta si querés borrar también la configuración (cámaras,
  zonas, ajustes, fotos y las contraseñas guardadas); **por defecto no borra nada**, y en la
  desinstalación silenciosa (`/SILENT`) tampoco.
- **Portable:**
  [`VigiaGatuno-v1.4.0-win64.zip`](https://github.com/Gurizzo/Vigia-gatuno/releases/latest/download/VigiaGatuno-v1.4.0-win64.zip).
  Sin instalar: se descomprime en cualquier carpeta.

El aviso de versión nueva ofrece el mismo tipo de descarga que usás: la app instalada, el
instalador; la portable, el `.zip` (si el Release no lo trae, abre su página). Con la app
instalada o descomprimida:

- **Probarla sin cámara:** doble clic en **`Probar con camara simulada.bat`**, o abrir
  `VigiaGatuno.exe` y tocar **Probar con cámara simulada**: abre **dos cámaras simuladas** en
  mosaico, vigiladas a la vez. No usa cámaras reales ni Telegram.
- **Usarla con tus cámaras:** abrir `VigiaGatuno.exe` y seguir los pasos de
  [Instalación y uso](#instalación-y-uso-sin-terminal). El zip no trae ninguna configuración:
  las cámaras, contraseñas y el bot se cargan en la ventana.

Windows SmartScreen puede avisar porque el ejecutable y el instalador no están firmados: "Más
información" > "Ejecutar de todas formas". Desde el código fuente, la demo es
`.venv\Scripts\python -m vigilancia.demo` (`--camaras 1` para una sola, hasta `--camaras 4`).

El modo demo usa **cámaras simuladas**: el video se genera por código (patio de adoquines, muro y
portón de rejas dibujados con OpenCV) y un gato recorre el patio y cruza el portón. En la primera
cámara es una foto CC0; en la segunda, la misma escena espejada, es el gato del autor y cruza unos
segundos después, así se ven dos avisos, cada uno con el nombre de su cámara. **El detector corre de verdad** sobre esas
escenas (no se inyectan detecciones simuladas) y pasa por el mismo motor que con cámaras reales:
un solo detector repartido por turnos. No usa ninguna cámara ni manda nada a Telegram.

> **Privacidad:** el repo no tiene ninguna imagen de una cámara real (ni capturas, ni recortes,
> ni versiones difuminadas). Las únicas imágenes son `docs/demo.gif` y `docs/casa_sola.gif`
> (cámaras simuladas), el
> logo y las dos fotos de gato de la demo, guardadas sin metadatos; una prueba automática falla
> si se agrega otra imagen o si alguna tiene metadatos.

## Cómo funciona

1. Lee el video de cada cámara por RTSP, cada una en su hilo.
2. Un **solo detector** analiza 1 imagen por segundo **de cada cámara** (`imagenes_por_segundo`),
   por turnos, y busca gatos (clase `cat` de COCO; también `dog`, porque visto desde arriba el
   modelo muchas veces confunde al gato con un perro). **Un perro también cuenta como gato.** Si
   el procesador no da abasto, todas bajan el ritmo por igual.
3. Sigue el punto donde apoya el gato (el centro de abajo de su recuadro) contra dos zonas que
   dibujás una vez por cámara: el **patio** (un polígono) y la **línea del portón**.
4. Avisa si:
   - **cruza el portón** de adentro hacia afuera (lo confirma con 2 detecciones seguidas), o
   - estaba en el patio y **no se lo ve durante N segundos** (60 por defecto).
   - Opcional: avisa también cuando **vuelve**.
5. **Modo casa sola** (opcional, apagado por defecto): avisa con foto si **entra una persona**
   (ver [abajo](#modo-casa-sola-aviso-si-entra-una-persona)).
6. Si una cámara deja de mandar imagen, reintenta con una espera creciente (1, 2, 4… hasta 60 s)
   sin frenar a las demás. Si sigue caída 5 minutos (`minutos_camara_caida`), avisa **una sola
   vez** por Telegram, y otra vez cuando vuelve. El rato sin imagen no cuenta como "no se ve al
   gato".

### Aviso al llegar en auto (riel del portón)

Para portones corredizos: si el gato duerme sobre el riel, al llegar en auto no se sabe si
está. Con este aviso, cuando llega un auto la app manda por Telegram cómo está el riel:

- 🚗 Llegó un auto — ✅ el riel está libre
- 🚗 Llegó un auto — ⚠️ ¡el gato está sobre el riel!
- 🚗 Llegó un auto — ❓ no puedo confirmar si el riel está libre (y el motivo)

La foto del aviso se elige en la ventana, en «Aviso al llegar en auto», con **Foto del aviso**:

- **entera** (predeterminada): la imagen de la cámara de llegada, para saber **qué auto llegó**.
  Puede mostrar la calle, matrículas o peatones, y queda en tus evidencias (y en tu chat de
  Telegram). Si esa cámara no diera imagen, usa el recorte del riel como respaldo.
- **riel**: sólo el recorte del riel (tu patio). Si la cámara del riel no tiene imagen, el aviso va
  sin foto.

**La app sólo avisa: no abre ni cierra el portón** y no lee matrículas.

- Se dibujan dos zonas más por cámara («Dibujar riel y llegada»): la **franja del riel** y la
  **llegada** (la entrada frente al portón). Pueden estar en la misma cámara o en dos.
  **Dibujá la llegada sobre tu entrada, no sobre la calle:** así sólo cuentan los autos que se
  paran frente a tu portón y no los que pasan, y no se analiza la vía pública.
- **Riel:** se analiza recortado y en hasta 3 tramos, así el modelo ve al gato más grande
  (acostado es una figura baja y chica), con una confianza más baja que la del patio según la
  sensibilidad (baja 45 %, media 30 %, alta 20 %). Un gato visto hace menos de 20 s sigue
  contando como «en el riel».
- **Llegada:** un vehículo (auto, moto, ómnibus o camión) que se queda quieto o se acerca en la
  zona durante los segundos elegidos (4 por defecto). Uno que pasa de largo no avisa, y uno que
  ya estaba al arrancar tampoco. No se repite el aviso antes de los minutos elegidos (5).
- **Ante la duda, nunca dice "libre":** si la cámara del riel está caída, la imagen está muy
  oscura o sin contraste (lluvia, niebla), hay algo con poca confianza o todavía no hay 3
  imágenes claras del riel, el aviso es «no puedo confirmar».
- Se configura en la ventana, en «Aviso al llegar en auto»: activarlo, qué cámara ve el riel y
  cuál la llegada, segundos, sensibilidad y minutos sin repetir.
- Demo sin cámara: `.venv\Scripts\python -m vigilancia.demo --porton` (un auto pasa de largo y
  llegan otros tres: con el gato en el riel, con el riel libre y con la cámara del riel caída).

Medido en la cámara real (XM533, 2304×1296), pegando el recorte del gato sobre el riel en 5
lugares, de día (la medición no sale de la PC):

| Alto del gato en la imagen | Se ve «en el riel» (sensibilidad media) | Resto |
|---|---|---|
| 100 px o más | 5 de 5 | — |
| 80 px | 5 de 5 | — |
| 60 px | 3 de 5 | 2 «no puedo confirmar» (nunca «libre») |

Con el recorte entero en vez de 3 tramos, uno de 100 px se veía 2 de 5 veces. Con el aviso
activado, una cámara pasa de 1,9 a 2,5 núcleos (el riel se analiza una vez por segundo).

## Instalación y uso (sin terminal)

Con el **ejecutable del Release** no hace falta Python: abrir `VigiaGatuno.exe` y seguir desde
el paso 2. Desde el código fuente hace falta Windows con
[Python 3.11](https://www.python.org/downloads/) o más nuevo.

1. Doble clic en **`Vigilancia.bat`**. La primera vez prepara todo (instala las librerías y baja
   los modelos: YOLOX-M de ~101 MB y YOLOX-S de ~35 MB, ver `modelos/LEEME.md`); después abre la
   ventana directo.
2. **Buscar cámaras…** encuentra solas las cámaras de la red (ver abajo). Elegí una, tocá
   **Agregar seleccionada…**, cargá usuario y contraseña y, si tiene ONVIF, **Detectar ruta
   (ONVIF)** completa la ruta del video. **Probar conexión** muestra una imagen si conecta.
   También se puede cargar a mano con **Agregar…**. Se pueden cargar varias cámaras; cada una
   tiene la casilla **Vigilar esta cámara** (o el botón **Vigilar sí/no**).
3. **Dibujar zonas**: se abre una imagen de la cámara. Clics en los vértices del **patio** y
   Enter; dos clics para la **línea del portón**; un clic del lado de **afuera**; Enter guarda.
   `Z` deshace y `Esc` sale. Cada cámara tiene sus propias zonas.
4. Cargar el **bot de Telegram** (token y chat ID) y tocar **Probar aviso**.
5. **▶ Vigilar** vigila **todas las cámaras marcadas** a la vez, en un solo proceso (sin ventana:
   avisa aunque no la mires). La lista muestra el estado de cada cámara (Vigilando, Sin imagen,
   Detenida) y cuántos gatos ve en esa imagen («3 gatos a la vista», «1 gato a la vista - uno
   AFUERA del portón», o «ningún gato a la vista (avisa si sigue así)» cuando el aviso de
   ausencia está activo). Si cambiás qué cámaras se vigilan,
   la vigilancia se reinicia sola. **Abrir evidencias** muestra las fotos de cada aviso.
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

- Arriba de cada cámara se ve cuántos gatos ve el motor (y si alguno está afuera) y los **fps** del
  video; si la cámara no se está vigilando dice "sin vigilar (solo video)" y si la vigilancia
  no recibe su imagen, "sin imagen (reconectando)". El aviso aparece en rojo en la cámara donde
  pasó.
- El visor usa el **flujo liviano** de la cámara (`stream=1` en XMEye, 800×448), que es más
  fluido. La detección **sigue usando el flujo principal**, porque con el liviano el gato
  daba muy poca confianza de noche; por eso el motor y el visor son procesos separados:
  abrir o cerrar el visor no corta la vigilancia. Para ver el principal:
  `python -m vigilancia.visor --camara ID --calidad alta`.
- Los recuadros que dibuja el visor son los del motor (unas 3 detecciones por segundo), así
  que pueden ir un poco atrás del video.

### Cámara con dos vistas (dividir la imagen)

Algunas cámaras duales muestran **dos vistas apiladas en el mismo video** (una arriba y otra
abajo, o una al lado de la otra). En «Editar cámara», **Dividir la imagen** elige
`arriba-abajo` o `izquierda-derecha`:

- La cámara se conecta **una sola vez** y aparece como **dos cámaras** (`Nombre (arriba)` y
  `Nombre (abajo)`), cada una con su nombre, sus zonas, su alarma de personas, su rol en el portón
  y su vista en vivo.
- Las zonas se dibujan **para cada mitad** (Dibujar zonas sobre la mitad que corresponda). Al
  dividir una cámara que ya tenía zonas, esas zonas dejan de usarse: hay que dibujarlas de nuevo.
- Las dos mitades comparten la clave y la conexión, y se vigilan o no juntas («Vigilar sí/no»).

### Controles PTZ (mover la cámara)

Si la cámara tiene movimiento (PTZ) por ONVIF, el visor la maneja con el teclado (sólo con una
cámara a la vez, no en el mosaico):

| Tecla | Qué hace |
|---|---|
| `I` `K` `J` `L` | Arriba, abajo, izquierda, derecha (un toque mueve un poco y frena solo) |
| `U` `O` | Zoom más y menos (si la cámara lo tiene) |
| `P` | Volver a la posición de vigilancia |
| `G` (dos veces) | Guardar la posición actual como la de vigilancia |
| `N` (dos veces) | Ir a la posición de inicio de la cámara (`GotoHomePosition`) |
| `T` (dos veces) | Encender la luz o sirena (sólo si la cámara tiene una salida de relé por ONVIF) |
| `Y` (dos veces) | Apagarla |

`G`, `N`, `T` e `Y` piden dos pulsaciones seguidas (en 4 segundos) para no mover la cámara ni prender una alarma por accidente.

- **Antes del primer movimiento de cada sesión** de visor, la app guarda la posición actual como la de
  vigilancia: crea el preset «Vigilancia gatuno» con `SetPreset` **sin token** (la cámara le asigna el número).
  **Con firmware XM, la primera vez conviene comprobar** que aparezca «Vigilancia gatuno» en la lista de presets de la cámara. Si ya existe ese preset, no lo pisa. Si no se puede
  guardar, el movimiento queda bloqueado y el visor lo dice. Se desactiva por cámara en «Editar cámara»
  (casilla «PTZ: guardar la posición de vigilancia antes de mover la cámara»).
- Cuando la cámara se mueve, el visor y la ventana principal avisan que **las zonas pueden no coincidir**.
  Con `P` vuelve a la posición de vigilancia (con un Stop antes, para cortar un movimiento en curso).
  La ventana principal tiene el botón **«Volver a vigilancia»**. Al cerrar el visor con la cámara movida, pregunta si vuelve.
- Algunas cámaras (como la XM533) no informan su posición: `GetStatus` devuelve siempre 0, así que la app
  no puede saber la posición real y se basa en su propio estado (movida o no).
- Si la cámara no tiene PTZ o no responde por ONVIF, el visor sigue igual, sin estas teclas.
- Las credenciales son las mismas de la cámara (Administrador de credenciales) y no se muestran.

### Rendimiento

Medido el 11/12/2026, con YOLOX-S y 3 imágenes por segundo (lo que se usaba hasta la 1.1.0; con
YOLOX-M ver [Detección de gatos y personas](#detección-de-gatos-y-personas)), en la PC de desarrollo (procesador de 16 hilos, sin placa de video) con el
flujo principal de una XiongMai XM533 (2304×1296, ~12 cuadros/s) y 3 imágenes analizadas por
segundo de cada cámara. La cámara acepta sólo 2 conexiones al flujo principal, así que con 4
cámaras las otras 2 son un video H.264 inventado de la misma resolución y ritmo.

| Cámaras | Procesador (todo el equipo) | RAM (conjunto de trabajo) | Imágenes analizadas por cámara |
|---|---|---|---|
| 1 | 12 % (1,9 núcleos) | 209 MB | 3,0 por segundo |
| 2 | 26 % (4,2 núcleos) | 309 MB | 3,0 por segundo |
| 4 | 60 % (9,6 núcleos) | 435 MB | 3,0 por segundo |
| 4, con `imagenes_por_segundo: 2` | 40 % (6,4 núcleos) | 435 MB | 2,0 por segundo |
| 4, con `imagenes_por_segundo: 1` | 19 % (3,0 núcleos) | 418 MB | 1,0 por segundo |

- Casi todo el procesador se va en el detector. Si es mucho, bajar `imagenes_por_segundo` en
  `config.yaml`: con 2 por segundo un cruce se sigue confirmando bien (hacen falta 2 detecciones
  seguidas).
- **Hilos del detector:** más hilos detectan más rápido pero gastan más procesador en total
  (1 hilo: 317 ms y 0,33 s de procesador por imagen; 16 hilos: 51 ms y 0,72 s). Con `hilos: 0`
  (lo predeterminado) al arrancar se eligen los menos que alcanzan para todas las cámaras: 4 con
  una cámara, 8 con dos, 16 con cuatro.
- **RAM:** OpenCV abre cada flujo con un hilo de decodificación por núcleo y gasta ~405 MB por
  cámara; se fija en 2 hilos (~75 MB, mismo ritmo). El modelo se carga una sola vez.

### Detección de gatos y personas

Con la cámara arriba del patio el gato se ve desde arriba y chico: YOLOX-S con la imagen de
2304×1296 reducida a 640 px no lo reconocía (decía «sin ver» con los gatos en el patio) y a
veces lo tomaba por una persona, igual que a un contador de agua junto al muro. Desde la 1.3.0:

- **Colores en el orden correcto (BGR)**: YOLOX se entrenó con imágenes BGR y la app le pasaba
  RGB; el gato sacaba puntajes mucho más bajos.
- **Mosaico** (`mosaico: 2`): la imagen se parte en dos mitades superpuestas y el modelo mira
  cada una a 640 px; las cajas repetidas se unen. Las imágenes chicas (la demo, 1280 px) no se
  parten.
- **YOLOX-M** (`modelo: modelos/yolox_m.onnx`), más grande que YOLOX-S.
- **Perro cuenta como gato** (`perro_es_gato: true`).
- **Personas**: una caja es persona sólo si «persona» le gana a gato y a perro, y no está encima
  de un gato o perro detectado. Un perro o un gato nunca cuenta como persona.
- **Lo que no se mueve no es una persona** (modo casa sola, `movimiento_minimo` en
  `ajustes.yaml`, 0,5 por defecto): para avisar, la «persona» tiene que haberse movido medio alto
  de su recuadro desde que apareció. Un contador, una maceta o una estatua nunca se mueven; alguien
  que entra al patio sí (y si después se queda quieto, igual avisa). 0 = no se exige.

Medido el 13/12/2026 en la PC de desarrollo (16 hilos) con fotos de la cámara real, llevadas a
2304×1296: 4 de día con 3 gatos cada una y 8 de noche con un gato acostado. Las fotos no están en
el repo (ver [Privacidad](#privacidad)).

| Detector | Gatos de día | Gatos de noche | Personas falsas (confianza ≥ 0,1) | Tiempo por imagen |
|---|---|---|---|---|
| Hasta la 1.1.0 (YOLOX-S, RGB, imagen entera) | 0 de 12 | 0 de 8 | 6 (3 en el contador, 2 en gatos) | 61 ms |
| YOLOX-S con los arreglos, sin mosaico | 2 de 12 | 0 de 8 | 0 | 58 ms |
| YOLOX-S con los arreglos y `mosaico: 2` | 4 de 12 | 0 de 8 | 0 | 120 ms |
| **YOLOX-M con `mosaico: 2` (por defecto)** | **12 de 12** | **6 de 8** | **0** | **282 ms** |

YOLOX-M con el mosaico gasta unas 5 veces más procesador por imagen que antes; por eso
`imagenes_por_segundo` bajó de 3 a 1. Con una cámara a 1 imagen por segundo el motor elige 4
hilos (565 ms por imagen) y gasta unos 2 núcleos, más o menos lo mismo que antes a 3 por segundo;
a 2 imágenes por segundo necesita 16 hilos y unos 7 núcleos. Cada cámara más suma lo mismo. Un cruce
muy rápido del portón se puede perder (hacen falta 2 imágenes de cada lado); el aviso de «no se
ve al gato» deja de fallar. Si falta `yolox_m.onnx`, la app usa YOLOX-S (`modelo_respaldo`) y lo
avisa en el registro.

**Volver a YOLOX-S** (menos procesador, ve bastante peor a los gatos desde arriba): en
`config.yaml`, `modelo: modelos/yolox_s.onnx`, `mosaico: 1` e `imagenes_por_segundo: 3`.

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

### Modo casa sola (aviso si entra una persona)

![Demo del modo casa sola: una persona dibujada pasa por la vereda detrás de la reja (no avisa) y después entra al patio (avisa)](docs/casa_sola.gif)

*Escena y persona dibujadas con OpenCV (`python -m vigilancia.demo --casa-sola`): no es nadie real.*

Para cuando la casa queda sola: con el interruptor **«Modo casa sola: avisar si entra una
persona»** prendido, si una persona entra a la zona vigilada llega por Telegram una foto con
la persona recuadrada y el texto `🚨 Persona en el patio (cámara X) dd/mm/aaaa hh:mm`.

- **Apagado por defecto.** Se prende y se apaga en la ventana, y la vigilancia lo toma en el
  momento, sin reiniciar. También desde Telegram: `/casasola on`, `/casasola off` y
  `/casasola` (estado). **Sólo obedece a tu chat privado con el bot**: tiene que coincidir el
  chat configurado y quien escribe, así que en un grupo nadie puede cambiarlo; los demás
  mensajes se ignoran sin contestar. Para apagar esa opción: `comandos_telegram: false` en
  `config.yaml`.
- **Cuándo**: «Siempre (continuo)», mientras el interruptor esté prendido, o «Por horario», en
  un rango de horas en formato 24 h y hora de Montevideo, por ejemplo de 23:00 a 07:00. El rango
  puede cruzar la medianoche, y si el inicio y el fin son iguales vale el día entero. Fuera del
  horario no se buscan personas y el registro avisa cuando empieza o termina. Una configuración
  de antes no tiene estos campos y queda en «Siempre», que es lo que hacía. `/casasola` contesta
  con el horario. Si se edita `ajustes.yaml` a mano, las horas van **entre comillas**
  (`desde: "23:00"`): sin comillas YAML lee `22:30` como un número. Igual la app lo entiende y
  lo vuelve a guardar bien.
- **Por cámara**: el interruptor vale para todas las cámaras. Para dejar una afuera (por
  ejemplo, una que da a la calle), «Editar…» esa cámara y destildar **«Alarma de personas en
  esta cámara»**; la vigilancia lo toma sin reiniciar y en esa cámara ni siquiera se buscan
  personas. Se guarda con los demás ajustes del modo (`ajustes.yaml`, `camaras_sin_alarma`): una
  configuración de antes no la tiene y la alarma vale para todas, sin reconfigurar nada.
- **Zona**: «Dibujar zona de personas» (o `python -m vigilancia.zonas --camara ID --personas`).
  Si no se dibuja, se usa la zona del **patio**; `N` en la herramienta elige toda la imagen.
  Cuenta dónde están los pies: alguien en la vereda, del otro lado de la reja, no avisa.
- **Contra falsos avisos**: la persona tiene que verse en varias imágenes seguidas (3 por
  defecto, ~1 s) con una confianza mínima (50 %), y entre dos avisos de la misma cámara pasan
  unos minutos (10). Las tres cosas se ajustan en la ventana. Además tiene que **haberse movido**
  (`movimiento_minimo`, ver [Detección de gatos y personas](#detección-de-gatos-y-personas)): algo
  fijo que el modelo confunde con una persona no avisa nunca. Un gato o un perro no cuentan como
  persona.
- **Sin costo extra de procesador**: el mismo detector da gatos y personas en una sola pasada
  (medido el 13/12/2026 con una imagen de 2304×1296 y 4 hilos: 111-113 ms con o sin personas,
  la diferencia es ruido de la medición).
- **Qué queda guardado**: cada aviso de persona queda en el registro de la ventana y su foto en
  `%APPDATA%\Vigilancia\evidencias`, igual que los avisos del gato.
- Si la cámara llega a ver la vereda o la calle, dibujá la zona del patio (o dejá la
  predeterminada) para no recibir avisos por peatones.

> **Apuntá las cámaras sólo a tu terreno**, no a la vía pública ni a las casas vecinas: filmar a
> otras personas está alcanzado por la Ley 18.331 de protección de datos personales.
>
> - **Dónde quedan las fotos:** en tu PC (`%APPDATA%\Vigilancia\evidencias`) y en tu chat de
>   Telegram, que es un servicio de terceros: también ahí conviene borrarlas cuando ya no hagan
>   falta.
> - **Cuánto guardarlas:** sólo lo necesario. Se recomienda no más de 30 días. Poné
>   `dias_evidencias: 30` en `ajustes.yaml` (carpeta de datos), en una línea propia, sin sangría y fuera de `alertas:`. Se aplica al detener y volver a vigilar (la vigilancia borra sola las fotos más viejas al
>   arrancar y una vez por hora). Por defecto (`0`) no borra nada; un valor inválido (texto,
>   `true`, `0.5`, negativo) tampoco borra nada y queda anotado en el registro. A mano, «Abrir
>   evidencias» en la ventana y borrar las carpetas o fotos.
> - **Cartel:** poné un cartel visible de «Zona videovigilada» en la entrada.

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
| Ajustes de la ventana (aviso al llegar en auto, modo casa sola) | `%APPDATA%\Vigilancia\ajustes.yaml` |
| Fotos de evidencia y capturas | `%APPDATA%\Vigilancia\evidencias\` y `capturas\` |
| Parámetros (tiempo de ausencia, confianza…) | `config.yaml` (dentro de la app; se reemplaza al actualizar) |
| Días de retención de fotos (`dias_evidencias`) | `%APPDATA%\Vigilancia\ajustes.yaml`, en una línea propia fuera de `alertas:` |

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
.venv\Scripts\python -m vigilancia.zonas --camara ID --personas  # zona del modo casa sola
.venv\Scripts\python -m vigilancia.zonas --camara ID --porton  # riel y llegada (aviso al llegar en auto)
.venv\Scripts\python -m vigilancia.demo --casa-sola         # demo del modo casa sola
.venv\Scripts\python -m vigilancia.demo --porton            # demo del aviso al llegar en auto
.venv\Scripts\python -m vigilancia --camara ID --captura    # imagen con detecciones
.venv\Scripts\python -m vigilancia                        # vigilar todas las marcadas (sin ventana)
.venv\Scripts\python -m vigilancia --camara ID             # vigilar una sola
.venv\Scripts\python -m vigilancia --mostrar               # vigilar viendo la imagen (mosaico)
.venv\Scripts\python -m vigilancia.visor --camara ID        # sólo mirar (flujo liviano)
.venv\Scripts\python -m vigilancia.visor --todas            # mosaico de todas
.venv\Scripts\python -m vigilancia --probar-aviso
```

## Cámaras compatibles

Probada con cámaras **XiongMai (XMEye)**. En "Tipo de cámara" hay rutas listas para XMEye,
Hikvision y Dahua/Imou; para otra marca se elige "Otra" y se escribe la ruta del video. Si la
ruta tiene `{usuario}` y `{clave}` se reemplazan ahí; si no, van en la URL
(`rtsp://usuario:clave@ip:puerto/ruta`).

### Armar el ejecutable (Release)

```powershell
.venv\Scripts\python -m pip install -r empaquetado\requirements.txt
winget install JRSoftware.InnoSetup   # una vez, para el instalador (gratis)
.venv\Scripts\python empaquetado\armar_release.py
```

La versión sale de `vigilancia/version.py` (la misma que muestra el «Acerca de» y que usa el aviso
de versión nueva): para un Release nuevo se cambia sólo ahí, y la etiqueta del Release tiene que
ser `vX.Y.Z` con ese mismo número. Deja `dist\VigiaGatuno-v<versión>-win64.zip`, armado con PyInstaller (carpeta con
`VigiaGatuno.exe`, sin consola). Incluye el modelo YOLOX, `config.yaml`, la foto CC0, el
`.bat` de la demo, un `LEEME.txt` y la carpeta `licencias` con las licencias de cada
componente. No incluye nada de `%APPDATA%\Vigilancia` ni del `.env`. Con
[Inno Setup 6](https://jrsoftware.org/isinfo.php) instalado deja además
`dist\VigiaGatuno-v<versión>-setup.exe` (`empaquetado/VigiaGatuno.iss`), con la misma carpeta y
un `instalado.txt` que le dice a la app que está instalada. El `.exe` lleva en sus propiedades el
ícono, la versión y el autor. Inno Setup es gratis para este uso (no comercial); los instaladores
que arma no tienen condiciones de licencia.

## Pruebas

```powershell
.venv\Scripts\python -m pytest
```

Prueban la lógica de cruce y ausencia con recorridos de gato inventados, el motor de varias
cámaras con cámaras, detector y reloj simulados (turnos, caídas, avisos por cámara), el modo
casa sola (imágenes seguidas, intervalo entre avisos, zona, interruptor apagado, alarma apagada
en una sola cámara, horario que cruza la medianoche en hora de Montevideo y el comando `/casasola` sólo desde el chat configurado), el aviso
de llegada con escenas simuladas (auto que llega, auto que pasa, gato en el riel, cámara del
riel caída, imagen mala), la demo del portón con el modelo real, que una
configuración vieja (sin los ajustes nuevos, o con campos de una versión más nueva, o la que deja
la rama `feat/porton-riel` con las zonas del portón) cargue
igual, que el ícono de la barra de tareas viaje con el código, la
configuración de cámaras con un llavero en memoria y el descubrimiento con respuestas ONVIF
simuladas, el aviso de versión nueva (comparación de versiones, etiquetas que no son de versión,
una consulta por día, «Ahora no», respuestas inválidas o enormes, redirecciones a otro sitio y
sin conexión) y que el «Acerca de» coincida con este README: no usan cámaras, la red ni
credenciales reales.

**Variables sólo para pruebas** (para probar la app, el instalador o la desinstalación sin tocar
los datos de verdad; no hacen falta para usarla):

| Variable | Qué cambia |
|---|---|
| `VIGILANCIA_DATOS` | La carpeta de datos (en vez de `%APPDATA%\Vigilancia`). Usar una carpeta de prueba con datos inventados. |
| `VIGILANCIA_CREDENCIALES` | El nombre del servicio en el Administrador de credenciales (en vez de `Vigilancia`), así las claves de prueba no se mezclan con las reales. |

Con las dos puestas, «Sí, borrar la configuración» al desinstalar borra sólo la carpeta y las
credenciales de prueba.

## Privacidad

Las imágenes de las cámaras, las zonas y las cámaras se guardan en `%APPDATA%\Vigilancia`, fuera
del repo; las contraseñas, en el Administrador de credenciales. Las fotos sólo salen de la PC
hacia tu propio chat de Telegram.

**Alarma de personas (modo casa sola):** las fotos de personas se tratan como las del gato:
quedan en tu PC y van sólo a tu chat. La detección corre en la PC (el modelo no manda nada a
ningún lado) y no reconoce caras ni identifica a nadie: sólo dice «hay una persona». Apuntá las
cámaras a tu terreno y poné el cartel (ver «Modo casa sola»).

**Aviso al llegar en auto:** busca vehículos sólo dentro de la zona de llegada y no lee ni guarda
matrículas. Por defecto la foto del aviso es la **imagen entera de la cámara de llegada**, para
saber qué auto llegó. Esa imagen puede mostrar la calle, matrículas o peatones, y queda guardada en
`%APPDATA%\Vigilancia\evidencias`. Si no querés eso, elegí **Foto del aviso: riel** (sólo el recorte
de tu patio; si la cámara del riel no tiene imagen, el aviso va sin foto). Dibujá la zona de llegada
sobre tu entrada y no sobre la vía pública, y con la foto entera poné `dias_evidencias: 30` en `ajustes.yaml` (carpeta de datos), en una línea propia, sin sangría y fuera de `alertas:`. Se aplica al detener y volver a vigilar para que la vigilancia borre sola las fotos viejas (Ley 18.331 de protección de datos
personales).

**Aviso de versión nueva:** lo único más que la app consulta por Internet es
`https://api.github.com/repos/Gurizzo/Vigia-gatuno/releases/latest`, al abrir la ventana y como
mucho una vez por día (5 s por operación y 10 s en total, como máximo). Es un pedido público, sin cuentas ni claves, que **no manda datos**: ni
las cámaras, ni sus IPs, ni fotos, ni el token de Telegram; sólo se identifica como `VigiaGatuno`.
Como en cualquier conexión, GitHub ve la dirección IP pública. Lo hace la ventana en segundo plano,
nunca el proceso que vigila, así que no frena la vigilancia ni los avisos. Sin conexión o con un
error no pasa nada. En `%APPDATA%\Vigilancia\actualizaciones.json` queda sólo la fecha de la
última consulta y la versión a la que se le dijo «Ahora no».

**ONVIF (PTZ, búsqueda y ruta del video):** la app habla con la cámara por **HTTP**, con el
usuario y la clave en un encabezado WS-Security con **digest** (la clave no viaja en texto plano en
ese encabezado). Sin cifrado de transporte: por eso funciona **sólo dentro de tu red local**; no hay
nube ni acceso desde afuera, y la app no abre puertos hacia Internet. Mantené la cámara en tu LAN y
con una clave propia. Las rutas RTSP de las cámaras XMEye llevan la clave en la URL, sin cifrar: también valen sólo dentro de tu red local.

## Licencias de terceros

La app las muestra en **Ayuda → Acerca de** (o el enlace «Acerca de» abajo a la derecha), y el
`.zip` del Release trae los textos completos en la carpeta `licencias`.

- Modelo [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX), de Megvii: YOLOX-M de los
  [Releases de Megvii](https://github.com/Megvii-BaseDetection/YOLOX/releases/tag/0.1.1rc0) y
  YOLOX-S del [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo) (Megvii y OpenCV):
  Apache-2.0.
- [OpenCV](https://opencv.org/): Apache-2.0.
- [FFmpeg](https://ffmpeg.org/) (va dentro de las DLL de OpenCV, para leer el video de las
  cámaras): LGPL-2.1. El texto completo está en `licencias/opencv-python/LICENSE-3RD-PARTY.txt`.
- [NumPy](https://numpy.org/): BSD-3-Clause.
- [PyYAML](https://github.com/yaml/pyyaml): MIT.
- [python-dotenv](https://github.com/theskumar/python-dotenv): BSD-3-Clause.
- [requests](https://github.com/psf/requests): Apache-2.0.
- [certifi](https://github.com/certifi/python-certifi) (certificados raíz para las conexiones
  seguras, de Kenneth Reitz y colaboradores): MPL-2.0.
- [tzdata](https://github.com/python/tzdata): Apache-2.0.
- [keyring](https://github.com/jaraco/keyring): MIT.
- [Python y Tkinter](https://www.python.org/): licencia PSF.
- Foto del gato de la primera cámara de la demo (`vigilancia/recursos/gato_cc0.png`): "Chelsea",
  de Stefan van der Walt, **CC0** (sin restricciones), tomada de los datos de ejemplo de
  [scikit-image](https://github.com/scikit-image/scikit-image).
- [PyInstaller](https://pyinstaller.org/) arma el ejecutable del Release: GPL con excepción para
  distribuir el ejecutable bajo cualquier licencia (no va en el código de la app).
- El gato de la segunda cámara (`vigilancia/recursos/gato_autor.png`) es **el gato del autor**,
  usado con su permiso: un recorte sin fondo y sin metadatos, hecho con OpenCV (GrabCut).
- El logo (`docs/logo.svg`, `docs/logo.png` y el ícono `vigilancia/recursos/vigia_gatuno.ico`) es una
  ilustración propia inspirada en ese gato; va con la licencia MIT del repo.

## Licencia

[MIT](LICENSE).
