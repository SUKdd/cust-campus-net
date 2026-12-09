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
	['VLANID', '账号被限制在指定 VLAN：AC 原话是「本帐号只能在指定VLANID使用(4095.4095)」。4095.4095 表示“未打标签/未绑定”，即这个账号只允许在校园网自己的网段上用，当前这片网络不在允许范围内。'],
	['VLAN', '同上：AC 认为本机必须使用指定的 VLANID。'],
	['userid error1', '账号在该 AC 上不存在。多半是多填了运营商后缀 —— 实测 @cmcc / @yd 都会返回这条，说明账号是校园用户。'],
	['AC认证失败', 'AC 拒绝请求。常见原因：wlan_user_ip 未转十进制，或缺少 wlan_user_mac。'],
	['无法获取用户认证账号', '账号字段名不对。经典接口要 DDDDD，新接口要 user_account。'],
	['无感知接口', '无感知认证在该账号或该 AC 上未开通（返回“调用无感知接口出现异常”）。用账号密码登录即可。'],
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

/* 只有 12 位十六进制、且不是系统禁用占位（全 0 / 02:00:00:00:00:00）才算有效 MAC */
export function isMac(s) {
	const t = String(s || '').replace(/[^0-9a-fA-F]/g, '').toUpperCase()
	if (!/^[0-9A-F]{12}$/.test(t)) return ''
	if (t === '000000000000' || t === '020000000000') return ''
	return t
}

/**
 * 认证被拒的判定规则。
 * keys 里能用 ASCII 的一律用 ASCII —— 服务端是 GBK，解码后中文会变乱码，
 * 但 "VLANID" / "4095.4095" / "userid error1" / "Radius" 这些原样保留。
 * 规则按先后顺序命中，越具体的放越前面。
 */
export const REJECT_RULES = [
	{
		fatal: true,
		keys: ['只能在指定VLANID使用', 'VLANID', '4095.4095'],
		title: '这片接入不放行这个账号',
		detail: 'AC 原话：本帐号只能在指定VLANID使用(4095.4095)。4095 在 Dr.COM 里表示「未打标签 / 未绑定」，'
			+ '即 AC 判定本机现在这条接入不在该账号允许的范围里。'
			+ '判定发生在接入侧，登录请求里塞参数改不了 —— '
			+ '已实测：带不带 MAC、带不带接入设备名(wlan_ac_name)，返回一字不差。'
			+ '同一账号连学校自己的无线 CUSTE 可以正常认证，换到别的接入（含自接路由）就报这条。',
		advice: '① 换到学校自己的无线 CUSTE 试 —— 同一账号在那里实测可登；'
			+ '② 手机若连的是别的 WiFi/热点，先切到与能登录的设备同一片网络再试；'
			+ '③ 拿不准就去学校自助服务（统一身份认证 mysso.cust.edu.cn）看这个账号的接入范围。'
	},
	{
		fatal: true,
		keys: ['userid error1'],
		title: '账号在该 AC 上不存在',
		detail: 'AC 原话：userid error1。多数是账号后面多带了运营商后缀。',
		advice: '把「运营商」改回「校园用户（无后缀）」。实测 @cmcc / @yd 都返回这条，说明这个账号是校园用户，不是运营商宽带账号。'
	},
	{
		keys: ['从Radius获取错误代码出现异常'],
		title: '认证被 Radius 拒绝',
		detail: '账号不存在、密码错误、重复认证都返回这一条，与密码无关。最常见的是重复认证 —— 该账号已经有在线会话。',
		advice: '看「账号在线设备」：如果已有别的设备在线，Dr.COM 会拒绝再认证；先让那台设备下线，或直接把本机 MAC 加进账号绑定。'
	},
	{
		keys: ['clientip online'],
		title: '本机 IP 已被认证',
		detail: 'AC 识别到本机 IP 已经在线，直接放行，不再校验密码。',
		advice: '按已在线处理，不需要重登。'
	},
	{
		keys: ['no webmode', 'Logout Error'],
		title: '该 AC 不支持网页自助注销',
		detail: '服务端设置，与客户端无关。',
		advice: '要下线只能断开 WiFi，或去学校自助服务页。不影响上网。'
	},
	{
		keys: ['无感知接口'],
		title: '无感知认证未开通',
		detail: 'AC 返回「调用无感知接口出现异常」。该账号或该 AC 没有开通无感知。',
		advice: '继续用账号密码登录即可。'
	},
	{
		keys: ['AC认证失败'],
		title: 'AC 拒绝请求',
		detail: '常见原因：wlan_user_ip 没转成十进制，或者缺少 wlan_user_mac。',
		advice: '在参数页打开「登录附带 wlan 参数」，并确认本机 IP 已经取到。'
	},
	{
		keys: ['访问后台接口失败'],
		title: '该接口在当前 AC 上不可用',
		detail: '后台未开放，或参数不匹配。',
		advice: '改用经典 Dr.COM 表单登录。'
	}
]

