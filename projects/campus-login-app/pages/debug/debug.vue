<template>
	<view class="page">
		<view class="group">
			<text class="group-t">接口</text>
			<view class="chips">
				<view class="chip" v-for="(e, i) in list" :key="i" :class="{ on: i === idx }" @click="select(i)">{{ e.name }}</view>
			</view>
		</view>

		<view class="group">
			<text class="group-t">请求</text>
			<view class="row">
				<text class="k">方法</text>
				<view class="segs">
					<text class="seg" :class="{ on: method === 'GET' }" @click="method = 'GET'">GET</text>
					<text class="seg" :class="{ on: method === 'POST' }" @click="method = 'POST'">POST</text>
				</view>
			</view>
			<view class="row">
				<text class="k">主机</text>
				<input class="ipt" v-model="host" placeholder="172.16.30.98" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="k">端口</text>
				<input class="ipt" type="number" v-model="port" placeholder="80" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="k">路径</text>
				<input class="ipt" v-model="path" placeholder="/" placeholder-class="ph" />
			</view>
		</view>

		<view class="group">
			<view class="head">
				<text class="group-t">参数（{{ params.length }}）</text>
				<text class="mini" @click="addParam">＋ 添加</text>
			</view>
			<view class="row" v-for="(p, i) in params" :key="i">
				<input class="pk" v-model="p.k" placeholder="名" placeholder-class="ph" />
				<input class="pv" v-model="p.v" placeholder="值" placeholder-class="ph" />
				<text class="del" @click="delParam(i)">删除</text>
			</view>
			<text class="note">参数留空即不参与请求，可用来试出哪些参数是必需的。</text>
		</view>

		<view class="foot">
			<view class="btn" @click="result = null">清空结果</view>
			<view class="btn primary" :class="{ off: sending }" @click="send">{{ sending ? '发送中…' : '发送' }}</view>
		</view>

		<view class="group" v-if="result">
			<text class="group-t">结果</text>
			<view class="line"><text class="lk">状态码</text><text class="lv">{{ result.status || '无响应' }}</text></view>
			<view class="line"><text class="lk">耗时</text><text class="lv">{{ result.ms }} ms</text></view>
			<view class="line"><text class="lk">长度</text><text class="lv">{{ (result.body || '').length }} 字符</text></view>
			<view class="line" v-if="result.error"><text class="lk">错误</text><text class="lv err">{{ result.error }}</text></view>
			<view class="line"><text class="lk">URL</text><text class="lv url">{{ result.url }}</text></view>
			<text class="note" v-if="jsonp">已解析出 JSONP 对象，见下方「解析」。</text>

			<view class="sub" v-if="jsonp">
				<text class="group-t">解析</text>
				<view class="line" v-for="(v, k) in jsonpFlat" :key="k">
					<text class="lk">{{ k }}</text><text class="lv">{{ v }}</text>
				</view>
			</view>

			<text class="group-t">原始返回</text>
			<view class="raw"><text class="raw-t">{{ bodyShown }}</text></view>
		</view>
	</view>
</template>

