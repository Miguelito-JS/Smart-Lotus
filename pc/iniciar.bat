@echo off
title Smart Lotus PC
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
python smart_lotus_pc.py
pause