/* 从返回文本里判定拒绝原因，判定不出来返回 null */
export function diagnose(text) {
	const s = String(text || '')
	for (let i = 0; i < REJECT_RULES.length; i++) {
		const r = REJECT_RULES[i]
		for (let j = 0; j < r.keys.length; j++) {
			if (s.indexOf(r.keys[j]) >= 0) return r
		}
	}
	return null
}

/* ---------------- 报文里的附加信息 ---------------- */

/* 账号绑定的设备：登录失败页里 mac1..mac5 / ty1..ty5 */
export function parseBoundMacs(html) {
	const s = String(html || '')
	const out = []
	for (let i = 1; i <= 5; i++) {
		const m = new RegExp("mac" + i + "\\s*=\\s*'([^']*)'").exec(s)
		if (!m) continue
		const mac = String(m[1]).replace(/[^0-9a-fA-F]/g, '').toUpperCase()
		if (mac.length !== 12) continue
		const t = new RegExp('ty' + i + '\\s*=\\s*([0-9]+)').exec(s)
		out.push({ mac: mac, type: t ? t[1] : '' })
	}
	return out
}

export function fmtMac(mac) {
	const s = String(mac || '').replace(/[^0-9a-fA-F]/g, '').toUpperCase()
	if (s.length !== 12) return String(mac || '')
	const p = []
	for (let i = 0; i < 12; i += 2) p.push(s.substr(i, 2))
	return p.join(':')
}

/* 首页里的接入信息：本机被分到哪个 VLAN、挂在哪个 AC、接入设备编号 */
export function parseAccess(html) {
	const s = String(html || '')
	const pick = function (re) {
		const m = re.exec(s)
		return m ? String(m[1]).trim() : ''
	}
	return {
		vlanid: pick(/vlanid\s*=\s*"?([^";]*)"?/),
		mip: pick(/\bmip\s*=\s*([0-9]+)/),
		acip: pick(/\bAC\s*=\s*"([^"]*)"/),
		eport: pick(/eport\s*=\s*(-?\d+)/),
		eclass: pick(/eclass\s*=\s*(\d+)/),
		aolno: pick(/aolno\s*=\s*(\d+)/),
		v4serip: pick(/v4serip\s*=\s*'([^']*)'/),
		v46ip: pick(/v46ip\s*=\s*'([^']*)'/),
		cvid: pick(/\bcvid\s*=\s*(\d+)/),
		pvid: pick(/\bpvid\s*=\s*(\d+)/)
	}
}

function base(cfg, host, port) {
	return 'http://' + host + ':' + port
}

/* 从 ubind 串里解析账号绑定的设备：ubind="mac1='xx',ty1=0,mac2='yy',ty2=0,..." */
export function parseUbind(s) {
	const t = String(s || '')
	if (!t) return []
	const out = []
	const re = /mac(\d)\s*=\s*'([^']*)'/g
	let m = re.exec(t)
	while (m) {
		const mac = m[2].replace(/[^0-9a-fA-F]/g, '').toUpperCase()
		if (mac.length === 12) {
			const ty = new RegExp('ty' + m[1] + '\\s*=\\s*([0-9]+)').exec(t)
			out.push({ mac: mac, type: ty ? ty[1] : '' })
		}
		m = re.exec(t)
	}
	return out
}