<script>
	import { loadConfig, fullAccount, hostList } from '../../common/config.js'
	import { request, postForm, pickJsonp, truncate, ip2int } from '../../common/net.js'
	import { encodeQuery } from '../../common/campusnet.js'
	import { resolve } from '../../common/device.js'

	function E(name, path, port, method, keys) {
		return { name: name, path: path, port: port, method: method, keys: keys }
	}

	export default {
		data() {
			return {
				list: [
					E('状态检测 /', '/', 'portal', 'GET', []),
					E('登录 Dr.COM 表单', '/drcom/login', 'portal', 'POST',
						['DDDDD', 'upass', '0MKKey', 'R1', 'R2', 'R3', 'R6', 'para', 'v6ip']),
					E('登录 JSONP', '/eportal/portal/login', 'auth', 'GET',
						['callback', 'login_method', 'user_account', 'user_password', 'wlan_user_ip',
							'wlan_user_ipv6', 'wlan_user_mac', 'wlan_ac_ip', 'wlan_ac_name', 'jsVersion',
							'terminal_type', 'lang', 'v']),
					E('在线会话 online_list', '/eportal/portal/online_list', 'auth', 'GET',
						['user_account', 'user_password', 'wlan_user_mac', 'wlan_user_ip', 'curr_user_ip', 'jsVersion']),
					E('页面配置 loadConfig', '/eportal/portal/page/loadConfig', 'auth', 'GET',
						['callback', 'jsVersion']),
					E('无感知 perceive', '/eportal/portal/perceive', 'auth', 'GET',
						['user_account', 'wlan_user_ip', 'wlan_user_mac', 'jsVersion']),
					E('注销 Dr.COM', '/drcom/logout', 'portal', 'GET',
						['callback', 'DDDDD', 'upass', '0MKKey', 'R1', 'R2', 'R3', 'R6', 'para', 'v6ip']),
					E('自定义', '', 'portal', 'GET', [])
				],
				idx: 0,
				method: 'GET',
				host: '',
				port: '',
				path: '/',
				params: [],
				sending: false,
				result: null,
				cfg: null,
				dev: { ip: '', mac: '' }
			}
		},
		computed: {
			jsonp() {
				if (!this.result || !this.result.body) return null
				return pickJsonp(this.result.body)
			},
			jsonpFlat() {
				const o = this.jsonp
				if (!o) return {}
				const out = {}
				for (const k in o) {
					let v = o[k]
					if (v && typeof v === 'object') {
						try { v = JSON.stringify(v) } catch (e) { v = String(v) }
					}
					out[k] = String(v)
				}
				return out
			},
			bodyShown() {
				return this.result ? truncate(this.result.body || '(空)', 6000) : ''
			}
		},
		onLoad() {
			this.cfg = loadConfig()
			this.dev = resolve(this.cfg)
			this.host = hostList(this.cfg)[0] || ''
			this.select(0)
		},
		methods: {
			select(i) {
				this.idx = i
				const e = this.list[i]
				this.path = e.path
				this.method = e.method
				this.port = e.port === 'auth' ? String(this.cfg.authPort) : String(this.cfg.portalPort)
				this.params = this.buildParams(e)
				this.result = null
			},
			buildParams(e) {
				const cfg = this.cfg
				const dev = this.dev || {}
				const ipInt = ip2int(dev.ip)
				const map = {
					DDDDD: fullAccount(cfg),
					upass: cfg.password,
					'0MKKey': '123456',
					R1: '0', R2: '', R3: '0', R6: '0', para: '00', v6ip: '',
					callback: 'dr1003',
					login_method: '1',
					user_account: fullAccount(cfg),
					user_password: cfg.password,
					wlan_user_ip: ipInt,
					wlan_user_ipv6: '',
					wlan_user_mac: String(dev.mac || '').toUpperCase(),
					wlan_ac_ip: '',
					wlan_ac_name: '',
					jsVersion: '4.X',
					terminal_type: '1',
					lang: 'zh-cn',
					v: String(Math.floor(1000 + Math.random() * 8999)),
					curr_user_ip: ipInt
				}
				const out = []
				for (let i = 0; i < e.keys.length; i++) {
					const k = e.keys[i]
					out.push({ k: k, v: map[k] == null ? '' : String(map[k]) })
				}
				return out
			},
			addParam() {
				this.params.push({ k: '', v: '' })
			},
			delParam(i) {
				this.params.splice(i, 1)
			},
			async send() {
				if (this.sending) return
				this.sending = true
				try {
					const url = 'http://' + this.host + ':' + this.port + this.path
					if (this.method === 'POST') {
						const obj = {}
						for (let i = 0; i < this.params.length; i++) {
							const p = this.params[i]
							if (p.k) obj[p.k] = p.v
						}
						this.result = await postForm(url, obj, this.cfg.timeout)
					} else {
						let qs = ''
						for (let i = 0; i < this.params.length; i++) {
							const p = this.params[i]
							if (p.k) qs += (qs ? '&' : '') + encodeURIComponent(p.k) + '=' + encodeURIComponent(p.v)
						}
						this.result = await request({ url: qs ? url + '?' + qs : url, method: 'GET', timeout: this.cfg.timeout })
					}
				} catch (e) {
					this.result = { status: 0, ms: 0, body: '', error: String((e && e.message) || e), url: '' }
				} finally {
					this.sending = false
				}
			}
		}
	}
