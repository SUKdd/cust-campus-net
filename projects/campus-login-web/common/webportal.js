/**
 * 网页驱动登录：不拼协议、不抓包。
 *
 * 思路：把门户网页放进 plus.webview，等页面加载完用 evalJS 注入一段脚本 ——
 * 找到账号框/密码框，写入账号密码，再点“登录”按钮。之后轮询 WebView 的标题：
 * 注入的脚本判定完会把 document.title 改成 __WL_OK__ / __WL_FAIL__<原因>，
 * 父页面据此决定“成功收工”还是“返回登录页再来一次”。
 *
 * 好处：加密、验证码之外的所有签名逻辑都由门户页面自己的 JS 完成，
 * 我们只做“人手会做的三件事”：填、点、回退重试。
 */

const DETECT_BODY = [
	'function __wlDetect() {',
	'  try {',
	'    var t = "";',
	'    try { t = ((document.body && (document.body.innerText || document.body.textContent)) || "").replace(/\\s+/g, " ").slice(0, 6000); } catch (e) {}',
	'    try { t += " " + String(document.title || ""); } catch (e) {}',
	'    try { if (window.__wlAlerts && window.__wlAlerts.length) { t += " " + window.__wlAlerts.join(" "); } } catch (e) {}',
	'    var ok = /登录成功|认证成功|注销|已在线|当前在线|上网成功|欢迎使用/.test(t);',
	'    var key = "";',
	'    if (/4095\\.4095|指定VLANID/i.test(t)) key = "vlan";',
	'    else if (/userid error/i.test(t)) key = "nouser";',
	'    else if (/radius/i.test(t)) key = "radius";',
	'    else if (/no webmode/i.test(t)) key = "noweb";',
	'    else if (/clientip online/i.test(t)) key = "online";',
	'    else if (/验证码|captcha/i.test(t)) key = "captcha";',
	'    else if (/(用户名|帐号|账号|密码)/.test(t) && /(错误|失败|不正确|无效|invalid)/i.test(t)) key = "auth";',
	'    else if (/登录失败|认证失败|错误代码|error/i.test(t)) key = "fail";',
	'    try {',
	'      var ps = document.querySelectorAll("input[type=password]");',
	'      for (var pi = 0; pi < ps.length; pi++) {',
	'        var pr = ps[pi].getBoundingClientRect();',
	'        if (pr.width > 4 && pr.height > 4) { if (!ok) key = key || "relogin"; break; }',
	'      }',
	'    } catch (e3) {}',
	'    var code = ok && !key ? "OK" : (key || "unknown");',
	'    document.title = (code === "OK") ? "__WL_OK__" : ("__WL_FAIL__" + code);',
	'    try { history.replaceState(null, "", "#__WL_MARK__" + code); } catch (e1) {',
	'      try { location.hash = "__WL_MARK__" + code; } catch (e2) {}',
	'    }',
	'  } catch (e) { document.title = "__WL_FAIL__js"; }',
	'}'
].join('\n')

export const DETECT_ONLY = ['(function () {', DETECT_BODY, '__wlDetect();', '})();'].join('\n')

/**
 * 生成“填 + 点 + 自检”的注入脚本。
 * 账号密码用 JSON.stringify 转义，避免引号/反斜杠把脚本弄坏。
 */
