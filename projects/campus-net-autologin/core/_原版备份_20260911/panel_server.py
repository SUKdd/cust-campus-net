# -*- coding: utf-8 -*-
"""
校园网状态面板 —— 本地网页版
启动: python panel_server.py  然后浏览器打开 http://127.0.0.1:8765
"""
import http.client
import json
import os
import random
import re
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import campus_login as cl

PORT = 8765
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_lock = threading.Lock()

FIELDS = ["uid", "time", "flow", "fee", "stime", "etime", "NID", "v4ip", "lip"]


def fetch_detail(cfg):
    """解析 portal 首页的所有状态字段"""
    url = "http://%s/" % cfg["portal_host"]
    info = {"online": False, "server": "%s:%s" % (cfg["portal_host"], cfg["auth_port"]),
            "account": cfg["account"], "checked_at": time.strftime("%H:%M:%S")}

    # 先挑出真正在校园网里的网卡，后续所有请求都绑定它发出
    ip, mac, name, warn = cl.resolve_endpoint(cfg)
    info["local_ip"] = ip or "-"
    info["local_mac"] = mac or "-"
    info["adapter"] = name or "-"
    if warn:
        info["adapter_warn"] = warn
    if not ip:
        info["error"] = "没有可用于校园网认证的网卡"
        return info

    try:
        html = cl.http_get(url, cfg["timeout"], source_ip=ip).decode("gbk", "replace")
    except Exception as e:
        info["error"] = "无法连接认证服务器 (%s)" % e
        return info

    for k in FIELDS:
        m = re.search(k + r"\s*=\s*'([^']*)'", html)
        if m:
            info[k] = m.group(1).strip()

    info["online"] = bool(info.get("uid"))
    if info["online"]:
        try:
            info["uptime"] = int(info.get("time") or 0)
        except ValueError:
            info["uptime"] = 0
        try:
            info["flow_bytes"] = int(info.get("flow") or 0)
        except ValueError:
            info["flow_bytes"] = 0

    return info


def sessions_info(cfg):
    """查账号当前所有在线会话（含每台设备的 IP/MAC/时长/流量）"""
    ip, mac, name, warn = cl.resolve_endpoint(cfg)
    if not ip:
        # 没有专用网卡也试一次：走默认路由，至少能查出来会话列表
        ip = cl.get_local_ip(cfg["portal_host"])
        mac = (cfg.get("mac") or cl.get_mac_by_ip(ip) or "").upper()
    if not ip:
        return {"ok": False, "msg": "无法确定发包网卡", "sessions": []}
    sessions, msg = cl.query_sessions(cfg, ip=ip, mac=mac, source_ip=ip)
    if sessions is None:
        return {"ok": False, "msg": msg, "sessions": []}
    out = []
    for s in sessions:
        try:
            secs = int(s.get("time_long") or 0)
        except ValueError:
            secs = 0
        try:
            up = int(s.get("uplink_bytes") or 0)
            down = int(s.get("downlink_bytes") or 0)
        except ValueError:
            up = down = 0
        out.append({
            "ip": s.get("online_ip", "-"),
            "mac": s.get("online_mac", "-"),
            "since": s.get("online_time", "-"),
            "seconds": secs,
            "uptime": fmt_duration(secs),
            "up": up, "down": down,
            "flow": human_bytes(up + down),
            "account": s.get("user_account", ""),
            # 以 IP/MAC 比对为准，is_owner_ip 不可靠
            "is_self": cl.is_own_session(s, ip, mac),
            "perceive": str(s.get("is_perceive")) == "1",
        })
    out.sort(key=lambda x: (not x["is_self"], x["ip"]))
    mine = [s for s in out if s["is_self"]]
    return {"ok": True, "msg": msg, "sessions": out,
            "mine": len(mine), "others": len(out) - len(mine),
            "local_ip": ip, "local_mac": mac, "adapter": name or "-"}


def fmt_duration(secs):
    h, m = secs // 3600, (secs % 3600) // 60
    return ("%d 小时 %d 分" % (h, m)) if h else ("%d 分" % m)


