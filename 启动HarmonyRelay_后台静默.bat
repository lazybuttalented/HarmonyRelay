@echo off
cd /d "%~dp0windows"
start "" "%~dp0windows\.venv\Scripts\pythonw.exe" "%~dp0windows\app\main.py" --minimized
