/**
 * 网络与报文解析
 *
 * 认证服务器返回的是 GBK 页面，uni.request 解码后中文可能是乱码。
 * 因此所有判断都只依赖 ASCII 标记（uid=、Dr.COMWebLoginID_3.htm、clientip online、
 * Radius、no webmode 等），不依赖中文文本；原始返回仅用于排障查看。
 */

/* -------------------------------------------------------------------------
   调试日志。
   真机排查用：uni-app 的 console.log 会进 Android 的 logcat（tag = console），
   抓法：adb logcat | findstr campus-net
   统一前缀 [campus-net][net]，正文一律压成单行，避免 logcat 把多行拆散。
   ------------------------------------------------------------------------- */
function dbg(msg) {
	try { console.log('[campus-net][net] ' + msg) } catch (e) {}
}

export function flat(s, n) {
	const t = String(s == null ? '' : s).replace(/\s*\r?\n\s*/g, ' ⏎ ')
	const lim = n || 300
	return t.length > lim ? t.slice(0, lim) + '…(共' + t.length + '字)' : t
}

/* 流程步骤 → logcat（首页每一步也会同步打到控制台） */
export function logStep(kind, text) {
	try { console.log('[campus-net][' + (kind || 'i') + '] ' + flat(text, 900)) } catch (e) {}
}

/* 一次性的大块内容（AC 原始返回、配置、设备信息） */
export function logRaw(tag, text, n) {
	try { console.log('[campus-net][' + tag + '] ' + flat(text, n || 1500)) } catch (e) {}
}

export function request(opt) {
	const t0 = Date.now()
	const timeout = (opt.timeout || 8) * 1000
	const reqBody = opt.data ? ' data=' + flat(JSON.stringify(opt.data), 400) : ''
	dbg('req ' + (opt.method || 'GET') + ' ' + flat(opt.url, 500) + reqBody)
	return new Promise(function (resolve) {
		uni.request({
			url: opt.url,
			method: opt.method || 'GET',
			data: opt.data,
			header: opt.header || {},
			timeout: timeout,
			dataType: 'text',
			success: function (res) {
				let body = res.data
				if (typeof body !== 'string') {
					try { body = JSON.stringify(body) } catch (e) { body = String(body) }
				}
				dbg('res ' + res.statusCode + ' ' + (Date.now() - t0) + 'ms len=' +
					(body ? body.length : 0) + ' body=' + flat(body, 500))
				resolve({
					ok: res.statusCode >= 200 && res.statusCode < 400 && res.statusCode !== 0,
					status: res.statusCode,
					body: body || '',
					ms: Date.now() - t0,
					url: opt.url
				})
			},
			fail: function (err) {
				dbg('ERR ' + ((err && err.errMsg) || '请求失败') + ' ' + flat(opt.url, 300))
				resolve({
					ok: false,
					status: 0,
					body: '',
					error: (err && err.errMsg) || '请求失败',
					ms: Date.now() - t0,
					url: opt.url
				})
			}
		})
	})
}

export function get(url, timeout) {
	return request({ url: url, method: 'GET', timeout: timeout })
}

export function postForm(url, obj, timeout) {
	return request({
		url: url,
		method: 'POST',
		data: obj,
		timeout: timeout,
		header: { 'Content-Type': 'application/x-www-form-urlencoded' }
	})
}

/* ---------------- 地址 ---------------- */

export function ip2int(ip) {
	const p = String(ip || '').split('.')
	if (p.length !== 4) return ''
	let n = 0
	for (let i = 0; i < 4; i++) {
		const v = parseInt(p[i], 10)
		if (!isFinite(v) || v < 0 || v > 255) return ''
		n = n * 256 + v
	}
	return String(n)
}

export function isIpv4(s) {
	return /^\d{1,3}(\.\d{1,3}){3}$/.test(String(s || '')) && String(s).indexOf('169.254.') !== 0
}

/* ---------------- 首页变量 ---------------- */

const VARS = ['uid', 'pwd', 'time', 'flow', 'fee', 'v4ip', 'v6ip', 'lip', 'stime', 'etime',
	'NID', 'oltime', 'olflow', 'zxopt', 'cvid', 'pvid', 'pwm', 'v46m', 'eport', 'ispid',
	'opip', 'xsele', 'fsele', 'xip', 'portalid', 'portalname', 'portalver', 'serialno',
	'welcome', 'charset', 'authtype', 'authsuccess', 'authfail', 'isquery', 'authhost']

export function pickVars(html) {
	const out = {}
	if (!html) return out
	for (let i = 0; i < VARS.length; i++) {
		const k = VARS[i]
		const m = new RegExp(k + "\\s*=\\s*'([^']*)'").exec(html)
		if (m) out[k] = String(m[1]).trim()
	}
	return out
}

/* msga='...' 里的提示文本（未解码的原始串） */
export function pickMsgA(html) {
	const m = /msga\s*=\s*'([^']*)'/.exec(html || '')
	return m ? String(m[1]).trim() : ''
}

/* dr1003({...}) / jsonpReturn({...}) */
export function pickJsonp(text) {
	const m = /(?:jsonpReturn|dr\d{2,6})\s*\(\s*(\{[\s\S]*?\})\s*\)/.exec(text || '')
	if (!m) return null
	try {
		return JSON.parse(m[1])
	} catch (e) {
		return null
	}
}

/* ---------------- 展示用的格式化 ---------------- */

export function humanBytes(n) {
	n = Number(n)
	if (!isFinite(n) || n <= 0) return '0 B'
	const u = ['B', 'KB', 'MB', 'GB', 'TB']
	let i = 0
	while (n >= 1024 && i < u.length - 1) {
		n = n / 1024
		i++
	}
	return n.toFixed(i >= 3 ? 2 : 1) + ' ' + u[i]
}

export function fmtDuration(sec) {
	sec = Math.floor(Number(sec) || 0)
	if (sec <= 0) return '--'
	const d = Math.floor(sec / 86400)
	const h = Math.floor((sec % 86400) / 3600)
	const m = Math.floor((sec % 3600) / 60)
	const s = sec % 60
	if (d) return d + ' 天 ' + h + ' 小时'
	if (h) return h + ' 小时 ' + m + ' 分'
	if (m) return m + ' 分 ' + s + ' 秒'
	return s + ' 秒'
}

export function nowText() {
	const d = new Date()
	function p(n) { return n < 10 ? '0' + n : '' + n }
	return p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds())
}

export function truncate(s, n) {
	s = String(s == null ? '' : s)
	return s.length > n ? s.slice(0, n) + '\n…（已截断，共 ' + s.length + ' 字符）' : s
}
