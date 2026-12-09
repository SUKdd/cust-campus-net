# -*- coding: utf-8 -*-
"""
macchanger.py —— 一键更换本机网卡 MAC（Windows）

【为什么要它】
    校园网对"一个账号下的设备数"有限制，超了就把你限速/断网几分钟。
    电脑开热点给手机时，AC 那边看到的上网设备就多了一台，容易触发这个限制。
    换一张"新网卡"（改 MAC）能让 AC 把电脑当成一台新设备，重新认证、重新计数。

【怎么改的】
    Windows 允许网卡驱动用一个注册表值覆盖硬件 MAC：
        HKLM\\SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e972-...}\\<NNNN>\\NetworkAddress
    写入 12 位十六进制（不带分隔符）后，禁用再启用一次网卡即可生效。
    这个改动是持久的（重启电脑仍然有效），所以另存了一份原始状态在 mac_backup.json，
    随时可以用 --restore 还原成硬件原始 MAC。

【注意】
    · 必须管理员权限：不是管理员时脚本会自动请求提权（UAC 弹窗点"是"）。
    · 自动跳过 VMware / Hyper-V / 手机 USB 共享等虚拟网卡，只改物理网卡。
    · 默认只随机后三个字节、保留原厂 OUI —— 在 AC 眼里仍像一张正常的厂商网卡。
    · 换 MAC 会让网卡重新初始化，网线会短暂断开；如果开着移动热点，手机也会掉一下。

【用法】
    python macchanger.py                        # 随机换 MAC + 自动重新登录（默认）
    python macchanger.py --list                 # 只列网卡和 MAC，不改任何东西
    python macchanger.py --set 02-11-22-33-44-55
    python macchanger.py --restore              # 还原硬件原始 MAC
    python macchanger.py --index 2              # 指定第 2 张网卡
    python macchanger.py --adapter 以太网        # 按连接名/描述指定网卡
    python macchanger.py --full-random          # 整体随机（连 OUI 一起换）
    python macchanger.py --no-restart           # 只写注册表，不重启网卡
    python macchanger.py --no-login             # 换完不登录
"""
import ctypes
import json
import os
import random
import re
import subprocess
import sys
import time
import winreg
from ctypes import wintypes

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BACKUP_PATH = os.path.join(BASE_DIR, "mac_backup.json")
sys.path.insert(0, BASE_DIR)

import campus_login as cl              # noqa: E402  复用日志 / 网卡识别 / 登录

CREATE_NO_WINDOW = 0x08000000
WOW64 = winreg.KEY_WOW64_64KEY

# 网络适配器类 GUID
CLASS_GUID = "{4d36e972-e325-11ce-bfc1-08002be10318}"
CLASS_KEY = r"SYSTEM\CurrentControlSet\Control\Class" + "\\" + CLASS_GUID
NET_KEY = r"SYSTEM\CurrentControlSet\Control\Network" + "\\" + CLASS_GUID
VALUE_NAME = "NetworkAddress"

FALLBACK_MAC = "001122334455"

# campus_login 里那套 VIRTUAL_HINTS 是给"判断哪张网卡能上网"用的，
# 改 MAC 还要再狠一点：下面这些是"有设备节点、但根本没有硬件 MAC"的假网卡，
# 改了毫无意义，而且它们的驱动键编号往往还很靠前，不排除掉会误选。
EXTRA_VIRTUAL_HINTS = [
    "wan miniport",          # SSTP / IKEv2 / L2TP / PPTP / PPPOE / IP / IPv6 / Network Monitor
    "kernel debug",          # Microsoft Kernel Debug Network Adapter
    "wi-fi direct",          # Microsoft Wi-Fi Direct Virtual Adapter（热点/直连用的）
    "teredo", "isatap",
]
FAKE_COMPONENT_IDS = ("ms_wanminiport",)


def log(msg):
    cl.log(msg)


# ================================================================ MAC 工具

def _norm_mac(mac):
    """AA-BB-CC-DD-EE-FF / AA:BB:.. / AABBCCDDEEFF -> 'AABBCCDDEEFF'；不合法返回 ''"""
    s = re.sub(r"[^0-9A-Fa-f]", "", str(mac or ""))
    return s.upper() if len(s) == 12 else ""