export function buildFillScript(cfg) {
	const U = JSON.stringify(String(cfg.account || ''))
	const P = JSON.stringify(String(cfg.password || ''))
	const WAIT = Math.max(1500, parseInt(cfg.submitWaitMs, 10) || 4500)

	return [
		'(function () {',
		'try {',
		'  if (window.__wlFilled) { return; }',
		'  window.__wlFilled = 1;',
		'  try { if (!window.__wlAlerts) { window.__wlAlerts = []; window.alert = function (m) { try { window.__wlAlerts.push(String(m)); } catch (e) {} }; } } catch (e) {}',
		'  var U = ' + U + ', P = ' + P + ', WAIT = ' + WAIT + ';',
		'  var href0 = location.href;',
		DETECT_BODY,
		'  function vis(el) {',
		'    try {',
		'      if (!el || el.disabled || el.readOnly) return false;',
		'      var r = el.getBoundingClientRect();',
		'      if (!r || r.width < 4 || r.height < 4) return false;',
		'      var s = window.getComputedStyle(el);',
		'      return s.display !== "none" && s.visibility !== "hidden" && Number(s.opacity) > 0.05;',
		'    } catch (e) { return false; }',
		'  }',
		'  function meta(el) {',
		'    return ((el.name || "") + " " + (el.id || "") + " " + (el.placeholder || "") + " " +',
		'      ((el.getAttribute && (el.getAttribute("aria-label") || "")) || "")).toLowerCase();',
		'  }',
		'  function typeOf(el) {',
		'    if (el.tagName === "TEXTAREA") return "textarea";',
		'    return String(el.getAttribute("type") || "text").toLowerCase();',
		'  }',
		'  function isText(el) {',
		'    var t = typeOf(el);',
		'    return t === "text" || t === "tel" || t === "number" || t === "email" || t === "textarea";',
		'  }',
		'  function setv(el, v) {',
		'    try { el.focus(); } catch (e) {}',
		'    var proto = el.tagName === "TEXTAREA" ? window.HTMLTextAreaElement.prototype : window.HTMLInputElement.prototype;',
		'    var desc = Object.getOwnPropertyDescriptor(proto, "value");',
		'    if (desc && desc.set) { desc.set.call(el, v); } else { el.value = v; }',
		'    ["input", "change", "keyup", "blur"].forEach(function (t) {',
		'      try { el.dispatchEvent(new Event(t, { bubbles: true })); } catch (e) {}',
		'    });',
		'  }',
		'  function collect(doc) {',
		'    var out = [];',
		'    function walk(d) {',
		'      var list = [];',
		'      try { list = d.querySelectorAll("input,textarea"); } catch (e) {}',
		'      for (var i = 0; i < list.length; i++) { if (vis(list[i])) out.push(list[i]); }',
		'      var frames = [];',
		'      try { frames = d.querySelectorAll("iframe"); } catch (e) {}',
		'      for (var j = 0; j < frames.length; j++) {',
		'        try { if (frames[j].contentDocument) walk(frames[j].contentDocument); } catch (e) {}',
		'      }',
		'    }',
		'    walk(doc);',
		'    return out;',
		'  }',
		'  function pickButton(doc) {',
		'    var sels = ["input[name=\\"0MKKey\\"]", "input[type=\\"submit\\"]", "button[type=\\"submit\\"]",',
		'      "#login", "[id*=\\"login\\"]", "[id*=\\"Login\\"]", "[class*=\\"login\\"]", "[class*=\\"Login\\"]", "button", "a"];',
		'    for (var i = 0; i < sels.length; i++) {',
		'      var list = [];',
		'      try { list = doc.querySelectorAll(sels[i]); } catch (e) {}',
		'      for (var j = 0; j < list.length; j++) {',
		'        var el = list[j];',
		'        if (!vis(el)) continue;',
		'        var s = String(el.innerText || el.value || "").replace(/\\s+/g, "");',
		'        if (i >= 3 && !/登录|登陆|立即登录|LOGIN|Signin|进入/.test(s)) continue;',
		'        return el;',
		'      }',
		'    }',
		'    return null;',
		'  }',
		'  var tries = 0;',
		'  function __wlFill() {',
		'    var els = collect(document);',
		'    var pwd = null, usr = null, i;',
		'    for (i = 0; i < els.length; i++) { if (typeOf(els[i]) === "password") { pwd = els[i]; break; } }',
		'    if (!pwd) { for (i = 0; i < els.length; i++) { if (isText(els[i]) && /密码|password|pwd/.test(meta(els[i]))) { pwd = els[i]; break; } } }',
		'    for (i = 0; i < els.length; i++) {',
		'      var el = els[i];',
		'      if (el === pwd || !isText(el)) continue;',
		'      if (/ddddd|user|account|账号|帐号|学号|卡号|number/.test(meta(el))) { usr = el; break; }',
		'    }',
		'    if (!usr) { for (i = 0; i < els.length; i++) { if (els[i] !== pwd && isText(els[i])) { usr = els[i]; break; } } }',
		'    if (!pwd) { try { var pe = document.querySelector("input[name=\\"upass\\"]"); if (pe && vis(pe)) pwd = pe; } catch (e) {} }',
		'    if (!usr) { try { var ue = document.querySelector("input[name=\\"DDDDD\\"]"); if (ue && vis(ue)) usr = ue; } catch (e) {} }',
		'    if (!usr || !pwd) {',
		'      tries++;',
		'      if (tries <= 10) { setTimeout(__wlFill, 400); return; }',
		'      __wlDetect();',
		'      if (String(document.title || "").indexOf("__WL_OK__") !== 0) { document.title = "__WL_FAIL__nofield"; }',
		'      return;',
		'    }',
		'    setv(usr, U);',
		'    setv(pwd, P);',
		'    var btn = pickButton(document);',
		'    if (btn) {',
		'      try { btn.click(); } catch (e) {}',
		'      setTimeout(function () {',
		'        try { if (location.href === href0) { btn.click(); } } catch (e) {}',
		'      }, 700);',
		'    } else if (pwd.form) {',
		'      try { pwd.form.submit(); } catch (e) { document.title = "__WL_FAIL__nobtn"; return; }',
		'    } else {',
		'      document.title = "__WL_FAIL__nobtn";',
		'      return;',
		'    }',
		'    setTimeout(function () {',
		'      try { if (location.href === href0) { __wlDetect(); } } catch (e) {}',
		'    }, WAIT);',
		'  }',
		'  __wlFill();',
		'} catch (e) {',
		'  try { document.title = "__WL_FAIL__js"; } catch (e2) {}',
		'}',
		'})();'
	].join('\n')
}

