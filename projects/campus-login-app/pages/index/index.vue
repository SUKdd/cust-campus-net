<template>
	<view class="page">
		<!-- 标题 -->
		<view class="brand">
			<image class="brand-logo" src="/static/logo.png" mode="aspectFit" />
			<view class="brand-txt">
				<text class="brand-name">长春理工大学校园网</text>
				<text class="brand-sub">Dr.COM EPortal · {{ host || (cfg && cfg.portalHosts) || '未连接' }} · v{{ version }}</text>
			</view>
		</view>

		<!-- 状态 -->
		<view class="hero" :class="state">
			<text class="hero-title">{{ title }}</text>
			<text class="hero-sub">{{ sub }}</text>
			<view class="acts">
				<view class="btn ghost" :class="{ off: busy }" @click="onLogout">注销</view>
				<view class="btn" :class="{ off: busy }" @click="onCheck">检测</view>
				<view class="btn primary" :class="{ off: busy }" @click="onLogin">登录</view>
			</view>
		</view>

		<!-- 首次使用：引导填写账号密码 -->
		<view v-if="state === 'needaccount'" class="card">
			<text class="card-h">首次使用</text>
			<text class="card-p">需要填写校园网账号与密码。保存后本地留存，之后每次启动自动使用，不再重复输入。</text>
			<view class="btn primary wide" @click="openConfig">去填写</view>
		</view>

		<!-- 判定结果：登录被拒时，这块直接说清原因和该怎么办 -->
		<view v-if="diag" class="card diag">
			<text class="card-h">登录被拒 · {{ diag.title }}</text>
			<text class="card-p">{{ diag.detail }}</text>
			<text class="card-p advice">{{ diag.advice }}</text>
			<text class="card-p mono-line">AC 原话：{{ diag.raw || '（未给出文本）' }}</text>
		</view>

		<!-- 账号绑定的设备：从登录失败页里解析出来的 -->
		<view v-if="boundMacs.length" class="sec">
			<text class="sec-t">账号已绑定的设备（{{ boundMacs.length }} 台）</text>
			<view class="grid">
				<view class="cell" v-for="(b, i) in boundMacs" :key="i">
					<text class="cell-k">{{ b.type === '0' ? '电脑' : ('终端类型 ' + b.type) }}</text>
					<text class="cell-v mono">{{ fmtMac(b.mac) }}</text>
				</view>
			</view>
			<text class="hint" :class="{ warn: !macBound }">本机 MAC {{ dev.mac ? fmtMac(dev.mac) : '未取到' }}{{ macBound ? '：在绑定列表里。' : '：不在绑定列表里。' }}{{ macBound ? '' : '账号按 MAC 绑定，本机不在列表里时 AC 也会拒 —— 需去学校自助服务页把这台设备加进去。' }}</text>
		</view>

		<!-- 本次流程 -->
		<view class="sec" v-if="steps.length">
			<text class="sec-t">本次流程</text>
			<view class="steps">
				<view class="step" v-for="(s, i) in steps" :key="i">
					<text class="step-t">{{ s.t }}</text>
					<text class="step-x" :class="s.kind">{{ s.text }}</text>
				</view>
			</view>
		</view>

		<!-- 关键参数 -->
		<view class="sec">
			<text class="sec-t">当前参数</text>
			<view class="grid">
				<view class="cell" v-for="(r, i) in rows" :key="i">
					<text class="cell-k">{{ r.k }}</text>
					<text class="cell-v" :class="{ mono: r.mono }">{{ r.v }}</text>
				</view>
			</view>
			<text v-if="!dev.ip && dev.ipErrs && dev.ipErrs.length" class="hint">本机 IP 未取到：{{ dev.ipErrs.join('；') }}
