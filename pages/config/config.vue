<template>
	<view class="page">
		<view class="group">
			<text class="group-t">账号</text>
			<view class="row">
				<text class="k">账号</text>
				<input class="ipt" v-model="c.account" placeholder="学号 / 上网账号" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="k">密码</text>
				<input class="ipt" v-model="c.password" :password="!showPwd" placeholder="上网密码" placeholder-class="ph" />
				<text class="eye" @click="showPwd = !showPwd">{{ showPwd ? '隐藏' : '显示' }}</text>
			</view>
			<view class="row" @click="pickSuffix">
				<text class="k">运营商</text>
				<text class="val">{{ suffixLabel }}</text>
				<text class="arrow">›</text>
			</view>
			<text class="note">{{ suffixNote }}</text>
			<text class="note">账号与密码以明文保存在本机应用存储中，除认证服务器外不会发往任何地方。首次填写后长期沿用，修改后下次运行即生效。</text>
		</view>

		<view class="group">
			<text class="group-t">接入设备（关键）</text>
			<view class="row">
				<text class="k">AC 名称</text>
				<input class="ipt" v-model="c.acName" placeholder="CCLGXYW-D05-ME60-B" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="k">AC 的 IP</text>
				<input class="ipt" v-model="c.acIp" placeholder="不知道就留空" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="k">本机 VLAN</text>
				<input class="ipt" v-model="c.vlanId" placeholder="留空即不带" placeholder-class="ph" />
			</view>
			<text class="note">{{ acNote }}</text>
		</view>

		<view class="group">
			<text class="group-t">认证服务器</text>
			<view class="row">
				<text class="k">门户地址</text>
				<input class="ipt" v-model="c.portalHosts" placeholder="172.16.30.98" placeholder-class="ph" />
			</view>
			<text class="note">多个地址用逗号分隔，按顺序探测，取第一个可达的。</text>
			<view class="row">
				<text class="k">门户端口</text>
				<input class="ipt" type="number" v-model="c.portalPort" placeholder="80" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="k">认证端口</text>
				<input class="ipt" type="number" v-model="c.authPort" placeholder="801" placeholder-class="ph" />
			</view>
			<view class="row" @click="pickProtocol">
				<text class="k">协议偏好</text>
				<text class="val">{{ protocolLabel }}</text>
				<text class="arrow">›</text>
			</view>
			<text class="note">登录走 /drcom/login（门户端口，POST 表单）；查会话走 /eportal/portal/online_list（认证端口）。</text>
			<view class="row">
				<text class="k">超时</text>
				<input class="ipt" type="number" v-model="c.timeout" placeholder="8" placeholder-class="ph" />
				<text class="unit">秒</text>
			</view>
			<view class="row">
				<text class="k">失败重试</text>
				<input class="ipt" type="number" v-model="c.retry" placeholder="2" placeholder-class="ph" />
				<text class="unit">轮</text>
			</view>
		</view>

		<view class="group">
			<text class="group-t">本机地址</text>
			<view class="row">
				<text class="k">指定 IP</text>
				<input class="ipt" v-model="c.localIp" placeholder="留空自动识别" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="k">指定 MAC</text>
				<input class="ipt" v-model="c.localMac" placeholder="留空自动识别" placeholder-class="ph" />
			</view>
			<text class="note">经典登录协议由 AC 按来源 IP 识别，一般无需填。若首页提示「本机 IP 未取到」，就在这里手填：
手机 设置 → WLAN → 点当前网络 → 看 IP 地址（形如 10.x.x.x）。填上之后新版 JSONP 协议才有条件走通。</text>
		</view>

		<view class="group">
			<text class="group-t">行为</text>
			<view class="row">
				<text class="k">启动自动登录</text>
				<switch :checked="c.autoLogin" color="#0075c2" @change="v => c.autoLogin = v.detail.value" />
			</view>
			<view class="row">
				<text class="k">前台心跳</text>
				<switch :checked="c.heartbeat" color="#0075c2" @change="v => c.heartbeat = v.detail.value" />
			</view>
			<view class="row">
				<text class="k">心跳间隔</text>
				<input class="ipt" type="number" v-model="c.checkInterval" placeholder="30" placeholder-class="ph" />
				<text class="unit">秒</text>
			</view>
			<view class="row">
				<text class="k">仅指定 WiFi 下登录</text>
				<switch :checked="c.onlyOnWifi" color="#0075c2" @change="v => c.onlyOnWifi = v.detail.value" />
			</view>
			<view class="row">
				<text class="k">WiFi 关键字</text>
				<input class="ipt" v-model="c.wifiKeywords" placeholder="CUST" placeholder-class="ph" />
			</view>
			<view class="row">
				<text class="k">登录附带 wlan 参数</text>
				<switch :checked="c.sendExtraParams" color="#0075c2" @change="v => c.sendExtraParams = v.detail.value" />
			</view>
			<view class="row">
				<text class="k">成功时震动</text>
				<switch :checked="c.vibrate" color="#0075c2" @change="v => c.vibrate = v.detail.value" />
			</view>
			<view class="row">
				<text class="k">成功后自动退出</text>
				<switch :checked="c.quitAfterLogin" color="#0075c2" @change="v => c.quitAfterLogin = v.detail.value" />
			</view>
			<text class="note">「附带 wlan 参数」在多 AC 环境下可尝试开启：登录表单会额外带 wlan_user_ip（十进制）与 wlan_user_mac。</text>
		</view>

		<view class="foot">
			<view class="btn" @click="reset">恢复默认</view>
			<view class="btn primary" @click="save">保存</view>
		</view>
		<text class="ver">长春理工大学 · Dr.COM EPortal 预设 · v{{ version }}</text>
	</view>
