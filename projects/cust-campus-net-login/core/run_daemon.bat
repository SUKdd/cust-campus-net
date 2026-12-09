@echo off
cd /d "%~dp0"

call "%~dp0_findpy.bat"
if not defined PY exit /b 1

%PY% campus_login.py --daemon
