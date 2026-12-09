@echo off
title 一键换 MAC 并重新登录
cd /d "%~dp0"

rem ============================================================
rem  改 MAC 要写注册表 + 重启网卡，必须有管理员权限。
rem  下面这段用 VBS 自提权：UAC 窗口点「是」之后，本脚本会以
rem  管理员身份重新跑一遍，第二次就会跳过这里直接往下执行。
rem ============================================================
net session >nul 2>&1
if errorlevel 1 (
    echo.
    echo   需要管理员权限，正在弹出授权窗口...
    echo   请在窗口里点「是」。
    echo.
    wscript "%~dp0core\_elevate.vbs" "%~f0"
    exit /b
)

call "%~dp0core\_findpy.bat"
if not defined PY (
    echo.
    echo   [错误] 没有找到 Python。
    echo   请先安装 Python，并在安装时勾选 "Add Python to PATH"。
    echo.
    pause
    exit /b 1
)

echo.
echo   ================================================
echo     一键换 MAC 并重新登录
echo   ================================================
echo.
%PY% "%~dp0core\macchanger.py" --random --login

echo.
echo   ------------------------------------------------
echo   换完会自动重新认证登录。
echo   想还原成网卡出厂 MAC：双击 8-恢复原MAC.bat
echo   详细记录见 core\login.log
echo   ------------------------------------------------
pause
