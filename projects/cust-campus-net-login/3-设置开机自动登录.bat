@echo off
title 设置开机自动登录
cd /d "%~dp0"
call "%~dp0core\_findpy.bat"
if not defined PY (
    echo   [错误] 没有找到 Python。
    pause
    exit /b 1
)

echo.
echo   正在设置开机自动登录...
echo.
%PY% "%~dp0core\campus_login.py" --install-autostart

echo.
echo   ------------------------------------------------
echo   设置完成后，每次开机登录 Windows 都会在后台
echo   自动检测校园网，掉线会自动重连。
echo   （不需要管理员权限）
echo   ------------------------------------------------
pause