def _fmt_mac(mac):
    """'AABBCCDDEEFF' -> 'AA-BB-CC-DD-EE-FF'（Windows 的显示习惯）"""
    m = _norm_mac(mac)
    if not m:
        return str(mac or "-")
    return "-".join(m[i:i + 2] for i in range(0, 12, 2))


def gen_mac(cur, full_random=False):
    """
    生成一个新 MAC。

    默认保留前三字节 OUI，只随机后三字节 —— 这样在 AC 眼里仍然是"某厂商的正常网卡"，
    比整体随机（第一字节本地管理位为 1）更不容易被当成手机私有地址一类的异常 MAC。
    full_random=True 时整体随机，但保证单播位为 0、本地管理位为 1。
    """
    cur = _norm_mac(cur) or FALLBACK_MAC
    for _ in range(64):
        if full_random:
            first = (random.randint(0, 255) & 0xFE) | 0x02
            mac = "%02X%02X%02X%02X%02X%02X" % (
                first, random.randint(0, 255), random.randint(0, 255),
                random.randint(0, 255), random.randint(0, 255), random.randint(0, 255))
        else:
            mac = cur[:6] + "%06X" % random.randint(0, 0xFFFFFF)
        if mac != cur and mac not in ("000000000000", "FFFFFFFFFFFF"):
            return mac
    return cur[:6] + "%06X" % random.randint(0, 0xFFFFFF)


# ================================================================ 注册表

def _read_val(key_path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0,
                            winreg.KEY_READ | WOW64) as k:
            v = winreg.QueryValueEx(k, name)[0]
        if isinstance(v, (list, tuple)):
            v = v[0] if v else ""
        return str(v)
    except OSError:
        return ""


def _conn_name(guid):
    """由 NetCfgInstanceId 反查"网络连接"里的名字（就是 ipconfig / netsh 用的那个名字）"""
    if not guid:
        return ""
    return _read_val("%s\\%s\\Connection" % (NET_KEY, guid), "Name")


def _reg_drivers():
    """枚举 HKLM\\...\\Class\\{网卡类}\\NNNN 下所有网卡驱动键"""
    out = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASS_KEY, 0,
                            winreg.KEY_READ | WOW64) as k:
            i = 0
            while True:
                try:
                    sub_name = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                if not re.match(r"^\d{4}$", sub_name):
                    continue
                sub = CLASS_KEY + "\\" + sub_name
                d = {"_key": sub, "_reg_name": sub_name}
                for v in ("DriverDesc", "NetCfgInstanceId", "NetworkAddress",
                          "PermanentAddress", "ComponentId", "Service"):
                    d[v] = _read_val(sub, v)
                out.append(d)
    except OSError:
        pass
    return out


def _write_mac(key_path, mac):
    """把 NetworkAddress 写进驱动键。返回 (ok, msg)"""
    mac = _norm_mac(mac)
    if not mac:
        return False, "MAC 格式不合法"
    try:
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, key_path, 0,
                                winreg.KEY_SET_VALUE | WOW64) as k:
            winreg.SetValueEx(k, VALUE_NAME, 0, winreg.REG_SZ, mac)
        return True, "已写入"
    except PermissionError:
        return False, "没有权限写注册表（需要管理员）"
    except OSError as e:
        return False, "写注册表失败: %s" % e


def _delete_mac(key_path):
    """删掉 NetworkAddress（等价于还原硬件 MAC）。返回 (ok, msg)"""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0,
                            winreg.KEY_SET_VALUE | WOW64) as k:
            winreg.DeleteValue(k, VALUE_NAME)
        return True, "已删除 NetworkAddress 覆盖值"
    except FileNotFoundError:
        return True, "本来就没有 NetworkAddress 覆盖值，无需处理"
    except PermissionError:
        return False, "没有权限改注册表（需要管理员）"
    except OSError as e:
        return False, "删除注册表值失败: %s" % e


# ================================================================ ipconfig 解析

