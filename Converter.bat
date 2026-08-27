@echo off
rem Converte uma pasta ou arquivo pela linha de comando.
rem Arraste a pasta com os SVG para este arquivo.
cd /d "%~dp0"
if "%~1"=="" (
  echo Arraste uma pasta ou um arquivo .svg para este .bat, ou rode:
  echo   python -m svgtotgs.cli ENTRADA
  echo.
  python -m svgtotgs.cli --help
  pause
  exit /b 2
)
python -m svgtotgs.cli %*
pause
