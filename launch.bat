@echo off
REM Lanzador para el Migrador de Perfiles Windows
REM Requiere: pip install -r requirements.txt

cd /d "%~dp0"
python main.py
if errorlevel 1 (
    echo.
    echo Presiona una tecla para cerrar...
    pause > nul
)
