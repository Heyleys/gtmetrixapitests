@echo off
chcp 65001 >nul
cd /d "%~dp0"
title GTmetrix

set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if defined PY goto run
python --version >nul 2>&1 && set "PY=python"
if defined PY goto run

echo Python не найден. Сейчас установлю его через winget, нужно подтвердить установку.
echo.
winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
echo.
echo Python установлен. Закройте это окно и запустите run.bat ещё раз.
pause
exit /b

:run
%PY% launcher.py
echo.
pause
