@echo off
title Smart Lotus PC
cd /d "%~dp0"
rem usa o Python 3.13 se estiver instalado (mais garantido para o Bluetooth)
set "PY=python"
py -3.13 -c "1" >nul 2>nul && set "PY=py -3.13"
echo Usando: %PY%
%PY% -m pip install -q -r requirements.txt
%PY% smart_lotus_pc.py
pause