</script>

<style>
	.page { padding: 24rpx 28rpx 60rpx; background: #f2f5f9; min-height: 100vh; }
	.group { background: #fff; border-radius: 18rpx; padding: 8rpx 26rpx 20rpx; margin-bottom: 22rpx;
		box-shadow: 0 2rpx 14rpx rgba(20,40,60,.05); }
	.group-t { font-size: 24rpx; font-weight: 600; color: #0075c2; display: block; padding: 22rpx 0 10rpx; }
	.head { display: flex; align-items: center; }
	.head .group-t { flex: 1; }
	.mini { font-size: 24rpx; color: #0075c2; padding-top: 22rpx; }

	.chips { display: flex; flex-wrap: wrap; padding-bottom: 8rpx; }
	.chip { font-size: 23rpx; color: #46586b; background: #f0f3f7; border-radius: 24rpx;
		padding: 12rpx 22rpx; margin: 0 14rpx 14rpx 0; }
	.chip.on { background: #0075c2; color: #fff; }

	.row { display: flex; align-items: center; min-height: 82rpx; border-bottom: 1rpx solid #f2f5f9; }
	.row:last-child { border-bottom: 0; }
	.k { font-size: 25rpx; color: #46586b; width: 120rpx; flex: none; }
	.ipt { flex: 1; font-size: 25rpx; color: #16202c; text-align: right; height: 82rpx; }
	.pk { width: 240rpx; font-size: 24rpx; color: #0075c2; height: 82rpx; }
	.pv { flex: 1; font-size: 24rpx; color: #16202c; height: 82rpx; }
	.ph { color: #b3bdca; }
	.del { font-size: 23rpx; color: #b3281a; padding-left: 20rpx; }

	.segs { flex: 1; display: flex; justify-content: flex-end; }
	.seg { font-size: 24rpx; color: #6b7a8c; background: #f0f3f7; padding: 10rpx 26rpx; margin-left: 12rpx; border-radius: 8rpx; }
	.seg.on { background: #0075c2; color: #fff; }

	.note { font-size: 22rpx; color: #8695a6; line-height: 1.7; display: block; padding: 14rpx 0 4rpx; }

	.foot { display: flex; margin: 6rpx 0 22rpx; }
	.btn { flex: 1; text-align: center; padding: 22rpx 0; margin-right: 18rpx; border-radius: 12rpx;
		font-size: 28rpx; color: #16202c; background: #eef1f6; border: 1rpx solid #e2e7ee; }
	.btn:last-child { margin-right: 0; }
	.btn.primary { background: #0075c2; border-color: #0075c2; color: #fff; font-weight: 600; }
	.btn.off { opacity: .5; }

	.line { display: flex; padding: 12rpx 0; border-bottom: 1rpx solid #f7f9fb; }
	.lk { font-size: 23rpx; color: #8695a6; width: 150rpx; flex: none; }
	.lv { font-size: 23rpx; color: #16202c; flex: 1; word-break: break-all; }
	.lv.err { color: #b3281a; }
	.lv.url { font-family: Consolas, monospace; font-size: 21rpx; color: #46586b; }
	.sub { padding-top: 6rpx; }
	.raw { background: #10151f; border-radius: 14rpx; padding: 20rpx; margin-top: 12rpx; }
	.raw-t { font-family: Consolas, monospace; font-size: 21rpx; color: #a9b6c9; line-height: 1.7; word-break: break-all; }
</style>
