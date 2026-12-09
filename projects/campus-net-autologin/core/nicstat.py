# -*- coding: utf-8 -*-
"""
nicstat.py —— 本机网卡实时速率（纯 ctypes，不启动任何子进程）

为什么需要它：
    校园网（Dr.COM）自己提供的两个流量字段其实是**冻结**的 ——
        · 首页注销页的 flow   （本次已用流量）
        · online_list 的 uplink_bytes / downlink_bytes
    实测连续采样 4 次（间隔 4 秒）它们一动不动，只在会话事件时才更新。
    所以想显示"此刻网速多少"，只能读 Windows 自己的网卡字节计数器。

实现要点：
    · GetIpAddrTable 拿到「IPv4 地址 -> 接口索引」
    · GetIfTable    拿到「接口索引 -> 收发字节数（32 位计数器）」
    · 两次采样求差得到速率；计数器是 32 位，会回绕，用回绕补偿还原差值
    · 全程无子进程，单次采样 < 1ms，可以放心每 2~3 秒采一次

对外接口：
    rate(ip)                     -> (下行字节/秒, 上行字节/秒) 或 (None, None)
    totals(ip)                   -> (已收字节, 已发字节) 或 (None, None)
    interface_index(ip)          -> 接口索引 或 None
    available()                  -> 本模块在本机是否可用
"""
import ctypes
import threading
import time
from ctypes import wintypes

NO_ERROR = 0
_U32 = 0x100000000

try:
    _iphlpapi = ctypes.WinDLL("iphlpapi.dll")
except Exception:                                    # 非 Windows / 库缺失
    _iphlpapi = None


class _MIB_IPADDRROW(ctypes.Structure):
    _fields_ = [("dwAddr", wintypes.DWORD), ("dwIndex", wintypes.DWORD),
                ("dwMask", wintypes.DWORD), ("dwBCastAddr", wintypes.DWORD),
                ("dwReasmSize", wintypes.DWORD), ("unused1", wintypes.USHORT),
                ("wType", wintypes.USHORT)]


class _MIB_IFROW(ctypes.Structure):
    _fields_ = [
        ("wszName", wintypes.WCHAR * 256), ("dwIndex", wintypes.DWORD),
        ("dwType", wintypes.DWORD), ("dwMtu", wintypes.DWORD),
        ("dwSpeed", wintypes.DWORD), ("dwPhysAddrLen", wintypes.DWORD),
        ("bPhysAddr", ctypes.c_ubyte * 8), ("dwAdminStatus", wintypes.DWORD),
        ("dwOperStatus", wintypes.DWORD), ("dwLastChange", wintypes.DWORD),
        ("dwInOctets", wintypes.DWORD), ("dwInUcastPkts", wintypes.DWORD),
        ("dwInNUcastPkts", wintypes.DWORD), ("dwInDiscards", wintypes.DWORD),
        ("dwInErrors", wintypes.DWORD), ("dwInUnknownProtos", wintypes.DWORD),
        ("dwOutOctets", wintypes.DWORD), ("dwOutUcastPkts", wintypes.DWORD),
        ("dwOutNUcastPkts", wintypes.DWORD), ("dwOutDiscards", wintypes.DWORD),
        ("dwOutErrors", wintypes.DWORD), ("dwOutQLen", wintypes.DWORD),
        ("dwDescrLen", wintypes.DWORD), ("bDescr", ctypes.c_ubyte * 256),
    ]


if _iphlpapi is not None:
    _iphlpapi.GetIpAddrTable.argtypes = [ctypes.c_void_p,
                                         ctypes.POINTER(wintypes.DWORD),
                                         wintypes.BOOL]
    _iphlpapi.GetIpAddrTable.restype = wintypes.DWORD
    _iphlpapi.GetIfTable.argtypes = [ctypes.c_void_p,
                                     ctypes.POINTER(wintypes.DWORD),
                                     wintypes.BOOL]
    _iphlpapi.GetIfTable.restype = wintypes.DWORD

_lock = threading.Lock()
_last = {}          # ip -> (采样时刻, 已收, 已发)


def available():
    return _iphlpapi is not None


def _call_table(fn):
    """
    两段式调用：先问大小，再取数据。返回 buffer 或 None。
    第一次调用不带缓冲区，必定返回 122(ERROR_INSUFFICIENT_BUFFER)，
    只有第二次的返回值代表成败。
    """
    size = wintypes.DWORD(0)
    fn(None, ctypes.byref(size), False)
    if not size.value:
        return None
    buf = ctypes.create_string_buffer(size.value)
    if fn(ctypes.cast(buf, ctypes.c_void_p), ctypes.byref(size), False) != NO_ERROR:
        return None
    return buf


def _ip_index_map():
    buf = _call_table(lambda b, s, f: _iphlpapi.GetIpAddrTable(b, s, f))
    if not buf:
        return {}
    n = ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD)).contents.value
    rows = ctypes.cast(ctypes.byref(buf, 4), ctypes.POINTER(_MIB_IPADDRROW))
    out = {}
    for i in range(n):
        try:
            a = rows[i].dwAddr
        except (IndexError, ValueError):
            break
        out["%d.%d.%d.%d" % (a & 0xFF, (a >> 8) & 0xFF,
                             (a >> 16) & 0xFF, (a >> 24) & 0xFF)] = rows[i].dwIndex
    return out


def _if_counters():
    buf = _call_table(lambda b, s, f: _iphlpapi.GetIfTable(b, s, f))
    if not buf:
        return {}
    n = ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD)).contents.value
    rows = ctypes.cast(ctypes.byref(buf, 4), ctypes.POINTER(_MIB_IFROW))
    out = {}
    for i in range(n):
        try:
            r = rows[i]
            idx = r.dwIndex
        except (IndexError, ValueError):
            break
        out[idx] = (r.dwInOctets, r.dwOutOctets)
    return out


def interface_index(ip):
    """把本机 IP 映射到网卡接口索引"""
    if _iphlpapi is None or not ip:
        return None
    try:
        return _ip_index_map().get(ip)
    except Exception:
        return None


def totals(ip):
    """返回 (已接收字节, 已发送字节)，读不到给 (None, None)"""
    if _iphlpapi is None or not ip:
        return None, None
    try:
        idx = _ip_index_map().get(ip)
        if idx is None:
            return None, None
        pair = _if_counters().get(idx)
        if not pair:
            return None, None
        return int(pair[0]), int(pair[1])
    except Exception:
        return None, None


def _delta(old, new):
    """32 位计数器求差，处理回绕"""
    if new >= old:
        return new - old
    return (_U32 - old) + new


def rate(ip):
    """
    返回 (下行字节/秒, 上行字节/秒)。
    第一次调用没有历史样本，返回 (None, None)，第二次开始才是真速率。
    """
    now = time.time()
    down, up = totals(ip)
    if down is None:
        return None, None
    with _lock:
        prev = _last.get(ip)
        _last[ip] = (now, down, up)
    if not prev:
        return None, None
    dt = now - prev[0]
    if dt <= 0.2:
        return None, None
    return _delta(prev[1], down) / dt, _delta(prev[2], up) / dt


def reset():
    with _lock:
        _last.clear()
