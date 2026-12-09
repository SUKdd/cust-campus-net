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

/* 部分机型可直接读 /sys/class/net/wlan0/address（Android 10+ 多被限制） */
export function getMacFromSys() {
	if (!available()) return ''
	try {
		const FileReader = plus.android.importClass('java.io.FileReader')
		const BufferedReader = plus.android.importClass('java.io.BufferedReader')
		const reader = new BufferedReader(new FileReader('/sys/class/net/wlan0/address'))
		const line = reader.readLine()
		reader.close()
		const mac = String(line || '').trim().replace(/:/g, '').toUpperCase()
		return /^[0-9A-F]{12}$/.test(mac) ? mac : ''
	} catch (e) {
		return ''
	}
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
	let mac = String(cfg.localMac || '').trim() || wifi.mac || getMacFromSys()
	mac = mac.replace(/:/g, '').toUpperCase()
	let macFrom = ''
	if (mac) macFrom = String(cfg.localMac || '').trim() ? 'manual' : (wifi.mac ? 'wifi' : 'sys')
	// 系统禁用占位（全 0 / 02:00:00:00:00:00）一律当无效 —— 顶上它会让 AC 建出死会话
	if (!/^[0-9A-F]{12}$/.test(mac) || mac === '000000000000' || mac === '020000000000') {
		mac = ''
		macFrom = ''
	}
	return {
		ip: ip,
		mac: mac,
		macFrom: macFrom,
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