可在「参数设置」里手动填写本机 IP。</text>
		</view>

		<!-- 在线会话 -->
		<view class="sec">
			<view class="sec-head">
				<text class="sec-t">账号在线设备</text>
				<text class="sec-btn" @click="loadSessions">刷新</text>
			</view>
			<view v-if="!sessions || !sessions.length" class="empty">{{ sessMsg || '该账号当前无在线会话' }}</view>
			<view v-else>
				<view class="dev" v-for="(s, i) in sessions" :key="i" :class="{ self: s.isSelf }">
					<view class="dev-r1">
						<text class="dev-ip">{{ s.ip }}</text>
						<text class="tag" :class="s.isSelf ? 'self' : 'other'">{{ s.isSelf ? '本机' : '其他设备' }}</text>
						<text v-if="s.perceive" class="tag plain">无感知</text>
						<text v-if="s.randomMac" class="tag plain">随机 MAC</text>
					</view>
					<text class="dev-r2">{{ s.mac }} · {{ s.since }} 起 · 在线 {{ fmtDur(s.seconds) }} · AC 计流量 {{ fmtBytes(s.up + s.down) }}</text>
				</view>
			</view>
		</view>

		<!-- 原始返回 -->
		<view class="sec" v-if="raw">
			<view class="sec-head">
				<text class="sec-t">原始返回</text>
				<text class="sec-btn" @click="showRaw = !showRaw">{{ showRaw ? '收起' : '展开' }}</text>
			</view>
			<text v-if="!showRaw" class="hint">末次请求的响应，共 {{ raw.length }} 字符。服务端为 GBK，中文可能乱码，不影响判定。</text>
			<view v-else class="raw"><text class="raw-t">{{ rawShown }}</text></view>
		</view>

		<!-- 入口 -->
		<view class="foot">
			<view class="btn" @click="openConfig">参数设置</view>
			<view class="btn" @click="openDebug">接口调试</view>
			<view class="btn" @click="copyDiag">复制诊断</view>
		</view>
		<text class="ver">自动登录 {{ autoText }} · 已运行 {{ runCount }} 次</text>
	</view>
</template>

