@echo off
cd /d "%~dp0"
echo LocalEngage: http://127.0.0.1:8075
python -B server.py
pause
