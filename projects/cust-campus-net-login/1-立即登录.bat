@echo off
title 校园网自动登录
cd /d "%~dp0"
call "%~dp0core\_findpy.bat"
if not defined PY (
    echo.
    echo   [错误] 没有找到 Python。
    echo   请先安装 Python 并在安装时勾选 "Add Python to PATH"。
    echo.
    pause
    exit /b 1
)

echo.
echo   ================================================
echo     校园网自动登录
echo   ================================================
echo.
%PY% "%~dp0core\campus_login.py" %*

echo.
echo   ------------------------------------------------
echo   详细记录见 core\login.log
echo   ------------------------------------------------
pause
