@echo off
title 校园网状态面板（关闭本窗口即停止）
cd /d "%~dp0"
call "%~dp0core\_findpy.bat"
if not defined PY (
    echo   [错误] 没有找到 Python。
    pause
    exit /b 1
)

echo.
echo   正在启动状态面板，浏览器会自动打开...
echo   关掉这个黑窗口，面板就停止了。
echo.
%PY% "%~dp0core\panel_server.py" --open
pause