const REASON_TEXT = {
	vlan: '账号被 AC 拒：本帐号只能在指定 VLANID 使用（4095.4095）。网页登录也是同一句，换回学校自己的 CUSTE 无线/有线再试，或找网络中心把本机无线 MAC 加进绑定',
	nouser: '账号不存在（userid error1）：校园用户不要加 @cmcc / @yd 后缀',
	radius: 'Radius 返回异常，通常是账号状态/欠费问题，需要找网络中心',
	noweb: 'AC 不支持网页注销（no webmode），不影响登录本身',
	online: '该 IP 已在线（clientip online），可能已经登录过了',
	captcha: '门户要求验证码，自动填写过不去 —— 请用“只打开网页”手动输入验证码',
	auth: '账号或密码不对，检查后重试',
	fail: '门户返回失败，页面里有错误提示',
	nofield: '页面上没找到账号/密码输入框，可能不是登录页 —— 已打开网页，可手动操作',
	nobtn: '没找到登录按钮，已尝试直接提交表单；可手动点一下',
	js: '注入脚本执行出错（页面结构特殊），可手动操作',
	timeout: '等了很久没有明确结果（可能白屏/被限速）',
	relogin: '提交后又回到登录页（账号被拒或页面重载）',
	unknown: '页面没有给出明确的成功或失败提示'
}

export function reasonText(key) {
	return REASON_TEXT[key] || ('登录未成功（' + key + '）')
}

function createWebview(cfg, id, withBar) {
	const styles = {
		top: '0px',
		bottom: '0px',
		background: '#ffffff'
	}
	if (withBar) {
		styles.titleNView = {
			titleText: '校园网登录',
			autoBackButton: true,
			backgroundColor: '#ffffff',
			titleColor: '#1b1b1f',
			titleSize: '17px'
		}
	}
	const wv = plus.webview.create(cfg.portalUrl, id, styles)
	try {
		const parent = plus.webview.currentWebview()
		if (parent) parent.append(wv)
	} catch (e) {}
	try { wv.show('fade-in', 150) } catch (e) {}
	return wv
}

export function openManual(cfg, hooks) {
	hooks = hooks || {}
	const log = (m, l) => { try { hooks.onLog && hooks.onLog(m, l || 'info') } catch (e) {} }
	if (typeof plus === 'undefined' || !plus.webview) {
		log('当前环境不支持 plus.webview，请用 HBuilderX 运行到手机', 'err')
		return null
	}
	const ID = 'wl_portal_manual'
	try { const old = plus.webview.getWebviewById(ID); if (old) old.close() } catch (e) {}
	const wv = createWebview(cfg, ID, true)
	log('已打开 ' + cfg.portalUrl + '，可手动填写并点击登录')
	wv.addEventListener('close', function () { log('网页已关闭') }, false)
	return {
		close: function () { try { wv.close() } catch (e) {} },
		getWebview: function () { return wv }
	}
}

/**
 * 自动登录会话。
 * hooks: { onLog(msg, level), onResult({ok, reason, attempts}) }
 */
