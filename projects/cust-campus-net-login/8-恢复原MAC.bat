@echo off
title 恢复原始 MAC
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
    echo.
    pause
    exit /b 1
)

echo.
echo   ================================================
echo     恢复原始 MAC（清掉覆盖值，还原成网卡出厂 MAC）
echo   ================================================
echo.
%PY% "%~dp0core\macchanger.py" --restore

echo.
echo   ------------------------------------------------
echo   还原后 MAC 变了，校园网那边等于换了台设备，
echo   可能需要双击 1-立即登录.bat 重新认证一次。
echo   ------------------------------------------------
pause