<script>
	import { loadConfig, saveConfig, ready, fullAccount, maskPassword, APP_VERSION } from '../../common/config.js'
	import { fmtDuration, humanBytes, truncate, nowText, ip2int, logStep, logRaw } from '../../common/net.js'
	import { doLogin as loginFlow, logoutDrcom, querySessions, probeHost, fmtMac, parseAccess } from '../../common/campusnet.js'
	import { resolve, onCampusWifi, pickMacFromSessions } from '../../common/device.js'

	/* 本机 IP 是从哪儿来的，显示给人看 */
	const IP_SRC = { manual: '手动指定', auto: '自动识别', cache: '上次缓存', none: '未取到' }
	const IPV4 = /^\d{1,3}(\.\d{1,3}){3}$/

	export default {
		data() {
			return {
				cfg: null,
				state: 'idle',
				title: '待检测',
				sub: '自动登录将在启动后执行',
				steps: [],
				runCount: 0,
				version: APP_VERSION,
				diag: null,
				boundMacs: [],
				access: {},
				busy: false,
				lastRun: 0,
				dev: { ip: '', mac: '', ssid: '' },
				host: '',
				vars: {},
				online: false,
				raw: '',
				showRaw: false,
				sessions: null,
				sessMsg: '',
				/* 本机自己的那条会话（按 IP 认）。chkstatus 的 time/stime 是账号级的，
				 * 会显示成别的设备的上线时间，所以在线时长和起算时间要用本机会话的 */
				ownSession: null,
				elapsedBase: 0,
				elapsedAt: 0,
				elapsedText: '--',
				timer: null,
				beatTimer: null,
				quitTimer: null,
				/* 被判为账号级拒绝后的冷却截止时间戳（毫秒）。冷却期内只探状态，不再发登录请求 */
				cooldownUntil: 0
			}
		},
		computed: {
			autoText() {
				return this.cfg && this.cfg.autoLogin ? '已开启' : '已关闭'
			},
			/* 本机 MAC 是否在账号的绑定列表里 */
			macBound() {
				if (!this.dev.mac || !this.boundMacs.length) return false
				const me = String(this.dev.mac).replace(/[^0-9a-fA-F]/g, '').toUpperCase()
				for (let i = 0; i < this.boundMacs.length; i++) {
					if (this.boundMacs[i].mac === me) return true
				}
				return false
			},
			rawShown() {
				return truncate(this.raw, 4000)
			},
			rows() {
				const v = this.vars || {}
				const cfg = this.cfg || {}
				const ac = this.access || {}
				return [
					{ k: '账号', v: fullAccount(cfg) || '--', mono: true },
					{ k: '密码', v: maskPassword(cfg.password) },
					{ k: '本机 IP', v: this.dev.ip ? (this.dev.ip + ' · ' + (IP_SRC[this.dev.ipSource] || '')) : '未取到', mono: true },
					{ k: '本机 MAC', v: this.dev.mac ? (fmtMac(this.dev.mac) + (this.dev.macFrom === 'ac' ? ' · 来自 AC(ss1)' : (this.dev.macFrom === 'manual' ? ' · 手动指定' : (this.dev.macFrom === 'wifi' ? ' · 系统接口' : '')))) : '未取到', mono: true },
					{ k: '当前 WiFi', v: this.dev.ssid || '未取到' },
					{ k: '上次成功 WiFi', v: cfg.lastGoodSsid ? (cfg.lastGoodSsid + (cfg.lastGoodAt ? ' · ' + cfg.lastGoodAt : '')) : '（还没成功过）' },
					{ k: '认证服务器', v: this.host || cfg.portalHosts || '--', mono: true },
					{ k: '接入设备(AC)', v: cfg.acName || '未设置（宿舍/路由器接入会被拒）' },
					{ k: '接入节点', v: v.NID || '--' },
					{ k: '本机 VLAN', v: (ac.vlanid === undefined || ac.vlanid === '') ? '--' : String(ac.vlanid) },
					{ k: '接入设备编号', v: ac.aolno || '--' },
					{ k: '在线时长', v: this.elapsedText },
					{ k: '本次流量', v: this.online ? humanBytes(v.flow) : '--' },
					{ k: '上线时间', v: (this.ownSession && this.ownSession.since) || v.stime || '--' },
					{ k: '会话 IP', v: v.v4ip || '--', mono: true },
					{ k: '协议偏好', v: cfg.protocol || '--' },
					{ k: '版本', v: 'v' + this.version }
				]
			}
		},
		onLoad() {
			this.cfg = loadConfig()
		},
		onShow() {
			// 启动、回到前台、从参数页返回都会走到这里
			this.cfg = loadConfig()
			if (!ready(this.cfg)) {
				this.state = 'needaccount'
				this.title = '未配置账号'
				this.sub = '填写账号与密码后自动登录'
				this.steps = []
				logRaw('onShow', '账号未配置，停在 needaccount')
				return
			}
			this.startTick()
			this.startBeat()
			if (this.busy) { logRaw('onShow', '正在忙，跳过本次自动登录'); return }
			if (Date.now() - this.lastRun < 8000) { logRaw('onShow', '距上次运行不足 8 秒，跳过'); return }
			if (this.cfg.autoLogin) {
				if (this.cooldownUntil > Date.now()) {
					const d = new Date(this.cooldownUntil)
					const p2 = function (n) { return n < 10 ? '0' + n : '' + n }
					logRaw('onShow', '冷却期内（到 ' + p2(d.getHours()) + ':' + p2(d.getMinutes()) +
						'），不自动重登；想立刻试就点「登录」')
					this.state = 'offline'
					this.title = '已掉线'
					this.sub = '被 AC 拒绝 · ' + p2(d.getHours()) + ':' + p2(d.getMinutes()) +
						' 之后再试一次（点「登录」可立刻重试）'
					return
				}
				logRaw('onShow', 'autoLogin=on → 启动自动登录')
				this.run('启动自动登录')
			} else {
				logRaw('onShow', 'autoLogin=off → 等用户点「登录」')
				this.state = 'idle'
				this.title = '待检测'
				this.sub = '自动登录已关闭，点「登录」手动认证'
			}
		},
		onHide() {
			this.stopTimers()
		},
		onUnload() {
			this.stopTimers()
		},
		methods: {
			fmtDur: fmtDuration,
			fmtBytes: humanBytes,

			addStep(text, kind) {
				this.steps.push({ t: nowText(), text: text, kind: kind || '' })
				if (this.steps.length > 40) this.steps.shift()
				logStep(kind, text)
			},
			startTick() {
				if (this.timer) return
				const self = this
				this.timer = setInterval(function () { self.tick() }, 1000)
			},
			startBeat() {
				if (this.beatTimer || !this.cfg || !this.cfg.heartbeat) return
				const self = this
				const sec = Math.max(10, Number(this.cfg.checkInterval) || 30)
				this.beatTimer = setInterval(function () {
					if (!self.busy) self.quietCheck()
				}, sec * 1000)
			},
			stopTimers() {
				if (this.timer) { clearInterval(this.timer); this.timer = null }
				if (this.beatTimer) { clearInterval(this.beatTimer); this.beatTimer = null }
				if (this.quitTimer) { clearTimeout(this.quitTimer); this.quitTimer = null }
			},
			tick() {
				if (!this.elapsedBase) { this.elapsedText = '--'; return }
				const extra = Math.max(0, Math.floor(Date.now() / 1000) - this.elapsedAt)
				this.elapsedText = fmtDuration(this.elapsedBase + extra)
			},

			hostOf() {
				const cfg = this.cfg || {}
				if (this.host) return this.host
				return String(cfg.portalHosts || '').split(/[,，\s]+/)[0] || ''
			},

			async run(reason) {
				if (this.busy) return
				this.busy = true
				this.lastRun = Date.now()
				this.runCount++
				const cfg = this.cfg
				try {
					this.addStep((reason || '开始') + '｜账号 ' + fullAccount(cfg))
					logRaw('cfg', JSON.stringify({
						acName: cfg.acName, acIp: cfg.acIp, vlanId: cfg.vlanId,
						protocol: cfg.protocol, portalHosts: cfg.portalHosts,
						portalPort: cfg.portalPort, authPort: cfg.authPort,
						suffix: cfg.suffix, autoLogin: !!cfg.autoLogin,
						onlyOnWifi: !!cfg.onlyOnWifi, wifiKeywords: cfg.wifiKeywords,
						localIp: cfg.localIp, localMac: cfg.localMac,
						heartbeat: !!cfg.heartbeat, checkInterval: cfg.checkInterval
					}))

			// 1. 设备信息
				const dev = resolve(cfg)
				this.dev = dev
				logRaw('dev', JSON.stringify(dev))
				const macSrc = dev.macFrom === 'manual' ? '（手动指定）'
					: dev.macFrom === 'wifi' ? '（系统）'
						: dev.macFrom === 'sys' ? '（sysfs）' : ''
				this.addStep('本机 IP ' + (dev.ip || '未取到') + '（' + (IP_SRC[dev.ipSource] || '-') + '）' +
					' · MAC ' + (dev.mac || '未取到') + macSrc + (dev.ssid ? ' · WiFi ' + dev.ssid : ''))
					if (!dev.ip && dev.ipErrs && dev.ipErrs.length) {
						this.addStep('本机 IP 取不到的原因：' + dev.ipErrs.join('；'), 'warn')
					}

					// 2. 仅在指定 WiFi 下登录
					if (cfg.onlyOnWifi && !onCampusWifi(cfg)) {
						this.state = 'offline'
						this.title = '未在校园网 WiFi'
						this.sub = '按设置跳过登录（限定 SSID 关键字：' + cfg.wifiKeywords + '）'
						this.addStep('命中「仅在指定 WiFi 下登录」，跳过', 'warn')
						return
					}

					// 3. 登录
					this.state = 'running'
					this.title = '正在登录'
					this.sub = '探测认证服务器…'
					const self = this
					const res = await loginFlow(cfg, dev, function (t) { self.addStep(t) })
					this.host = res.host || this.host
					this.raw = res.raw || this.raw

					if (!res.ok) {
						this.online = false
						this.elapsedBase = 0
						this.state = 'offline'
						this.title = '登录失败'
						this.sub = res.msg || '未知原因'
						this.addStep(res.msg, 'err')
						logRaw('raw', this.raw)
						logRaw('fail', 'fatal=' + !!res.fatal +
							' msgA=' + ((res.last && res.last.msgA) || '') +
							' reject=' + ((res.last && res.last.reject && res.last.reject.title) || '-') +
							' bound=' + (((res.last && res.last.boundMacs) || [])
								.map(function (b) { return b.mac }).join(',') || '-'))
						// 把 AC 的原话、判定出的原因、账号绑定的设备都留下来
						const lastRes = res.last || {}
						if (lastRes.raw) this.raw = lastRes.raw
						this.boundMacs = lastRes.boundMacs || []
						if (lastRes.access) this.access = lastRes.access
						if (lastRes.reject) {
							this.diag = Object.assign({}, lastRes.reject, { raw: lastRes.msgA || res.msg })
							this.title = res.fatal ? '本机在这片网络用不了' : '登录被拒'
							this.sub = lastRes.reject.title
						} else {
							this.diag = null
						}
						await this.loadSessions()
						if (this.diag) this.checkSsid()
						else this.diagnose()
						// ★ 被判为账号级拒绝（VLAN 绑定 / 账号不存在这类）时进入冷却：
						// 一直每 30 秒猛撞只会一直撞在 AC 的处罚窗口里。
						// 开源实现（如 usx-campus-auth）对"设备数/limit"这类拒绝也是这个做法：先等，再试。
						if (res.fatal || (lastRes && lastRes.reject)) {
							const sec = Math.max(30, parseInt(cfg.cooldownSec, 10) || 300)
							this.cooldownUntil = Date.now() + sec * 1000
							const d = new Date(this.cooldownUntil)
							const p2 = function (n) { return n < 10 ? '0' + n : '' + n }
							this.sub = '被 AC 拒绝 · ' + p2(d.getHours()) + ':' + p2(d.getMinutes()) +
								' 之后再试一次（冷却 ' + Math.round(sec / 60) + ' 分钟，期间只探状态不发登录）'
							this.addStep('进入 ' + Math.round(sec / 60) + ' 分钟冷却：' + this.diag.title, 'warn')
							logRaw('cooldown', '直到 ' + d.toLocaleTimeString() + '（' + sec + 's）')
						}
						return
					}

					// 4. 复核在线状态
					const chk = await probeHost(cfg, res.host)
					if (chk.boundMacs && chk.boundMacs.length) this.boundMacs = chk.boundMacs
					this.applyVars(chk.ok ? chk.vars : res.vars, res.raw || res.body || (chk && chk.body))
					if (!chk.ok || !this.online) {
						this.state = 'offline'
						this.title = '仍未在线'
						this.sub = '接口回了 result=1，但复核时仍未在线（可能生效有延迟，可再点一次）'
						this.addStep('状态复核：未在线', 'warn')
						logRaw('raw', res.raw || res.body || this.raw)
						return
					}
				this.setOnline()
				this.cooldownUntil = 0
				this.addStep('已在线', 'ok')
				await this.loadSessions()
				// 会话列表回来后，用本机自己的那条会话刷新「起算时间」
				this.setOnline()
				this.applyOwnSession()

					if (cfg.vibrate) {
						try { uni.vibrateShort({}) } catch (e) {}
					}
					if (cfg.quitAfterLogin) {
						this.addStep('按设置自动退出应用')
						this.quitTimer = setTimeout(function () {
							try { plus.runtime.quit() } catch (e) {}
						}, 1200)
					}
				} catch (e) {
					this.state = 'error'
					this.title = '运行异常'
					this.sub = String((e && e.message) || e)
					this.addStep('异常：' + this.sub, 'err')
				} finally {
					this.busy = false
					logRaw('state', this.state + ' | ' + this.title + ' | ' + this.sub, 600)
				}
			},

			applyVars(vars, body) {
				if (vars) this.vars = vars
				if (body) {
					if (!this.raw) this.raw = body
					// 顺手把本机的接入信息（VLAN / 接入设备编号）也解析出来
					const a = parseAccess(body)
					if (a && (a.vlanid !== '' || a.aolno !== '' || a.eclass !== '')) this.access = a
				}
				this.online = !!(this.vars && this.vars.uid)
				if (this.online) {
					this.elapsedBase = parseInt(this.vars.time, 10) || 0
					this.elapsedAt = Math.floor(Date.now() / 1000)
					this.tick()
					this.rememberIp(this.vars.v4ip)
					this.rememberSsid(this.dev.ssid)
				}
			},

			/* 自动识别拿不到 IP 时，用 AC 回传的会话 IP 兜底并记住 —— 下次就不用再猜 */
			rememberIp(v4) {
				const ip = String(v4 || '')
				if (!IPV4.test(ip)) return
				const cfg = this.cfg
				if (!cfg || cfg.localIp) return
				if (cfg.cachedIp === ip) return
				if (this.dev.ipSource !== 'none' && this.dev.ipSource !== 'cache') return
				const next = Object.assign({}, cfg, { cachedIp: ip })
				this.cfg = next
				this.dev.ip = ip
				this.dev.ipSource = 'cache'
				saveConfig(next)
			},

			/* 记下登录成功时所在的 WiFi —— 下次在别的 SSID 上失败时能提醒 */
			rememberSsid(ssid) {
				const s = String(ssid || '')
				if (!s) return
				const cfg = this.cfg
				if (!cfg || cfg.lastGoodSsid === s) return
				const d = new Date()
				const p = function (n) { return n < 10 ? '0' + n : '' + n }
				const at = d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' +
					p(d.getHours()) + ':' + p(d.getMinutes())
				const next = Object.assign({}, cfg, { lastGoodSsid: s, lastGoodAt: at })
				this.cfg = next
				saveConfig(next)
			},

			/* 现在这片 WiFi 和上次成功登录的不是同一个时，补一句提醒 */
			checkSsid() {
				if (!this.diag) return
				const cur = this.dev.ssid || ''
				const good = (this.cfg && this.cfg.lastGoodSsid) || ''
				if (!cur || !good || cur === good) return
				const extra = '另外：上次登录成功是在「' + good + '」' +
					((this.cfg && this.cfg.lastGoodAt) ? '（' + this.cfg.lastGoodAt + '）' : '') +
					'，现在连的是「' + cur + '」—— 不是同一片网络。'
				this.diag = Object.assign({}, this.diag, { advice: this.diag.advice + ' ' + extra })
			},

			/* 失败后补一句人话：账号被别的设备占着是最常见的原因 */
			diagnose() {
				const list = this.sessions || []
				if (!list.length) return
				let mine = 0
				for (let i = 0; i < list.length; i++) {
					if (list[i].isSelf) mine++
				}
				if (!this.dev.ip) {
					this.sub += '｜查到 ' + list.length + ' 条在线会话，但本机 IP 未知，无法判断哪条属于本机。'
				} else if (!mine) {
					this.sub += '｜同账号另有 ' + list.length + ' 条设备会话在线；Dr.COM 不允许同账号重复认证。'
				}
			},
		setOnline() {
			this.state = 'online'
			this.title = '已在线'
			const t = (this.ownSession && this.ownSession.since) || (this.vars && this.vars.stime) || ''
			this.sub = '本机 ' + (this.dev.ip || '--') + (t ? ' · 会话起算 ' + t : '')
		},

		/* 拿到会话列表后，用本机 IP 那条会话校准在线时长（chkstatus 的 time 是账号级） */
		applyOwnSession() {
			if (this.ownSession && this.ownSession.seconds) {
				this.elapsedBase = this.ownSession.seconds
				this.elapsedAt = Math.floor(Date.now() / 1000)
				this.tick()
			}
		},

		async loadSessions() {
			const host = this.hostOf()
			if (!host) { this.sessions = []; this.sessMsg = '未配置门户地址'; return }
			this.sessMsg = '查询中…'
			const r = await querySessions(this.cfg, host, this.dev)
			this.sessions = r.list || []
			this.sessMsg = r.msg || ''
			// AC 的会话列表给出的 MAC 最准，用它补上本机 MAC
			this.ownSession = null
			if (r.list && r.list.length) {
				const m = pickMacFromSessions(r.list, this.dev.ip)
				if (m) this.dev.mac = m
				for (let i = 0; i < r.list.length; i++) {
					if (r.list[i].ip && r.list[i].ip === this.dev.ip) { this.ownSession = r.list[i]; break }
				}
			}
			this.applyOwnSession()
		},

			/* 心跳：只查状态，掉线才重登 */
			async quietCheck() {
				const host = this.hostOf()
				if (!host) { logRaw('beat', '没有可用门户地址，跳过心跳', 200); return }
				const p = await probeHost(this.cfg, host)
				logRaw('beat', 'ok=' + p.ok + ' online=' + p.online +
					(p.error ? ' err=' + p.error : '') +
					((p.vars && p.vars.uid) ? ' uid=' + p.vars.uid : ''), 300)
				if (!p.ok) {
					if (this.state === 'online') {
						this.state = 'error'
						this.title = '认证服务器不可达'
						this.sub = p.error || ''
					}
					return
				}
				this.host = p.host
				if (p.online) {
					this.applyVars(p.vars, p.body)
					this.setOnline()
					this.cooldownUntil = 0
					return
				}
				this.online = false
				this.elapsedBase = 0
				this.state = 'offline'
				this.title = '已掉线'
				// ★ 冷却期内不再发登录请求，只探状态（避免每 30 秒撞一次 AC 的处罚窗口）
				const left = Math.ceil((this.cooldownUntil - Date.now()) / 1000)
				if (left > 0) {
					logRaw('beat', '冷却中，剩余 ' + left + ' 秒，本次不发登录', 200)
					const d = new Date(this.cooldownUntil)
					const p2 = function (n) { return n < 10 ? '0' + n : '' + n }
					this.sub = '被 AC 拒绝 · ' + p2(d.getHours()) + ':' + p2(d.getMinutes()) + ' 之后再试一次'
					return
				}
				this.sub = this.cfg.autoLogin ? '正在自动重登录…' : '自动登录已关闭'
				this.addStep('检测到掉线', 'warn')
				if (this.cfg.autoLogin) await this.run('心跳重登录')
			},

			async onLogin() {
				if (!ready(this.cfg)) { this.openConfig(); return }
				await this.run('手动登录')
			},
			async onCheck() {
				if (!ready(this.cfg)) { this.openConfig(); return }
				if (this.busy) return
				this.busy = true
				try {
					const host = this.hostOf()
					this.addStep('检测 ' + host)
					const p = await probeHost(this.cfg, host)
					if (!p.ok) {
						this.state = 'error'
						this.title = '认证服务器不可达'
						this.sub = p.error || ''
						this.addStep(p.error || '不可达', 'err')
						return
					}
					this.host = p.host
					this.applyVars(p.vars, p.body)
					if (this.online) {
						this.setOnline()
						this.addStep('已在线', 'ok')
					} else {
						this.state = 'offline'
						this.title = '未登录'
						this.sub = '认证服务器可达，本机无会话'
						this.addStep('未登录')
					}
				await this.loadSessions()
				if (this.online) { this.setOnline(); this.applyOwnSession() }
			} catch (e) {
				this.state = 'error'
				this.title = '检测异常'
				this.sub = String((e && e.message) || e)
			} finally {
				this.busy = false
			}
		},
			onLogout() {
				const self = this
				uni.showModal({
					title: '注销当前会话',
					content: '本 AC 不支持网页自助注销，预计返回失败。彻底下线需手动断开 WiFi。',
					cancelText: '取消',
					confirmText: '确定',
					success: async function (r) {
						if (!r.confirm) return
						const res = await logoutDrcom(self.cfg, self.hostOf())
						self.raw = res.raw || self.raw
						self.addStep('注销：' + res.msg, res.ok ? 'ok' : 'err')
						uni.showToast({ title: String(res.msg).slice(0, 60), icon: 'none', duration: 3000 })
					}
				})
			},

			openConfig() {
				uni.navigateTo({ url: '/pages/config/config' })
			},
			openDebug() {
				uni.navigateTo({ url: '/pages/debug/debug' })
			},
			copyDiag() {
				const cfg = this.cfg || {}
				const v = this.vars || {}
				const lines = [
					'# 长春理工大学校园网登录 · 诊断',
					'版本: v' + this.version,
					'时间: ' + new Date().toLocaleString(),
					'状态: ' + this.state + ' / ' + this.title,
					'提示: ' + this.sub,
					'账号: ' + (fullAccount(cfg) || '-') + '（密码省略）',
					'门户: ' + this.hostOf() + ':' + cfg.portalPort + '  认证端口: ' + cfg.authPort + '  协议: ' + cfg.protocol,
					'本机IP: ' + (this.dev.ip || '-') + '（' + (IP_SRC[this.dev.ipSource] || '-') + '）' +
						'  MAC: ' + (this.dev.mac || '-') + '  WiFi: ' + (this.dev.ssid || '-'),
					'IP 探测错误: ' + ((this.dev.ipErrs && this.dev.ipErrs.length) ? this.dev.ipErrs.join(' | ') : '无'),
					'WiFi 探测错误: ' + ((this.dev.wifiErrs && this.dev.wifiErrs.length) ? this.dev.wifiErrs.join(' | ') : '无'),
					'IP十进制: ' + (ip2int(this.dev.ip) || '-'),
					'在线: ' + this.online + '  接入节点: ' + (v.NID || '-') + '  时长(s): ' + (v.time || '-') + '  流量(B): ' + (v.flow || '-'),
					'会话数: ' + (this.sessions ? this.sessions.length : '未查询'),
					'上次成功 WiFi: ' + (cfg.lastGoodSsid || '-') + (cfg.lastGoodAt ? '（' + cfg.lastGoodAt + '）' : ''),
					'本机 VLAN: ' + ((this.access && this.access.vlanid) || '-') +
						'  接入设备编号: ' + ((this.access && this.access.aolno) || '-'),
					'',
					'# 判定结果',
					this.diag ? (this.diag.title + '｜' + this.diag.detail + '｜建议：' + this.diag.advice + '｜AC原话：' + (this.diag.raw || '-'))
						: '（没有识别出明确的拒绝原因）',
					'# 账号绑定的设备(' + this.boundMacs.length + ') ' + '本机MAC' + (this.macBound ? '在列表里' : '不在列表里'),
					this.boundMacs.map(function (b) {
						return '  ' + fmtMac(b.mac) + '  终端类型=' + (b.type || '-')
					}).join('\n'),
					'',
					'# 流程',
					this.steps.map(function (s) { return s.t + '  ' + s.text }).join('\n'),
					'',
					'# 末次原始返回（截断 1500 字符）',
					truncate(this.raw, 1500)
				]
				uni.setClipboardData({
					data: lines.join('\n'),
					success: function () { uni.showToast({ title: '诊断信息已复制', icon: 'none' }) }
				})
			}
		}
	}