def _parse_ipconfig():
    """解析 ipconfig /all，返回 {连接名小写: {name, ip, mac, desc, disconnected}}（含未插网线的）"""
    try:
        out = subprocess.run(["ipconfig", "/all"], capture_output=True, timeout=15,
                             creationflags=CREATE_NO_WINDOW)
        text = out.stdout.decode("gbk", "replace")
    except Exception:
        return {}
    res = {}
    for block in re.split(r"(?m)^(?=\S)", text):
        if not block.strip():
            continue
        lines = [l for l in block.splitlines() if l.strip()]
        if not lines:
            continue
        m_name = re.match(r".*?(?:适配器|adapter)\s+(.+?)\s*[:：]$", lines[0].strip(), re.I)
        if not m_name:
            continue
        name = m_name.group(1).strip()
        m_ip = re.search(r"IPv4[^:：]*[:：]\s*([0-9]{1,3}(?:\.[0-9]{1,3}){3})", block)
        m_mac = re.search(r"(?:物理地址|Physical Address)[^:：]*[:：]\s*([0-9A-Fa-f\-:]{17})", block)
        m_desc = re.search(r"(?:描述|Description)[^:：]*[:：]\s*(.+)", block)
        low = block.lower()
        res[name.lower()] = {
            "name": name,
            "ip": m_ip.group(1) if m_ip else "",
            "mac": _norm_mac(m_mac.group(1)) if m_mac else "",
            "desc": m_desc.group(1).strip() if m_desc else "",
            "disconnected": ("媒体已断开" in block) or ("media disconnected" in low),
        }
    return res


# ================================================================ 网卡枚举与选择

def list_targets():
    """列出所有网卡（含未插网线的），标注能否改 MAC、是否是虚拟网卡"""
    ipmap = _parse_ipconfig()
    present = _present_driver_keys()      # None = SetupAPI 不可用，那就不过滤
    out = []
    for drv in _reg_drivers():
        guid = drv.get("NetCfgInstanceId") or ""
        conn = _conn_name(guid)
        if not guid or not conn:
            continue
        if present is not None and drv["_reg_name"].upper() not in present:
            # 设备本身已经不在机器上了（插过的手机、拆掉的网卡留下的注册表残项）
            continue
        info = ipmap.get(conn.lower()) or {}
        desc = drv.get("DriverDesc") or info.get("desc") or conn
        blob = (desc + " " + conn).lower()
        comp = (drv.get("ComponentId") or "").lower()
        override = _norm_mac(drv.get(VALUE_NAME))

        virtual = (any(k in blob for k in cl.VIRTUAL_HINTS)
                   or any(k in blob for k in EXTRA_VIRTUAL_HINTS)
                   or comp in FAKE_COMPONENT_IDS)
        shared = any(k in blob for k in cl.SHARED_HINTS)

        hw = _norm_mac(drv.get("PermanentAddress"))
        if not hw and not override:
            # 从没被 NetworkAddress 覆盖过，那 ipconfig 报的就是硬件 MAC
            hw = info.get("mac") or ""

        out.append({
            "key": drv["_key"],
            "reg_name": drv["_reg_name"],
            "guid": guid,
            "conn": conn,
            "desc": desc,
            "ip": info.get("ip") or "",
            "mac": info.get("mac") or "",
            "disconnected": bool(info.get("disconnected")),
            "virtual": virtual,
            "shared": shared,
            "override": override,
            "hardware_mac": hw,
            "usable": (not virtual) and (not shared),
        })
    out.sort(key=lambda x: (not x["usable"], x["conn"]))
    return out


def pick_target(cfg, index=None, name=None):
    """挑一张要改的网卡。返回 (target, warn)；target 为 None 表示没找到。"""
    targets = [t for t in list_targets() if t["usable"]]
    if not targets:
        return None, "没有找到可改 MAC 的物理网卡"

    if index:
        if 1 <= index <= len(targets):
            return targets[index - 1], None
        return None, "序号超出范围（可选项 1~%d）" % len(targets)

    if name:
        key = name.strip().lower()
        for t in targets:
            if key == t["conn"].lower() or key == t["reg_name"].lower() or key in t["desc"].lower():
                return t, None
        return None, "没有匹配 %r 的网卡（用 --list 看有哪些）" % name

    # 自动：优先选"能连到认证服务器"的那张，其次选有 IP 的，最后选第一张
    host, port = cfg.get("portal_host"), int(cfg.get("portal_port") or 80)
    for t in targets:
        if t["ip"] and not t["ip"].startswith("169.254.") and cl.can_reach(t["ip"], host, port, 3):
            return t, None
    for t in targets:
        if t["ip"] and not t["ip"].startswith("169.254."):
            return t, None
    return targets[0], "该网卡当前没有 IP（网线没插或还没拿到地址），仍按它处理"


def _current_mac_of(conn):
    return (_parse_ipconfig().get(conn.lower()) or {}).get("mac", "")


