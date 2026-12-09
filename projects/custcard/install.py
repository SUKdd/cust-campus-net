# -*- coding: utf-8 -*-
"""创建桌面快捷方式与图标。

用虚拟环境里的 python 运行一次即可：
    <venv>\\Scripts\\python.exe install.py
"""

import os
import sys

from win32com.client import Dispatch

from make_icon import build_ico

CARD_URL = "https://ect.cust.edu.cn/plat/pay?appId=16&nodeId=15"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DESKTOP = os.path.join(os.environ["USERPROFILE"], "Desktop")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
EDGE_PROFILE = os.path.join(os.environ["LOCALAPPDATA"], "CustCard", "edge-profile")
ICON = os.path.join(BASE_DIR, "icon.ico")

APP_SHORTCUT = "一卡通.lnk"
EDGE_SHORTCUT = "一卡通 Edge 版.lnk"


def make_shortcut(filename, target, arguments, description, workdir=None):
    shell = Dispatch("WScript.Shell")
    shortcut = shell.CreateShortCut(os.path.join(DESKTOP, filename))
    shortcut.TargetPath = target
    shortcut.Arguments = arguments
    shortcut.Description = description
    shortcut.IconLocation = ICON + ",0"
    if workdir:
        shortcut.WorkingDirectory = workdir
    shortcut.Save()
    return os.path.join(DESKTOP, filename)


def main():
    build_ico(ICON, os.path.join(BASE_DIR, "icon.png"))
    os.makedirs(EDGE_PROFILE, exist_ok=True)

    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    app_script = os.path.join(BASE_DIR, "app.py")

    if os.path.exists(pythonw):
        path = make_shortcut(
            APP_SHORTCUT,
            pythonw,
            '"%s"' % app_script,
            "一卡通展码 · 应用版",
            BASE_DIR,
        )
        print("已创建:", path)
    else:
        print("未找到 pythonw.exe，跳过应用版快捷方式")

    if os.path.exists(EDGE):
        arguments = (
            '--app="%s" --user-data-dir="%s" --no-first-run --no-default-browser-check'
            % (CARD_URL, EDGE_PROFILE)
        )
        path = make_shortcut(EDGE_SHORTCUT, EDGE, arguments, "一卡通展码 · Edge 版")
        print("已创建:", path)
    else:
        print("未找到 Edge，跳过 Edge 版快捷方式")


if __name__ == "__main__":
    main()
