@echo off
cd /d "%~dp0"
set PYTHONPATH=.
set OPENBLAS_NUM_THREADS=1
set OMP_NUM_THREADS=1
where py >nul 2>&1
if errorlevel 1 goto fallback
py -3 -c "import numpy" >nul 2>&1
if errorlevel 1 goto fallback
echo Abrir http://127.0.0.1:8765/ en el navegador. Ctrl+C para detener.
py -3 -m demos.ncu4d_local serve delivery
goto done
:fallback
where python >nul 2>&1
if errorlevel 1 goto missing
python -c "import numpy" >nul 2>&1
if errorlevel 1 goto missing
echo Abrir http://127.0.0.1:8765/ en el navegador. Ctrl+C para detener.
python -m demos.ncu4d_local serve delivery
goto done
:missing
echo No se encontro Python con NumPy. Abri NeuroCore_NC-U4-D.html para ver los registros sin instalar nada.
:done
pause
