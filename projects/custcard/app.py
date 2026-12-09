# -*- coding: utf-8 -*-
"""一卡通展码 · 桌面应用

双击图标直接进入消费/通行码页面，不再经过企业微信的入口层级。
会话数据保存在本目录的 session 文件夹，Cookie 持久化，进程重启不丢。

命令行：
    pythonw app.py            正常启动
    pythonw app.py --reset    清空本地会话后启动（登录卡住时用）
"""

import os
import sys
import threading
import time

import webview

CARD_URL = "https://ect.cust.edu.cn/plat/pay?appId=16&nodeId=15"
LOGIN_MARKERS = ("mysso.cust.edu.cn", "portal.cust.edu.cn", "/plat/login")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SESSION_DIR = os.path.join(BASE_DIR, "session")
LOG_PATH = os.path.join(BASE_DIR, "session.log")
ICON_PATH = os.path.join(BASE_DIR, "icon.ico")

WIDTH, HEIGHT = 480, 860
MIN_WIDTH, MIN_HEIGHT = 380, 560
POLL_SECONDS = 5
USE_TRAY = True

# 自检用：设置环境变量 CUSTCARD_AUTOCLOSE=20 时，程序会在 20 秒后自行退出。
AUTOCLOSE_SECONDS = int(os.environ.get("CUSTCARD_AUTOCLOSE", "0") or 0)

state = {"quitting": False}
_icon = {"obj": None}
_log_lock = threading.Lock()


def log(text):
    with _log_lock:
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as fh:
                fh.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
        except OSError:
            pass


def watch(window):
    """记录地址跳转，用于判断会话是在哪一层失效的。"""
    seen = None
    while not state["quitting"]:
        time.sleep(POLL_SECONDS)
        try:
            url = window.get_current_url() or ""
        except Exception:
            return
        if url == seen:
            continue
        seen = url
        if not url:
            continue
        at_login = any(marker in url for marker in LOGIN_MARKERS)
        log(("需要登录  " if at_login else "已进入  ") + url)
        try:
            window.set_title("一卡通 · 需要重新登录" if at_login else "一卡通")
        except Exception:
            pass


def tray_image():
    from PIL import Image, ImageDraw

    size = 64
    image = Image.new("RGB", (size, size), "#0C447C")
    draw = ImageDraw.Draw(image)
    margin = size * 0.125
    span = (size - 2 * margin) / 7.0

    def cell(cx, cy, w=1.0, color="#FFFFFF"):
        x0 = margin + cx * span
        y0 = margin + cy * span
        draw.rectangle([x0, y0, x0 + w * span - 1, y0 + w * span - 1], fill=color)

    for cx, cy in ((0, 0), (4, 0), (0, 4)):
        cell(cx, cy, 3.0)
        cell(cx + 0.75, cy + 0.75, 1.5, color="#0C447C")
    for cx, cy in ((4, 4), (5, 5), (6, 4), (5, 6), (4, 6), (6, 6), (5, 2), (3, 5), (2, 3)):
        cell(cx, cy)
    return image


def run_tray(window):
    try:
        from pystray import Icon, Menu, MenuItem
    except Exception as exc:
        log("托盘不可用: %r" % (exc,))
        return

    def show():
        try:
            window.show()
        except Exception:
            pass

    def reload_card():
        try:
            window.load_url(CARD_URL)
        except Exception:
            pass

    def quit_app(icon):
        state["quitting"] = True
        try:
            icon.stop()
        except Exception:
            pass
        try:
            window.destroy()
        except Exception:
            pass

    try:
        icon = Icon(
            "custcard",
            tray_image(),
            "一卡通",
            Menu(
                MenuItem("显示展码窗口", show, default=True),
                MenuItem("重新加载", reload_card),
                MenuItem("退出", quit_app),
            ),
        )
        _icon["obj"] = icon
        icon.run()
    except Exception as exc:
        log("托盘启动失败: %r" % (exc,))


def start_tray(window):
    threading.Thread(target=run_tray, args=(window,), daemon=True).start()


def schedule_autoclose(window):
    time.sleep(AUTOCLOSE_SECONDS)
    state["quitting"] = True
    try:
        window.destroy()
    except Exception:
        pass


def build_window_events(window):
    def on_closing():
        # 返回 False 表示取消关闭，窗口收到托盘里
        if state["quitting"]:
            return True
        try:
            window.hide()
        except Exception:
            pass
        return False

    def on_closed():
        icon = _icon["obj"]
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass

    window.events.closing += on_closing
    window.events.closed += on_closed


def main():
    os.makedirs(SESSION_DIR, exist_ok=True)

    if not os.path.exists(ICON_PATH):
        try:
            from make_icon import build_ico

            build_ico(ICON_PATH)
        except Exception as exc:
            log("图标生成失败: %r" % (exc,))

    window = webview.create_window(
        "一卡通",
        CARD_URL,
        width=WIDTH,
        height=HEIGHT,
        min_size=(MIN_WIDTH, MIN_HEIGHT),
        text_select=False,
    )

    if USE_TRAY:
        build_window_events(window)

    log("启动")
    threading.Thread(target=watch, args=(window,), daemon=True).start()
    if AUTOCLOSE_SECONDS > 0:
        threading.Thread(target=schedule_autoclose, args=(window,), daemon=True).start()

    icon = ICON_PATH if os.path.exists(ICON_PATH) else None
    if USE_TRAY:
        webview.start(
            start_tray,
            (window,),
            private_mode=False,
            storage_path=SESSION_DIR,
            icon=icon,
        )
    else:
        webview.start(private_mode=False, storage_path=SESSION_DIR, icon=icon)


if __name__ == "__main__":
    if "--reset" in sys.argv:
        import shutil

        shutil.rmtree(SESSION_DIR, ignore_errors=True)
        print("已清空本地会话:", SESSION_DIR)
    main()
