# Modelos

Los modelos no se suben al repo por su tamaño. Los dos son de
[YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) (Megvii), licencia **Apache-2.0**, en
formato ONNX. `Vigilancia.bat` los baja solo la primera vez (YOLOX-M sólo se usa si su SHA-256 coincide;
si no, lo descarta y queda el de respaldo); a mano:

## YOLOX-M (el que se usa, ~101 MB)

De los [Releases de Megvii](https://github.com/Megvii-BaseDetection/YOLOX/releases/tag/0.1.1rc0).
Con la cámara arriba del patio reconoce a los gatos mucho mejor que YOLOX-S (medido en el README,
«Detección de gatos y personas»), pero gasta unas 5 veces más procesador por imagen.

```powershell
curl.exe -L -o modelos/yolox_m.onnx https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_m.onnx
```

SHA-256 esperado: `21ff6cfdeb53b013bac2249599e55f00bff3cfdfdab37ed7a4620818c1d15b3f`

## YOLOX-S (respaldo y pruebas, ~35 MB)

Del [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox).
Lo usan las pruebas y el CI, y la app si falta YOLOX-M.

```powershell
curl.exe -L -o modelos/yolox_s.onnx https://huggingface.co/opencv/object_detection_yolox/resolve/main/object_detection_yolox_2022nov.onnx
```

SHA-256 esperado: `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`

Para comprobar un archivo: `Get-FileHash modelos\yolox_m.onnx` (PowerShell).

## Si falta un modelo

- Falta `yolox_m.onnx` y está `yolox_s.onnx`: la app usa YOLOX-S (`modelo_respaldo` en
  `config.yaml`) y escribe en el registro «AVISO: no está modelos/yolox_m.onnx; uso
  modelos/yolox_s.onnx…». Sigue vigilando, pero ve bastante peor a los gatos desde arriba.
- No está ninguno: la vigilancia no arranca y dice que hay que bajarlo (ver arriba).

## Volver a YOLOX-S

En `config.yaml`: `modelo: modelos/yolox_s.onnx`, `mosaico: 1` e `imagenes_por_segundo: 3` (lo
que se usaba hasta la 1.1.0, con la mitad o menos de procesador).

Nada de Ultralytics (YOLOv5/v8/11): su licencia es AGPL y ataría la del repo.
