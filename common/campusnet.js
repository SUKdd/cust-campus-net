/**
 * 校园网认证协议层
 *
 * 两套协议：
 *   drcom —— 经典 Dr.COM 表单，POST /drcom/login，字段 DDDDD / upass / 0MKKey，
 *            走网页服务器端口（默认 80）。长春理工大学实测可用，优先使用。
 *   jsonp —— 新版 JSONP，GET /eportal/portal/login，字段 user_account / user_password，
 *            走认证端口（默认 801），wlan_user_ip 需为十进制整数。
 *
 * 所有判断只认 ASCII 标记，不依赖中文（GBK 页面解码后中文可能乱码）。
 */

import { get, postForm, pickVars, pickMsgA, pickJsonp, ip2int } from './net.js'
import { hostList, fullAccount } from './config.js'

/* 服务器提示 -> 人话解释。键取 ASCII 片段，避免乱码导致匹配不上 */
export const MSG_HINT = [
	['clientip online', '本机 IP 已在 AC 上认证过，AC 直接放行、不再校验密码。按已在线处理。'],
	['Radius', '认证被 Radius 拒绝。实测：账号不存在、密码错误、密码正确都返回这一条，与账号密码无关。最常见的原因是重复认证 —— 该账号已有在线会话，AC 不允许再认证一次。'],
	['no webmode', '该 AC 不支持网页自助注销。属服务端设置，与客户端无关。'],
	['Logout Error', '注销接口不可用（同上）。'],
	['VLANID', 'AC 提示 VLANID 绑定问题（4095.4095 在哆点里表示“未绑定”）。多半是账号的 VLAN 绑定与当前接入的网络不匹配。'
		+ '先用手机浏览器打开门户首页手动登录一次：若官方页面同样报这一句，就是学校侧的绑定/开通问题，客户端改参数绕不过去。'],
	['VLAN', '同上：AC 认为本机必须使用指定的 VLANID。'],
	['AC认证失败', 'AC 拒绝请求。常见原因：wlan_user_ip 未转十进制，或缺少 wlan_user_mac。'],
	['无法获取用户认证账号', '账号字段名不对。经典接口要 DDDDD，新接口要 user_account。'],
	['获取用户在线信息数据为空', '该 IP / MAC 当前没有在线会话。'],
	['访问后台接口失败', '该接口在当前 AC 上不可用。']
]

export function explain(msg) {
	const s = String(msg || '')
	for (let i = 0; i < MSG_HINT.length; i++) {
		if (s.indexOf(MSG_HINT[i][0]) >= 0) {
			return s + ' —— ' + MSG_HINT[i][1]
		}
	}
	return s
}

function base(cfg, host, port) {
	return 'http://' + host + ':' + port
}

/* 访问门户首页：既用来探测地址是否可达，也用来判断在线状态 */
export async function probeHost(cfg, host) {
	const url = base(cfg, host, cfg.portalPort) + '/'
	const r = await get(url, cfg.timeout)
	if (!r.body) {
		return { ok: false, host: host, url: url, ms: r.ms, status: r.status, error: r.error || ('HTTP ' + r.status) }
	}
	const vars = pickVars(r.body)
	return { ok: true, host: host, url: url, ms: r.ms, status: r.status, body: r.body, vars: vars, online: !!vars.uid }
}

/* ---------------- 登录 ---------------- */

export async function loginDrcom(cfg, host, dev) {
	const fields = {
		DDDDD: fullAccount(cfg),
		upass: cfg.password,
		'0MKKey': 123456,
		R1: '0', R2: '', R3: '0', R6: '0', para: '00', v6ip: ''
	}
	if (cfg.sendExtraParams) {
		if (dev && dev.mac) fields.wlan_user_mac = String(dev.mac).toUpperCase()
		if (dev && dev.ip) fields.wlan_user_ip = ip2int(dev.ip) || dev.ip
	}
	const url = base(cfg, host, cfg.portalPort) + '/drcom/login'
	const r = await postForm(url, fields, cfg.timeout)
	if (!r.body) {
		return { ok: false, proto: 'drcom', host: host, url: url, ms: r.ms,
			msg: '无响应：' + (r.error || ('HTTP ' + r.status)) }
	}
	const msgA = pickMsgA(r.body)
	if (/Dr\.COMWebLoginID_3\.htm/i.test(r.body)) {
		return { ok: true, proto: 'drcom', host: host, url: url, ms: r.ms, raw: r.body, msg: '登录成功（Dr.COM 表单）' }
	}
	if (/online/i.test(msgA) || /clientip online/i.test(r.body)) {
		return { ok: true, proto: 'drcom', host: host, url: url, ms: r.ms, raw: r.body, msg: '本机已在线，无需重登' }
	}
	if (msgA) {
		return { ok: false, proto: 'drcom', host: host, url: url, ms: r.ms, raw: r.body, msg: explain(msgA) }
	}
	return { ok: null, proto: 'drcom', host: host, url: url, ms: r.ms, raw: r.body,
		msg: '返回无法判定，需查在线状态确认' }
}

