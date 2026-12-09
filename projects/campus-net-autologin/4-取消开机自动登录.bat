@echo off
title 取消开机自动登录
cd /d "%~dp0"
call "%~dp0core\_findpy.bat"
if not defined PY (
    echo   [错误] 没有找到 Python。
    pause
    exit /b 1
)

echo.
echo   正在取消开机自动登录...
echo.
%PY% "%~dp0core\campus_login.py" --uninstall-autostart
echo.
pause
