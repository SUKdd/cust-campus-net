# -*- coding: utf-8 -*-
"""
校园网状态面板 —— 本地网页版（v2）

相比 v1 的改动：
  1. 后台**只用一个采集线程**定时抓数据，写进内存快照。
     浏览器不再各自去戳认证服务器 —— 开多少个标签页，都只有一份请求。
  2. /api/snapshot 一次返回全部信息（状态+会话+网速+日志），
     页面打开就把所有卡片填满，不用一个个接口去等。
  3. /api/stream 是 SSE 实时推送：数据一变就推给页面，
     页面不用轮询。（浏览器不支持 SSE 时会自动退回轮询 /api/snapshot）
  4. 新增「实时网速」：校园网自己的流量字段是冻结的（实测 4 次采样一动不动），
     只能读 Windows 网卡计数器，见 nicstat.py。
  5. 网卡解析结果缓存 60 秒 —— 原来每次抓状态都要跑一次 ipconfig /all。

启动: python panel_server.py [--port=8765] [--open] [--open=debug]
"""
import http.client
import json
import os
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
import nicstat

PORT = 8765
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_lock = threading.RLock()          # 串行化"会打认证服务器"的动作，并保证可重入
_wake = threading.Event()          # 让采集线程可以被打断去立刻重新采集

# 首页状态变量（会话级）
FIELDS = ["uid", "time", "flow", "fee", "stime", "etime", "NID", "v4ip", "lip"]

# 技术细节里想展示的全部首页 JS 变量（fields.js 里有对应的中文解释）
JS_VARS = ["uid", "pwd", "time", "flow", "fee", "v4ip", "v6ip", "lip", "stime",
           "etime", "NID", "oltime", "olflow", "zxopt", "cvid", "pvid", "pwm",
           "v46m", "v6af", "v6df", "eport", "eclass", "ispid", "opip",
           "fsele", "xsele", "xip", "portalid", "portalname", "portalver",
           "serialno", "welcome", "charset", "authtype", "authsuccess",
           "authfail", "isquery", "authhost", "querytype", "querypath"]

# 网卡解析缓存：resolve_endpoint 要跑 ipconfig /all，没必要每次都跑
_ep_cache = {"ts": 0.0, "val": None}
EP_TTL = 60.0


def cfg_int(cfg, key, default, lo, hi):
    try:
        v = int(cfg.get(key, default))
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


def endpoint(cfg, force=False):
    """带缓存的网卡选择。缓存 60 秒，避免每次采样都跑 ipconfig。"""
    now = time.time()
    with _lock:
        if not force and _ep_cache["val"] and now - _ep_cache["ts"] < EP_TTL:
            return _ep_cache["val"]
    val = cl.resolve_endpoint(cfg)
    with _lock:
        _ep_cache["ts"] = time.time()
        _ep_cache["val"] = val
    return val


def drop_endpoint_cache():
    with _lock:
        _ep_cache["ts"] = 0.0
        _ep_cache["val"] = None


# ---------------------------------------------------------------- 数据抓取