/* ---------------- 状态查询：官方 /drcom/chkstatus ----------------
 * 直接给 JSON：uid / time / flow / stime / etime / v4ip / vid / ss1 / ubind ...
 * 比解析 HTML 页面可靠，而且 ubind 就是账号绑定的设备列表。
 */
export async function chkStatus(cfg, host) {
	const url = base(cfg, host, cfg.portalPort) + '/drcom/chkstatus?' +
		encodeQuery({ callback: 'dr1003', jsVersion: '4.X' })
	const r = await get(url, cfg.timeout)
	if (!r.body) return { ok: false, msg: '无响应：' + (r.error || ('HTTP ' + r.status)), ms: r.ms }
	const j = pickJsonp(r.body)
	if (!j) return { ok: false, msg: 'chkstatus 返回无法解析', ms: r.ms, raw: r.body }
	let uid = ''
	try {
		uid = String(j.uid == null ? '' : j.uid).trim()
	} catch (e) {
		uid = ''
	}
	return {
		ok: true, ms: r.ms, raw: r.body, data: j, online: !!uid, uid: uid,
		// ss1：AC 视角下本次请求来源的 MAC（12 位十六进制）。Android 10+ 起系统
		// 不再向三方 App 提供真实 MAC，这个字段是唯一不用权限的替补来源。
		ss1: String(j.ss1 == null ? '' : j.ss1).trim(),
		boundMacs: parseUbind(j.ubind),
		vars: {
			uid: uid,
			time: String(j.time == null ? '' : j.time),
			flow: String(j.flow == null ? '' : j.flow),
			stime: String(j.stime == null ? '' : j.stime),
			etime: String(j.etime == null ? '' : j.etime),
			v4ip: String(j.v4ip == null ? '' : j.v4ip),
			lip: String(j.lip == null ? '' : j.lip),
			vlanid: String(j.vid == null ? '' : j.vid)
		}
	}
}

/* ---------------- 官方登录（带接入身份字段） ----------------
 * 门户前端 JS（gzip 压缩，解开是明文）里，官方登录提交的数据带这些字段：
 *   wlan_user_ip / wlan_user_mac / wlan_ac_ip / wlan_ac_name / wlan_vlan_id / account_suffix
 * 其中 wlan_ac_name 与 wlan_ac_ip 客户端**只能从 AC 重定向的 URL 里拿到**：
 *   http://<门户>/a79.htm?wlanuserip=<本机IP>&wlanacname=<AC名>
 * 页面变量里没有、接口也不返回。实测本校区 AC 名 = CCLGXYW-D05-ME60-B。
 *
 * 不带这个字段时：在宿舍/路由器这一片接入上会被拒
 *   （msga = 本帐号只能在指定VLANID使用(4095.4095)），
 * 而学校自己的无线 CUSTE 不校验它 —— 这就是"只有 CUSTE 能自动登录"的原因。
 * 官方接口还有 JSONP 形态：GET /drcom/login?callback=dr1003，返回 JSON 而不是 HTML。
 */
