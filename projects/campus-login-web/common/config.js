/**
 * 配置：默认值、读写
 *
 * 与 V2.0 的区别：这里的账号密码只用于「填进门户网页的输入框」，
 * 不再参与任何接口签名 / 协议拼接，所以后缀、AC 名、VLAN 这些参数全部不需要。
 */

const KEY = 'wl_config_v1'

export const APP_VERSION = '1.0.0'

export const PRESET = {
	account: '',
	password: '',
	portalUrl: 'http://172.16.30.98/',
	retry: 4,             // 登录失败后：返回登录页再试几次
	submitWaitMs: 4500,   // 点下登录后等多久判定结果（毫秒）
	retryGapMs: 1500,     // 两次尝试之间的间隔
	autoStart: false      // 打开 App 是否立即开始
}

function num(v, d, min, max) {
	const n = parseInt(v, 10)
	if (!isFinite(n)) return d
	return Math.max(min, Math.min(max, n))
}

export function loadConfig() {
	let saved = {}
	try {
		saved = uni.getStorageSync(KEY) || {}
	} catch (e) {
		saved = {}
	}
	const cfg = Object.assign({}, PRESET, saved)
	cfg.account = String(cfg.account || '').trim()
	cfg.password = String(cfg.password || '')
	cfg.portalUrl = String(cfg.portalUrl || '').trim() || PRESET.portalUrl
	if (!/^https?:\/\//i.test(cfg.portalUrl)) cfg.portalUrl = 'http://' + cfg.portalUrl
	cfg.retry = num(cfg.retry, PRESET.retry, 0, 9)
	cfg.submitWaitMs = num(cfg.submitWaitMs, PRESET.submitWaitMs, 1500, 20000)
	cfg.retryGapMs = num(cfg.retryGapMs, PRESET.retryGapMs, 300, 10000)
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

export function ready(cfg) {
	return !!(cfg && cfg.account && cfg.password)
}