def fetch_detail(cfg):
    """解析 portal 首页的所有状态字段"""
    url = "http://%s/" % cfg["portal_host"]
    info = {"online": False, "reachable": False,
            "server": "%s:%s" % (cfg["portal_host"], cfg["auth_port"]),
            "portal_host": cfg["portal_host"],
            "account": cfg["account"],
            "checked_at": time.strftime("%H:%M:%S"),
            "checked_ts": time.time()}

    # 先挑出真正在校园网里的网卡，后续所有请求都绑定它发出
    ip, mac, name, warn = endpoint(cfg)
    info["local_ip"] = ip or "-"
    info["local_mac"] = mac or "-"
    info["adapter"] = name or "-"
    if warn:
        info["adapter_warn"] = warn
    if not ip:
        info["error"] = warn or "没有可用于校园网认证的网卡"
        info["state"] = "noadapter"
        return info

    try:
        html = cl.http_get(url, cfg["timeout"], source_ip=ip).decode("gbk", "replace")
    except Exception as e:
        info["error"] = "无法连接认证服务器 (%s)" % e
        info["state"] = "error"
        return info

    info["reachable"] = True
    info["vars"] = vars_ = {}
    for k in JS_VARS:
        m = re.search(k + r"\s*=\s*'([^']*)'", html)
        if m:
            vars_[k] = m.group(1).strip()
    for k in FIELDS:
        if k in vars_:
            info[k] = vars_[k]

    info["online"] = bool(info.get("uid"))
    info["state"] = "online" if info["online"] else "offline"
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
    ip, mac, name, warn = endpoint(cfg)
    if not ip:
        # 没有专用网卡也试一次：走默认路由，至少能查出来会话列表
        ip = cl.get_local_ip(cfg["portal_host"])
        mac = (cfg.get("mac") or cl.get_mac_by_ip(ip) or "").upper()
    if not ip:
        return {"ok": False, "msg": "无法确定发包网卡", "sessions": [],
                "checked_ts": time.time()}
    sessions, msg = cl.query_sessions(cfg, ip=ip, mac=mac, source_ip=ip)
    if sessions is None:
        return {"ok": False, "msg": msg, "sessions": [], "checked_ts": time.time()}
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
            # 首字节的"本地管理位"为 1（02/06/0a/0e/…/be）说明是随机 MAC，多为手机私有地址
            "random_mac": _is_random_mac(s.get("online_mac") or ""),
        })
    out.sort(key=lambda x: (not x["is_self"], x["ip"]))
    mine = [s for s in out if s["is_self"]]
    return {"ok": True, "msg": msg, "sessions": out,
            "mine": len(mine), "others": len(out) - len(mine),
            "local_ip": ip, "local_mac": mac, "adapter": name or "-",
            "checked_at": time.strftime("%H:%M:%S"), "checked_ts": time.time()}


def _is_random_mac(mac):
    try:
        first = int(str(mac).replace(":", "").replace("-", "")[:2], 16)
        return bool(first & 0x02)
    except (ValueError, IndexError):
        return False


def fmt_duration(secs):
    h, m = secs // 3600, (secs % 3600) // 60
    return ("%d 小时 %d 分" % (h, m)) if h else ("%d 分" % m)


