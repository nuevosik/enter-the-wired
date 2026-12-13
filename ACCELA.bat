@echo off
REM ACCELA (Windows port) - double-click to run
cd /d "%~dp0src"
start "" "%~dp0.venv\Scripts\pythonw.exe" main.py
