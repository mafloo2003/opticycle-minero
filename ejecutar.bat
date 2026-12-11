@echo off
REM Ejecuta el programa sin crear el .exe. Usa el entorno de build_exe.bat si existe; si no, Python 3.12.
cd /d "%~dp0"
if exist ".venv_build\Scripts\python.exe" (
    ".venv_build\Scripts\python.exe" app.py
) else (
    py -3.12 app.py
)
if errorlevel 1 (
    echo.
    echo No se pudo iniciar. Ejecute primero build_exe.bat ^(crea el entorno con las librerias^) o instale
    echo Python 3.12 de 64 bits y luego: py -3.12 -m pip install --only-binary=:all: -r requirements.txt
)
pause