export async function loginDrcomJson(cfg, host, dev) {
	const ip = (dev && dev.ip) || ''
	const q = {
		callback: 'dr1003',
		DDDDD: fullAccount(cfg),
		upass: cfg.password,
		'0MKKey': '123456',
		wlan_user_ip: ip,
		wlan_user_ipv6: '',
		wlan_user_mac: String((dev && dev.mac) || '').toUpperCase(),
		wlan_ac_ip: cfg.acIp || '',
		wlan_ac_name: cfg.acName || '',
		wlan_vlan_id: String(cfg.vlanId == null ? '' : cfg.vlanId),
		account_suffix: cfg.suffix || '',
		data_format: '0',
		login_method: '1',
		jsVersion: '4.X'
	}
	const url = base(cfg, host, cfg.portalPort) + '/drcom/login?' + encodeQuery(q)
	const r = await get(url, cfg.timeout)
	const tag = { proto: 'drcom_json', host: host, url: url, ms: r.ms, raw: r.body }
	if (!r.body) {
		return Object.assign(tag, { ok: false, msg: '无响应：' + (r.error || ('HTTP ' + r.status)) })
	}
	const j = pickJsonp(r.body)
	if (j) {
		// ★ 成功判据只能是 result === 1。
		// 官方接口在【被拒】时同样会回 uid（实测 uid=本账号、result=0、
		// msga="[01], 本帐号只能在指定VLANID使用(4095.4095)"），
		// 早先拿"有 uid 就算成功"是错的 —— 会把 AC 的拒绝显示成「登录成功」。
		let msga = String(j.msga == null ? '' : j.msga)
		// 该接口的 msg 在成功/失败时都可能是数字 "1"，不能当原因用
		if (!msga && typeof j.msg === 'string' && !/^\d+$/.test(j.msg)) msga = j.msg
		if (String(j.result) === '1') {
			return Object.assign(tag, { ok: true, msg: '登录成功（官方 /drcom/login JSONP）', boundMacs: parseUbind(j.ubind) })
		}
		if (/clientip online/i.test(msga)) {
			return Object.assign(tag, { ok: true, msg: '本机 IP 已在线（clientip online）' })
		}
		return Object.assign(tag, {
			ok: false, msgA: msga, reject: diagnose(msga),
			boundMacs: parseUbind(j.ubind),
			msg: msga ? explain(msga) : '官方接口未返回原因（result=' + String(j.result) + '）'
		})
	}
	// 不是 JSONP：可能又给了 HTML 结果页，退回 HTML 解析
	const msgA = pickMsgA(r.body)
	return Object.assign(tag, {
		ok: msgA ? false : null, msgA: msgA, reject: diagnose(msgA || r.body),
		boundMacs: parseBoundMacs(r.body),
		msg: msgA ? explain(msgA) : '返回无法判定，需查在线状态确认'
	})
}

