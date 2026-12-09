/**
 * 配置：默认值、读写、预设
 *
 * 账号与密码默认留空 —— 首次启动会引导填写，保存后本地留存，
 * 之后每次启动沿用同一份凭据，不再重复输入。
 * 想跳过这一步，把 PRESET 里的 account / password 填上即可。
 */

const KEY = 'cn_config_v1'
const KEY_INIT = 'cn_inited_v1'

/* 版本号：界面和技术细节里都会显示，方便你确认装的是哪一版 */
export const APP_VERSION = '2.2.0'

/* 长春理工大学预设 */
export const PRESET = {
	account: '',
	password: '',
	suffix: '',                 // 运营商后缀：校园用户 ''，电信 '@dx'，联通 '@lt'
	portalHosts: '172.16.30.98',
	portalPort: 80,
	authPort: 801,
	protocol: 'auto',           // auto / drcom / jsonp
	acName: 'CCLGXYW-D05-ME60-B', // 接入设备(AC/BAS)名称 —— 官方登录必带，见下
	acIp: '',                   // 同上，AC 的 IP；不知道就留空
	vlanId: '',                 // 本机接入 VLAN（门户首页 vlanid 字段），留空即不带
	localIp: '',                // 留空自动识别
	localMac: '',               // 留空自动识别
	cachedIp: '',               // 自动识别失败时的兜底：上次取到的 IP（程序自己写）
	lastGoodSsid: '',           // 上次成功登录时所在的 WiFi 名（程序自己写）
	lastGoodAt: '',             // 上次成功登录时间（程序自己写）
	timeout: 8,
	checkInterval: 30,          // 前台心跳间隔（秒）
	retry: 2,                   // 登录失败重试次数（遇到账号级拒绝时会提前停止，不会来回撞）
	cooldownSec: 300,           // ★ 被判为账号级拒绝后，多久之内不再尝试登录（默认 5 分钟）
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
	{ label: '校园联通 @lt', value: '@lt' },
	{ label: '校园移动 @cmcc', value: '@cmcc' },
	{ label: '校园移动 @yd', value: '@yd' }
]

/* 后缀怎么选（实测结论） */
export const SUFFIX_NOTE = '这个账号实测是「校园用户（无后缀）」。加 @cmcc / @yd 会返回 userid error1（账号不存在）'
	+ ' —— 只有运营商宽带的账号才需要后缀。'

/* 「接入设备(AC)名称」这一项该怎么理解（2026-09-14 实测修正）
 *
 * 原先的判断（"不带这个名字所以被拒"）已被实测推翻：
 *   在笔记本所在的接入上，带 / 不带 wlan_ac_name 各发一次，AC 的应答【一字不差】，
 *   两次都是 result=0、msga="[01], 本帐号只能在指定VLANID使用(4095.4095)"。
 * 所以这个名字不是能不能登的原因。仍然保留它，是因为官方门户网页确实会带（跟着格式走没坏处）。
 * 真正决定成败的是【接入这条路】：学校自己的无线 CUSTE / 学校自己的网口可以，
 * 自接路由器或别的 WiFi 会返回上面那条 VLAN 拒绝。
 */
export const AC_NAME_NOTE = '官方门户网页登录时会带这个名称（AC/BAS 的名字），所以本工具也跟着带。\n'
	+ '但实测：带与不带，AC 的应答完全一样 —— 它不是能不能登录的原因（详见 使用说明）。\n'
	+ '名字来自 AC 重定向浏览器时给出的网址：\n'
	+ 'http://172.16.30.98/a79.htm?wlanuserip=你的IP&wlanacname=这里就是AC名\n'
	+ '本工具在未认证时会自动去抓（抓不到就用这里填的值）。'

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