export function openSession(cfg, hooks) {
	hooks = hooks || {}
	const log = (m, l) => { try { hooks.onLog && hooks.onLog(m, l || 'info') } catch (e) {} }
	const emit = (r) => { try { hooks.onResult && hooks.onResult(r) } catch (e) {} }
	if (typeof plus === 'undefined' || !plus.webview) {
		log('当前环境不支持 plus.webview，请用 HBuilderX 运行到手机', 'err')
		return null
	}

	const ID = 'wl_portal'
	try { const old = plus.webview.getWebviewById(ID); if (old) old.close() } catch (e) {}

	let wv = null
	let pollTimer = null
	let gapTimer = null
	const S = { running: true, attempt: 0, phase: 'fill', loginUrl: '', deadline: 0, filledAt: 0 }

	function clearTimers() {
		if (pollTimer) { clearTimeout(pollTimer); pollTimer = null }
		if (gapTimer) { clearTimeout(gapTimer); gapTimer = null }
	}

	function stop() {
		S.running = false
		clearTimers()
	}

	function finish(ok, reason) {
		stop()
		if (ok) {
			log('登录成功（第 ' + S.attempt + ' 次尝试）', 'ok')
		} else {
			log('停止重试：' + reasonText(reason), 'err')
		}
		try {
			if (plus.device && hooks.vibrate !== false) plus.device.vibrate(ok ? [0, 90, 60, 90] : [0, 60])
		} catch (e) {}
		emit({ ok: ok, reason: reason || '', attempts: S.attempt })
	}

	function poll() {
		pollTimer = null
		if (!S.running || !wv) return
		let title = ''
		let url = ''
		try { title = String(wv.getTitle() || '') } catch (e) {}
		try { url = String(wv.getURL() || '') } catch (e) {}
		const mark = url.indexOf('__WL_MARK__') >= 0 ? url.slice(url.indexOf('__WL_MARK__') + 11) : ''
		if (title.indexOf('__WL_OK__') === 0 || mark === 'OK') return finish(true, '')
		if (title.indexOf('__WL_FAIL__') === 0 || mark) {
			const key = title.indexOf('__WL_FAIL__') === 0 ? (title.slice(11) || 'unknown') : mark
			if (S.attempt <= cfg.retry) return scheduleRetry(key)
			return finish(false, key)
		}
		if (Date.now() > S.deadline) {
			if (S.attempt <= cfg.retry) return scheduleRetry('timeout')
			return finish(false, 'timeout')
		}
		pollTimer = setTimeout(poll, 700)
	}

	function startPoll() {
		if (pollTimer) { clearTimeout(pollTimer); pollTimer = null }
		S.deadline = Date.now() + (parseInt(cfg.submitWaitMs, 10) || 4500) + 5000
		pollTimer = setTimeout(poll, 900)
	}

	function scheduleRetry(key) {
		clearTimers()
		log('第 ' + S.attempt + ' 次未成功：' + reasonText(key), 'warn')
		S.phase = 'fill'
		log('返回登录页，准备第 ' + (S.attempt + 1) + ' 次…')
		gapTimer = setTimeout(function () {
			if (!S.running || !wv) return
			try {
				wv.loadURL(S.loginUrl || cfg.portalUrl)
			} catch (e) {
				try { wv.reload() } catch (e2) {}
			}
		}, Math.max(300, parseInt(cfg.retryGapMs, 10) || 1500))
	}

	function onLoaded() {
		if (!S.running || !wv) return
		let url = ''
		try { url = String(wv.getURL() || '') } catch (e) {}
		// 忽略空地址与 about:blank（创建瞬间可能触发一次）
		if (!url || url.indexOf('about:') === 0) return
		if (!S.loginUrl) {
			S.loginUrl = url
			log('登录页地址：' + url)
		}
		if (S.phase === 'checking') {
			// 刚注入完就来的 loaded 多为重定向中间页，别急着判定
			if (Date.now() - S.filledAt < 1200) return
			log('页面已跳转，检测结果…')
			setTimeout(function () {
				if (!S.running || !wv) return
				try { wv.evalJS(DETECT_ONLY) } catch (e) {}
			}, 500)
			startPoll()
			return
		}
		S.attempt++
		S.phase = 'checking'
		S.filledAt = Date.now()
		log('第 ' + S.attempt + ' 次：填充账号密码并点击登录')
		try {
			wv.evalJS(buildFillScript(cfg))
		} catch (e) {
			log('注入脚本失败：' + e.message, 'err')
		}
		startPoll()
	}

	wv = createWebview(cfg, ID, true)
	wv.addEventListener('loaded', onLoaded, false)
	wv.addEventListener('close', function () {
		stop()
		log('网页已关闭')
	}, false)

	return {
		close: function () {
			stop()
			try { wv.close() } catch (e) {}
		},
		retryNow: function () {
			if (!S.running) return
			scheduleRetry('manual')
		},
		getWebview: function () { return wv }
	}
}
