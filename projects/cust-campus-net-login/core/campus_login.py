# -*- coding: utf-8 -*-
"""
校园网(Dr.COM EPortal)自动登录脚本
- 检测在线状态 -> 掉线时自动登录 -> 记录日志
- 用法:
    python campus_login.py            # 检测一次，掉线就登录
    python campus_login.py --force    # 强制登录（不考虑当前状态）
    python campus_login.py --daemon   # 后台守护，每 N 秒检测一次，掉线自动重连
    python campus_login.py --status   # 只查看状态，不登录
    python campus_login.py --remac    # 随机换一张网卡 MAC，然后重新登录（转 macchanger.py）
    python campus_login.py --restore-mac  # 还原网卡出厂 MAC（转 macchanger.py）

换 MAC 的具体实现在 macchanger.py 里，这里只是转发，方便统一入口。

登录用的是"官方接口优先"：门户前端 a41.js 真正调的那条 /drcom/login（JSONP 形态），
它会带上接入设备身份字段 wlan_ac_name / wlan_ac_ip / wlan_vlan_id。
这几个字段客户端只能从 AC 的拦截跳转里拿到（未认证时访问任意明文外网站点即会被拦），
本脚本会在登录前自动现场抓取并写入 config.json 的 last_ac_name / last_ac_ip。
少了它们，在宿舍/自接路由这一片接入上会被 AC 拒（本帐号只能在指定VLANID使用(4095.4095)），
而在学校自己的无线 CUSTE 上则照常放行 —— 这就是"只有 CUSTE 能自动登录"的原因。
"""
import http.client
import json
import os
import random
import re
import socket
import struct
import subprocess
import sys
import time
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
LOG_PATH = os.path.join(BASE_DIR, "login.log")
PID_PATH = os.path.join(BASE_DIR, "daemon.pid")
STARTUP_NAME = "CampusNetAutoLogin.vbs"

DEFAULT_CONFIG = {
    "portal_host": "172.16.30.98",
    "portal_port": 80,
    "auth_port": 801,
    "account": "",
    "password": "",
    "suffix": "",          # 运营商后缀：校园用户=""  校园电信="@dx"  校园联通="@lt"
    "check_interval": 30,  # 守护模式检测间隔(秒)
    "timeout": 8,          # 单次请求超时(秒)
    "mac": "",             # 留空则自动获取
    "ip": "",              # 留空则自动获取
    # 登录协议偏好：
    #   auto(默认)  = 官方 JSONP 接口 -> 新版 JSONP -> 经典表单，依次回退
    #   drcom_json  = 官方 /drcom/login 的 JSONP 形态（带接入身份字段）
    #   jsonp       = 新版 /eportal/portal/login
    #   drcom       = 经典 POST 表单 /drcom/login
    "login_protocol": "auto",

    # ---- 接入设备(AC/BAS)身份：官方登录必带 ----
    # 少这几个字段，在宿舍/自接路由这一片接入上会被 AC 拒：
    #   msga = 本帐号只能在指定VLANID使用(4095.4095)
    # 而在学校自己的无线 CUSTE 上则照常放行 —— 这就是"只有 CUSTE 能自动登录"的原因。
    # 官方门户页之所以能登，是因为它从 AC 的拦截跳转里把这几个字段带上了。
    "wlan_ac_name": "CCLGXYW-D05-ME60-B",  # 留空 = 每次登录前自动现场抓（抓不到则用 last_ac_name）
    "wlan_ac_ip": "",                      # 同上；不知道就留空
    "wlan_vlan_id": "",                    # 本机接入 VLAN；留空即不带
    "last_ac_name": "",                    # 程序自己写：上次现场抓到的 AC 名称
    "last_ac_ip": "",                      # 程序自己写
}

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def fix_console_encoding():
    """
    让中文输出跟随控制台的代码页，避免乱码。
    必须做这一步：某些环境（如 WorkBuddy）会设置 PYTHONUTF8=1，
    Python 就会强制输出 UTF-8，而 cmd 控制台是 936(GBK)，两边对不上就成乱码。
    日志文件始终按 UTF-8 写，不受这里影响。
    """
    cp = 0
    try:
        import ctypes
        cp = ctypes.windll.kernel32.GetConsoleOutputCP() or 0
    except Exception:
        cp = 0
    if not cp:
        return
    enc = "cp%d" % cp
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream is not None and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding=enc, errors="replace")
        except Exception:
            pass


def log(msg):
    line = "[%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        print(line)
    except Exception:
        pass
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)
        log("已生成默认配置文件 config.json，请按需修改")
    except Exception as e:
        log("读取配置失败，使用默认配置: %s" % e)
    return cfg


