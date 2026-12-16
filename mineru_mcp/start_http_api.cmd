@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" start_api.py
if errorlevel 1 pause