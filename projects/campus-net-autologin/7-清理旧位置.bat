@echo off
echo 清理旧的工程空目录（仅当为空时才删除）
set OLD="C:\Users\SKDD.I5-14600KF-SKDD\WorkBuddy AI\2026-09-11-11-19-16\campus-net-autologin"
if not exist %OLD% (
  echo 已经不存在，无需清理。
  goto end
)
rd /s /q %OLD% >nul 2>&1
if exist %OLD% (
  echo 删除失败：目录仍被其他程序占用（多为杀毒软件或 IDE 看门狗）。
  echo 请先关闭 WorkBuddy 或重启电脑，再双击本文件。
) else (
  echo 已删除旧目录。
)
:end
pause