def get_local_ip(host, port=80):
    """获取访问校园网出口使用的本机 IP"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(2)
    try:
        s.connect((host, port))
        return s.getsockname()[0]
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "0.0.0.0"
    finally:
        s.close()


def get_mac_by_ip(ip):
    """在 Windows 上通过 ipconfig /all 找到该 IP 所在网卡的物理地址"""
    try:
        out = subprocess.run(["ipconfig", "/all"], capture_output=True, timeout=10,
                             creationflags=0x08000000)  # CREATE_NO_WINDOW
        text = out.stdout.decode("gbk", "replace")
    except Exception:
        text = ""
    if not text:
        return ""
    blocks = re.split(r"\r?\n\r?\n", text)
    mac_re = re.compile(r"(?:物理地址|Physical Address)[\. ]*:?\s*([0-9A-Fa-f\-:]{17})")
    for b in blocks:
        if ip and ip in b:
            m = mac_re.search(b)
            if m:
                return m.group(1).replace("-", "").replace(":", "").upper()
    m = mac_re.search(text)
    return m.group(1).replace("-", "").replace(":", "").upper() if m else ""


VIRTUAL_HINTS = [
    "vmware", "hyper-v", "virtual", "tap-windows", "wi-fi direct", "loopback",
    "bluetooth", "vethernet", "virtualbox", "docker", "npcap", "wintun",
    "openvpn", "zerotier", "tailscale", "teredo", "isatap",
]
SHARED_HINTS = [
    "rndis", "internet sharing", "usb ethernet", "remote ndis", "android",
    "iphone", "mobile", "共享", "便携式设备",
]


def list_adapters():
    """枚举本机所有带 IPv4 的网卡 -> [{'name','desc','ip','mac'}]"""
    try:
        out = subprocess.run(["ipconfig", "/all"], capture_output=True, timeout=10,
                             creationflags=0x08000000)
        text = out.stdout.decode("gbk", "replace")
    except Exception:
        return []
    adapters = []
    # 按"顶格行"切块：适配器标题顶格，属性行都是缩进的。
    # 不能用空行切——标题和属性之间可能夹着空行，会把标题切丢。
    for block in re.split(r"(?m)^(?=\S)", text):
        if not block.strip():
            continue
        low = block.lower()
        if "媒体已断开" in block or "media disconnected" in low:
            continue
        m_ip = re.search(r"IPv4[^:：]*[:：]\s*([0-9]{1,3}(?:\.[0-9]{1,3}){3})", block)
        if not m_ip:
            continue
        m_mac = re.search(r"(?:物理地址|Physical Address)[^:：]*[:：]\s*([0-9A-Fa-f\-]{17})", block)
        m_desc = re.search(r"(?:描述|Description)[^:：]*[:：]\s*(.+)", block)
        # 标题行就是块的第一行，形如「以太网适配器 以太网:」
        lines = [l for l in block.splitlines() if l.strip()]
        first = lines[0].strip() if lines else ""
        m_name = re.match(r".*?(?:适配器|adapter)\s+(.+?)\s*[:：]$", first, re.I)
        desc = m_desc.group(1).strip() if m_desc else ""
        adapters.append({
            "name": m_name.group(1).strip() if m_name else "",
            "desc": desc,
            "label": desc or first,   # 给人看的名字，描述比「以太网」更有信息量
            "ip": m_ip.group(1),
            "mac": m_mac.group(1).replace("-", "").replace(":", "").upper() if m_mac else "",
        })
    return adapters


def can_reach(ip, host, port=80, timeout=3):
    """绑定指定网卡源 IP，测试能否连上目标（用于判断哪张网卡真正在校园网里）"""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.bind((ip, 0))
        s.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def resolve_endpoint(cfg, verbose=False):
    """
    挑出真正能到达认证服务器的网卡。
    返回 (ip, mac, 网卡名, 警告信息)。ip 为 None 表示没找到可用网卡。
    重点：排除 VMware / Hyper-V / 手机 USB 共享等虚拟或非校园网网卡。
    """
    if cfg.get("ip"):
        ip = cfg["ip"]
        return ip, (cfg.get("mac") or get_mac_by_ip(ip) or "").upper(), "配置指定", None

    adapters = list_adapters()
    if verbose:
        log("检测到 %d 个带 IPv4 的网卡:" % len(adapters))
        for a in adapters:
            d = (a["desc"] + " " + a["name"]).lower()
            tag = ""
            if any(k in d for k in VIRTUAL_HINTS):
                tag = " [虚拟网卡]"
            elif any(k in d for k in SHARED_HINTS):
                tag = " [共享网络]"
            log("  %s | %s | %s%s" % (a["ip"], a["mac"] or "无MAC", a["desc"] or a["name"], tag))

    real, shared = [], []
    for a in adapters:
        d = (a["desc"] + " " + a["name"]).lower()
        if any(k in d for k in VIRTUAL_HINTS):
            continue
        if a["ip"].startswith("169.254."):
            continue
        (shared if any(k in d for k in SHARED_HINTS) else real).append(a)

    to = min(int(cfg.get("timeout", 8)), 5)
    host, port = cfg["portal_host"], cfg.get("portal_port", 80)

    reach_real = [a for a in real if can_reach(a["ip"], host, port, to)]
    if reach_real:
        reach_real.sort(key=lambda a: (not a["mac"], "wi-fi" in a["desc"].lower()
                                       or "wireless" in a["desc"].lower() or "无线" in a["label"]))
        a = reach_real[0]
        if verbose:
            log("选用网卡: %s (%s) MAC=%s" % (a["label"], a["ip"], a["mac"]))
        return a["ip"], a["mac"], a["label"], None

    reach_shared = [a for a in shared if can_reach(a["ip"], host, port, to)]
    if reach_shared:
        a = reach_shared[0]
        warn = ("当前电脑只能通过【%s】连到认证服务器，这是手机USB共享/热点类网卡。\n"
                "           通过手机共享上网时，认证会话是手机的，电脑发的认证请求跟 AC 对不上，"
                "必然失败。\n"
                "           请拔掉手机USB共享，改用电脑自己的网线或连校园网 WiFi，再运行本脚本。"
                % a["label"])
        # 直接判定为不可用，避免误报"已在线"（那个在线的是手机的会话）
        return None, None, a["label"], warn

    ip = get_local_ip(host, port)
    if ip and ip != "0.0.0.0":
        warn = "没有网卡能直接连到认证服务器，回退到默认路由 %s，结果可能不准" % ip
        return ip, (cfg.get("mac") or get_mac_by_ip(ip) or "").upper(), "默认路由", warn
    return None, None, None, "没有找到任何可用的网络连接，请检查网线/WiFi 是否已连接"


def ip2int(ip):
    try:
        return struct.unpack("!I", socket.inet_aton(ip))[0]
    except Exception:
        return 0


def http_get(url, timeout=8, referer=None, source_ip=None):
    """
    发 GET 请求。source_ip 不为空时，强制从指定网卡发出。
    这点很关键：机器同时接着手机USB共享和网线时，不绑定源 IP 的请求会走默认路由（手机），
    导致认证请求落到错误的网络上。
    """
    u = urllib.parse.urlsplit(url)
    host = u.hostname
    port = u.port or (443 if u.scheme == "https" else 80)
    path = u.path + (("?" + u.query) if u.query else "")
    headers = {
        "User-Agent": UA,
        "Referer": referer or url,
        "Accept": "*/*",
        "Host": u.netloc,
        "Connection": "close",
    }
    src = (source_ip, 0) if source_ip else None
    if u.scheme == "https":
        conn = http.client.HTTPSConnection(host, port, timeout=timeout, source_address=src)
    else:
        conn = http.client.HTTPConnection(host, port, timeout=timeout, source_address=src)
    try:
        conn.request("GET", path, headers=headers)
        return conn.getresponse().read()
    finally:
        conn.close()


def http_post(url, body, timeout=8, referer=None, source_ip=None):
    """
    POST 请求。source_ip 不为空时强制从指定网卡发出（多网卡/手机共享场景）。
    校园网登录用的是经典 Dr.COM 表单 POST 到 /drcom/login（网页服务器端口）。
    """
    u = urllib.parse.urlsplit(url)
    host = u.hostname
    port = u.port or (443 if u.scheme == "https" else 80)
    path = u.path + (("?" + u.query) if u.query else "")
    headers = {
        "User-Agent": UA,
        "Content-Type": "application/x-www-form-urlencoded",
        "Referer": referer or url,
        "Accept": "*/*",
        "Host": u.netloc,
        "Connection": "close",
    }
    src = (source_ip, 0) if source_ip else None
    conn = http.client.HTTPConnection(host, port, timeout=timeout, source_address=src)
    try:
        conn.request("POST", path, body=body, headers=headers)
        return conn.getresponse().read()
    finally:
        conn.close()


def http_probe(url, timeout=8, source_ip=None):
    """
    发一次 GET，返回 (状态码, 响应头dict(键全小写), 正文字节)。
    **不跟随重定向** —— 抓 AC 的拦截地址必须这样，跟随了就看到重定向之后的页面了。
    """
    u = urllib.parse.urlsplit(url)
    host = u.hostname
    port = u.port or (443 if u.scheme == "https" else 80)
    path = u.path + (("?" + u.query) if u.query else "")
    headers = {
        "User-Agent": UA,
        "Accept": "*/*",
        "Host": u.netloc,
        "Connection": "close",
    }
    src = (source_ip, 0) if source_ip else None
    if u.scheme == "https":
        conn = http.client.HTTPSConnection(host, port, timeout=timeout, source_address=src)
    else:
        conn = http.client.HTTPConnection(host, port, timeout=timeout, source_address=src)
    try:
        conn.request("GET", path, headers=headers)
        r = conn.getresponse()
        hdr = dict((k.lower(), v) for k, v in r.getheaders())
        return r.status, hdr, r.read()
    finally:
        conn.close()


# ---------------------------------------------------------------- 接入设备身份
# 为什么需要它：门户前端 a41.js 提交登录时会带
#   wlan_user_ip / wlan_user_mac / wlan_ac_ip / wlan_ac_name / wlan_vlan_id / account_suffix
# 其中 wlan_ac_name / wlan_ac_ip 客户端**只能从 AC 的拦截跳转里拿到**：
#   http://<门户>/a79.htm?wlanuserip=<本机IP>&wlanacname=<AC名>&wlanacip=<AC IP>
# 已逐页核验：门户首页 / a70.htm / a79.htm / a40.htm / a41.js / a43.js 里都搜不到这个名字，
# 接口也不返回（chkstatus 里的 AC 字段其实是【账号】，NID 在本服务器上是乱码）。
# 所以办法只有一个：未认证时主动请求一个明文外网站点，让 AC 把跳转地址吐给我们。

AC_PROBES = [
    ("connect.rom.miui.com", "/generate_204"),
    ("www.msftconnecttest.com", "/redirect"),
    ("www.gstatic.com", "/generate_204"),
    ("114.114.114.114", "/"),
    ("1.1.1.1", "/"),
]


def discover_ac(cfg, source_ip=None):
    """
    试着从 AC 的拦截跳转里抓接入设备身份。
    返回 {'ac_name':.., 'ac_ip':.., 'user_ip':.., 'from':url}；抓不到返回 {}。
    注意：本机已经在线时 AC 不再拦截，必然抓不到 —— 这是正常的，此时用配置里的已知值即可。
    """
    to = min(int(cfg.get("timeout", 8) or 8), 5)
    for h, path in AC_PROBES:
        url = "http://%s%s" % (h, path)
        try:
            status, headers, body = http_probe(url, to, source_ip)
        except Exception:
            continue
        loc = headers.get("location", "") or ""
        blob = loc + "\n" + body.decode("gbk", "replace")
        got = {}
        for key, out in (("wlanacname", "ac_name"), ("wlanacip", "ac_ip"),
                         ("wlanuserip", "user_ip"), ("nasname", "ac_name")):
            m = re.search(key + r"=([^&'\"\s>]+)", blob, re.I)
            if m and not got.get(out):
                got[out] = urllib.parse.unquote(m.group(1))
        if got.get("ac_name"):
            got["from"] = url
            return got
    return {}


def remember_ac(cfg, ac):
    """把现场抓到的接入身份写进 config.json，下次没抓到时有已知值兜底。"""
    if not ac.get("ac_name"):
        return
    try:
        raw = {}
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            raw = {}
        raw["last_ac_name"] = ac.get("ac_name") or ""
        if ac.get("ac_ip"):
            raw["last_ac_ip"] = ac.get("ac_ip")
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log("写入 config.json 失败: %s" % e)


def parse_ubind(s):
    """解析 ubind 串：mac1='00e2699d1853',ty1=0,mac2='...',ty2=0,... → [{'mac','type'}]"""
    t = str(s or "")
    if not t:
        return []
    out = []
    for m in re.finditer(r"mac(\d)\s*=\s*'([^']*)'", t):
        mac = re.sub(r"[^0-9a-fA-F]", "", m.group(2)).upper()
        if len(mac) == 12:
            ty = re.search(r"ty" + m.group(1) + r"\s*=\s*([0-9]+)", t)
            out.append({"mac": mac, "type": ty.group(1) if ty else ""})
    return out


CHKSTATUS_PATH = "/drcom/chkstatus"


def chk_status(cfg, source_ip=None):
    """
    官方状态查询：GET /drcom/chkstatus?callback=dr1003&jsVersion=4.X
    直接返回 JSON（不是 HTML），比解析注销页可靠。返回的键很多：
      result(=1 在线) / uid / v4ip / vid / time / flow / stime / etime / lip / NID ...
    返回 {'ok':bool, 'online':bool, 'data':dict, 'msg':str}
    """
    host = cfg["portal_host"]
    port = int(cfg.get("portal_port") or 80)
    url = "http://%s:%d%s?callback=dr1003&jsVersion=4.X" % (host, port, CHKSTATUS_PATH)
    try:
        raw = http_get(url, cfg["timeout"], referer="http://%s/" % host, source_ip=source_ip)
    except Exception as e:
        return {"ok": False, "online": False, "data": {}, "msg": "状态查询失败: %s" % e}
    txt = raw.decode("utf-8", "replace")
    m = re.search(r"^\s*\w+\(([\s\S]*)\)\s*;?\s*$", txt.strip())
    if not m:
        return {"ok": False, "online": False, "data": {}, "msg": "chkstatus 非 JSONP"}
    try:
        j = json.loads(m.group(1))
    except Exception:
        return {"ok": False, "online": False, "data": {}, "msg": "chkstatus 解析失败"}
    if not isinstance(j, dict):
        return {"ok": False, "online": False, "data": {}, "msg": "chkstatus 结构异常"}
    uid = str(j.get("uid") or "").strip()
    return {"ok": True, "online": bool(uid), "data": j, "msg": ""}


def is_online(cfg, source_ip=None):
    """
    判断本机是否在线。
    优先用官方 /drcom/chkstatus（返回 JSON，可靠），失败再退回解析门户首页
    （已登录会返回含 uid='xxx' 的注销页；未登录返回登录页）。
    """
    try:
        cs = chk_status(cfg, source_ip=source_ip)
        if cs["ok"]:
            if cs["online"]:
                return True, str(cs["data"].get("uid") or "")
            return False, "未登录"
    except Exception:
        pass
    url = "http://%s/" % cfg["portal_host"]
    try:
        html = http_get(url, cfg["timeout"], source_ip=source_ip).decode("gbk", "replace")
    except Exception as e:
        return None, "无法访问认证服务器: %s" % e
    m = re.search(r"uid\s*=\s*'([^']*)'", html)
    if m and m.group(1).strip():
        return True, m.group(1).strip()
    return False, "未登录"


MSG_HINT = {
    "从Radius获取错误代码出现异常！":
        "Radius 拒绝了这次认证。已实测：不存在的账号、错误密码、正确密码返回的都是这一条，"
        "跟账号密码无关。\n"
        "           真实原因几乎总是【重复认证】：这个账号（或这台机器）已经有一个在线会话了，"
        "AC 不允许同一个账号再认证一次。\n"
        "           怎么确认：打开状态面板看「在线会话」，如果里面有 IP/MAC 和你本机一致的条目，"
        "说明你已经在线、能上网，根本不需要再登录。",
    "clientip online":
        "本机 IP 已经被认证（在线）了。这是 Dr.COM 的正常现象：当客户端 IP 已经在线时，"
        "登录请求会被 AC 直接回 'clientip online'，不再校验账号密码。\n"
        "           也就是说——你现在已经能上网，登录其实已经成功/无需再登。脚本会把这种情况当作『已在线』处理。",
    "Logout Error(no webmode)":
        "这台 AC 不支持网页自助注销（返回 no webmode）。这是学校后台的设置，不是脚本的问题。\n"
        "           想下线只能：手动断开校园网（拔网线/关 WiFi），或去学校自助服务页面操作。",
    "无法获取用户认证账号！":
        "账号字段名不对。/drcom/login 这类经典接口要的是 DDDD（不是 user_account）。",
    "AC认证失败":
        "AC 拒绝请求。通常是 wlan_user_ip 未转成十进制整数，或未带上 wlan_user_mac。",
    "无法获取用户认证密码！":
        "密码为空。",
    "获取用户在线信息数据为空！":
        "这个 IP/MAC 当前没有在线会话，说明本机还没登上校园网。",
    "调用无感知接口成功！":
        "无感知接口可用（注意这个接口的 wlan_user_ip 要传点分形式，不是整数）。",
    "访问后台接口失败":
        "该接口在本套系统上不可用（缺参数或后台未开放），不用再试。",
    "Portal协议注销失败":
        "这台 AC 不支持自助注销。已实测 19 种参数组合（整数/点分 IP、POST/GET、"
        "带 online_session/nas_ip/ac_logout、传统路径），全部返回这一条。\n"
        "           所以「注销下线」和「踢下线」在本校用不了 —— 这不是脚本的问题。\n"
        "           想下线只能：手机/电脑上主动断开校园网，或者去学校的自助服务页面。",
    "本帐号只能在指定VLANID使用":
        "AC 判定这次接入不在这个账号允许的 VLAN 上。\n"
        "           同一个账号在学校自己的无线 CUSTE 上能正常登录，在宿舍/自接路由这一片就报这条 ——\n"
        "           区别在于这份请求没带「接入设备身份」(wlan_ac_name / wlan_ac_ip / wlan_vlan_id)。\n"
        "           官方门户网页能登，就是因为它从 AC 的拦截跳转里把这几个字段带上了。\n"
        "           本脚本会自动现场抓这几个字段；若仍报此条，说明没抓到 —— 确认网络已连上，"
        "或在 config.json 里手动填 wlan_ac_name。",
    "设备数量超限":
        "账号同一时间的在线设备数超过上限了（本校学生号是 2 台）。\n"
        "           学校《校园网实名认证制度》第 4 条：系统发现设备数超限会停用该账号 5 分钟，"
        "到时检测合规才自动开通。\n"
        "           办法：去自助服务页把不用的设备解绑，或先让别的设备下线再登这台。",
}


def explain(msg):
    for k, v in MSG_HINT.items():
        if k in msg:
            return "%s —— %s" % (msg, v)
    return msg


ONLINE_LIST_PATH = "/eportal/portal/online_list"


def is_own_session(session, ip=None, mac=None):
    """
    判断某个在线会话是不是本机的。

    不要只看 is_owner_ip —— 实测在有 NAT/代理的网络里它并不可靠
    （本机 IP/MAC 明明和会话完全一致，它也可能给 0）。
    以 IP / MAC 比对为准，is_owner_ip 只作为附加信号。
    """
    sip = (session.get("online_ip") or "").strip()
    smac = (session.get("online_mac") or "").strip().lower()
    if ip and sip == str(ip).strip():
        return True
    if mac and smac == str(mac).strip().lower():
        return True
    return str(session.get("is_owner_ip")) == "1"


def query_sessions(cfg, ip=None, mac=None, source_ip=None):
    """
    查询账号当前的在线会话。

    参数集是从认证服务器自己的前端 JS（a41.js 的 checkStatus）里扒出来的，是权威的：
        user_account / user_password / wlan_user_mac / wlan_user_ip / curr_user_ip / jsVersion
    其中 wlan_user_ip 与 curr_user_ip 都要传十进制整数。

    返回 (sessions, msg)：
        sessions 是 list，每个元素含 online_ip / online_mac / online_time / time_long
        / uplink_bytes / downlink_bytes / user_account / is_owner_ip 等字段
    """
    if source_ip is None:
        source_ip = ip
    host = cfg["portal_host"]
    port = cfg.get("auth_port") or 801
    params = {
        "user_account": cfg["account"] + (cfg.get("suffix") or ""),
        "user_password": cfg["password"],
        "wlan_user_mac": (mac or cfg.get("mac") or "").upper(),
        "wlan_user_ip": ip2int(ip) if ip else "",
        "curr_user_ip": ip2int(ip) if ip else "",
        "jsVersion": "4.X",
    }
    url = "http://%s:%s%s?%s" % (host, port, ONLINE_LIST_PATH,
                                 urllib.parse.urlencode(params))
    try:
        raw = http_get(url, cfg["timeout"], source_ip=source_ip).decode("utf-8", "replace")
    except Exception as e:
        return None, "查询在线会话失败: %s" % e

    m = re.search(r"(?:jsonpReturn|dr\d+)\((\{.*\})\)", raw, re.S)
    if not m:
        return None, "返回内容异常: %s" % raw[:120].replace("\n", " ")
    try:
        res = json.loads(m.group(1))
    except Exception:
        return None, "解析失败: %s" % raw[:120]

    if res.get("result") != 1:
        return [], res.get("msg", "无在线会话")
    return res.get("list") or [], res.get("msg", "")


def _drcom_logout_once(cfg, src_ip, mac):
    """向 /drcom/logout（网页服务器端口）发一次注销请求，返回 (ok, msg)。"""
    host = cfg["portal_host"]
    port = int(cfg.get("portal_port") or 80)
    params = {
        "callback": "dr1003",
        "DDDDD": cfg["account"] + (cfg.get("suffix") or ""),
        "upass": cfg["password"],
        "0MKKey": 123456,
        "R1": "0", "R2": "", "R3": "0", "R6": "0", "para": "00", "v6ip": "",
        "terminal_type": 1, "lang": "zh-cn", "jsVersion": "4.X",
    }
    url = "http://%s:%d/drcom/logout?%s" % (host, port, urllib.parse.urlencode(params))
    try:
        raw = http_get(url, cfg["timeout"], referer="http://%s/" % host, source_ip=src_ip)
    except Exception as e:
        return False, "注销请求失败: %s" % e
    try:
        t = raw.decode("utf-8", "replace")
    except Exception:
        t = raw.decode("gbk", "replace")
    m = re.search(r"dr\d+\((\{.*\})\)", t, re.S)
    if m:
        try:
            res = json.loads(m.group(1))
        except Exception:
            return False, "注销返回解析失败"
        if res.get("result") == 1:
            return True, "已注销"
        msga = res.get("msga") or res.get("msg") or ""
        txt = str(msga) if msga else str(res.get("msg", "注销失败"))
        return False, explain(txt)
    if "注销成功" in t or "logout success" in t.lower():
        return True, "已注销"
    return False, "注销返回异常: %s" % t[:80].replace("\n", " ")


def kick_session(cfg, ip, mac, endpoint=None):
    """
    把指定 IP/MAC 的会话踢下线（实际也是走 /drcom/logout）。

    用法上要小心：如果你自己正靠那个会话上网（例如手机开了共享），
    踢掉它会把你自己也断掉。
    """
    if endpoint:
        src_ip = endpoint[0]
    else:
        src_ip, _, _, _ = resolve_endpoint(cfg)
    if not src_ip:
        src_ip = get_local_ip(cfg["portal_host"])
    if not src_ip:
        return False, "无法确定发包网卡"
    ok, msg = _drcom_logout_once(cfg, src_ip, mac)
    if ok:
        return True, "已踢下线 %s (%s)" % (ip, mac)
    return False, msg


def do_logout(cfg, endpoint=None):
    """注销当前认证会话：走 /drcom/logout（网页服务器端口）。"""
    if endpoint:
        ip, mac, name, warn = endpoint
    else:
        ip, mac, name, warn = resolve_endpoint(cfg)
    if warn:
        log("提示: %s" % warn)
    if not ip:
        # 没有专用网卡也允许试一次：要注销的可能正是手机那个会话，
        # 而它恰好只能通过默认路由（手机共享）访问到
        ip = get_local_ip(cfg["portal_host"])
        mac = (cfg.get("mac") or get_mac_by_ip(ip) or "").upper()
        log("没有可用专用网卡，改用默认路由 %s 尝试注销" % ip)
    ok, msg = _drcom_logout_once(cfg, ip, mac)
    return ok, msg


def _login_drcom_json(cfg, ip, mac, account, ac=None):
    """
    官方 /drcom/login 的 JSONP 形态（GET，带接入身份字段）。
    这是门户前端 a41.js 真正在用的那条：返回 JSON 而不是 HTML，解析可靠，
    并且会带上 wlan_ac_name / wlan_ac_ip / wlan_vlan_id —— 少了这组字段，
    在宿舍/自接路由这一片接入上会被 AC 拒（本帐号只能在指定VLANID使用(4095.4095)），
    而在学校自己的无线 CUSTE 上则照常放行。
    返回 (ok, msg, extra)：ok 语义同 _login_drcom；extra 里带 ubind（绑定设备列表）等。
    """
    ac = ac or {}
    host = cfg["portal_host"]
    port = int(cfg.get("portal_port") or 80)
    q = {
        "callback": "dr1003",
        "DDDDD": account,
        "upass": cfg["password"],
        "0MKKey": "123456",
        "wlan_user_ip": ip or "",
        "wlan_user_ipv6": "",
        "wlan_user_mac": (mac or "").upper(),
        "wlan_ac_ip": ac.get("ac_ip") or cfg.get("wlan_ac_ip") or "",
        "wlan_ac_name": ac.get("ac_name") or cfg.get("wlan_ac_name") or "",
        "wlan_vlan_id": str(cfg.get("wlan_vlan_id") or ""),
        "account_suffix": cfg.get("suffix") or "",
        "data_format": "0",
        "login_method": "1",
        "jsVersion": "4.X",
    }
    url = "http://%s:%d/drcom/login?%s" % (host, port, urllib.parse.urlencode(q))
    referer = "http://%s/" % host
    try:
        raw = http_get(url, cfg["timeout"], referer=referer, source_ip=ip)
    except Exception as e:
        return False, "官方登录请求失败: %s" % e, {}
    txt = raw.decode("utf-8", "replace")
    extra = {}

    def _html_verdict(t):
        mk = re.search(r"Dr\.COMWebLoginID_(\d)\.htm", t)
        if mk and mk.group(1) == "3":
            return True, "登录成功(官方接口 HTML 页) (IP=%s MAC=%s)" % (ip, mac)
        m2 = re.search(r"msga='([^']*)'", t)
        v = m2.group(1).strip() if m2 else ""
        if "online" in v.lower() or "已经在线" in v or "已在线" in v:
            return True, "本机 IP 已在线，无需重登 (IP=%s)" % ip
        if v:
            return None, "官方: %s" % explain(v)
        return None, "官方接口未知返回 %s" % t[:120].replace("\n", " ")

    m = re.search(r"^\s*\w+\(([\s\S]*)\)\s*;?\s*$", txt.strip())
    if m:
        try:
            j = json.loads(m.group(1))
        except Exception:
            j = None
        if isinstance(j, dict):
            extra["ubind"] = parse_ubind(j.get("ubind"))
            extra["data"] = j
            msga = str(j.get("msga") or j.get("msg") or "")
            uid = str(j.get("uid") or "").strip()
            if str(j.get("result")) == "1":
                return True, "登录成功(官方 /drcom/login，带接入身份) (IP=%s MAC=%s)" % (ip, mac), extra
            if "online" in msga.lower() or "已经在线" in msga or "已在线" in msga:
                return True, "本机 IP 已在线，无需重登 (IP=%s)" % ip, extra
            if msga:
                return None, "官方: %s" % explain(msga), extra
            if uid:
                # 有 uid 但 result 不是 1、也没有失败原因 —— 交给上层按在线状态判定
                return None, "官方接口结果不明确（uid=%s）" % uid, extra
            return None, "官方接口返回无法判定", extra
        # 不是 JSONP：可能又是 HTML 结果页
    ok, msg = _html_verdict(txt)
    return ok, msg, extra


def _login_drcom(cfg, ip, mac, account, ac=None):
    """
    经典 Dr.COM 表单登录：POST 到网页服务器端口(portal_port)的 /drcom/login。
    字段名是 DDDD / upass / 0MKKey（不是 user_account / user_password）。
    同样带上接入身份字段（官方表单也带）。
    返回 (status, msg)：
      True  = 明确成功（成功页 / clientip online）
      False = 请求级失败（网络错误等）
      None  = 结果不明确（交给上层用 is_online 确认）
    """
    ac = ac or {}
    fields = {
        "DDDDD": account,
        "upass": cfg["password"],
        "0MKKey": 123456,
        "R1": "0", "R2": "", "R3": "0", "R6": "0", "para": "00", "v6ip": "",
        "wlan_user_ip": ip or "",
        "wlan_user_mac": (mac or "").upper(),
        "wlan_ac_ip": ac.get("ac_ip") or cfg.get("wlan_ac_ip") or "",
        "wlan_ac_name": ac.get("ac_name") or cfg.get("wlan_ac_name") or "",
        "wlan_vlan_id": str(cfg.get("wlan_vlan_id") or ""),
        "account_suffix": cfg.get("suffix") or "",
    }
    body = urllib.parse.urlencode(fields)
    host = cfg["portal_host"]
    port = int(cfg.get("portal_port") or 80)
    url = "http://%s:%d/drcom/login" % (host, port)
    referer = "http://%s/" % host
    try:
        raw = http_post(url, body, cfg["timeout"], referer, source_ip=ip)
    except Exception as e:
        return False, "Dr.COM 登录请求失败: %s" % e
    try:
        html = raw.decode("gbk", "replace")
    except Exception:
        html = raw.decode("utf-8", "replace")

    # 0) 服务端也可能返回 JSONP（同一路径的另一种形态）
    mj = re.search(r"^\s*\w+\(([\s\S]*)\)\s*;?\s*$", html.strip())
    if mj:
        try:
            j = json.loads(mj.group(1))
        except Exception:
            j = None
        if isinstance(j, dict):
            msga = str(j.get("msga") or j.get("msg") or "")
            if str(j.get("result")) == "1":
                return True, "登录成功(Dr.COM 表单/JSON) (IP=%s MAC=%s)" % (ip, mac)
            if "online" in msga.lower() or "已经在线" in msga or "已在线" in msga:
                return True, "本机 IP 已在线，无需重登(Dr.COM) (IP=%s)" % ip
            if msga:
                return None, "Dr.COM: %s" % explain(msga)
    # 1) 成功页
    mk = re.search(r"Dr\.COMWebLoginID_(\d)\.htm", html)
    if mk and mk.group(1) == "3":
        return True, "登录成功(Dr.COM 表单) (IP=%s MAC=%s)" % (ip, mac)
    # 2) 本机 IP 已在线（AC 直接放行，不校验密码）
    msga = re.search(r"msga='([^']*)'", html)
    msg = (msga.group(1).strip() if msga else "")
    if "online" in msg.lower() or "已经在线" in msg or "已在线" in msg:
        return True, "本机 IP 已在线，无需重登(Dr.COM) (IP=%s)" % ip
    # 3) 其它情况交给上层 is_online 判定（包括 404 / 未知 msga）
    if msg:
        return None, "Dr.COM: %s" % explain(msg)
    return None, "Dr.COM: 未知返回 %s" % html[:120].replace("\n", " ")


def _login_jsonp(cfg, ip, mac, account):
    """
    较新系统的 JSONP 登录：GET /eportal/portal/login (auth_port)。
    字段 user_account / user_password；wlan_user_ip 必须转十进制整数。
    返回语义同 _login_drcom（True / False / None）。
    """
    host = cfg["portal_host"]
    port = int(cfg.get("auth_port") or 801)
    params = {
        "callback": "dr1003",
        "login_method": "1",
        "user_account": account,
        "user_password": cfg["password"],
        "wlan_user_ip": str(ip2int(ip)),
        "wlan_user_ipv6": "",
        "wlan_user_mac": (mac or "").upper(),
        "wlan_ac_ip": cfg.get("wlan_ac_ip") or "",
        "wlan_ac_name": cfg.get("wlan_ac_name") or "",
        "jsVersion": "4.1",
        "terminal_type": "1",
        "lang": "zh-cn",
        "v": str(random.randint(1000, 9999)),
    }
    url = "http://%s:%d/eportal/portal/login?%s" % (host, port, urllib.parse.urlencode(params))
    referer = "http://%s/a70.htm" % host
    try:
        raw = http_get(url, cfg["timeout"], referer=referer, source_ip=ip)
    except Exception as e:
        return False, "JSONP 登录请求失败: %s" % e
    try:
        body = raw.decode("utf-8", "replace")
    except Exception:
        body = raw.decode("gbk", "replace")

    m = re.search(r"(?:jsonpReturn|dr\d+)\(([\s\S]*)\)", body)
    if m:
        try:
            j = json.loads(m.group(1))
        except Exception:
            j = None
        if isinstance(j, dict):
            msg = j.get("msg") or ""
            if j.get("result") == 1 or j.get("ret_code") == 1 or "成功" in msg:
                return True, "登录成功(JSONP) (IP=%s MAC=%s)" % (ip, mac)
            # 重复认证 / 已在线 → 交给上层 is_online 判定
            if "Radius" in msg or "在线" in msg or "已经在线" in msg:
                return None, "JSONP: %s" % explain(msg)
            if msg:
                return None, "JSONP: %s" % explain(msg)
    # 没有可解析的 JSONP 或没有 msg → 交给上层 is_online 判定
    return None, "JSONP: 未知返回 %s" % body[:120].replace("\n", " ")


def do_login(cfg, endpoint=None):
    """
    登录（官方接口优先，三协议回退）。

    顺序（login_protocol='auto'，默认）：
      1. drcom_json —— 官方 /drcom/login 的 JSONP(GET)，带 wlan_ac_name 等接入身份字段。
         这是门户前端真正在用的那条，也是本校"能在自接路由/宿舍网口登录"的关键。
      2. jsonp      —— 新版 /eportal/portal/login。
      3. drcom      —— 经典 POST 表单 /drcom/login。
    可用 login_protocol 指定优先项（auto / drcom_json / jsonp / drcom），其余按默认顺序回退。
    任一协议让本机在线即视为成功，这样换学校/换接入也还能用。
    返回值 (ok, msg)：ok=True 登录成功 / False 失败。
    """
    if endpoint:
        ip, mac, name, warn = endpoint
    else:
        ip, mac, name, warn = resolve_endpoint(cfg)
    if warn:
        log("提示: %s" % warn)
    if not ip:
        return False, "无法确定上网网卡，登录中止"

    log("使用网卡: %s (%s) MAC=%s" % (name or "-", ip, mac or "-"))
    account = cfg["account"] + (cfg.get("suffix") or "")

    # 接入身份：只有未认证时 AC 才会拦我们的请求把地址吐出来，所以现场抓优先
    ac = {}
    try:
        ac = discover_ac(cfg, source_ip=ip)
    except Exception as e:
        log("抓接入设备身份失败（忽略）: %s" % e)
    if ac.get("ac_name"):
        log("接入设备: ac_name=%s ac_ip=%s（现场抓自 %s）"
            % (ac.get("ac_name"), ac.get("ac_ip") or "-", ac.get("from")))
        remember_ac(cfg, ac)
    else:
        known = cfg.get("wlan_ac_name") or cfg.get("last_ac_name") or ""
        if known:
            ac = {"ac_name": known,
                  "ac_ip": cfg.get("wlan_ac_ip") or cfg.get("last_ac_ip") or ""}
        log("未能现场抓取接入设备名（本机已在线时属正常），改用已知值: %s" % (known or "（空）"))

    preferred = (cfg.get("login_protocol") or "auto").lower()
    order = {
        "drcom": ["drcom", "drcom_json", "jsonp"],
        "drcom_json": ["drcom_json", "jsonp", "drcom"],
        "jsonp": ["jsonp", "drcom_json", "drcom"],
    }.get(preferred, ["drcom_json", "jsonp", "drcom"])

    tried = []
    for proto in order:
        if proto == "drcom_json":
            ok, msg, extra = _login_drcom_json(cfg, ip, mac, account, ac)
            if extra.get("ubind"):
                log("账号绑定的设备: %s"
                    % ", ".join(x["mac"] for x in extra["ubind"]))
        elif proto == "jsonp":
            ok, msg = _login_jsonp(cfg, ip, mac, account)
        else:
            ok, msg = _login_drcom(cfg, ip, mac, account, ac)
        tried.append((proto, msg))
        log("尝试 %s 登录: %s" % (proto, msg))
        if ok is True:
            return True, msg
        if ok is None:
            # 该协议结果不明确，用"本机是否真的在线"来判定
            o, _ = is_online(cfg, source_ip=ip)
            if o:
                return True, "登录成功(%s) (IP=%s MAC=%s)" % (proto, ip, mac)

    # 三种协议都试过仍不明确 → 最后再确认一次在线状态
    o, info = is_online(cfg, source_ip=ip)
    if o:
        return True, "登录成功 (IP=%s MAC=%s)" % (ip, mac)
    errs = "；".join("%s: %s" % (p, m) for p, m in tried if m)
    return False, "登录失败（已依次尝试 %s）: %s" % ("/".join(order), errs or "未知")


def tail_log(n=40):
    try:
        with open(LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
            return f.readlines()[-n:]
    except Exception:
        return []


def write_report(cfg, reason="", min_interval=300):
    """
    把当前网络状况写成一份可以直接发出去的诊断报告。
    出问题时把 core\\诊断报告.txt 发出来，就不用靠回忆描述现场了。
    """
    path = os.path.join(BASE_DIR, "诊断报告.txt")
    if min_interval:
        try:
            if os.path.exists(path) and time.time() - os.path.getmtime(path) < min_interval:
                return path
        except Exception:
            pass

    L = ["========== 校园网自动登录 · 诊断报告 ==========",
         "生成时间: %s" % time.strftime("%Y-%m-%d %H:%M:%S")]
    if reason:
        L.append("触发原因: %s" % reason)
    L.append("")

    L.append("--- 1. 本机所有网卡 ---")
    adapters = list_adapters()
    if not adapters:
        L.append("  (没检测到任何带 IPv4 的网卡)")
    for a in adapters:
        d = (a["desc"] + " " + a["name"]).lower()
        if any(k in d for k in VIRTUAL_HINTS):
            tag = "虚拟网卡"
        elif any(k in d for k in SHARED_HINTS):
            tag = "手机共享"
        else:
            tag = "普通网卡"
        try:
            reach = "能连认证服务器" if can_reach(
                a["ip"], cfg["portal_host"], cfg.get("portal_port", 80), 3) else "连不上"
        except Exception:
            reach = "测试失败"
        L.append("  IP=%-16s MAC=%-14s [%s] %s" % (a["ip"], a["mac"] or "-", tag, reach))
        L.append("      描述: %s" % (a["desc"] or a["name"]))
    L.append("")

    L.append("--- 2. 脚本选中的网卡 ---")
    ip, mac, name, warn = resolve_endpoint(cfg)
    L.append("  名称: %s" % (name or "-"))
    L.append("  IP  : %s" % (ip or "-"))
    L.append("  MAC : %s" % (mac or "-"))
    if warn:
        L.append("  警告: %s" % warn.replace("\n", " ").strip())
    L.append("")

    L.append("--- 3. 认证状态 ---")
    if ip:
        ok, info = is_online(cfg, source_ip=ip)
        L.append("  %s" % ("在线，账号 %s" % info if ok else info))
    else:
        L.append("  跳过（没有可用网卡）")
    L.append("")

    L.append("--- 3b. 该账号的在线会话 ---")
    sip = ip or get_local_ip(cfg["portal_host"])
    smac = mac
    if not smac and sip:
        smac = (cfg.get("mac") or get_mac_by_ip(sip) or "").upper()
    if sip:
        sessions, smsg = query_sessions(cfg, ip=sip, mac=smac, source_ip=sip)
        if sessions is None:
            L.append("  查询失败: %s" % smsg)
        elif not sessions:
            L.append("  没有在线会话（%s）" % smsg)
        else:
            L.append("  共 %d 个会话在线：" % len(sessions))
            L.append("  （字段含义：online_ip=会话源IP  online_mac=会话源MAC  "
                     "time_long=已在线秒数  is_perceive=无感知  is_bind_mac=已绑定MAC）")
            for s in sessions:
                try:
                    mins = int(s.get("time_long") or 0) // 60
                except ValueError:
                    mins = 0
                try:
                    up = int(s.get("uplink_bytes") or 0)
                    down = int(s.get("downlink_bytes") or 0)
                except ValueError:
                    up = down = 0
                mine = "是" if is_own_session(s, sip, smac) else "否"
                L.append("    IP=%-16s MAC=%-14s 上线=%s 已在线=%d分钟 上行=%dB 下行=%dB "
                         "无感知=%s 绑定MAC=%s 本机=%s" % (
                             s.get("online_ip", "-"), s.get("online_mac", "-"),
                             s.get("online_time", "-"), mins, up, down,
                             s.get("is_perceive", "-"), s.get("is_bind_mac", "-"), mine))
            L.append("  → 标着【本机=是】的那条就是你当前的上网会话。")
            L.append("  → 如果没有【本机=是】，说明本机没登上，账号被别的设备占着；")
            L.append("     这时登录会被 AC 以'重复认证'拒绝（报 Radius 错误）。")
    else:
        L.append("  跳过（无法确定发包网卡）")
    L.append("")

    L.append("--- 4. 配置（密码已隐藏）---")
    for k in ("portal_host", "portal_port", "auth_port", "account", "suffix",
              "check_interval", "timeout"):
        L.append("  %s = %r" % (k, cfg.get(k)))
    L.append("  password = %s" % ("*" * len(str(cfg.get("password", "")))))
    L.append("")

    L.append("--- 5. 最近日志 ---")
    for line in tail_log(30):
        L.append("  " + line.rstrip())
    L.append("")
    L.append("========== 报告结束 ==========")

    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(L) + "\n")
        log("已生成诊断报告: %s" % path)
    except Exception as e:
        log("写诊断报告失败: %s" % e)
    return path


_last_state = None
_last_state_log = 0.0


def log_state(state, full_msg, brief_msg, interval=1800):
    """
    状态变化时记录完整信息；状态不变则每隔 interval 秒只记一行简报。
    守护模式每 30 秒跑一次，不加节流的话一晚上能把日志刷爆。
    """
    global _last_state, _last_state_log
    now = time.time()
    if state != _last_state:
        log(full_msg)
        _last_state = state
        _last_state_log = now
    elif now - _last_state_log >= interval:
        log(brief_msg)
        _last_state_log = now


def run_once(cfg, force=False, report=True):
    ep = resolve_endpoint(cfg)
    ip, mac, name, warn = ep

    if not ip:
        log_state("blocked", warn,
                  "仍在等待可用网卡（还在用手机共享上网？），继续等待",
                  interval=1800)
        if report:
            write_report(cfg, "没有可用于校园网认证的网卡")
        return False

    if warn:
        log_state("fallback", "提示: %s" % warn, "仍在使用默认路由（结果可能不准）")

    ok, info = is_online(cfg, source_ip=ip)
    if ok is None:
        log_state("unreachable", "状态检测: %s" % info,
                  "仍连不上认证服务器，继续等待", interval=900)
        if report:
            write_report(cfg, "无法连接认证服务器")
        return False

    if ok and not force:
        log_state("online", "已在线，账号 %s，无需登录" % info,
                  "仍在线（账号 %s）" % info, interval=3600)
        return True

    log_state("login", "检测到掉线，尝试登录账号 %s ..." % cfg["account"],
              "仍未登录成功，继续重试", interval=1800)
    success, msg = do_login(cfg, ep)
    log(msg)

    # do_login 在「本机已在线」时会返回 True（msg 含『已在线』），这里统一处理
    if success:
        return True

    # 登录失败：查一下在线会话，帮忙判断是不是"账号被别的设备占着"
    if report:
        sessions, smsg = query_sessions(cfg, ip=ip, mac=mac, source_ip=ip)
        if sessions:
            mine = [s for s in sessions if is_own_session(s, ip, mac)]
            others = [s for s in sessions if not is_own_session(s, ip, mac)]
            if mine:
                s = mine[0]
                try:
                    mins = int(s.get("time_long") or 0) // 60
                except ValueError:
                    mins = 0
                log("注意：本机 (%s / %s) 其实已经在线了，已在线 %d 分钟。" % (
                    s.get("online_ip"), s.get("online_mac"), mins))
                log("      登录接口回的『已在线』和这里一致，不影响上网，无需处理。")
                return True
            if others:
                log("该账号有 %d 个在线会话，但都不是本机：" % len(others))
                for s in others:
                    try:
                        mins = int(s.get("time_long") or 0) // 60
                    except ValueError:
                        mins = 0
                    log("   - IP=%-15s MAC=%-14s 已在线 %d 分钟" % (
                        s.get("online_ip", "-"), s.get("online_mac", "-"), mins))
                log("   → 这些会话占着账号，AC 不允许重复认证。")
                log("     可在状态面板的「在线会话」里把它们踢下线，再登录。")
        elif sessions == []:
            log("   在线会话查询：%s（账号当前没有会话，问题不在这里）" % smsg)
        write_report(cfg, "登录失败")

    return success


def verify(cfg, tries=3):
    """
    全流程验证：注销 -> 重新登录 -> 确认在线。会短暂断网。

    这是唯一能真正证明"掉线后能不能自动连上"的方法，
    所以登录会重试几次（校园网 AC 刚注销完有时要等一两秒才放行）。
    """
    log("=== 全流程验证开始（会短暂断网约 5 秒）===")
    ep = resolve_endpoint(cfg)
    ip, mac, name, warn = ep
    if warn:
        log("提示: %s" % warn)
    if not ip:
        log("没有可用网卡，验证中止")
        return False

    ok, info = is_online(cfg, source_ip=ip)
    log("验证前状态: %s" % ("在线 (%s)" % info if ok else info))
    was_online = bool(ok)

    if ok:
        s, m = do_logout(cfg, ep)
        log("注销: %s" % m)
        time.sleep(3)

    ok2, info2 = is_online(cfg, source_ip=ip)
    log("注销后状态: %s" % ("仍在线 (%s)" % info2 if ok2 else "已离线，符合预期"))

    # 关键：没下线就说明这个验证根本没成立。
    # 之前这里会一路走下去，最后因为"仍在线"就报验证通过 —— 那是假阳性。
    if ok2:
        log("=== 验证无法进行：注销没成功，会话还在 ===")
        log("    这不代表自动登录有问题，只是没能制造出'掉线'这个前提。")
        log("    这台 AC 不支持网页自助注销（返回 no webmode），多 AC 场景常见。")
        log("    注意：登录接口已经换成正确的 /drcom/login（经典 Dr.COM 表单协议），")
        log("    掉线后本机自己重登应该能用。想真实验证，最可靠的办法是：")
        log("      1) 拔掉网线（或禁用 WiFi）等 5~10 秒，让本机真正掉线；")
        log("      2) 重新插回网线，然后双击 1-立即登录.bat；")
        log("      3) 看它是否自动连上（能打开百度即成功）。")
        return None

    success = False
    for i in range(1, tries + 1):
        success, msg = do_login(cfg, ep)
        log("第 %d 次登录: %s" % (i, msg))
        if success:
            break
        time.sleep(3)

    time.sleep(2)
    ok3, info3 = is_online(cfg, source_ip=ip)
    log("登录后状态: %s" % ("在线 (%s)" % info3 if ok3 else info3))

    if ok3:
        log("=== 验证通过：掉线后能自动连上，可以放心用 ===")
        return True

    log("=== 验证失败：注销后没能自动登回来 ===")
    log("    补救：打开浏览器访问 http://%s/ 手动登录一次即可恢复上网。" % cfg["portal_host"])
    log("    然后把 core\\login.log 和 core\\诊断报告.txt 发出来。")
    write_report(cfg, "全流程验证失败", min_interval=0)
    return False


def _startup_dir():
    base = os.environ.get("APPDATA")
    if not base:
        base = os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Roaming")
    return os.path.join(base, r"Microsoft\Windows\Start Menu\Programs\Startup")


def install_autostart():
    """把静默启动脚本放进 Windows 启动文件夹（不需要管理员权限）"""
    d = _startup_dir()
    if not os.path.isdir(d):
        log("找不到启动文件夹: %s" % d)
        return False
    bat = os.path.join(BASE_DIR, "run_daemon.bat")
    if not os.path.isfile(bat):
        log("找不到 %s" % bat)
        return False
    content = ("' CampusNetAutoLogin - start campus net daemon silently\r\n"
               "Set ws = CreateObject(\"WScript.Shell\")\r\n"
               "ws.Run \"\"\"%s\"\"\", 0, False\r\n" % bat)
    target = os.path.join(d, STARTUP_NAME)
    try:
        with open(target, "w", encoding="gbk") as f:
            f.write(content)
    except Exception as e:
        log("写入启动项失败: %s" % e)
        return False
    log("已设置开机自动登录")
    log("启动项位置: %s" % target)
    log("以后每次开机登录 Windows，后台会自动检测并重连校园网")
    return True


def _kill_daemon():
    """结束守护进程。先核对 PID 确实是我们的 python 进程，避免 PID 复用误杀别人。"""
    if not os.path.isfile(PID_PATH):
        return False
    try:
        with open(PID_PATH) as f:
            pid = int(f.read().strip())
    except Exception:
        return False

    alive = False
    try:
        out = subprocess.run(["tasklist", "/fi", "PID eq %d" % pid, "/nh"],
                             capture_output=True, timeout=10, creationflags=0x08000000)
        alive = "python" in out.stdout.decode("gbk", "replace").lower()
    except Exception:
        alive = False

    if not alive:
        # PID 已经不属于我们的进程了，只清掉残留的 pid 文件
        try:
            os.remove(PID_PATH)
        except Exception:
            pass
        return False

    try:
        subprocess.run(["taskkill", "/f", "/pid", str(pid)],
                       capture_output=True, creationflags=0x08000000)
        os.remove(PID_PATH)
        return True
    except Exception:
        return False


def uninstall_autostart():
    """移除开机自启，并结束正在运行的守护进程"""
    target = os.path.join(_startup_dir(), STARTUP_NAME)
    removed = False
    if os.path.isfile(target):
        try:
            os.remove(target)
            removed = True
        except Exception as e:
            log("删除启动项失败: %s" % e)
    if _kill_daemon():
        log("已结束后台守护进程")
    if removed:
        log("已取消开机自动登录")
    else:
        log("没有找到开机自启项（可能本来就没设置）")
    return True


def daemon(cfg):
    interval = int(cfg.get("check_interval", 30))
    try:
        with open(PID_PATH, "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    log("守护模式启动，每 %d 秒检测一次" % interval)
    fail_streak = 0
    try:
        while True:
            try:
                ok = run_once(cfg)
                fail_streak = 0 if ok else fail_streak + 1
            except Exception as e:
                log("守护循环异常: %s" % e)
                fail_streak += 1
            # 一直失败时把间隔放缓，但最多 2 分钟，
            # 保证网线插上后能较快自动连上
            time.sleep(interval if fail_streak < 5 else min(interval * 4, 120))
    finally:
        try:
            os.remove(PID_PATH)
        except Exception:
            pass


def main():
    fix_console_encoding()
    cfg = load_config()
    args = sys.argv[1:]

    # 换 MAC 是独立模块（macchanger.py），这里只做转发，方便统一入口：
    #   campus_login.py --remac         -> 随机换 MAC + 重新登录
    #   campus_login.py --restore-mac   -> 还原网卡出厂 MAC
    # 必须放在账号密码检查之前 —— 换 MAC 本身不需要凭据，只有随后的登录才需要。
    if "--remac" in args:
        import macchanger
        rest = [a for a in args if a != "--remac"]
        return macchanger.main(["--random", "--login"] + rest)
    if "--restore-mac" in args:
        import macchanger
        rest = [a for a in args if a != "--restore-mac"]
        return macchanger.main(["--restore"] + rest)

    if not str(cfg.get("account") or "").strip() or not str(cfg.get("password") or ""):
        log("尚未填写账号密码，无法登录。")
        log("请编辑 %s，填入 account 与 password 后重跑。" % CONFIG_PATH)
        return 2
    if "--install-autostart" in args:
        return 0 if install_autostart() else 1
    if "--uninstall-autostart" in args:
        return 0 if uninstall_autostart() else 1
    if "--status" in args:
        ip = resolve_endpoint(cfg)[0]
        ok, info = is_online(cfg, source_ip=ip)
        log("状态: %s" % ("在线 (%s)" % info if ok else info))
        return 0
    if "--daemon" in args:
        daemon(cfg)
        return 0
    if "--test" in args:
        r = verify(cfg)
        # None = 注销没成功，验证没做成（不是失败，是没法测）
        return 0 if r is True else (2 if r is None else 1)
    if "--diag" in args:
        log("=== 网络诊断 ===")
        ip, mac, name, warn = resolve_endpoint(cfg, verbose=True)
        log("最终选用: %s | %s | %s" % (name or "-", ip or "-", mac or "-"))
        if warn:
            log("警告: %s" % warn)
        ok, info = is_online(cfg, source_ip=ip)
        log("认证状态: %s" % ("在线 (%s)" % info if ok else info))

        sip = ip or get_local_ip(cfg["portal_host"])
        smac = mac or (cfg.get("mac") or (get_mac_by_ip(sip) if sip else "") or "").upper()
        if sip:
            sessions, smsg = query_sessions(cfg, ip=sip, mac=smac, source_ip=sip)
            if sessions:
                log("该账号当前有 %d 个在线会话:" % len(sessions))
                for s in sessions:
                    try:
                        mins = int(s.get("time_long") or 0) // 60
                    except ValueError:
                        mins = 0
                    log("   IP=%-15s MAC=%-14s 已在线 %d 分钟  本机=%s" % (
                        s.get("online_ip", "-"), s.get("online_mac", "-"), mins,
                        "是" if is_own_session(s, sip, smac) else "否"))
                if any(is_own_session(s, sip, smac) for s in sessions):
                    log("   → 标着【本机=是】的那条就是你这台机器，说明已经在线、能上网。")
                else:
                    log("   → 没有【本机=是】的会话，说明本机没登上，账号被别的设备占着。")
            else:
                log("在线会话: %s" % smsg)

        write_report(cfg, "手动诊断", min_interval=0)
        return 0
    ok = run_once(cfg, force=("--force" in args))
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("已退出")
