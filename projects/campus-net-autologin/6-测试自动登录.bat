@echo off
title 测试自动登录（会短暂断网）
cd /d "%~dp0"
call "%~dp0core\_findpy.bat"
if not defined PY (
    echo   [错误] 没有找到 Python。
    pause
    exit /b 1
)

echo.
echo   ============================================================
echo    这个测试会：先把你注销下线，再自动登录回来。
echo    中途大概断网 5 秒，用来验证"掉线后能不能自动连上"。
echo.
echo    如果自动登录失败，你会真的断网。补救办法：
echo      打开浏览器访问 http://172.16.30.98/ 手动登录一次即可恢复。
echo   ============================================================
echo.
echo    退出码含义（测试结束看窗口最后一行）：
echo      0 = 通过：掉线后本机自动连上了
echo      2 = 没法测：本校 AC 关了网页自助注销，注销没成功，
echo          没法定成“掉线”这个前提（正常现象，不是脚本坏了）
echo          想真测：拔网线几秒再插回，双击 1-立即登录.bat 看能否自动连上
echo      1 = 失败：自动登录确实没连上（需排查账号/网卡）
echo.
set /p GO=  确认现在测试吗？输入 y 回车继续，直接回车取消： 
if /i not "%GO%"=="y" (
    echo.
    echo   已取消。
    pause
    exit /b 0
)
echo.
%PY% "%~dp0core\campus_login.py" --test
echo.
pause
