@echo off
rem Abre la ventana de Vigilancia. La primera vez prepara el entorno y baja el modelo.
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe (
  echo Preparando Vigilancia por primera vez, puede tardar unos minutos...
  python -m venv .venv || goto error
  .venv\Scripts\python -m pip install -r requirements.txt || goto error
)
if not exist modelos\yolox_s.onnx (
  echo Bajando el modelo de respaldo, unos 35 MB...
  curl.exe -L -o modelos\yolox_s.onnx https://huggingface.co/opencv/object_detection_yolox/resolve/main/object_detection_yolox_2022nov.onnx || goto error
)
rem YOLOX-M es el que se usa. Si no baja, la app anda con el de respaldo y lo avisa.
if not exist modelos\yolox_m.onnx call :bajar_modelo_m
start "" .venv\Scripts\pythonw.exe -m vigilancia.interfaz
exit /b 0
:error
echo.
echo Algo fallo. Revisar que Python 3.11 o mas nuevo este instalado.
pause
exit /b 1

:bajar_modelo_m
rem Se baja a un temporal y solo se usa si el SHA-256 coincide con el de modelos\LEEME.md.
echo Bajando el modelo de deteccion, unos 101 MB...
curl.exe -L -f -o modelos\yolox_m.descarga https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_m.onnx || goto descarga_fallida
certutil -hashfile modelos\yolox_m.descarga SHA256 | findstr /i /x "21ff6cfdeb53b013bac2249599e55f00bff3cfdfdab37ed7a4620818c1d15b3f" >nul || goto modelo_distinto
move /y modelos\yolox_m.descarga modelos\yolox_m.onnx >nul
exit /b 0
:modelo_distinto
echo El modelo bajado no coincide con el esperado (SHA-256): se descarta y se usa el de respaldo.
:descarga_fallida
if exist modelos\yolox_m.descarga del modelos\yolox_m.descarga
exit /b 0
