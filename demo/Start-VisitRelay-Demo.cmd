@echo off
cd /d "%~dp0"
set "WHATSAPP_ENABLE=0"
echo Visit Relay synthetic demo: http://127.0.0.1:8076
python -B server.py --port 8076
pause
