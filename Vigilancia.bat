@echo off
rem Abre la ventana de Vigilancia. La primera vez prepara el entorno y baja el modelo.
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo Preparando Vigilancia por primera vez, puede tardar unos minutos...
  python -m venv .venv || goto error
  .venv\Scripts\python -m pip install -r requirements.txt || goto error
)
if not exist modelos\yolox_s.onnx (
  echo Bajando el modelo de deteccion, unos 35 MB...
  curl.exe -L -o modelos\yolox_s.onnx https://huggingface.co/opencv/object_detection_yolox/resolve/main/object_detection_yolox_2022nov.onnx || goto error
)
start "" .venv\Scripts\pythonw.exe -m vigilancia.interfaz
exit /b 0
:error
echo.
echo Algo fallo. Revisar que Python 3.11 o mas nuevo este instalado.
pause
exit /b 1
