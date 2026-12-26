@echo off
cd /d "%~dp0"
set PYTHONPATH=.
set OPENBLAS_NUM_THREADS=1
set OMP_NUM_THREADS=1
where py >nul 2>&1
if errorlevel 1 goto python
py -3 -c "import numpy" >nul 2>&1
if errorlevel 1 goto python
py -3 -m demos.ncu4i_local
goto done
:python
where python >nul 2>&1
if errorlevel 1 goto missing
python -c "import numpy" >nul 2>&1
if errorlevel 1 goto missing
python -m demos.ncu4i_local
goto done
:missing
echo No se encontro Python con NumPy. No se instala nada automaticamente.
:done
pause
