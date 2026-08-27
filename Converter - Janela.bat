@echo off
rem Abre a janela de conversao. Arraste uma pasta ou um .svg para este arquivo
rem para ja abrir com ele carregado.
cd /d "%~dp0"
python -m svgtotgs.gui %*
if errorlevel 1 pause
