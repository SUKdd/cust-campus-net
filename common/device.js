/**
 * 设备信息：本机 IP、MAC、当前 WiFi 名称
 *
 * 全部走 plus.android（Android 原生反射）。取不到不抛错，而是把**失败原因**一起带回去 ——
 * 真机上「IP 未取到」必须能说清是哪一步失败，否则没法查。
 *
 * 取 IP 的两条路：
 *   1. WifiManager.getConnectionInfo().getIpAddress()  —— 最快，不需要定位权限
 *   2. 枚举 NetworkInterface（用 Collections.list 把 Enumeration 转成 List，桥接更稳）
 * 都失败时退回上次缓存到的 IP（cfg.cachedIp）。
 */

function msg(e) {
	return String((e && (e.message || e.errMsg)) || e || '未知错误')
}

export function available() {
	return typeof plus !== 'undefined' && !!plus.android
}

/* ---------- WiFi：SSID 与 MAC ---------- */

export function getWifiInfo() {
	const out = { ssid: '', mac: '', errs: [] }
	if (!available()) {
		out.errs.push('plus.android 不可用')
		return out
	}
	try {
		const main = plus.android.runtimeMainActivity()
		const Context = plus.android.importClass('android.content.Context')
		const wifi = main.getSystemService(Context.WIFI_SERVICE)
		plus.android.importClass(wifi)
		const info = wifi.getConnectionInfo()
		plus.android.importClass(info)
		try {
			out.ssid = String(info.getSSID() || '').replace(/^"|"$/g, '')
		} catch (e) {
			out.errs.push('SSID: ' + msg(e))
		}
		try {
			out.mac = String(info.getMacAddress() || '').replace(/:/g, '').toUpperCase()
		} catch (e) {
			out.errs.push('wifi MAC: ' + msg(e))
		}
	} catch (e) {
		out.errs.push('WifiManager: ' + msg(e))
	}
	if (out.ssid === '<unknown>' || out.ssid === 'unknown' || out.ssid === '0x' || out.ssid === '') {
		out.ssid = ''
	}
	if (!/^[0-9A-F]{12}$/.test(out.mac) || /^0{12}$/.test(out.mac) || out.mac === '020000000000') {
		out.mac = ''
	}
	return out
}

/* ---------- 本机 IPv4 ---------- */

export function detectIp() {
	const errs = []
	if (!available()) {
		errs.push('plus.android 不可用（当前不是 App 运行环境？）')
		return { ip: '', errs: errs }
	}

	// 1) WifiManager 直取
	try {
		const main = plus.android.runtimeMainActivity()
		const Context = plus.android.importClass('android.content.Context')
		const wifi = main.getSystemService(Context.WIFI_SERVICE)
		plus.android.importClass(wifi)
		const info = wifi.getConnectionInfo()
		plus.android.importClass(info)
		const raw = info.getIpAddress()
		const n = (raw < 0 ? raw + 4294967296 : Number(raw)) >>> 0
		if (n > 0) {
			const ip = (n & 255) + '.' + ((n >>> 8) & 255) + '.' + ((n >>> 16) & 255) + '.' + ((n >>> 24) & 255)
			if (/^\d{1,3}(\.\d{1,3}){3}$/.test(ip) && ip !== '0.0.0.0') {
				return { ip: ip, errs: errs }
			}
		}
		errs.push('WifiManager 返回 0.0.0.0（未连 WiFi？）')
	} catch (e) {
		errs.push('WifiManager: ' + msg(e))
	}

	// 2) 枚举网卡
	try {
		const NetworkInterface = plus.android.importClass('java.net.NetworkInterface')
		const Collections = plus.android.importClass('java.util.Collections')
		const nifs = Collections.list(NetworkInterface.getNetworkInterfaces())
		plus.android.importClass(nifs)
		const n = nifs.size()
		let fallback = ''
		let seen = []
		for (let i = 0; i < n; i++) {
			const nif = nifs.get(i)
			plus.android.importClass(nif)
			let up = false
			try { up = !!nif.isUp() } catch (e) {}
			if (!up) continue
			try { if (nif.isLoopback()) continue } catch (e) {}
			const name = String(nif.getName())
			seen.push(name)
			const addrs = Collections.list(nif.getInetAddresses())
			plus.android.importClass(addrs)
			const m = addrs.size()
			for (let j = 0; j < m; j++) {
				const a = addrs.get(j)
				plus.android.importClass(a)
				try { if (a.isLoopbackAddress()) continue } catch (e) {}
				const ip = String(a.getHostAddress())
				if (!/^\d{1,3}(\.\d{1,3}){3}$/.test(ip)) continue
				if (ip.indexOf('169.254.') === 0) continue
				if (name === 'wlan0') return { ip: ip, errs: errs }
				if (!fallback) fallback = ip
			}
		}
		if (fallback) return { ip: fallback, errs: errs }
		errs.push('网卡枚举没找到 IPv4（可见网卡：' + (seen.join(',') || '无') + '）')
	} catch (e) {
		errs.push('NetworkInterface: ' + msg(e))
	}
	return { ip: '', errs: errs }
}

