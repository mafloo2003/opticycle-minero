@echo off
setlocal EnableExtensions
REM ==========================================================================
REM  Genera dist\OptimizadorMinero.exe  (Windows 64 bits)
REM
REM  Requisito: Python 3.12 de 64 bits (python.org) con el lanzador "py".
REM  Este script NO usa "py" a secas (podria elegir Python 3.14, sin ruedas de NumPy/SciPy
REM  y con errores de MinGW-W64 / SubprocessDiedError). Usa SIEMPRE "py -3.12" y un entorno
REM  virtual propio (.venv_build), instala solo paquetes binarios (wheels) con versiones
REM  fijas (requirements.txt) y ejecuta PyInstaller desde ese entorno.
REM ==========================================================================
cd /d "%~dp0"
set "VENV=.venv_build"
set "PYV=%VENV%\Scripts\python.exe"

echo [1/7] Comprobando Python 3.12 de 64 bits...
py -3.12 -c "import sys,struct; assert sys.version_info[:2]==(3,12), 'no es 3.12'; assert struct.calcsize('P')*8==64, 'no es de 64 bits'; print('OK Python', sys.version.split()[0], '64 bits')"
if errorlevel 1 (
    echo.
    echo ERROR: no se encontro Python 3.12 de 64 bits. Instalelo desde https://www.python.org/downloads/windows/
    echo        y vuelva a ejecutar este archivo. No se usara otra version de Python.
    goto :fallo
)

echo.
echo [2/7] Creando el entorno virtual limpio %VENV% ...
if exist "%VENV%" rmdir /s /q "%VENV%"
py -3.12 -m venv "%VENV%"
if errorlevel 1 ( echo ERROR: no se pudo crear el entorno virtual. & goto :fallo )

echo.
echo [3/7] Instalando dependencias (solo paquetes binarios, versiones fijas)...
"%PYV%" -m pip install --upgrade pip
if errorlevel 1 ( echo ERROR: no se pudo actualizar pip. & goto :fallo )
"%PYV%" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 ( echo ERROR: fallo la instalacion de dependencias. & goto :fallo )

echo.
echo [4/7] Ejecutando las pruebas automaticas...
"%PYV%" -m pytest tests -q -p no:cacheprovider
if errorlevel 1 ( echo ERROR: hay pruebas que fallan; no se genera el ejecutable. & goto :fallo )

echo.
echo [5/7] Eliminando ejecutables y compilaciones anteriores...
if exist dist\OptimizadorMinero.exe del /f /q dist\OptimizadorMinero.exe
if exist dist\OptimizadorMinero.exe ( echo ERROR: no se pudo borrar el ejecutable anterior ^(esta abierto?^). & goto :fallo )
if exist build rmdir /s /q build
if exist OptimizadorMinero.spec del /f /q OptimizadorMinero.spec

echo.
echo [6/7] Creando el ejecutable con PyInstaller (puede tardar varios minutos)...
"%PYV%" -m PyInstaller --noconfirm --clean --onefile --windowed --add-data "assets;assets" --name OptimizadorMinero app.py
if errorlevel 1 ( echo ERROR: PyInstaller fallo. & goto :fallo )
if not exist dist\OptimizadorMinero.exe ( echo ERROR: PyInstaller termino pero no genero dist\OptimizadorMinero.exe. & goto :fallo )

echo.
echo [7/7] Verificando el ejecutable nuevo (autotest del motor, Excel e interfaz)...
if exist autotest_exe.txt del /f /q autotest_exe.txt
start /wait "" dist\OptimizadorMinero.exe --autotest autotest_exe.txt
if errorlevel 1 ( echo ERROR: el autotest del ejecutable fallo. Vea autotest_exe.txt & goto :fallo )
if not exist autotest_exe.txt ( echo ERROR: el ejecutable no escribio autotest_exe.txt. & goto :fallo )
findstr /c:"RESULTADO: OK" autotest_exe.txt >nul
if errorlevel 1 ( echo ERROR: el autotest del ejecutable no termino en OK. Vea autotest_exe.txt & goto :fallo )

echo.
echo ============================================================
echo  LISTO: dist\OptimizadorMinero.exe  (generado y verificado ahora)
echo ============================================================
type autotest_exe.txt
endlocal
pause
exit /b 0

:fallo
echo.
echo *** NO SE GENERO UN EJECUTABLE VALIDO. Revise los mensajes anteriores. ***
if exist dist\OptimizadorMinero.exe echo     (Cuidado: dist\OptimizadorMinero.exe, si existe, NO corresponde a esta compilacion.)
endlocal
pause
exit /b 1
