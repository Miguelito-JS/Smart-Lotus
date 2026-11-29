@echo off
title Smart Lotus PC
cd /d "%~dp0"
rem usa o Python 3.13 se estiver instalado (mais garantido para o Bluetooth)
set "PY=python"
py -3.13 -c "1" >nul 2>nul && set "PY=py -3.13"
echo Usando: %PY%
echo Instalando o que precisa (so demora na 1a vez)...
%PY% -m pip install -q --disable-pip-version-check -r requirements.txt
rem bless direto do GitHub: a versao nova ja funciona no Python 3.12+
%PY% -m pip install -q --disable-pip-version-check --no-deps --upgrade "https://github.com/kevincar/bless/archive/refs/heads/master.zip"
%PY% smart_lotus_pc.py
pause
