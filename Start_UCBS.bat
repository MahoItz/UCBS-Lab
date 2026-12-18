@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title UCBS Lab
echo UCBS Lab   Локальный запуск
echo Для остановки нажмите кнопку питания на сайте или Ctrl+C в этом окне.
if not exist ".venv\Scripts\python.exe" goto error
if not exist "lab\dist\index.html" goto build
if exist "lab\dist\pine-license.txt" goto serve
:build
(
    pushd lab
    call npm.cmd ci --no-audit --no-fund && call npm.cmd run build
    popd
    if not exist "lab\dist\index.html" goto error
    if not exist "lab\dist\pine-license.txt" goto error
)
:serve
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, httpx, numpy, numba" >nul 2>&1
if errorlevel 1 ".venv\Scripts\python.exe" -m pip install -q -r lab\requirements.txt
".venv\Scripts\python.exe" -m lab
if not errorlevel 1 exit /b 0
:error
echo Запуск не удался. Проверьте папку проекта, зависимости и доступность портов 8765 и 8766.
pause
exit /b 1