</template>

<script>
	import { loadConfig, saveConfig, resetConfig, markInited, PRESET, SUFFIX_OPTIONS, PROTOCOL_OPTIONS, SUFFIX_NOTE, AC_NAME_NOTE, APP_VERSION } from '../../common/config.js'

	export default {
		data() {
			return {
				c: {},
				showPwd: false,
				version: APP_VERSION,
				suffixNote: SUFFIX_NOTE,
				acNote: AC_NAME_NOTE,
				SUFFIX_OPTIONS: SUFFIX_OPTIONS,
				PROTOCOL_OPTIONS: PROTOCOL_OPTIONS
			}
		},
		computed: {
			suffixLabel() {
				for (let i = 0; i < SUFFIX_OPTIONS.length; i++) {
					if (SUFFIX_OPTIONS[i].value === (this.c.suffix || '')) return SUFFIX_OPTIONS[i].label
				}
				return '校园用户（无后缀）'
			},
			protocolLabel() {
				for (let i = 0; i < PROTOCOL_OPTIONS.length; i++) {
					if (PROTOCOL_OPTIONS[i].value === (this.c.protocol || 'auto')) return PROTOCOL_OPTIONS[i].label
				}
				return '自动'
			}
		},
		onLoad() {
			this.c = loadConfig()
		},
		methods: {
			pickSuffix() {
				const self = this
				uni.showActionSheet({
					itemList: SUFFIX_OPTIONS.map(function (o) { return o.label }),
					success: function (r) { self.c.suffix = SUFFIX_OPTIONS[r.tapIndex].value }
				})
			},
			pickProtocol() {
				const self = this
				uni.showActionSheet({
					itemList: PROTOCOL_OPTIONS.map(function (o) { return o.label }),
					success: function (r) { self.c.protocol = PROTOCOL_OPTIONS[r.tapIndex].value }
				})
			},
			save() {
				const c = Object.assign({}, PRESET, this.c)
				c.account = String(c.account || '').trim()
				c.password = String(c.password || '')
				c.portalHosts = String(c.portalHosts || '').trim()
				if (!c.account || !c.password) {
					uni.showToast({ title: '账号与密码都需要填写', icon: 'none' })
					return
				}
				if (!c.portalHosts) {
					uni.showToast({ title: '门户地址不能为空', icon: 'none' })
					return
				}
				c.portalPort = parseInt(c.portalPort, 10) || PRESET.portalPort
				c.authPort = parseInt(c.authPort, 10) || PRESET.authPort
				c.timeout = parseInt(c.timeout, 10) || PRESET.timeout
				c.checkInterval = parseInt(c.checkInterval, 10) || PRESET.checkInterval
				c.retry = Math.max(0, Math.min(9, parseInt(c.retry, 10) || 0))
				c.localIp = String(c.localIp || '').trim()
				c.localMac = String(c.localMac || '').replace(/[:-\s]/g, '').toUpperCase()
				c.wifiKeywords = String(c.wifiKeywords || '').trim()
				saveConfig(c)
				markInited()
				uni.showToast({ title: '已保存', icon: 'none' })
				setTimeout(function () { uni.navigateBack() }, 600)
			},
			reset() {
				const self = this
				uni.showModal({
					title: '恢复默认',
					content: '将清空账号、密码与全部设置，恢复长春理工大学预设。',
					cancelText: '取消',
					confirmText: '确定',
					success: function (r) {
						if (!r.confirm) return
						self.c = resetConfig()
						uni.showToast({ title: '已恢复默认', icon: 'none' })
					}
				})
			}
		}
	}
</script>

<style>
	.page { padding: 24rpx 28rpx 60rpx; background: #f2f5f9; min-height: 100vh; }
	.group { background: #fff; border-radius: 18rpx; padding: 8rpx 26rpx 20rpx; margin-bottom: 24rpx;
		box-shadow: 0 2rpx 14rpx rgba(20,40,60,.05); }
	.group-t { font-size: 24rpx; font-weight: 600; color: #0075c2; display: block; padding: 22rpx 0 8rpx; }
	.row { display: flex; align-items: center; min-height: 88rpx; border-bottom: 1rpx solid #f2f5f9; }
	.row:last-child { border-bottom: 0; }
	.k { font-size: 26rpx; color: #46586b; width: 240rpx; flex: none; }
	.ipt { flex: 1; font-size: 26rpx; color: #16202c; text-align: right; height: 88rpx; }
	.ph { color: #b3bdca; font-size: 25rpx; }
	.val { flex: 1; font-size: 26rpx; color: #16202c; text-align: right; }
	.arrow { font-size: 30rpx; color: #c2ccd8; padding-left: 12rpx; }
	.unit { font-size: 24rpx; color: #8695a6; padding-left: 10rpx; }
	.eye { font-size: 24rpx; color: #0075c2; padding-left: 18rpx; }
	.note { font-size: 22rpx; color: #8695a6; line-height: 1.7; display: block; padding: 16rpx 0 4rpx; }
	.foot { display: flex; margin-top: 30rpx; }
	.btn { flex: 1; text-align: center; padding: 22rpx 0; margin-right: 18rpx; border-radius: 12rpx;
		font-size: 28rpx; color: #16202c; background: #eef1f6; border: 1rpx solid #e2e7ee; }
	.btn:last-child { margin-right: 0; }
	.btn.primary { background: #0075c2; border-color: #0075c2; color: #fff; font-weight: 600; }
	.ver { display: block; text-align: center; font-size: 21rpx; color: #9aa7b6; margin-top: 26rpx; }
</style>
