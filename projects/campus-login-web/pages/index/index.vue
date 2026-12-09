<template>
	<view class="page">
		<view class="hero">
			<text class="hero-title">校园网网页登录</text>
			<text class="hero-sub">打开门户网页 → 自动填账号密码 → 自动点登录 → 没成功就返回登录页再来一次</text>
		</view>

		<view class="card">
			<view class="row">
				<text class="label">账号</text>
				<input class="input" v-model="form.account" placeholder="学号 / 账号" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="label">密码</text>
				<input class="input" v-model="form.password" password placeholder="密码" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="label">门户</text>
				<input class="input" v-model="form.portalUrl" placeholder="http://172.16.30.98/" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="label">重试</text>
				<input class="input" type="number" v-model="form.retry" placeholder="4" placeholder-class="ph" />
				<text class="unit">次</text>
			</view>
		</view>

		<button class="btn primary" :disabled="busy" @click="startAuto">{{ busy ? '正在登录…' : '开始自动登录' }}</button>
		<button class="btn ghost" @click="startManual">只打开网页（手动登录）</button>

		<view class="card note">
			<text class="note-title">它到底做了什么</text>
			<text class="note-line">• 不抓包、不拼协议：加密与签名都由门户页面自己的 JS 完成</text>
			<text class="note-line">• 自动填账号密码并点“登录”；判定失败就重新载入登录页，按上面的次数重试</text>
			<text class="note-line">• 遇到验证码会提示你改用「只打开网页」手动输入</text>
		</view>

		<view class="card" v-if="logs.length">
			<view class="row between">
				<text class="label">运行日志</text>
				<text class="clear" @click="logs = []">清空</text>
			</view>
			<scroll-view scroll-y class="logbox">
				<text v-for="(l, i) in logs" :key="i" class="logline" :class="l.level">{{ l.time }}  {{ l.msg }}</text>
			</scroll-view>
		</view>

		<view class="card hint" v-if="hint">
			<text class="hint-text">{{ hint }}</text>
		</view>

		<view class="foot">v{{ version }} · 网页驱动 · 不依赖抓包与私有协议</view>
	</view>
</template>

<script>
	import { loadConfig, saveConfig, ready, APP_VERSION } from '../../common/config.js'
	import { openSession, openManual, reasonText } from '../../common/webportal.js'

	export default {
		data() {
			return {
				version: APP_VERSION,
				form: {
					account: '',
					password: '',
					portalUrl: '',
					retry: 4,
					submitWaitMs: 4500,
					retryGapMs: 1500
				},
				logs: [],
				hint: '',
				busy: false,
				session: null
			}
		},
		onLoad() {
			this.form = loadConfig()
		},
		onUnload() {
			this.closeSession()
		},
		methods: {
			closeSession() {
				if (this.session) {
					try { this.session.close() } catch (e) {}
					this.session = null
				}
			},
			now() {
				const d = new Date()
				const p = (n) => (n < 10 ? '0' + n : '' + n)
				return p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds())
			},
			push(msg, level) {
				this.logs.push({ time: this.now(), msg: msg, level: level || 'info' })
				if (this.logs.length > 80) this.logs.splice(0, this.logs.length - 80)
			},
			persist() {
				const cfg = Object.assign({}, this.form)
				cfg.retry = parseInt(cfg.retry, 10)
				if (!isFinite(cfg.retry)) cfg.retry = 4
				cfg.retry = Math.max(0, Math.min(9, cfg.retry))
				this.form.retry = cfg.retry
				saveConfig(cfg)
				return loadConfig()
			},
			startAuto() {
				if (this.busy) return
				const cfg = this.persist()
				if (!ready(cfg)) {
					this.hint = '先把账号和密码填上。'
					return
				}
				this.closeSession()
				this.hint = ''
				this.busy = true
				this.push('开始：' + cfg.portalUrl + '，最多重试 ' + cfg.retry + ' 次')
				this.session = openSession(cfg, {
					onLog: (m, l) => this.push(m, l),
					onResult: (r) => this.onResult(r)
				})
				if (!this.session) this.busy = false
			},
			startManual() {
				const cfg = this.persist()
				this.closeSession()
				this.hint = ''
				this.busy = false
				this.push('手动模式：打开 ' + cfg.portalUrl)
				this.session = openManual(cfg, {
					onLog: (m, l) => this.push(m, l)
				})
			},
			onResult(r) {
				this.busy = false
				if (r.ok) {
					this.hint = '已登录成功（第 ' + r.attempts + ' 次尝试）。可以关掉网页了。'
					this.push('成功', 'ok')
					return
				}
				this.hint = reasonText(r.reason) + '（共尝试 ' + r.attempts + ' 次）'
				this.push('结束：' + r.reason, 'err')
			}
		}
	}
