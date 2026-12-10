# Modelos

El detector usa **YOLOX-S** en formato ONNX, del [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_yolox)
(licencia **Apache-2.0**). No se sube al repo por su tamaño (~35 MB). Para bajarlo:

```powershell
curl.exe -L -o modelos/yolox_s.onnx https://huggingface.co/opencv/object_detection_yolox/resolve/main/object_detection_yolox_2022nov.onnx
```

SHA-256 esperado: `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`