# ================================================================ 重启网卡

# --- SetupAPI：直接操作设备节点，不需要外部命令，也不受系统语言影响 ---
_setupapi = None
try:
    _setupapi = ctypes.WinDLL("setupapi.dll", use_last_error=True)
except Exception:
    _setupapi = None

DIGCF_PRESENT = 0x02
DIF_PROPERTYCHANGE = 0x12
DICS_ENABLE = 0x01
DICS_DISABLE = 0x02
DICS_PROPCHANGE = 0x03
DICS_FLAG_GLOBAL = 0x01
SPDRP_DRIVER = 0x09


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


class _SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("ClassGuid", _GUID),
                ("DevInst", wintypes.DWORD), ("Reserved", ctypes.c_void_p)]


class _SP_CLASSINSTALL_HEADER(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("InstallFunction", wintypes.DWORD)]


class _SP_PROPCHANGE_PARAMS(ctypes.Structure):
    _fields_ = [("ClassInstallHeader", _SP_CLASSINSTALL_HEADER),
                ("StateChange", wintypes.DWORD),
                ("Scope", wintypes.DWORD),
                ("HwProfile", wintypes.DWORD)]


_NET_CLASS_GUID = _GUID(0x4d36e972, 0xe325, 0x11ce,
                        (ctypes.c_ubyte * 8)(0xbf, 0xc1, 0x08, 0x00, 0x2b, 0xe1, 0x03, 0x18))

if _setupapi is not None:
    _setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(_GUID), wintypes.LPCWSTR,
                                               wintypes.HWND, wintypes.DWORD]
    _setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    _setupapi.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, wintypes.DWORD,
                                                ctypes.POINTER(_SP_DEVINFO_DATA)]
    _setupapi.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
    _setupapi.SetupDiGetDeviceRegistryPropertyW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_SP_DEVINFO_DATA), wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD)]
    _setupapi.SetupDiGetDeviceRegistryPropertyW.restype = wintypes.BOOL
    _setupapi.SetupDiSetClassInstallParamsW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_SP_DEVINFO_DATA), ctypes.c_void_p, wintypes.DWORD]
    _setupapi.SetupDiSetClassInstallParamsW.restype = wintypes.BOOL
    _setupapi.SetupDiChangeState.argtypes = [ctypes.c_void_p, ctypes.POINTER(_SP_DEVINFO_DATA)]
    _setupapi.SetupDiChangeState.restype = wintypes.BOOL
    _setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    _setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL


def _present_driver_keys():
    """
    用 SetupAPI 列出"此刻真实存在"的网卡驱动键名（形如 {'0000','0011',...}）。

    为什么要它：注册表 \\Class\\{网卡类}\\NNNN 里会长期保留已经拔掉的设备残项
    （插过的手机 USB 网卡、换掉的网卡……），这些残项照样有连接名，
    照单全收会让列表里冒出一堆"以太网 4/5/6"之类的幽灵，还可能在选网卡时选错。
    DIGCF_PRESENT 只返回当前存在的设备，正好用来过滤。
    返回 None 表示 SetupAPI 不可用（那就不过滤，宁可多列也不漏）。
    """
    if _setupapi is None:
        return None
    h = _setupapi.SetupDiGetClassDevsW(ctypes.byref(_NET_CLASS_GUID), None, None, DIGCF_PRESENT)
    invalid = ctypes.c_void_p(-1).value
    if not h or h == invalid:
        return None
    keys = set()
    try:
        i = 0
        while True:
            did = _SP_DEVINFO_DATA()
            did.cbSize = ctypes.sizeof(_SP_DEVINFO_DATA)
            if not _setupapi.SetupDiEnumDeviceInfo(h, i, ctypes.byref(did)):
                break
            i += 1
            buf = ctypes.create_unicode_buffer(512)
            need = wintypes.DWORD(0)
            if _setupapi.SetupDiGetDeviceRegistryPropertyW(
                    h, ctypes.byref(did), SPDRP_DRIVER, None,
                    ctypes.cast(buf, ctypes.c_void_p), ctypes.sizeof(buf), ctypes.byref(need)):
                if buf.value:
                    keys.add(buf.value.split("\\")[-1].upper())
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(h)
    return keys