</script>

<style>
	.page { padding: 24rpx 28rpx 60rpx; background: #f2f5f9; min-height: 100vh; }

	/* 标题 */
	.brand { display: flex; align-items: center; padding: 8rpx 4rpx 24rpx; }
	.brand-logo { width: 88rpx; height: 88rpx; margin-right: 20rpx; }
	.brand-txt { display: flex; flex-direction: column; flex: 1; }
	.brand-name { font-size: 34rpx; font-weight: 600; color: #16202c; }
	.brand-sub { font-size: 22rpx; color: #8695a6; margin-top: 6rpx; }

	/* 状态 */
	.hero { background: #fff; border-radius: 20rpx; padding: 28rpx 30rpx; border-left: 8rpx solid #b9c4d0;
		box-shadow: 0 2rpx 14rpx rgba(20,40,60,.05); }
	.hero.online { border-left-color: #0f9d70; }
	.hero.offline { border-left-color: #e0402f; }
	.hero.error { border-left-color: #d98613; }
	.hero.running { border-left-color: #0075c2; }
	.hero.needaccount { border-left-color: #0075c2; }
	.hero-title { font-size: 44rpx; font-weight: 700; color: #16202c; display: block; }
	.hero.online .hero-title { color: #0b7a56; }
	.hero.offline .hero-title { color: #b3281a; }
	.hero.error .hero-title { color: #a86a09; }
	.hero-sub { font-size: 24rpx; color: #6b7a8c; margin-top: 10rpx; line-height: 1.6; display: block; }
	.acts { display: flex; margin-top: 24rpx; }

	/* 按钮 */
	.btn { flex: 1; text-align: center; padding: 20rpx 0; margin-right: 16rpx; border-radius: 12rpx;
		font-size: 27rpx; color: #16202c; background: #eef1f6; border: 1rpx solid #e2e7ee; }
	.btn:last-child { margin-right: 0; }
	.btn.primary { background: #0075c2; border-color: #0075c2; color: #fff; font-weight: 600; }
	.btn.ghost { background: #fff; color: #6b7a8c; }
	.btn.off { opacity: .45; }
	.btn.wide { margin-right: 0; margin-top: 22rpx; }

	/* 卡片与分区 */
	.card { background: #fff; border-radius: 20rpx; padding: 30rpx; margin-top: 24rpx;
		box-shadow: 0 2rpx 14rpx rgba(20,40,60,.05); }
	.card-h { font-size: 32rpx; font-weight: 600; color: #16202c; display: block; }
	.card-p { font-size: 25rpx; color: #6b7a8c; line-height: 1.7; margin-top: 14rpx; display: block; }

	/* 登录被拒时的判定卡 */
	.card.diag { border-left: 8rpx solid #d98613; background: #fffdf8; }
	.card.diag .card-h { color: #a86a09; }
	.card-p.advice { color: #8a5a0b; background: #fef6e8; border-radius: 10rpx; padding: 16rpx 18rpx; }
	.card-p.mono-line { font-family: Consolas, monospace; font-size: 22rpx; color: #8695a6; }

	.sec { margin-top: 30rpx; }
	.sec-head { display: flex; align-items: center; }
	.sec-t { font-size: 26rpx; font-weight: 600; color: #16202c; flex: 1; margin-bottom: 16rpx; }
	.sec-btn { font-size: 24rpx; color: #0075c2; margin-bottom: 16rpx; padding-left: 20rpx; }

	/* 流程 */
	.steps { background: #fff; border-radius: 16rpx; padding: 8rpx 24rpx; }
	.step { display: flex; padding: 12rpx 0; border-bottom: 1rpx solid #f2f5f9; }
	.step:last-child { border-bottom: 0; }
	.step-t { font-size: 22rpx; color: #9aa7b6; width: 140rpx; flex: none; }
	.step-x { font-size: 24rpx; color: #46586b; flex: 1; line-height: 1.6; }
	.step-x.ok { color: #0b7a56; }
	.step-x.err { color: #b3281a; }
	.step-x.warn { color: #a86a09; }

	/* 参数 */
	.grid { background: #fff; border-radius: 16rpx; overflow: hidden; }
	.cell { display: flex; align-items: flex-start; padding: 20rpx 24rpx; border-bottom: 1rpx solid #f2f5f9; }
	.cell:last-child { border-bottom: 0; }
	.cell-k { font-size: 24rpx; color: #8695a6; width: 160rpx; flex: none; }
	.cell-v { font-size: 25rpx; color: #16202c; flex: 1; word-break: break-all; text-align: right; }
	.cell-v.mono { font-family: Consolas, monospace; font-size: 23rpx; }

	/* 设备 */
	.dev { background: #fff; border-radius: 16rpx; padding: 22rpx 24rpx; margin-bottom: 14rpx; border-left: 6rpx solid #dbe3ec; }
	.dev.self { border-left-color: #0f9d70; background: #f7fdfa; }
	.dev-r1 { display: flex; align-items: center; flex-wrap: wrap; }
	.dev-ip { font-size: 28rpx; font-weight: 600; color: #16202c; margin-right: 14rpx; }
	.tag { font-size: 20rpx; padding: 4rpx 14rpx; border-radius: 20rpx; margin-right: 10rpx; }
	.tag.self { background: #e6f8f1; color: #0b7a56; }
	.tag.other { background: #e9f2fb; color: #1f5f9c; }
	.tag.plain { background: #f0f3f7; color: #6b7a8c; }
	.dev-r2 { font-size: 22rpx; color: #6b7a8c; margin-top: 10rpx; display: block; line-height: 1.6; }

	.empty { background: #fff; border-radius: 16rpx; padding: 34rpx; text-align: center;
		font-size: 24rpx; color: #8695a6; }

	/* 原始返回 */
	.hint { font-size: 22rpx; color: #8695a6; line-height: 1.7; display: block; }
	.raw { background: #10151f; border-radius: 14rpx; padding: 20rpx; max-height: 620rpx; overflow: hidden; }
	.raw-t { font-family: Consolas, monospace; font-size: 21rpx; color: #a9b6c9; line-height: 1.7; word-break: break-all; }

	.foot { display: flex; margin-top: 36rpx; }
	.ver { display: block; text-align: center; font-size: 21rpx; color: #9aa7b6; margin-top: 24rpx; }
</style>