/* 访问门户首页：既用来探测地址是否可达，也用来判断在线状态 */
export async function probeHost(cfg, host) {
	const url = base(cfg, host, cfg.portalPort) + '/'
	const r = await get(url, cfg.timeout)
	if (!r.body) {
		return { ok: false, host: host, url: url, ms: r.ms, status: r.status, error: r.error || ('HTTP ' + r.status) }
	}
	const vars = pickVars(r.body)
	let online = !!vars.uid
	let boundMacs = parseBoundMacs(r.body)
	let access = parseAccess(r.body)
	let ss1 = ''
	// 再用官方 chkstatus 复核一次：JSON 更可靠，还顺带给出账号绑定的设备和本机在 AC 视角的 MAC
	try {
		const cs = await chkStatus(cfg, host)
		if (cs.ok) {
			if (cs.online) {
				online = true
				for (const k in cs.vars) {
					if (cs.vars[k]) vars[k] = cs.vars[k]
				}
			}
			if (cs.boundMacs && cs.boundMacs.length) boundMacs = cs.boundMacs
			if (cs.ss1) ss1 = cs.ss1
		}
	} catch (e) {}
	return {
		ok: true, host: host, url: url, ms: r.ms, status: r.status, body: r.body,
		vars: vars, online: online, access: access, boundMacs: boundMacs, ss1: ss1
	}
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
			msg: '无响应：' + (r.error || ('HTTP ' + r.status)), reject: null }
	}
	const bound = parseBoundMacs(r.body)
	const access = parseAccess(r.body)
	if (/Dr\.COMWebLoginID_3\.htm/i.test(r.body)) {
		return { ok: true, proto: 'drcom', host: host, url: url, ms: r.ms, raw: r.body,
			boundMacs: bound, access: access, reject: null, msg: '登录成功（Dr.COM 表单）' }
	}
	const msgA = pickMsgA(r.body)
	if (/online/i.test(msgA) || /clientip online/i.test(r.body)) {
		return { ok: true, proto: 'drcom', host: host, url: url, ms: r.ms, raw: r.body,
			boundMacs: bound, access: access, reject: null, msg: '本机已在线，无需重登' }
	}
	// 失败：把 AC 的原话、判定出的原因、账号绑定的设备一起带回去
	const brief = {
		proto: 'drcom', host: host, url: url, ms: r.ms, raw: r.body,
		boundMacs: bound, access: access,
		page: (/Dr\.COMWebLoginID_(\d)\.htm/i.exec(r.body) || [])[1] || '',
		msgA: msgA
	}
	if (msgA) {
		// AC 明确给了提示 => 这次是确定的拒绝
		brief.ok = false
		brief.reject = diagnose(msgA)
		brief.msg = explain(msgA)
		return brief
	}
	// 没有提示文本 => 结果不明确，交给上层查在线状态复核
	brief.ok = null
	brief.reject = diagnose(r.body)
	brief.msg = '返回无法判定，需查在线状态确认'
	return brief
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
	let last = null
	const rounds = 1 + Math.max(0, parseInt(cfg.retry, 10) || 0)
	for (let round = 1; round <= rounds; round++) {
		if (round > 1) {
			if (onStep) onStep('第 ' + round + ' 轮重试')
			await sleep(1200)
		}
		const d = await detect(cfg, onStep)
		if (!d.ok) {
			return { ok: false, msg: d.msg, tried: tried, last: last }
		}
		// ★ Android 10+ 起系统不再向三方 App 提供真实 MAC（WifiManager 一律回
		// 02:00:00:00:00:00，读 /sys 也被 SELinux 挡）。空 MAC 会让 AC 建出一条
		// 「门户显示登录成功、但一条流量都不放」的假会话（2026-10-12 实测：
		// 路由器接入，result=1、MAC=000000000000、up/down=0、外网 ping 不通）。
		// chkstatus 的 ss1 是 AC 视角下本机 IP 的 MAC，顶上；登录成功后还会用
		// online_list 的本机会话再核一次。
		if (dev && !isMac(dev.mac) && isMac(d.ss1)) {
			// 直接改传入的对象：页面上的「本机 MAC」要跟着变成这个值
			dev.mac = String(d.ss1).toUpperCase()
			dev.macFrom = 'ac'
			if (onStep) onStep('系统未提供 MAC（Android 10+ 限制），改用 AC 视角 MAC：' + dev.mac)
		}
		if (d.online) {
			return { ok: true, host: d.host, vars: d.vars, body: d.body, access: d.access, proto: 'none',
				msg: '已在线，无需登录', tried: tried }
		}
		// 顺序：官方的 /drcom/login(JSONP，带 AC 名称) → eportal JSONP → 经典表单
		// 带接入身份字段的那条放最前：宿舍/路由器这片接入只认它。
		const orders = cfg.protocol === 'drcom' ? ['drcom_json', 'drcom']
			: cfg.protocol === 'jsonp' ? ['jsonp', 'drcom_json'] : ['drcom_json', 'jsonp', 'drcom']
		for (let i = 0; i < orders.length; i++) {
			const proto = orders[i]
			const label = proto === 'drcom_json' ? '官方 /drcom/login（JSONP，带 AC 名称）'
				: proto === 'drcom' ? '经典 Dr.COM 表单' : 'eportal JSONP'
			if (onStep) onStep('尝试 ' + label + ' 登录')
			const res = proto === 'drcom_json' ? await loginDrcomJson(cfg, d.host, dev)
				: proto === 'drcom' ? await loginDrcom(cfg, d.host, dev)
					: await loginJsonp(cfg, d.host, dev)
			last = res
			tried.push({ proto: proto, msg: res.msg, ms: res.ms })
			if (onStep) onStep(res.msg)
			if (res.ok === true) {
				return { ok: true, host: d.host, proto: proto, msg: res.msg, raw: res.raw,
					boundMacs: res.boundMacs, access: res.access, tried: tried }
			}
			if (res.ok === null) {
				const chk = await probeHost(cfg, d.host)
				if (chk.ok && chk.online) {
					return { ok: true, host: d.host, proto: proto, vars: chk.vars, body: chk.body,
						access: chk.access, msg: '已在线（由状态复核确认）', tried: tried }
				}
			}
			// 账号层面的拒绝（VLAN 绑定 / 账号不存在）换个协议也一样被拒，别再来回撞
			if (res.reject && res.reject.fatal) {
				if (onStep) onStep('判定为账号层面的限制，停止重试', 'warn')
				return { ok: false, fatal: true, msg: '登录失败：' + res.msg, tried: tried, last: res }
			}
		}
	}
	const msg = tried.length ? tried[tried.length - 1].msg : '未知原因'
	return { ok: false, msg: '登录失败：' + msg, tried: tried, last: last }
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