def human_bytes(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return "%.1f %s" % (n, unit)
        n /= 1024.0
    return "%.1f TB" % n


# ---------------------------------------------------------------- 内存快照

class Store(object):
    """采集线程写、HTTP 线程读。整块替换字段，绝不原地改，读取时无需加锁。"""

    def __init__(self):
        self.cv = threading.Condition()
        self._ver = 0
        self.status = {"online": False, "state": "starting", "checked_at": "--"}
        self.sessions = {"ok": False, "msg": "还没查", "sessions": []}
        self.net = {"available": nicstat.available(), "down_bps": None,
                    "up_bps": None, "history": []}
        self.log = []
        self.started_ts = time.time()
        self.stats = {"cycles": 0, "errors": 0, "last_ms": 0}
        self.conf = {"port": PORT, "interval": 3, "sessions_interval": 12,
                     "target": "", "account": ""}

    def update(self, **kw):
        with self.cv:
            for k, v in kw.items():
                setattr(self, k, v)
            self._ver += 1
            self.cv.notify_all()

    def wait_ver(self, seen, timeout):
        with self.cv:
            if self._ver == seen:
                self.cv.wait(timeout)
            return self._ver

    def snapshot(self):
        with self.cv:
            return {
                "version": self._ver,
                "server_ts": time.time(),
                "started_ts": self.started_ts,
                "conf": self.conf,
                "status": self.status,
                "sessions": self.sessions,
                "net": self.net,
                "log": list(self.log),
                "stats": dict(self.stats),
            }


STORE = Store()
HISTORY_LEN = 100          # 100 点 × 3 秒 ≈ 5 分钟曲线


def new_net(bps_d, bps_u, history, iface):
    return {"available": nicstat.available(), "down_bps": bps_d, "up_bps": bps_u,
            "history": history, "iface_index": iface, "ts": time.time()}


def collector(cfg):
    """唯一的采集线程：状态 / 网速 / 会话 / 日志"""
    interval = cfg_int(cfg, "panel_interval", 3, 1, 30)
    sess_interval = cfg_int(cfg, "panel_sessions_interval", 12, 5, 600)
    every = max(1, int(round(float(sess_interval) / interval)))
    history = []
    smooth = {"d": 0.0, "u": 0.0}
    iface = None
    STORE.update(conf={"port": Handler.port, "interval": interval,
                       "sessions_interval": sess_interval,
                       "target": cfg["portal_host"], "account": cfg["account"]})
    cycle = 0
    while True:
        t0 = time.time()
        try:
            with _lock:
                st = fetch_detail(cfg)

            # --- 实时网速：读本机网卡计数器（和校园网接口无关，所以是活的）---
            ip = st.get("local_ip")
            if ip and ip != "-":
                if iface is None:
                    iface = nicstat.interface_index(ip)
                d, u = nicstat.rate(ip)
            else:
                d = u = None
                iface = None
            if not nicstat.available():
                sample_d = sample_u = None
                history = []
            elif d is None:
                # 首轮无对照样本，记 0，避免显示为“读不到”
                sample_d = sample_u = 0.0
            else:
                smooth["d"] = smooth["d"] * 0.55 + d * 0.45
                smooth["u"] = smooth["u"] * 0.55 + u * 0.45
                sample_d, sample_u = round(smooth["d"], 1), round(smooth["u"], 1)
            if sample_d is not None:
                history = (history + [[round(time.time(), 1), sample_d, sample_u]])[-HISTORY_LEN:]

            STORE.update(status=st, net=new_net(sample_d, sample_u, history, iface),
                         log=tail_log(80))
            st_stats = dict(STORE.stats)
            st_stats["cycles"] = cycle + 1
            st_stats["last_ms"] = int((time.time() - t0) * 1000)
            STORE.update(stats=st_stats)

            # --- 会话列表：不用那么勤，默认 12 秒一次 ---
            if cycle % every == 0:
                with _lock:
                    STORE.update(sessions=sessions_info(cfg))
        except Exception as e:                                   # 采集线程绝不能死
            st_stats = dict(STORE.stats)
            st_stats["cycles"] = cycle + 1
            st_stats["errors"] = st_stats.get("errors", 0) + 1
            st_stats["last_ms"] = int((time.time() - t0) * 1000)
            STORE.update(stats=st_stats)
            STORE.update(status={"online": False, "state": "error", "reachable": False,
                                 "error": "面板采集出错: %s" % e,
                                 "checked_at": time.strftime("%H:%M:%S"),
                                 "checked_ts": time.time(),
                                 "account": cfg.get("account", ""),
                                 "local_ip": "-", "local_mac": "-", "adapter": "-",
                                 "server": "%s:%s" % (cfg.get("portal_host"),
                                                      cfg.get("auth_port"))})
        cycle += 1
        _wake.wait(interval)
        _wake.clear()


def collect_now():
    """手动操作（登录/注销/踢人）后让采集线程立刻重新采集一次"""
    _wake.set()


# ---------------------------------------------------------------- 原始请求（调试台）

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


# ---------------------------------------------------------------- HTTP

class Handler(BaseHTTPRequestHandler):
    cfg = None
    port = PORT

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

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _file(self, name, ctype):
        with open(os.path.join(BASE_DIR, name), "rb") as f:
            self._send(200, f.read(), ctype)

    def _query(self):
        return urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)

    def _sse(self):
        """SSE 实时推送：数据一变就推一帧，15 秒没动静就发个心跳"""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        seen = -1
        try:
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while True:
                v = STORE.wait_ver(seen, 15)
                if v != seen:
                    snap = STORE.snapshot()
                    seen = snap["version"]
                    payload = json.dumps(snap, ensure_ascii=False)
                    self.wfile.write(("event: snap\ndata: %s\n\n" % payload).encode("utf-8"))
                else:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except Exception:
            return

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        q = self._query()
        try:
            if path in ("/", "/index.html"):
                self._file("panel.html", "text/html; charset=utf-8")
            elif path == "/api/snapshot":
                self._json(STORE.snapshot())
            elif path == "/api/stream":
                self._sse()
            elif path == "/api/status":
                self._json(STORE.status)
            elif path == "/api/net":
                self._json(STORE.net)
            elif path == "/api/log":
                self._json({"lines": tail_log()})
            elif path in ("/debug", "/debug.html"):
                self._file("debug.html", "text/html; charset=utf-8")
            elif path == "/fields.js":
                self._file("fields.js", "application/javascript; charset=utf-8")
            elif path == "/api/adapters":
                self._json({"adapters": cl.list_adapters(),
                            "portal": self.cfg["portal_host"],
                            "account": self.cfg["account"],
                            "password": self.cfg["password"],
                            "suffix": self.cfg.get("suffix", ""),
                            "auth_port": self.cfg.get("auth_port", 801),
                            "wlan_ac_name": self.cfg.get("wlan_ac_name")
                                            or self.cfg.get("last_ac_name") or "",
                            "wlan_ac_ip": self.cfg.get("wlan_ac_ip")
                                          or self.cfg.get("last_ac_ip") or ""})
            elif path == "/api/sessions":
                cached = STORE.sessions or {}
                fresh = q.get("fresh", ["0"])[0] == "1"
                try:
                    age = time.time() - float(cached.get("checked_ts") or 0)
                except (TypeError, ValueError):
                    age = 999
                if fresh or age > 8 or not cached.get("ok"):
                    with _lock:
                        cached = sessions_info(self.cfg)
                    STORE.update(sessions=cached)
                self._json(cached)
            elif path == "/api/login":
                with _lock:
                    ok, msg = cl.do_login(self.cfg)
                collect_now()
                self._json({"ok": ok, "msg": msg})
            elif path == "/api/logout":
                with _lock:
                    ok, msg = cl.do_logout(self.cfg)
                collect_now()
                self._json({"ok": ok, "msg": msg})
            else:
                self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": str(e)}, 500)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
        except Exception as e:
            self._json({"error": "请求体解析失败: %s" % e}, 400)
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
                self._json(res)
            elif path == "/api/kick":
                with _lock:
                    ok, msg = cl.kick_session(self.cfg,
                                              data.get("ip") or "",
                                              data.get("mac") or "")
                collect_now()
                self._json({"ok": ok, "msg": msg})
            else:
                self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": str(e)}, 500)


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
    request_queue_size = 32


def _arg_port(argv):
    for a in argv:
        if a.startswith("--port="):
            try:
                return int(a.split("=", 1)[1])
            except ValueError:
                pass
    return None


def main():
    cl.fix_console_encoding()
    cfg = cl.load_config()
    port = _arg_port(sys.argv[1:]) or PORT

    # 已经有面板在跑 → 直接把浏览器指过去，不要再起一个
    if _port_in_use(port):
        url = "http://127.0.0.1:%d" % port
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

    for _ in range(10):
        try:
            srv = PanelServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            port += 1
    else:
        print("端口被占用，启动失败")
        return 1

    Handler.cfg = cfg
    Handler.port = port

    # 采集线程在服务之前就跑起来，页面一打开就有数据
    threading.Thread(target=collector, args=(cfg,), daemon=True).start()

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