</script>

<style>
	.page {
		padding: 24rpx 24rpx 60rpx;
	}

	.hero {
		padding: 8rpx 8rpx 24rpx;
	}

	.hero-title {
		display: block;
		font-size: 44rpx;
		font-weight: 700;
		color: #17181c;
		letter-spacing: 1rpx;
	}

	.hero-sub {
		display: block;
		margin-top: 12rpx;
		font-size: 25rpx;
		line-height: 38rpx;
		color: #6b7280;
	}

	.card {
		background: #ffffff;
		border-radius: 20rpx;
		padding: 8rpx 24rpx;
		margin-bottom: 20rpx;
		box-shadow: 0 2rpx 12rpx rgba(17, 24, 39, 0.04);
	}

	.row {
		display: flex;
		align-items: center;
		min-height: 92rpx;
		border-bottom: 1rpx solid #f0f1f5;
	}

	.row:last-child {
		border-bottom: none;
	}

	.row.between {
		justify-content: space-between;
	}

	.label {
		width: 110rpx;
		font-size: 28rpx;
		color: #4b5563;
	}

	.input {
		flex: 1;
		font-size: 29rpx;
		color: #111827;
	}

	.ph {
		color: #b6bac3;
	}

	.unit {
		font-size: 25rpx;
		color: #9aa1ad;
	}

	.clear {
		font-size: 24rpx;
		color: #2f6fed;
		padding: 10rpx 0 10rpx 20rpx;
	}

	.btn {
		height: 92rpx;
		line-height: 92rpx;
		border-radius: 16rpx;
		font-size: 31rpx;
		margin-bottom: 18rpx;
		border: none;
	}

	.btn.primary {
		background: #2f6fed;
		color: #ffffff;
		font-weight: 600;
	}

	.btn.primary[disabled] {
		background: #a9c1f7;
		color: #ffffff;
	}

	.btn.ghost {
		background: #ffffff;
		color: #2f6fed;
		border: 1rpx solid #cfdcfb;
	}

	.note-title {
		display: block;
		font-size: 26rpx;
		font-weight: 600;
		color: #374151;
		padding: 20rpx 0 10rpx;
	}

	.note-line {
		display: block;
		font-size: 24rpx;
		line-height: 40rpx;
		color: #6b7280;
		padding-bottom: 4rpx;
	}

	.note {
		padding-bottom: 18rpx;
	}

	.logbox {
		max-height: 420rpx;
		padding: 10rpx 0 18rpx;
	}

	.logline {
		display: block;
		font-size: 23rpx;
		line-height: 34rpx;
		color: #5b6270;
		font-family: Consolas, Menlo, monospace;
		word-break: break-all;
	}

	.logline.ok {
		color: #15803d;
	}

	.logline.warn {
		color: #b45309;
	}

	.logline.err {
		color: #b91c1c;
	}

	.hint {
		border-left: 6rpx solid #2f6fed;
		padding: 22rpx 24rpx;
	}

	.hint-text {
		font-size: 26rpx;
		line-height: 40rpx;
		color: #374151;
	}

	.foot {
		margin-top: 18rpx;
		text-align: center;
		font-size: 22rpx;
		color: #a3a9b4;
	}
</style>
