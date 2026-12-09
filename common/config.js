/**
 * 配置：默认值、读写、预设
 *
 * 账号与密码默认留空 —— 首次启动会引导填写，保存后本地留存，
 * 之后每次启动沿用同一份凭据，不再重复输入。
 * 想跳过这一步，把 PRESET 里的 account / password 填上即可。
 */

const KEY = 'cn_config_v1'
const KEY_INIT = 'cn_inited_v1'

/* 长春理工大学预设 */
export const PRESET = {
	account: '',
	password: '',
	suffix: '',                 // 运营商后缀：校园用户 ''，电信 '@dx'，联通 '@lt'
	portalHosts: '172.16.30.98',
	portalPort: 80,
	authPort: 801,
	protocol: 'auto',           // auto / drcom / jsonp
	localIp: '',                // 留空自动识别
	localMac: '',               // 留空自动识别
	cachedIp: '',               // 自动识别失败时的兜底：上次取到的 IP（程序自己写）
	timeout: 8,
	checkInterval: 30,          // 前台心跳间隔（秒）
	retry: 2,                   // 登录失败重试次数
	autoLogin: true,
	heartbeat: true,
	onlyOnWifi: false,
	wifiKeywords: 'CUST,cust,长春理工',
	sendExtraParams: false,     // 登录时附带 wlan_user_ip / wlan_user_mac
	quitAfterLogin: false,
	vibrate: true,
	showRaw: true
}

export const SUFFIX_OPTIONS = [
	{ label: '校园用户（无后缀）', value: '' },
	{ label: '校园电信 @dx', value: '@dx' },
	{ label: '校园联通 @lt', value: '@lt' }
]

export const PROTOCOL_OPTIONS = [
	{ label: '自动（先 Dr.COM，失败再试 JSONP）', value: 'auto' },
	{ label: '仅 Dr.COM 表单 /drcom/login', value: 'drcom' },
	{ label: '仅新版 JSONP /eportal/portal/login', value: 'jsonp' }
]

function num(v, d) {
	const n = Number(v)
	return isFinite(n) && n > 0 ? n : d
}

export function loadConfig() {
	let saved = {}
	try {
		saved = uni.getStorageSync(KEY) || {}
	} catch (e) {
		saved = {}
	}
	const cfg = Object.assign({}, PRESET, saved)
	cfg.timeout = num(cfg.timeout, PRESET.timeout)
	cfg.checkInterval = num(cfg.checkInterval, PRESET.checkInterval)
	cfg.portalPort = num(cfg.portalPort, PRESET.portalPort)
	cfg.authPort = num(cfg.authPort, PRESET.authPort)
	cfg.retry = Math.max(0, Math.min(9, parseInt(cfg.retry, 10) || 0))
	cfg.account = String(cfg.account || '').trim()
	cfg.password = String(cfg.password || '')
	cfg.portalHosts = String(cfg.portalHosts || '').trim()
	return cfg
}

export function saveConfig(cfg) {
	try {
		uni.setStorageSync(KEY, cfg)
		return true
	} catch (e) {
		return false
	}
}

export function resetConfig() {
	try {
		uni.removeStorageSync(KEY)
	} catch (e) {}
	return Object.assign({}, PRESET)
}

/* 账号密码是否齐备 */
export function ready(cfg) {
	return !!(cfg && cfg.account && cfg.password)
}

/* 是否已完成首次填写（用于决定要不要显示引导） */
export function inited() {
	try {
		return uni.getStorageSync(KEY_INIT) === 1
	} catch (e) {
		return false
	}
}

export function markInited() {
	try {
		uni.setStorageSync(KEY_INIT, 1)
	} catch (e) {}
}

/* "172.16.30.98, 172.16.30.99" -> ['172.16.30.98', '172.16.30.99'] */
export function hostList(cfg) {
	return String((cfg && cfg.portalHosts) || '')
		.split(/[,，;\s]+/)
		.filter(function (s) { return !!s })
}

/* 登录用的完整账号（含运营商后缀） */
export function fullAccount(cfg) {
	return String(cfg.account || '') + String(cfg.suffix || '')
}

export function maskPassword(p) {
	p = String(p || '')
	return p ? new Array(Math.min(p.length, 12) + 1).join('•') : '（未设置）'
}