export async function loginJsonp(cfg, host, dev) {
	// 本机 IP 未知也照发：AC 是按 TCP 来源 IP 识别客户端的，
	// wlan_user_ip 只用于 AC 定位会话，缺了不一定失败 —— 直接放弃才是真的没机会。
	const ip = (dev && dev.ip) || ''
	const q = {
		callback: 'dr1003',
		login_method: '1',
		user_account: fullAccount(cfg),
		user_password: cfg.password,
		wlan_user_ip: ip ? ip2int(ip) : '',
		wlan_user_ipv6: '',
		wlan_user_mac: String((dev && dev.mac) || '').toUpperCase(),
		wlan_ac_ip: '',
		wlan_ac_name: '',
		jsVersion: '4.1',
		terminal_type: '1',
		lang: 'zh-cn',
		v: String(Math.floor(1000 + Math.random() * 8999))
	}
	const url = base(cfg, host, cfg.authPort) + '/eportal/portal/login'
	const r = await get(url + '?' + encodeQuery(q), cfg.timeout)
	const tail = ip ? '' : '（本机 IP 未知，已省略 wlan_user_ip）'
	if (!r.body) {
		return { ok: false, proto: 'jsonp', host: host, url: url, ms: r.ms,
			msg: '无响应：' + (r.error || ('HTTP ' + r.status)) + tail }
	}
	const j = pickJsonp(r.body)
	if (j) {
		const msg = String(j.msg || '')
		if (j.result === 1 || j.ret_code === 1 || msg.indexOf('成功') >= 0) {
			return { ok: true, proto: 'jsonp', host: host, url: url, ms: r.ms, raw: r.body, msg: '登录成功（JSONP）' + tail }
		}
		return { ok: null, proto: 'jsonp', host: host, url: url, ms: r.ms, raw: r.body,
			msg: explain(msg || 'JSONP 返回失败') + tail }
	}
	return { ok: null, proto: 'jsonp', host: host, url: url, ms: r.ms, raw: r.body,
		msg: '返回无法判定，需查在线状态确认' + tail }
}

/* 探测可用门户 + 当前在线状态；返回首个可达的地址 */
export async function detect(cfg, onStep) {
	const hosts = hostList(cfg)
	if (!hosts.length) {
		return { ok: false, msg: '未配置门户地址' }
	}
	let lastErr = ''
	for (let i = 0; i < hosts.length; i++) {
		if (onStep) onStep('探测认证服务器 ' + hosts[i])
		const p = await probeHost(cfg, hosts[i])
		if (p.ok) {
			if (onStep) onStep('已连接 ' + hosts[i] + '（' + p.ms + ' ms）')
			return p
		}
		lastErr = p.error || '不可达'
		if (onStep) onStep(hosts[i] + ' 不可达：' + lastErr)
	}
	return { ok: false, msg: '所有门户地址都不可达：' + lastErr }
}

/**
 * 登录主流程：探测 -> 已在线则跳过 -> 按协议顺序尝试 -> 用在线状态复核
 * cfg.retry 为额外重试轮数
 */
/* 重试之间歇一下：连续猛打只会让 AC 一直拒，也让日志刷得看不清 */
function sleep(ms) {
	return new Promise(function (r) { setTimeout(r, ms) })
}

export async function doLogin(cfg, dev, onStep) {
	const tried = []
	const rounds = 1 + Math.max(0, parseInt(cfg.retry, 10) || 0)
	for (let round = 1; round <= rounds; round++) {
		if (round > 1) {
			if (onStep) onStep('第 ' + round + ' 轮重试')
			await sleep(1200)
		}
		const d = await detect(cfg, onStep)
		if (!d.ok) {
			return { ok: false, msg: d.msg, tried: tried }
		}
		if (d.online) {
			return { ok: true, host: d.host, vars: d.vars, body: d.body, proto: 'none',
				msg: '已在线，无需登录', tried: tried }
		}
		const orders = cfg.protocol === 'drcom' ? ['drcom']
			: cfg.protocol === 'jsonp' ? ['jsonp'] : ['drcom', 'jsonp']
		for (let i = 0; i < orders.length; i++) {
			const proto = orders[i]
			if (onStep) onStep('尝试 ' + (proto === 'drcom' ? 'Dr.COM 表单' : 'JSONP') + ' 登录')
			const res = proto === 'drcom'
				? await loginDrcom(cfg, d.host, dev)
				: await loginJsonp(cfg, d.host, dev)
			tried.push({ proto: proto, msg: res.msg, ms: res.ms })
			if (onStep) onStep(res.msg)
			if (res.ok === true) {
				return { ok: true, host: d.host, proto: proto, msg: res.msg, raw: res.raw, tried: tried }
			}
			if (res.ok === null) {
				const chk = await probeHost(cfg, d.host)
				if (chk.ok && chk.online) {
					return { ok: true, host: d.host, proto: proto, vars: chk.vars, body: chk.body,
						msg: '已在线（由状态复核确认）', tried: tried }
				}
			}
		}
	}
	const last = tried.length ? tried[tried.length - 1].msg : '未知原因'
	return { ok: false, msg: '登录失败：' + last, tried: tried }
}

