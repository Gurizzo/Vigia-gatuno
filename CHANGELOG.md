# Cambios

Formato: una sección por versión, la más nueva arriba. Fechas en dd/mm/aaaa.

## 1.4.0 (20/12/2026)

- **PTZ: volver a vigilancia.** Antes del primer movimiento de cada sesión se guarda la posición como
  preset «Vigilancia gatuno» (sin pisar uno existente; si no se puede guardar, no se mueve). Nuevo botón
  «Volver a vigilancia» en la ventana principal y tecla `P` en el visor; aviso de que las zonas pueden no
  coincidir en la ventana y en la vista; pregunta al cerrar el visor con la cámara movida. Opción por cámara
  «PTZ: guardar la posición de vigilancia antes de mover la cámara» (sí por defecto).
- **Al actualizar, el aviso de llegada pasa a mandar la foto entera.** Si ya lo tenías activo, la
  ventana pregunta **una sola vez** si querés volver al recorte del riel (también se cambia después en
  «Foto del aviso»).
- **Retención de fotos (`dias_evidencias`) en `ajustes.yaml`.** Antes se leía de `config.yaml`, que la
  instalación reemplaza al actualizar. Ahora `ajustes.yaml` (carpeta de datos) gana y `config.yaml` es el
  valor de fábrica. Poné `dias_evidencias: 30` en `ajustes.yaml`, en una línea propia, sin sangría y fuera
  de `alertas:`; se aplica al detener y volver a vigilar. **Si cambiaste `dias_evidencias` en
  `config.yaml`, volvé a ponerlo en `ajustes.yaml` una vez.** Un valor inválido (`true`, `0.5`, texto,
  negativo) o un `ajustes.yaml` que no se puede leer no borran nada.
- **Cierre del visor sin cartel de error**: al cerrar la ventana con la X, con Esc o al cerrarse
  la app, OpenCV ya había destruido la ventana y el visor lanzaba `cv2.error`. Ahora sale limpio
  y suelta las cámaras igual (`tests/test_visor.py`).
- **Foto del aviso de llegada**: nueva opción «Foto del aviso» en «Aviso al llegar en auto».
  **entera** (predeterminada) manda la imagen de la cámara de llegada para ver qué auto llegó;
  **riel** manda sólo el recorte del riel, como antes. Por privacidad, la foto entera puede mostrar
  la calle y queda en evidencias: ver el README.
- **Cámara dual**: «Dividir la imagen» (`arriba-abajo` o `izquierda-derecha`). Una conexión, dos
  cámaras (cada una con sus zonas, alarma, rol en el portón y vista). Ver el README.
- **Controles PTZ por ONVIF** en el visor (mover, zoom, volver a la posición de vigilancia,
  guardarla, inicio y luz o sirena si hay relé). Aviso cuando la cámara se movió y las zonas ya no
  coinciden. Todo opcional: una cámara sin PTZ no muestra nada.
  «G», «T», «Y» y «N» piden dos pulsaciones. El PTZ sólo acepta direcciones de la propia cámara.
- Quitar la división de una cámara, o borrarla, borra las zonas y la alarma de sus mitades.

## 1.3.0 (14/12/2026)

- **Detección de gatos vistos desde arriba**: colores en el orden que espera el modelo (BGR),
  mosaico de 2 recortes y YOLOX-M por defecto, a 1 imagen por segundo. En la cámara real pasó de
  0 a 12 gatos de 12 de día y de 0 a 6 de 8 de noche. Si falta YOLOX-M usa YOLOX-S y lo avisa.
- Un **perro cuenta como gato** (`perro_es_gato`); ninguno de los dos cuenta como persona.
- **Personas falsas**: «persona» tiene que ganarle a gato y perro, no estar encima de un animal
  y, en el modo casa sola, haberse movido (`movimiento_minimo`): un contador de agua o una maceta
  no avisan.
- El cartel dice cuántos gatos ve («3 gatos a la vista») en vez de «gato: sin ver (armado)».
- **Instalador para Windows** (`VigiaGatuno-v1.3.0-setup.exe`, Inno Setup): sin permisos de
  administrador, accesos directos en el escritorio y el menú Inicio, desinstalación desde
  Windows que pregunta si borrar la configuración (por defecto no). Sigue el `.zip` portable.
- El aviso de versión nueva descarga el instalador o el `.zip` según cómo esté la app.
- El `.exe` tiene versión, nombre y autor en sus propiedades.

## 1.2.0

No se publicó: sus cambios (aviso de versión nueva, «Acerca de», alarma de personas por cámara y
por horario, aviso al llegar en auto) salen con la 1.3.0.

## 1.1.0 (11/12/2026)

- Todas las cámaras en un solo proceso, con un solo detector por turnos.
- Release con un `.zip` autocontenido para Windows.

## 1.0.0

- Primera versión: aviso por Telegram cuando el gato cruza el portón o deja de verse.
