@echo off
rem ============================================================
rem  查找可用的 Python，结果放进变量 PY 供调用方使用
rem  注意：不要写死版本号，WorkBuddy 升级后目录名会变
rem ============================================================
set "PY="

rem --- 1. 系统 PATH 里的 python / py ---
where python >nul 2>&1 && set "PY=python"
if not defined PY ( where py >nul 2>&1 && set "PY=py -3" )

rem --- 2. 用户自己装的 Python（python.org 默认装这里）---
if not defined PY (
    for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
        if exist "%%~fD\python.exe" set "PY=%%~fD\python.exe"
    )
)
if not defined PY (
    for /d %%D in ("%ProgramFiles%\Python3*") do (
        if exist "%%~fD\python.exe" set "PY=%%~fD\python.exe"
    )
)

rem --- 3. WorkBuddy 自带的 Python（用通配符匹配版本目录）---
if not defined PY (
    for /d %%D in ("%USERPROFILE%\.workbuddy-ai\binaries\python\versions\*") do (
        if exist "%%~fD\python.exe" set "PY=%%~fD\python.exe"
    )
)
if not defined PY (
    for /d %%D in ("%APPDATA%\..\Local\Programs\WorkBuddyAI\resources\python\*") do (
        if exist "%%~fD\python.exe" set "PY=%%~fD\python.exe"
    )
)