/* ---------------- 注销与在线会话 ---------------- */

export async function logoutDrcom(cfg, host) {
	const q = {
		callback: 'dr1003',
		DDDDD: fullAccount(cfg),
		upass: cfg.password,
		'0MKKey': 123456,
		R1: '0', R2: '', R3: '0', R6: '0', para: '00', v6ip: '',
		terminal_type: 1, lang: 'zh-cn', jsVersion: '4.X'
	}
	const url = base(cfg, host, cfg.portalPort) + '/drcom/logout'
	const r = await get(url + '?' + encodeQuery(q), cfg.timeout)
	if (!r.body) {
		return { ok: false, msg: '无响应：' + (r.error || ('HTTP ' + r.status)), raw: '' }
	}
	const j = pickJsonp(r.body)
	if (j) {
		if (j.result === 1) return { ok: true, msg: '已注销', raw: r.body }
		const msg = String(j.msga || j.msg || '注销失败')
		return { ok: false, msg: explain(msg), raw: r.body }
	}
	if (/logout success|注销成功/i.test(r.body)) return { ok: true, msg: '已注销', raw: r.body }
	return { ok: false, msg: explain(pickMsgA(r.body) || '注销返回异常'), raw: r.body }
}

/* 查该账号的全部在线会话。wlan_user_ip / curr_user_ip 要传十进制整数 */
export async function querySessions(cfg, host, dev) {
	const ip = (dev && dev.ip) || ''
	const mac = String((dev && dev.mac) || '').toUpperCase()
	const q = {
		user_account: fullAccount(cfg),
		user_password: cfg.password,
		wlan_user_mac: mac,
		wlan_user_ip: ip2int(ip),
		curr_user_ip: ip2int(ip),
		jsVersion: '4.X'
	}
	const url = base(cfg, host, cfg.authPort) + '/eportal/portal/online_list?' + encodeQuery(q)
	const r = await get(url, cfg.timeout)
	if (!r.body) {
		return { ok: false, msg: '无响应：' + (r.error || ('HTTP ' + r.status)), list: [] }
	}
	const j = pickJsonp(r.body)
	if (!j) {
		return { ok: false, msg: '返回无法解析：' + r.body.slice(0, 80), list: [], raw: r.body }
	}
	if (j.result !== 1) {
		return { ok: true, msg: String(j.msg || '该账号当前无在线会话'), list: [], raw: r.body }
	}
	const raw = j.list || []
	const list = []
	for (let i = 0; i < raw.length; i++) {
		list.push(normalizeSession(raw[i], ip, mac))
	}
	list.sort(function (a, b) {
		if (a.isSelf !== b.isSelf) return a.isSelf ? -1 : 1
		return a.ip < b.ip ? -1 : 1
	})
	return { ok: true, msg: String(j.msg || ''), list: list, raw: r.body }
}

/* 把 AC 返回的一条会话整理成前端好用的形状 */
export function normalizeSession(s, ip, mac) {
	const secs = parseInt(s.time_long || 0, 10) || 0
	const up = parseInt(s.uplink_bytes || 0, 10) || 0
	const down = parseInt(s.downlink_bytes || 0, 10) || 0
	const sip = String(s.online_ip || '')
	const smac = String(s.online_mac || '').toLowerCase()
	const isSelf = (!!ip && sip === ip) || (!!mac && smac === String(mac).toLowerCase())
	const first = smac.slice(0, 2)
	const randomMac = /^[0-9a-f]{2}$/.test(first) && (parseInt(first, 16) & 2) === 2
	return {
		ip: sip, mac: smac, since: String(s.online_time || ''),
		seconds: secs, up: up, down: down,
		isSelf: isSelf, perceive: String(s.is_perceive) === '1', randomMac: randomMac,
		account: String(s.user_account || '')
	}
}

/* 把对象拼成 query string（uni.request 的 GET data 也可以，但这里要拼进调试台展示） */
export function encodeQuery(obj) {
	const parts = []
	for (const k in obj) {
		if (!Object.prototype.hasOwnProperty.call(obj, k)) continue
		parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(obj[k] == null ? '' : obj[k]))
	}
	return parts.join('&')
}