def _setupapi_change(reg_name, state_change):
    """
    用 SetupAPI 对指定网卡做 启用/禁用/属性重启。
    reg_name 是驱动键名（形如 '0001'），正好等于设备注册表属性 SPDRP_DRIVER 的后缀。
    """
    if _setupapi is None:
        return False, "setupapi 不可用"
    h = _setupapi.SetupDiGetClassDevsW(ctypes.byref(_NET_CLASS_GUID), None, None, DIGCF_PRESENT)
    invalid = ctypes.c_void_p(-1).value
    if not h or h == invalid:
        return False, "SetupDiGetClassDevs 失败"
    try:
        i = 0
        while True:
            did = _SP_DEVINFO_DATA()
            did.cbSize = ctypes.sizeof(_SP_DEVINFO_DATA)
            if not _setupapi.SetupDiEnumDeviceInfo(h, i, ctypes.byref(did)):
                break
            i += 1
            buf = ctypes.create_unicode_buffer(512)
            need = wintypes.DWORD(0)
            ok = _setupapi.SetupDiGetDeviceRegistryPropertyW(
                h, ctypes.byref(did), SPDRP_DRIVER, None,
                ctypes.cast(buf, ctypes.c_void_p), ctypes.sizeof(buf), ctypes.byref(need))
            if not ok or not buf.value:
                continue
            if buf.value.split("\\")[-1].upper() != reg_name.upper():
                continue

            params = _SP_PROPCHANGE_PARAMS()
            params.ClassInstallHeader.cbSize = ctypes.sizeof(_SP_CLASSINSTALL_HEADER)
            params.ClassInstallHeader.InstallFunction = DIF_PROPERTYCHANGE
            params.StateChange = state_change
            params.Scope = DICS_FLAG_GLOBAL
            params.HwProfile = 0
            if not _setupapi.SetupDiSetClassInstallParamsW(
                    h, ctypes.byref(did), ctypes.byref(params), ctypes.sizeof(params)):
                return False, "SetupDiSetClassInstallParams 失败(err=%d)" % ctypes.get_last_error()
            if not _setupapi.SetupDiChangeState(h, ctypes.byref(did)):
                return False, "SetupDiChangeState 失败(err=%d)" % ctypes.get_last_error()
            return True, "SetupAPI 生效"
        return False, "没在设备列表里找到 %s" % reg_name
    finally:
        _setupapi.SetupDiDestroyDeviceInfoList(h)


def _netsh_change(conn, state):
    try:
        p = subprocess.run(["netsh", "interface", "set", "interface",
                            "name=%s" % conn, "admin=%s" % state],
                           capture_output=True, timeout=40, creationflags=CREATE_NO_WINDOW)
    except Exception as e:
        return False, str(e)
    raw = (p.stdout or b"") + (p.stderr or b"")
    txt = raw.decode("gbk", "replace").strip()
    low = txt.lower()
    if p.returncode == 0 and "错误" not in txt and "error" not in low and "失败" not in txt:
        return True, "netsh %s 成功" % state
    last = txt.splitlines()[-1] if txt else ("返回码 %d" % p.returncode)
    return False, last


def restart_adapter(conn, reg_name):
    """
    让新 MAC 生效：先试 SetupAPI 的"属性重启"（最平滑，不断链路），
    不行再退回"禁用 -> 启用"。返回 (ok, msg)
    """
    if reg_name:
        ok, msg = _setupapi_change(reg_name, DICS_PROPCHANGE)
        if ok:
            return True, "已重新初始化网卡（SetupAPI 属性重启）"
        first_err = msg
    else:
        first_err = "无驱动键名"

    log("属性重启没成功（%s），改用禁用再启用..." % first_err)
    ok, msg = _netsh_change(conn, "disabled")
    if not ok:
        ok2, msg2 = _setupapi_change(reg_name, DICS_DISABLE) if reg_name else (False, "")
        if not ok2:
            return False, "禁用网卡失败：netsh=%s / setupapi=%s" % (msg, msg2)
    time.sleep(2)
    ok, msg = _netsh_change(conn, "enabled")
    if not ok:
        ok2, msg2 = _setupapi_change(reg_name, DICS_ENABLE) if reg_name else (False, "")
        if not ok2:
            return False, "启用网卡失败：netsh=%s / setupapi=%s" % (msg, msg2)
    return True, "已禁用再启用网卡"


