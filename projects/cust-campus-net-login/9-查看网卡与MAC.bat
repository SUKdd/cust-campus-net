@echo off
title 查看网卡与 MAC（只读，不改任何东西）
cd /d "%~dp0"

call "%~dp0core\_findpy.bat"
if not defined PY (
    echo.
    echo   [错误] 没有找到 Python。
    echo.
    pause
    exit /b 1
)

echo.
%PY% "%~dp0core\macchanger.py" --list
echo.
pause