/* 备选 MAC：枚举网卡的 getHardwareAddress()。
 *
 * ★ 2026-10-13 vivo V2425A（Android 14+，OriginOS）实测：
 *   原先走 plus.android 反射读 /sys/class/net/wlan0/address 这条路已被系统彻底封死 ——
 *   文件读不到只是小事，真正致命的是反射构造函数失败后 InvProxy 层会 NPE，
 *   直接打断 WebView 渲染进程（logcat: chromium Renderer process crash detected, code -1），
 *   APP 启动约 2 秒后退回桌面，用户看到的就是「打不开 / 登录不了」。
 *   Android 11+ 已拿不到真实 MAC，这条 /sys 读取整体删除，不再尝试。
 *   现在改成枚举网卡问系统要（Android 11+ 多半也返回 null，失败就放弃）；
 *   MAC 只用于登录时附带 wlan_user_mac，拿不到不影响经典表单登录，
 *   被 AC 以缺 MAC 为由拒绝时，上层会用会话列表按本机 IP 反查真实 MAC 重试。
 */
export function getMacFromInterface() {
	if (!available()) return ''
	try {
		const NetworkInterface = plus.android.importClass('java.net.NetworkInterface')
		const Collections = plus.android.importClass('java.util.Collections')
		const nifs = Collections.list(NetworkInterface.getNetworkInterfaces())
		plus.android.importClass(nifs)
		const n = nifs.size()
		for (let i = 0; i < n; i++) {
			const nif = nifs.get(i)
			plus.android.importClass(nif)
			const name = String(nif.getName())
			if (name !== 'wlan0' && name !== 'wlan') continue
			try { if (!nif.isUp()) continue } catch (e) {}
			let hw = null
			try { hw = nif.getHardwareAddress() } catch (e) { hw = null }
			if (!hw || !hw.length) continue
			const parts = []
			for (let j = 0; j < hw.length && parts.length < 6; j++) {
				const x = (Number(hw[j]) & 0xff).toString(16)
				parts.push(x.length < 2 ? '0' + x : x)
			}
			if (parts.length !== 6) continue
			const mac = parts.join('').toUpperCase()
			if (/^[0-9A-F]{12}$/.test(mac) && mac !== '020000000000') return mac
		}
	} catch (e) {}
	return ''
}

/* 从 AC 返回的会话列表里按本机 IP 反查 MAC —— 最可靠的一路 */
export function pickMacFromSessions(list, ip) {
	if (!ip || !list || !list.length) return ''
	for (let i = 0; i < list.length; i++) {
		if (list[i].ip === ip && list[i].mac) {
			return String(list[i].mac).replace(/:/g, '').toUpperCase()
		}
	}
	return ''
}

/* 汇总：手动指定 > 自动识别 > 上次缓存 */
export function resolve(cfg) {
	const wifi = getWifiInfo()
	const det = detectIp()
	let ip = String(cfg.localIp || '').trim()
	let source = ip ? 'manual' : ''
	if (!ip) {
		if (det.ip) {
			ip = det.ip
			source = 'auto'
		} else if (cfg.cachedIp) {
			ip = String(cfg.cachedIp).trim()
			source = 'cache'
		}
	}
	let mac = String(cfg.localMac || '').trim() || wifi.mac || getMacFromInterface()
	mac = mac.replace(/:/g, '').toUpperCase()
	if (!/^[0-9A-F]{12}$/.test(mac)) mac = ''
	return {
		ip: ip,
		mac: mac,
		ssid: wifi.ssid,
		ipSource: source || 'none',
		ipErrs: det.errs,
		wifiErrs: wifi.errs
	}
}

/* 连的是不是校园网 WiFi（按关键字模糊匹配 SSID；未取到 SSID 时不拦） */
export function onCampusWifi(cfg) {
	const kw = String(cfg.wifiKeywords || '').split(/[,，\s]+/).filter(function (s) { return !!s })
	if (!kw.length) return true
	const info = getWifiInfo()
	if (!info.ssid) return true
	const ssid = info.ssid.toLowerCase()
	for (let i = 0; i < kw.length; i++) {
		if (ssid.indexOf(String(kw[i]).toLowerCase()) >= 0) return true
	}
	return false
}