def wait_for_ip(conn, timeout=45):
    """等网卡重新拿到 IPv4（排除 169.254 自动私有地址）。返回 IP 或 ''"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        info = _parse_ipconfig().get(conn.lower()) or {}
        ip = info.get("ip") or ""
        if ip and not ip.startswith("169.254."):
            return ip
        time.sleep(2)
    return ""


# ================================================================ 备份

def _load_backup():
    try:
        with open(BACKUP_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_backup(data):
    try:
        with open(BACKUP_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        log("保存备份失败: %s" % e)


def _backup_once(target):
    """
    只在第一次换 MAC 时记录原始状态（保留"最初的样子"），
    之后每次换只更新 history，不动 old_network_address。
    """
    data = _load_backup()
    hist = data.get("history") or []
    cur = _current_mac_of(target["conn"]) or target["override"] or target["hardware_mac"]
    if cur and cur not in hist:
        hist.append(cur)
    if data.get("reg_key") == target["key"]:
        data["history"] = hist
        data["last_changed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        data["current_mac"] = cur
        _save_backup(data)
        return data
    data = {
        "reg_key": target["key"],
        "reg_name": target["reg_name"],
        "conn": target["conn"],
        "desc": target["desc"],
        "guid": target["guid"],
        "had_network_address": bool(target["override"]),
        "old_network_address": target["override"],
        "hardware_mac": target["hardware_mac"],
        "current_mac": cur,
        "history": hist,
        "first_changed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "last_changed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    _save_backup(data)
    return data


# ================================================================ 权限

def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(argv):
    """以管理员身份重新运行本脚本。返回 True 表示已发起提权（调用方应立刻退出）。"""
    script = os.path.abspath(__file__)
    # 带上 --elevated：新窗口跑完会停一下，不然 python.exe 一结束窗口就没了，
    # 用户根本看不到换 MAC 的结果（从 bat 走则无所谓，bat 自己有 pause）。
    cmd = subprocess.list2cmdline([script] + list(argv) + ["--elevated"])
    log("当前不是管理员，正在请求提权 —— 请在弹出的 UAC 窗口点『是』。")
    try:
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, cmd, BASE_DIR, 1)
    except Exception as e:
        log("请求管理员权限失败: %s" % e)
        return False
    if r > 32:
        log("已弹出授权窗口，新窗口里会继续换 MAC。")
        return True
    log("提权被取消（返回 %s），换 MAC 中止。" % r)
    return False


# ================================================================ 子命令

def cmd_list(cfg):
    targets = list_targets()
    usable = [t for t in targets if t["usable"]]
    log("=" * 62)
    log("网卡清单（换 MAC 只动「可改」的那些物理网卡）")
    log("=" * 62)

    if not usable:
        log("  没有找到可改 MAC 的物理网卡。")
    else:
        log("  序号  连接名            当前 MAC           状态")
        for i, t in enumerate(usable, 1):
            if t["override"]:
                state = "已改过(注册表=%s)" % _fmt_mac(t["override"])
            elif t["disconnected"]:
                state = "未插网线"
            elif t["ip"]:
                state = "有 IP %s" % t["ip"]
            else:
                state = "无 IP"
            log("   %-4d %-16s %-18s %s" % (i, t["conn"][:16], _fmt_mac(t["mac"]), state))
        log("")
        log("  硬件原始 MAC（网卡出厂值，永远不变）：")
        for i, t in enumerate(usable, 1):
            log("   %-4d %-16s %s" % (i, t["conn"][:16], _fmt_mac(t["hardware_mac"]) or "-"))
        picked, warn = pick_target(cfg)
        if picked:
            log("")
            names = [t["reg_name"] for t in usable]
            if picked["reg_name"] in names:
                log("  不指定的话，默认会改：第 %d 张【%s】"
                    % (names.index(picked["reg_name"]) + 1, picked["conn"]))
            if warn:
                log("  提示：%s" % warn)

    skipped = [t for t in targets if not t["usable"]]
    if skipped:
        log("")
        log("  已跳过的虚拟/共享网卡（改它们没有意义）：")
        for t in skipped:
            tag = "手机共享" if t["shared"] else "虚拟网卡"
            log("   - %-40s [%s]" % (t["conn"][:40], tag))

    bk = _load_backup()
    if bk:
        log("")
        log("  上次换 MAC 记录：")
        log("    网卡      : %s" % bk.get("conn", "-"))
        log("    当前 MAC  : %s" % _fmt_mac(bk.get("current_mac", "")))
        log("    原始 MAC  : %s" % _fmt_mac(bk.get("hardware_mac", "")))
        log("    最近一次  : %s" % bk.get("last_changed_at", "-"))
        log("    换过的 MAC: %s" % "、".join(_fmt_mac(m) for m in (bk.get("history") or [])[-6:]))
    log("=" * 62)
    return 0


def cmd_change(cfg, action, new_mac, index, adapter, argv):
    want_login = ("--login" in argv) or (action == "random" and "--no-login" not in argv)

    target, warn = pick_target(cfg, index=index, name=adapter)
    if not target:
        log("换 MAC 失败：%s" % warn)
        return 1
    if warn:
        log("提示: %s" % warn)

    cur = _current_mac_of(target["conn"]) or target["override"] or target["hardware_mac"]
    cur = _norm_mac(cur) or FALLBACK_MAC

    if action == "set":
        new = new_mac
        if _norm_mac(new) == cur:
            log("新 MAC 和当前一样（%s），换个别的吧。" % _fmt_mac(new))
            return 2
    else:
        new = gen_mac(cur, full_random=("--full-random" in argv))
        if new == cur:
            new = gen_mac(cur, full_random=True)

    backup = _backup_once(target)

    log("=" * 62)
    log("  网卡      : %s" % target["conn"])
    log("  描述      : %s" % target["desc"])
    log("  当前 MAC  : %s" % _fmt_mac(cur))
    log("  新   MAC  : %s" % _fmt_mac(new))
    if backup.get("hardware_mac"):
        log("  出厂 MAC  : %s（已记录，可随时还原）" % _fmt_mac(backup["hardware_mac"]))
    log("=" * 62)

    ok, msg = _write_mac(target["key"], new)
    log("写注册表 %s\\%s = %s → %s" % (target["reg_name"], VALUE_NAME, new, msg))
    if not ok:
        return 1

    if "--no-restart" in argv:
        log("按参数要求跳过网卡重启；新 MAC 会在网卡下次启用时生效。")
        return 0

    log("正在重启网卡让新 MAC 生效（会短暂断网，约 5~20 秒）...")
    if target["conn"]:
        log("提示：如果你正开着移动热点给手机用，手机会跟着掉一下，稍后自动恢复。")
    ok, msg = restart_adapter(target["conn"], target["reg_name"])
    log(msg)
    if not ok:
        log("网卡重启失败。可以手动在「控制面板 → 网络连接」里把【%s】禁用再启用一次。" % target["conn"])
        log("想还原：双击 8-恢复原MAC.bat。")
        return 1

    ip = wait_for_ip(target["conn"])
    if ip:
        log("网卡已恢复，当前 IP: %s" % ip)
    else:
        log("网卡还没拿到 IP（可能还在向 DHCP 要地址），稍等十几秒再登录即可。")

    got = _norm_mac(_current_mac_of(target["conn"]))
    if got:
        if got == new:
            log("校验通过：网卡当前 MAC = %s" % _fmt_mac(got))
        else:
            log("注意：读回的 MAC 是 %s，和期望的 %s 不一致。" % (_fmt_mac(got), _fmt_mac(new)))
            log("      少数网卡驱动不支持 NetworkAddress 覆盖，或者要重启电脑才生效。")
            log("      可以双击 8-恢复原MAC.bat 还原。")

    # 记录到备份
    bk = _load_backup()
    hist = bk.get("history") or []
    if got and got not in hist:
        hist.append(got)
    bk["history"] = hist
    bk["current_mac"] = got or new
    bk["last_changed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _save_backup(bk)

    if not want_login:
        log("已按要求跳过登录。要上网请双击 1-立即登录.bat。")
        return 0

    if not str(cfg.get("account") or "").strip() or not str(cfg.get("password") or "").strip():
        log("换 MAC 完成。但 config.json 里还没填账号密码，没法自动登录。")
        log("请编辑 core\\config.json 填好 account / password，再双击 1-立即登录.bat。")
        return 0

    if cfg.get("mac"):
        log("注意：config.json 里写死了 mac=%s，换 MAC 后它已经不对了。" % cfg["mac"])
        log("      本次登录临时忽略它（不动你的文件）；建议把 mac 改成空字符串。")
        cfg = dict(cfg)
        cfg["mac"] = ""

    log("换 MAC 完成，开始重新认证登录...")
    ok = cl.run_once(cfg, force=True, report=False)
    if ok:
        log("=== 换 MAC + 重新登录 全部完成 ===")
        return 0
    log("登录没成功。可以双击 2-打开状态面板.bat 看在线会话，或再点一次 7-一键换MAC并登录.bat。")
    return 1


def cmd_restore(cfg, index, adapter, argv):
    bk = _load_backup()
    if bk.get("reg_key"):
        key = bk["reg_key"]
        conn = bk.get("conn") or ""
        reg_name = bk.get("reg_name") or key.split("\\")[-1]
        old = bk.get("old_network_address") or ""
        had = bool(bk.get("had_network_address"))
        log("找到换 MAC 记录：%s（%s）" % (conn, bk.get("desc") or "-"))
    else:
        target, warn = pick_target(cfg, index=index, name=adapter)
        if not target:
            log("还原失败：%s" % warn)
            return 1
        if warn:
            log("提示: %s" % warn)
        key, conn, reg_name = target["key"], target["conn"], target["reg_name"]
        old, had = "", False
        log("没找到换 MAC 记录，将直接把【%s】的 NetworkAddress 覆盖值删掉" % conn)
        log("（等价于还原成网卡出厂 MAC；如果你从没手动设过 MAC，这样做是安全的）")

    if had and old:
        ok, msg = _write_mac(key, old)
        log("还原成 %s → %s" % (_fmt_mac(old), msg))
    else:
        ok, msg = _delete_mac(key)
        log("清除 MAC 覆盖 → %s" % msg)
    if not ok:
        return 1

    if "--no-restart" in argv:
        log("按参数要求跳过网卡重启；下次启用网卡时生效。")
        return 0

    log("正在重启网卡让还原生效...")
    ok, msg = restart_adapter(conn, reg_name)
    log(msg)
    if not ok:
        log("网卡重启失败，请手动在「网络连接」里把【%s】禁用再启用一次。" % conn)
        return 1

    ip = wait_for_ip(conn)
    if ip:
        log("网卡已恢复，当前 IP: %s" % ip)
    got = _norm_mac(_current_mac_of(conn))
    if got:
        log("现在网卡 MAC = %s" % _fmt_mac(got))

    # 还原后备份标记为已还原
    if bk.get("reg_key"):
        bk["current_mac"] = got or (old or bk.get("hardware_mac", ""))
        bk["restored_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _save_backup(bk)

    log("=== 已还原成原始 MAC ===")
    log("提示：MAC 变了，校园网那边等于换了台设备，可能需要重新登录一次。")
    return 0


# ================================================================ main

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cl.fix_console_encoding()

    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0

    cfg = cl.load_config()

    action = "random"
    if "--list" in argv or "-l" in argv:
        action = "list"
    elif "--restore" in argv:
        action = "restore"
    elif "--set" in argv:
        action = "set"

    index = None
    if "--index" in argv:
        i = argv.index("--index")
        if i + 1 < len(argv):
            try:
                index = int(argv[i + 1])
            except ValueError:
                log("--index 后面要跟数字，例如 --index 1")
                return 2

    adapter = None
    if "--adapter" in argv:
        i = argv.index("--adapter")
        if i + 1 < len(argv):
            adapter = argv[i + 1]

    if action == "list":
        return cmd_list(cfg)

    if action == "set":
        i = argv.index("--set")
        if i + 1 >= len(argv):
            log("--set 后面要跟一个 MAC，例如 --set 02-11-22-33-44-55")
            return 2
        new_mac = _norm_mac(argv[i + 1])
        if not new_mac:
            log("MAC 格式不对：%s（应该是 12 位十六进制，可以带 - 或 :）" % argv[i + 1])
            return 2
    else:
        new_mac = None

    # 改 MAC / 还原都要管理员权限
    if not is_admin():
        if relaunch_as_admin(argv):
            return 0
        return 1

    if action == "restore":
        return cmd_restore(cfg, index, adapter, argv)
    return cmd_change(cfg, action, new_mac, index, adapter, argv)


if __name__ == "__main__":
    try:
        rc = main()
    except KeyboardInterrupt:
        log("已取消")
        rc = 130
    # 提权出来的新窗口：跑完停一下，别一闪而过（从 bat 走时 bat 自己会 pause）
    if "--elevated" in sys.argv[1:]:
        try:
            input("\n执行完毕，按回车键关闭窗口...")
        except Exception:
            pass
    sys.exit(rc)