def human_bytes(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return "%.1f %s" % (n, unit)
        n /= 1024.0
    return "%.1f TB" % n


def raw_request(cfg, path, port=None, params=None, src=None, timeout=8, method="GET"):
    """按指定路径+参数发一次请求，返回原始响应，供调试台用。
    method 可为 GET/POST；POST 时按表单(x-www-form-urlencoded)发送 params。"""
    host = cfg["portal_host"]
    port = int(port or cfg.get("auth_port") or 801)
    params = params or {}
    method = (method or "GET").upper()
    conn = http.client.HTTPConnection(
        host, port, timeout=timeout,
        source_address=(src, 0) if src else None)
    t0 = time.time()
    try:
        if method == "POST":
            body = urllib.parse.urlencode(params).encode("utf-8") if params else b""
            full = path
            url = "http://%s:%d%s" % (host, port, full)
            headers = {
                "User-Agent": cl.UA,
                "Content-Type": "application/x-www-form-urlencoded",
                "Referer": "http://%s/" % host,
                "Accept": "*/*",
                "Host": "%s:%d" % (host, port),
                "Connection": "close",
            }
            conn.request("POST", full, body=body, headers=headers)
        else:
            qs = urllib.parse.urlencode(params) if params else ""
            full = path + ((("&" if "?" in path else "?") + qs) if qs else "")
            url = "http://%s:%d%s" % (host, port, full)
            conn.request("GET", full, headers={
                "User-Agent": cl.UA,
                "Referer": "http://%s/a70.htm" % host,
                "Accept": "*/*",
                "Host": "%s:%d" % (host, port),
                "Connection": "close",
            })
        resp = conn.getresponse()
        raw = resp.read()
        status = resp.status
        headers = dict(resp.getheaders())
    except Exception as e:
        return {"ok": False, "url": url, "status": 0, "elapsed": round(time.time() - t0, 2),
                "body": "", "error": "%s: %s" % (type(e).__name__, e)}
    finally:
        try:
            conn.close()
        except Exception:
            pass

    try:
        body = raw.decode("utf-8")
    except UnicodeDecodeError:
        body = raw.decode("gbk", "replace")
    return {"ok": True, "url": url, "status": status,
            "elapsed": round(time.time() - t0, 2), "body": body,
            "ctype": headers.get("Content-Type", ""),
            "bytes": len(raw)}


def tail_log(n=40):
    return cl.tail_log(n)


class Handler(BaseHTTPRequestHandler):
    cfg = None

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            if path in ("/", "/index.html"):
                html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "panel.html")
                with open(html_path, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            elif path == "/api/status":
                with _lock:
                    self._send(200, json.dumps(fetch_detail(self.cfg), ensure_ascii=False))
            elif path == "/api/log":
                self._send(200, json.dumps({"lines": tail_log()}, ensure_ascii=False))
            elif path in ("/debug", "/debug.html"):
                with open(os.path.join(BASE_DIR, "debug.html"), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            elif path == "/fields.js":
                with open(os.path.join(BASE_DIR, "fields.js"), "rb") as f:
                    self._send(200, f.read(), "application/javascript; charset=utf-8")
            elif path == "/api/adapters":
                self._send(200, json.dumps(
                    {"adapters": cl.list_adapters(),
                     "portal": self.cfg["portal_host"],
                     "account": self.cfg["account"],
                     "password": self.cfg["password"],
                     "suffix": self.cfg.get("suffix", ""),
                     "auth_port": self.cfg.get("auth_port", 801)},
                    ensure_ascii=False))
            elif path == "/api/sessions":
                with _lock:
                    self._send(200, json.dumps(sessions_info(self.cfg), ensure_ascii=False))
            elif path == "/api/login":
                with _lock:
                    ok, msg = cl.do_login(self.cfg)
                self._send(200, json.dumps({"ok": ok, "msg": msg}, ensure_ascii=False))
            elif path == "/api/logout":
                with _lock:
                    ok, msg = cl.do_logout(self.cfg)
                self._send(200, json.dumps({"ok": ok, "msg": msg}, ensure_ascii=False))
            else:
                self._send(404, json.dumps({"error": "not found"}))
        except Exception as e:
            self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
        except Exception as e:
            self._send(400, json.dumps({"error": "请求体解析失败: %s" % e}, ensure_ascii=False))
            return
        try:
            if path == "/api/call":
                with _lock:
                    res = raw_request(
                        self.cfg,
                        data.get("path") or "/",
                        data.get("port"),
                        data.get("params") or {},
                        data.get("src") or None,
                        int(data.get("timeout") or 8),
                        data.get("method") or "GET")
                self._send(200, json.dumps(res, ensure_ascii=False))
            elif path == "/api/kick":
                with _lock:
                    ok, msg = cl.kick_session(self.cfg,
                                              data.get("ip") or "",
                                              data.get("mac") or "")
                self._send(200, json.dumps({"ok": ok, "msg": msg}, ensure_ascii=False))
            else:
                self._send(404, json.dumps({"error": "not found"}, ensure_ascii=False))
        except Exception as e:
            self._send(500, json.dumps({"error": str(e)}, ensure_ascii=False))


def _port_in_use(port):
    """端口上是否已经有服务在响应（不只是被占用）"""
    s = socket.socket()
    s.settimeout(0.6)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except Exception:
        return False
    finally:
        try:
            s.close()
        except Exception:
            pass


class PanelServer(ThreadingHTTPServer):
    # Windows 上 SO_REUSEADDR 允许两个进程绑同一个 127.0.0.1:port，
    # 结果是请求被随机分给其中一个（表现为"页面时好时坏、接口时通时不通"）。
    # 必须关掉，让重复启动直接失败。
    allow_reuse_address = False
    daemon_threads = True


def main():
    cl.fix_console_encoding()
    cfg = cl.load_config()
    Handler.cfg = cfg

    # 已经有面板在跑 → 直接把浏览器指过去，不要再起一个
    if _port_in_use(PORT):
        url = "http://127.0.0.1:%d" % PORT
        print("检测到面板服务已经在运行: %s" % url)
        print("直接为你打开页面，不需要重复启动。")
        page = url
        for a in sys.argv[1:]:
            if a.startswith("--open="):
                p = a.split("=", 1)[1].strip("/")
                if p:
                    page = "%s/%s" % (url, p)
        if "--open" in sys.argv or any(a.startswith("--open=") for a in sys.argv[1:]):
            webbrowser.open(page)
        print("要停止服务，请关掉原来那个黑窗口。")
        return 0

    port = PORT
    for _ in range(10):
        try:
            srv = PanelServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            port += 1
    else:
        print("端口被占用，启动失败")
        return 1
    url = "http://127.0.0.1:%d" % port
    print("校园网状态面板已启动: %s" % url)
    print("接口调试台: %s/debug" % url)
    print("关闭本窗口即停止服务")

    # --open        打开状态面板
    # --open=debug  直接打开接口调试台
    want_open = None
    for a in sys.argv[1:]:
        if a == "--open":
            want_open = url
        elif a.startswith("--open="):
            page = a.split("=", 1)[1].strip("/")
            want_open = "%s/%s" % (url, page) if page else url
    if want_open:
        threading.Timer(0.8, lambda: webbrowser.open(want_open)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    return 0


if __name__ == "__main__":
    sys.exit(main())
