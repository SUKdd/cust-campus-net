<script>
	/**
	 * 应用入口。
	 * 自动登录放在首页 pages/index/index.vue 的 onShow 里执行 ——
	 * 冷启动、从后台切回、从参数页返回，这三种情况都会重新认证；
	 * App.vue 只保留最小化的生命周期日志。
	 */
	export default {
		onLaunch: function() {
			console.log('[campus-net] launch')
		},
		onShow: function() {
			console.log('[campus-net] show')
		},
		onHide: function() {
			console.log('[campus-net] hide')
		}
	}
</script>

<style>
	/* 每个页面公共 css */
	page {
		background-color: #f2f5f9;
	}
</style>
