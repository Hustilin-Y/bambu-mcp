// node_modules/preact/dist/preact.module.js
var e, t, n, r, i, a, o, s, c, l, u, d, f, p, m, h = {}, g = [], _ = /acit|ex(?:s|g|n|p|$)|rph|grid|ows|mnc|ntw|ine[ch]|zoo|^ord|itera/i, v = Array.isArray;
function y(e, t) {
	for (var n in t) e[n] = t[n];
	return e;
}
function b(e) {
	e && e.parentNode && e.parentNode.removeChild(e);
}
function x(t, n, r) {
	var i, a, o, s = {};
	for (o in n) o == "key" ? i = n[o] : o == "ref" ? a = n[o] : s[o] = n[o];
	if (arguments.length > 2 && (s.children = arguments.length > 3 ? e.call(arguments, 2) : r), typeof t == "function" && t.defaultProps != null) for (o in t.defaultProps) s[o] === void 0 && (s[o] = t.defaultProps[o]);
	return S(t, s, i, a, null);
}
function S(e, r, i, a, o) {
	var s = {
		type: e,
		props: r,
		key: i,
		ref: a,
		__k: null,
		__: null,
		__b: 0,
		__e: null,
		__c: null,
		constructor: void 0,
		__v: o ?? ++n,
		__i: -1,
		__u: 0
	};
	return o == null && t.vnode != null && t.vnode(s), s;
}
function C(e) {
	return e.children;
}
function w(e, t) {
	this.props = e, this.context = t;
}
function T(e, t) {
	if (t == null) return e.__ ? T(e.__, e.__i + 1) : null;
	for (var n; t < e.__k.length; t++) if ((n = e.__k[t]) != null && n.__e != null) return n.__e;
	return typeof e.type == "function" ? T(e) : null;
}
function E(e) {
	if (e.__P && e.__d) {
		var n = e.__v, r = n.__e, i = [], a = [], o = y({}, n);
		o.__v = n.__v + 1, t.vnode && t.vnode(o), ae(e.__P, o, n, e.__n, e.__P.namespaceURI, 32 & n.__u ? [r] : null, i, r ?? T(n), !!(32 & n.__u), a), o.__v = n.__v, o.__.__k[o.__i] = o, se(i, o, a), n.__e = n.__ = null, o.__e != r && D(o);
	}
}
function D(e) {
	if ((e = e.__) != null && e.__c != null) return e.__e = e.__c.base = null, e.__k.some(function(t) {
		if (t != null && t.__e != null) return e.__e = e.__c.base = t.__e;
	}), D(e);
}
function O(e) {
	(!e.__d && (e.__d = !0) && r.push(e) && !k.__r++ || i != t.debounceRendering) && ((i = t.debounceRendering) || a)(k);
}
function k() {
	try {
		for (var e, t = 1; r.length;) r.length > t && r.sort(o), e = r.shift(), t = r.length, E(e);
	} finally {
		r.length = k.__r = 0;
	}
}
function ee(e, t, n, r, i, a, o, s, c, l, u) {
	var d, f, p, m, _, v, y = r && r.__k || g, b = t.length;
	for (c = A(n, t, y, c, b), d = 0; d < b; d++) (p = n.__k[d]) != null && (f = p.__i != -1 && y[p.__i] || h, p.__i = d, v = ae(e, p, f, i, a, o, s, c, l, u), m = p.__e, p.ref && f.ref != p.ref && (f.ref && ue(f.ref, null, p), u.push(p.ref, p.__c || m, p)), _ == null && m != null && (_ = m), 4 & p.__u ? (c = te(p, c, e), f.__e && (f.__e = null)) : typeof p.type == "function" && v !== void 0 ? c = v : m && (c = m.nextSibling), p.__u &= -7);
	return n.__e = _, c;
}
function A(e, t, n, r, i) {
	var a, o, s, c, l, u = n.length, d = u, f = 0;
	for (e.__k = Array(i), a = 0; a < i; a++) (o = t[a]) != null && typeof o != "boolean" && typeof o != "function" ? (typeof o == "string" || typeof o == "number" || typeof o == "bigint" || o.constructor == String ? o = e.__k[a] = S(null, o, null, null, null) : v(o) ? o = e.__k[a] = S(C, { children: o }, null, null, null) : o.constructor === void 0 && o.__b > 0 ? o = e.__k[a] = S(o.type, o.props, o.key, o.ref ? o.ref : null, o.__v) : e.__k[a] = o, c = a + f, o.__ = e, o.__b = e.__b + 1, s = null, (l = o.__i = ne(o, n, c, d)) != -1 && (d--, (s = n[l]) && (s.__u |= 2)), s == null || s.__v == null ? (l == -1 && (i > u ? f-- : i < u && f++), typeof o.type != "function" && (o.__u |= 4)) : l != c && (l == c - 1 ? f-- : l == c + 1 ? f++ : (l > c ? f-- : f++, o.__u |= 4))) : e.__k[a] = null;
	if (d) for (a = 0; a < u; a++) (s = n[a]) != null && !(2 & s.__u) && (s.__e == r && (r = T(s)), de(s, s));
	return r;
}
function te(e, t, n) {
	var r, i;
	if (typeof e.type == "function") {
		for (r = e.__k, i = 0; r && i < r.length; i++) r[i] && (r[i].__ = e, t = te(r[i], t, n));
		return t;
	}
	e.__e != t && (t && e.type && !t.parentNode && (t = T(e)), t = n.insertBefore(e.__e, t || null));
	do
		t &&= t.nextSibling;
	while (t != null && t.nodeType == 8);
	return t;
}
function ne(e, t, n, r) {
	var i, a, o, s = e.key, c = e.type, l = t[n], u = l != null && !(2 & l.__u);
	if (l === null && s == null || u && s == l.key && c == l.type) return n;
	if (r > +!!u) {
		for (i = n - 1, a = n + 1; i >= 0 || a < t.length;) if ((l = t[o = i >= 0 ? i-- : a++]) != null && !(2 & l.__u) && s == l.key && c == l.type) return o;
	}
	return -1;
}
function re(e, t, n) {
	t[0] == "-" ? e.setProperty(t, n ?? "") : e[t] = n == null ? "" : typeof n != "number" || _.test(t) ? n : n + "px";
}
function j(e, t, n, r, i) {
	var a, o;
	n: if (t == "style") {
		if (typeof n == "string") e.style.cssText = n;
		else {
			if (typeof r == "string" && (e.style.cssText = r = ""), r) for (t in r) n && t in n || re(e.style, t, "");
			if (n) for (t in n) r && n[t] == r[t] || re(e.style, t, n[t]);
		}
	} else if (t[0] == "o" && t[1] == "n") a = t != (t = t.replace(u, "$1")), o = t.toLowerCase(), t = o in e || t == "onFocusOut" || t == "onFocusIn" ? o.slice(2) : t.slice(2), e.l ||= {}, e.l[t + a] = n, n ? r ? n[l] = r[l] : (n[l] = d, e.addEventListener(t, a ? p : f, a)) : e.removeEventListener(t, a ? p : f, a);
	else {
		if (i == "http://www.w3.org/2000/svg") t = t.replace(/xlink(H|:h)/, "h").replace(/sName$/, "s");
		else if (t != "width" && t != "height" && t != "href" && t != "list" && t != "form" && t != "tabIndex" && t != "download" && t != "rowSpan" && t != "colSpan" && t != "role" && t != "popover" && t in e) try {
			e[t] = n ?? "";
			break n;
		} catch {}
		typeof n == "function" || (n == null || !1 === n && t[4] != "-" ? e.removeAttribute(t) : e.setAttribute(t, t == "popover" && n == 1 ? "" : n));
	}
}
function ie(e) {
	return function(n) {
		if (this.l) {
			var r = this.l[n.type + e];
			if (n[c] == null) n[c] = d++;
			else if (n[c] < r[l]) return;
			return r(t.event ? t.event(n) : n);
		}
	};
}
function ae(e, n, r, i, a, o, s, c, l, u) {
	var d, f, p, m, h, _, x, S, E, D, O, k, A, te, ne, re, j = n.type;
	if (n.constructor !== void 0) return null;
	128 & r.__u && (l = !!(32 & r.__u), o = [c = n.__e = r.__e]), (d = t.__b) && d(n);
	n: if (typeof j == "function") {
		f = s.length;
		try {
			if (E = n.props, D = j.prototype && j.prototype.render, O = (d = j.contextType) && i[d.__c], k = d ? O ? O.props.value : d.__ : i, r.__c ? S = (p = n.__c = r.__c).__ = p.__E : (D ? n.__c = p = new j(E, k) : (n.__c = p = new w(E, k), p.constructor = j, p.render = fe), O && O.sub(p), p.state || (p.state = {}), p.__n = i, m = p.__d = !0, p.__h = [], p._sb = []), D && p.__s == null && (p.__s = p.state), D && j.getDerivedStateFromProps != null && (p.__s == p.state && (p.__s = y({}, p.__s)), y(p.__s, j.getDerivedStateFromProps(E, p.__s))), h = p.props, _ = p.state, p.__v = n, m) D && j.getDerivedStateFromProps == null && p.componentWillMount != null && p.componentWillMount(), D && p.componentDidMount != null && p.__h.push(p.componentDidMount);
			else {
				if (D && j.getDerivedStateFromProps == null && E !== h && p.componentWillReceiveProps != null && p.componentWillReceiveProps(E, k), n.__v == r.__v || !p.__e && p.shouldComponentUpdate != null && !1 === p.shouldComponentUpdate(E, p.__s, k)) {
					n.__v != r.__v && (p.props = E, p.state = p.__s, p.__d = !1), n.__e = r.__e, n.__k = r.__k, n.__k.some(function(e) {
						e && (e.__ = n);
					}), g.push.apply(p.__h, p._sb), p._sb = [], p.__h.length && s.push(p), c = T(r);
					break n;
				}
				p.componentWillUpdate != null && p.componentWillUpdate(E, p.__s, k), D && p.componentDidUpdate != null && p.__h.push(function() {
					p.componentDidUpdate(h, _, x);
				});
			}
			if (p.context = k, p.props = E, p.__P = e, p.__e = !1, A = t.__r, te = 0, D) p.state = p.__s, p.__d = !1, A && A(n), d = p.render(p.props, p.state, p.context), g.push.apply(p.__h, p._sb), p._sb = [];
			else do
				p.__d = !1, A && A(n), d = p.render(p.props, p.state, p.context), p.state = p.__s;
			while (p.__d && ++te < 25);
			p.state = p.__s, p.getChildContext != null && (i = y(y({}, i), p.getChildContext())), D && !m && p.getSnapshotBeforeUpdate != null && (x = p.getSnapshotBeforeUpdate(h, _)), ne = d != null && d.type === C && d.key == null ? ce(d.props.children) : d, c = ee(e, v(ne) ? ne : [ne], n, r, i, a, o, s, c, l, u), p.base = n.__e, n.__u &= -161, p.__h.length && s.push(p), S && (p.__E = p.__ = null);
		} catch (e) {
			if (s.length = f, n.__v = null, l || o != null) {
				if (e.then) {
					for (n.__u |= l ? 160 : 128; c && c.nodeType == 8 && c.nextSibling;) c = c.nextSibling;
					o != null && (o[o.indexOf(c)] = null), n.__e = c;
				} else if (o != null) for (re = o.length; re--;) b(o[re]);
			} else n.__e = r.__e;
			n.__k ??= r.__k || [], e.then || oe(n), t.__e(e, n, r);
		}
	} else o == null && n.__v == r.__v ? (n.__k = r.__k, n.__e = r.__e) : c = n.__e = le(r.__e, n, r, i, a, o, s, l, u);
	return (d = t.diffed) && d(n), 128 & n.__u ? void 0 : c;
}
function oe(e) {
	e && (e.__c && (e.__c.__e = !0), e.__k && e.__k.some(oe));
}
function se(e, n, r) {
	for (var i = 0; i < r.length; i++) ue(r[i], r[++i], r[++i]);
	t.__c && t.__c(n, e), e.some(function(n) {
		try {
			e = n.__h, n.__h = [], e.some(function(e) {
				e.call(n);
			});
		} catch (e) {
			t.__e(e, n.__v);
		}
	});
}
function ce(e) {
	return typeof e != "object" || !e || e.__b > 0 ? e : v(e) ? e.map(ce) : e.constructor === void 0 ? y({}, e) : null;
}
function le(n, r, i, a, o, s, c, l, u) {
	var d, f, p, m, g, _, y, x = i.props || h, S = r.props, C = r.type;
	if (C == "svg" ? o = "http://www.w3.org/2000/svg" : C == "math" ? o = "http://www.w3.org/1998/Math/MathML" : o ||= "http://www.w3.org/1999/xhtml", s != null) {
		for (d = 0; d < s.length; d++) if ((g = s[d]) && "setAttribute" in g == !!C && (C ? g.localName == C : g.nodeType == 3)) {
			n = g, s[d] = null;
			break;
		}
	}
	if (n == null) {
		if (C == null) return document.createTextNode(S);
		n = document.createElementNS(o, C, S.is && S), l &&= (t.__m && t.__m(r, s), !1), s = null;
	}
	if (C == null) x === S || l && n.data == S || (n.data = S);
	else {
		if (s = C == "textarea" && S.defaultValue != null ? null : s && e.call(n.childNodes), !l && s != null) for (x = {}, d = 0; d < n.attributes.length; d++) x[(g = n.attributes[d]).name] = g.value;
		for (d in x) g = x[d], d == "dangerouslySetInnerHTML" ? p = g : d == "children" || d in S || d == "value" && "defaultValue" in S || d == "checked" && "defaultChecked" in S || j(n, d, null, g, o);
		for (d in S) g = S[d], d == "children" ? m = g : d == "dangerouslySetInnerHTML" ? f = g : d == "value" ? _ = g : d == "checked" ? y = g : l && typeof g != "function" || x[d] === g || j(n, d, g, x[d], o);
		if (f) l || p && (f.__html == p.__html || f.__html == n.innerHTML) || (n.innerHTML = f.__html), r.__k = [];
		else if (p && (n.innerHTML = ""), ee(r.type == "template" ? n.content : n, v(m) ? m : [m], r, i, a, C == "foreignObject" ? "http://www.w3.org/1999/xhtml" : o, s, c, s ? s[0] : i.__k && T(i, 0), l, u), s != null) for (d = s.length; d--;) b(s[d]);
		l && C != "textarea" || (d = "value", C == "progress" && _ == null ? n.removeAttribute("value") : _ != null && (_ !== n[d] || C == "progress" && !_ || C == "option" && _ != x[d]) && j(n, d, _, x[d], o), d = "checked", y != null && y != n[d] && j(n, d, y, x[d], o));
	}
	return n;
}
function ue(e, n, r) {
	try {
		if (typeof e == "function") {
			var i = typeof e.__u == "function";
			i && e.__u(), i && n == null || (e.__u = e(n));
		} else e.current = n;
	} catch (e) {
		t.__e(e, r);
	}
}
function de(e, n, r) {
	var i, a;
	if (t.unmount && t.unmount(e), (i = e.ref) && (i.current && i.current != e.__e || ue(i, null, n)), (i = e.__c) != null) {
		if (i.componentWillUnmount) try {
			i.componentWillUnmount();
		} catch (e) {
			t.__e(e, n);
		}
		i.base = i.__P = i.__n = null;
	}
	if (i = e.__k) for (a = 0; a < i.length; a++) i[a] && de(i[a], n, r || typeof e.type != "function");
	r || b(e.__e), e.__c = e.__ = e.__e = void 0;
}
function fe(e, t, n) {
	return this.constructor(e, n);
}
function pe(n, r, i) {
	var a, o, s, c;
	r == document && (r = document.documentElement), t.__ && t.__(n, r), o = (a = typeof i == "function") ? null : i && i.__k || r.__k, s = [], c = [], ae(r, n = (!a && i || r).__k = x(C, null, [n]), o || h, h, r.namespaceURI, !a && i ? [i] : o ? null : r.firstChild ? e.call(r.childNodes) : null, s, !a && i ? i : o ? o.__e : r.firstChild, a, c), se(s, n, c), n.props.children = null;
}
function me(e) {
	function t(e) {
		var n, r;
		return this.getChildContext || (n = /* @__PURE__ */ new Set(), (r = {})[t.__c] = this, this.getChildContext = function() {
			return r;
		}, this.componentWillUnmount = function() {
			n = null;
		}, this.shouldComponentUpdate = function(e) {
			this.props.value != e.value && n.forEach(function(e) {
				e.__e = !0, O(e);
			});
		}, this.sub = function(e) {
			n.add(e);
			var t = e.componentWillUnmount;
			e.componentWillUnmount = function() {
				n && n.delete(e), t && t.call(e);
			};
		}), e.children;
	}
	return t.__c = "__cC" + m++, t.__ = e, t.Provider = t.__l = (t.Consumer = function(e, t) {
		return e.children(t);
	}).contextType = t, t;
}
e = g.slice, t = { __e: function(e, t, n, r) {
	for (var i, a, o; t = t.__;) if ((i = t.__c) && !i.__) try {
		if ((a = i.constructor) && a.getDerivedStateFromError != null && (i.setState(a.getDerivedStateFromError(e)), o = i.__d), i.componentDidCatch != null && (i.componentDidCatch(e, r || {}), o = i.__d), o) return i.__E = i;
	} catch (t) {
		e = t;
	}
	throw e;
} }, n = 0, w.prototype.setState = function(e, t) {
	var n = this.__s != null && this.__s != this.state ? this.__s : this.__s = y({}, this.state);
	typeof e == "function" && (e = e(y({}, n), this.props)), e && y(n, e), e != null && this.__v && (t && this._sb.push(t), O(this));
}, w.prototype.forceUpdate = function(e) {
	this.__v && (this.__e = !0, e && this.__h.push(e), O(this));
}, w.prototype.render = C, r = [], a = typeof Promise == "function" ? Promise.prototype.then.bind(Promise.resolve()) : setTimeout, o = function(e, t) {
	return e.__v.__b - t.__v.__b;
}, k.__r = 0, s = Math.random().toString(8), c = "__d" + s, l = "__a" + s, u = /(PointerCapture)$|Capture$/i, d = 0, f = ie(!1), p = ie(!0), m = 0;
// src/api.js
var he = {
	"too many requests": "Слишком много запросов сразу. Повтори через пару секунд.",
	"answer too large": "Ответ слишком большой для вкладки.",
	"answer not JSON": "Ответ не прочитался.",
	"nothing came back": "Ответа нет.",
	"that add-in can't do it now": "Дополнение сейчас не может это сделать."
};
function ge(e) {
	let t = String(e ?? ""), n = /^the relay answered (\d+)$/.exec(t);
	return n ? `Релей ответил ${n[1]}.` : Object.hasOwn(he, t) ? he[t] : t;
}
var _e = (e) => `Не отправилось: ${ge(e?.message || e)}`, ve = (e) => e?.error ? {
	...e,
	error: ge(e.error)
} : e;
function ye(e) {
	let t = /* @__PURE__ */ new Set(), n = !1, r = null;
	async function i(t, n = {}) {
		try {
			return ve(await e.request(t, n));
		} catch (e) {
			return { error: _e(e) };
		}
	}
	async function a(t, n = {}) {
		let r = { name: t };
		for (let [e, t] of Object.entries(n)) t != null && (r[e] = typeof t == "boolean" ? t : String(t));
		let i;
		try {
			i = await e.request("view", r);
		} catch (e) {
			throw _e(e);
		}
		if (i?.error) throw ge(i.error);
		return i?.data;
	}
	function o(i) {
		return t.add(i), n ? r && i(r.state) : (n = !0, e.onState((e) => {
			r = { state: e };
			for (let n of [...t]) n(e);
		})), () => t.delete(i);
	}
	return {
		request: i,
		view: a,
		onState: o
	};
}
// node_modules/preact/hooks/dist/hooks.module.js
var M, N, be, xe, Se = 0, Ce = [], P = t, we = P.__b, Te = P.__r, Ee = P.diffed, De = P.__c, Oe = P.unmount, ke = P.__;
function Ae(e, t) {
	P.__h && P.__h(N, e, Se || t), Se = 0;
	var n = N.__H || (N.__H = {
		__: [],
		__h: []
	});
	return e >= n.__.length && n.__.push({}), n.__[e];
}
function F(e) {
	return Se = 1, je(Be, e);
}
function je(e, t, n) {
	var r = Ae(M++, 2);
	if (r.t = e, !r.__c && (r.__ = [n ? n(t) : Be(void 0, t), function(e) {
		var t = r.__N ? r.__N[0] : r.__[0], n = r.t(t, e);
		t !== n && (r.__N = [n, r.__[1]], r.__c.setState({}));
	}], r.__c = N, !N.__f)) {
		var i = function(e, t, n) {
			if (!r.__c.__H) return !0;
			var i = !1, o = r.__c.props !== e;
			if (r.__c.__H.__.some(function(e) {
				if (e.__N) {
					i = !0;
					var t = e.__[0];
					e.__ = e.__N, e.__N = void 0, t !== e.__[0] && (o = !0);
				}
			}), a) {
				var s = a.call(this, e, t, n);
				return i ? s || o : s;
			}
			return !i || o;
		};
		N.__f = !0;
		var a = N.shouldComponentUpdate, o = N.componentWillUpdate;
		N.componentWillUpdate = function(e, t, n) {
			if (this.__e) {
				var r = a;
				a = void 0, i(e, t, n), a = r;
			}
			o && o.call(this, e, t, n);
		}, N.shouldComponentUpdate = i;
	}
	return r.__N || r.__;
}
function I(e, t) {
	var n = Ae(M++, 3);
	!P.__s && ze(n.__H, t) && (n.__ = e, n.u = t, N.__H.__h.push(n));
}
function Me(e, t) {
	var n = Ae(M++, 4);
	!P.__s && ze(n.__H, t) && (n.__ = e, n.u = t, N.__h.push(n));
}
function L(e) {
	return Se = 5, Ne(function() {
		return { current: e };
	}, []);
}
function Ne(e, t) {
	var n = Ae(M++, 7);
	return ze(n.__H, t) && (n.__ = e(), n.__H = t, n.__h = e), n.__;
}
function R(e) {
	var t = N.context[e.__c], n = Ae(M++, 9);
	return n.c = e, t ? (n.__ ?? (n.__ = !0, t.sub(N)), t.props.value) : e.__;
}
function Pe() {
	for (var e; e = Ce.shift();) {
		var t = e.__H;
		if (e.__P && t) try {
			t.__h.some(Le), t.__h.some(Re), t.__h = [];
		} catch (n) {
			t.__h = [], P.__e(n, e.__v);
		}
	}
}
P.__b = function(e) {
	N = null, we && we(e);
}, P.__ = function(e, t) {
	e && t.__k && t.__k.__m && (e.__m = t.__k.__m), ke && ke(e, t);
}, P.__r = function(e) {
	Te && Te(e), M = 0;
	var t = (N = e.__c).__H;
	t && (be === N ? (t.__h = [], N.__h = [], t.__.some(function(e) {
		e.__N && (e.__ = e.__N), e.u = e.__N = void 0;
	})) : (t.__h.some(Le), t.__h.some(Re), t.__h = [], M = 0)), be = N;
}, P.diffed = function(e) {
	Ee && Ee(e);
	var t = e.__c;
	t && t.__H && (t.__H.__h.length && (Ce.push(t) !== 1 && xe === P.requestAnimationFrame || ((xe = P.requestAnimationFrame) || Ie)(Pe)), t.__H.__.some(function(e) {
		e.u &&= (e.__H = e.u, void 0);
	})), be = N = null;
}, P.__c = function(e, t) {
	t.some(function(e) {
		try {
			e.__h.some(Le), e.__h = e.__h.filter(function(e) {
				return !e.__ || Re(e);
			});
		} catch (n) {
			t.some(function(e) {
				e.__h &&= [];
			}), t = [], P.__e(n, e.__v);
		}
	}), De && De(e, t);
}, P.unmount = function(e) {
	Oe && Oe(e);
	var t, n = e.__c;
	n && n.__H && (n.__H.__.some(function(e) {
		try {
			Le(e);
		} catch (e) {
			t = e;
		}
	}), n.__H = void 0, t && P.__e(t, n.__v));
};
var Fe = typeof requestAnimationFrame == "function";
function Ie(e) {
	var t, n = function() {
		clearTimeout(r), Fe && cancelAnimationFrame(t), setTimeout(e);
	}, r = setTimeout(n, 35);
	Fe && (t = requestAnimationFrame(n));
}
function Le(e) {
	var t = N, n = e.__c;
	typeof n == "function" && (e.__c = void 0, n()), N = t;
}
function Re(e) {
	var t = N;
	e.__c = e.__(), N = t;
}
function ze(e, t) {
	return !e || e.length !== t.length || t.some(function(t, n) {
		return t !== e[n];
	});
}
function Be(e, t) {
	return typeof t == "function" ? t(e) : t;
}
// src/actions.js
var Ve = ["prepare", "confirm"];
function He(e, t = {}) {
	return [e, ...Object.keys(t).sort().map((e) => t[e])].join("|");
}
function Ue(e, t = {}, n = null) {
	return e === "prepare" || e === "confirm" && (t.index === "0" || n == null || n !== t.message_id);
}
function We(e, t = !1) {
	return t ? "⏳" : e === "prepare" ? "⏳ Готовлю…" : "⏳ …";
}
function Ge({ request: e, toast: t, facts: n, changed: r = () => {} }) {
	let i = /* @__PURE__ */ new Set();
	function a(e, t = null) {
		let r = n().preparing;
		return !!r && String(r.job_id) === String(e) && (t == null || String(r.plate) === String(t));
	}
	function o(e, t = {}) {
		if (i.has(He(e, t))) return !0;
		let { preparing: r, confirmId: a } = n();
		return Ue(e, t, a) ? !!r || [...i].some((e) => Ve.includes(e.split("|")[0])) : !1;
	}
	function s(e, t = {}) {
		return i.has(He(e, t)) || e === "prepare" && a(t.job_id, t.plate);
	}
	function c(e) {
		return a(e) || [...i].some((t) => t.startsWith(`prepare|${e}|`));
	}
	async function l(n, a = {}) {
		if (o(n, a)) return;
		let s = He(n, a);
		i.add(s), r();
		let c;
		try {
			c = await e(n, a);
		} catch (e) {
			c = { error: _e(e) };
		} finally {
			i.delete(s);
		}
		return c?.error ? t(c.error) : c?.text && t(c.text), r(), c;
	}
	return {
		ask: l,
		waits: o,
		mine: s,
		preparing: c,
		inFlight: a
	};
}
var Ke = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }), qe = new Intl.NumberFormat("ru-RU", {
	minimumFractionDigits: 2,
	maximumFractionDigits: 2
}), Je = (e) => e != null && Number.isFinite(Number(e));
function z(e) {
	if (!Je(e)) return "";
	let t = Math.round(Number(e));
	return t >= 60 ? `${Math.floor(t / 60)} ч ${t % 60} мин` : `${t} мин`;
}
function B(e, t) {
	if (!Je(e)) return "";
	let n = Number(e);
	return `${(Number.isInteger(n) ? Ke : qe).format(n)}${t ? "\xA0" + t : ""}`;
}
function V(e) {
	return Je(e) ? `${Math.round(Number(e))} г` : "";
}
function H(e) {
	return (/* @__PURE__ */ new Date(e * 1e3)).toLocaleTimeString("ru-RU", {
		hour: "2-digit",
		minute: "2-digit"
	});
}
function Ye(e) {
	let t = Math.max(0, Math.round(e || 0));
	return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
}
// src/confirm.js
var Xe = /^#[0-9a-fA-F]{6}$/;
function Ze(e, t = Date.now() / 1e3) {
	let n = e?.snapshot;
	if (!n) return null;
	let r = (n.pending || []).find((e) => e.kind === "start" || e.kind === "stop");
	return r ? {
		message_id: r.message_id,
		kind: r.kind,
		text: r.text || "",
		labels: r.labels || [],
		checklist: r.kind === "start" ? Qe(r, e.files, n.currency?.symbol || "", t) : null
	} : null;
}
function Qe(e, t, n, r) {
	let i = e.facts;
	if (!i || typeof i != "object") return null;
	let a = (t || []).find((t) => t.name === `confirm:${e.message_id}`), o = a ? Math.max(0, Math.round(r - a.at)) : null, s = [`нужно ${V(i.grams)}`, i.spool_grams == null ? "" : `из ${V(i.spool_grams)}`].filter(Boolean).join(" ");
	return {
		title: `Печать ${i.name}, стол ${i.plate}`,
		thumb: `plate:${i.job_id}:${i.plate}`,
		slot: [
			i.slot === "external" ? "Внешняя катушка" : i.slot == null ? "Слот не выбран" : `Слот ${i.slot}`,
			[i.material, i.color].filter(Boolean).join(" "),
			s
		].filter(Boolean).join(" · "),
		color: Xe.test(i.color_hex || "") ? i.color_hex : null,
		low: i.spool_grams != null && Number(i.grams) > Number(i.spool_grams),
		numbers: [
			z(i.minutes),
			B(i.cost, n),
			i.on_server ? "без ПК" : "разбудит ПК"
		].filter(Boolean).join(" · "),
		plate: i.plate_type ? `На столе: ${i.plate_type}` : null,
		frame: a ? {
			key: a.key,
			at: a.at
		} : null,
		frameAge: o == null ? null : o < 60 ? `снимок ${o} с назад` : `снимок ${Math.round(o / 60)} мин назад`
	};
}
var $e = "Кнопки те же, что в Telegram. Старт только по нажатию.";
function et(e) {
	return e ? `Стол пуст? ${e.charAt(0).toUpperCase()}${e.slice(1)}` : "Стол пуст?";
}
function tt(e) {
	let t = (e || []).map((e, t) => ({
		label: e,
		index: t,
		primary: t === 0
	}));
	return [...t.slice(1), ...t.slice(0, 1)];
}
function nt(e) {
	let t;
	try {
		t = JSON.parse(e);
	} catch {
		return null;
	}
	if (!t || typeof t != "object") return null;
	let n = t.printer || {};
	return {
		line: [
			n.model,
			n.ams_units ? `AMS: ${n.ams_units} × ${n.ams_slots}` : "без AMS, внешняя катушка",
			`камера ${n.camera}`,
			`носитель ${n.storage}`
		].filter(Boolean).join(" · "),
		unverified: n.unverified?.length ? `Не проверено на живом принтере: ${n.unverified.join(", ")}` : null,
		groups: [
			["read", "Смотреть"],
			["change", "Менять"],
			["destructive", "Опасное (нужно подтверждение)"]
		].map(([e, n]) => ({
			title: n,
			rows: (t.tools || []).filter((t) => t.class === e).map((e) => [e.name, e.summary])
		})),
		buttons: (t.buttons || []).map((e) => [e.label, e.what])
	};
}
// src/tab.js
var U = me(null);
function rt(e, t) {
	let { page: n } = R(U), [, r] = F(0);
	return n.has(e) || n.set(e, typeof t == "function" ? t() : t), [n.get(e), (t) => {
		n.set(e, typeof t == "function" ? t(n.get(e)) : t), r((e) => e + 1);
	}];
}
// src/ui/cls.js
var W = (...e) => e.filter(Boolean).join(" "), it = 0;
Array.isArray;
function G(e, n, r, i, a, o) {
	n ||= {};
	var s, c, l = n;
	if ("ref" in l) for (c in l = {}, n) c == "ref" ? s = n[c] : l[c] = n[c];
	var u = {
		type: e,
		props: l,
		key: r,
		ref: s,
		__k: null,
		__: null,
		__b: 0,
		__e: null,
		__c: null,
		constructor: void 0,
		__v: --it,
		__i: -1,
		__u: 0,
		__source: a,
		__self: o
	};
	if (typeof e == "function" && (s = e.defaultProps)) for (c in s) l[c] === void 0 && (l[c] = s[c]);
	return t.vnode && t.vnode(u), u;
}
// src/ui/Icon.jsx
function K({ name: e }) {
	return /* @__PURE__ */ G("span", {
		class: `bt-icon bt-i-${e}`,
		"aria-hidden": "true"
	});
}
// src/ui/Act.jsx
function q({ action: e, values: t = {}, off: n = !1, kind: r = "plain", icon: i, aria: a, then: o, class: s, children: c }) {
	let { actions: l } = R(U), u = l.mine(e, t);
	return /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-button", `bt-button-${r}`, a && "bt-icon-button", s),
		disabled: n || l.waits(e, t),
		onClick: () => {
			l.ask(e, t), o?.();
		},
		"aria-label": a || void 0,
		title: a || void 0,
		children: u ? We(e, !!a) : /* @__PURE__ */ G(C, { children: [i ? /* @__PURE__ */ G(K, { name: i }) : null, c] })
	});
}
// src/ui/Picture.jsx
function at({ file: e, label: t, variant: n = "picture", class: r }) {
	let { pictures: i } = R(U), a = i.get(e.key);
	return n === "row" && a.status !== "ready" ? /* @__PURE__ */ G("div", { class: W("bt-thumb", "bt-placeholder", r) }) : a.status === "expired" ? /* @__PURE__ */ G("p", {
		class: "bt-note",
		children: "Картинка устарела, обнови."
	}) : a.status === "failed" ? /* @__PURE__ */ G("p", {
		class: "bt-note",
		children: "Картинка не загрузилась."
	}) : a.status === "loading" ? /* @__PURE__ */ G("p", {
		class: "bt-note",
		children: "Загружаю картинку…"
	}) : /* @__PURE__ */ G("figure", {
		class: W(n === "row" ? "bt-thumb" : "bt-picture", r),
		children: [/* @__PURE__ */ G("img", {
			src: a.url,
			alt: t
		}), /* @__PURE__ */ G("figcaption", {
			class: "bt-sub",
			children: [
				t,
				", ",
				H(e.at)
			]
		})]
	});
}
// src/ConfirmSheet.jsx
function ot() {
	let { state: e } = R(U), t = Ze(e), n = L(null), [r, i] = F(0), a = !!t;
	if (Me(() => {
		let e = n.current;
		if (!a || !e) {
			i(0);
			return;
		}
		let t = () => i(e.offsetHeight ? e.offsetHeight + 16 : 0);
		t();
		let r = globalThis.ResizeObserver, o = r ? new r(t) : null;
		o?.observe(e);
		let s = globalThis.Telegram?.WebApp;
		return globalThis.addEventListener?.("resize", t), s?.onEvent?.("viewportChanged", t), () => {
			o?.disconnect(), globalThis.removeEventListener?.("resize", t), s?.offEvent?.("viewportChanged", t);
		};
	}, [a]), !t) return null;
	let o = t.checklist, s = o && e?.thumbs?.[o.thumb];
	return /* @__PURE__ */ G(C, { children: [/* @__PURE__ */ G("div", {
		class: "bt-confirm-room",
		style: { height: `${r}px` }
	}), /* @__PURE__ */ G("div", {
		class: "bt-confirm",
		ref: n,
		role: "region",
		"aria-label": "Подтверждение",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-handle",
				"aria-hidden": "true"
			}),
			o ? /* @__PURE__ */ G(C, { children: [
				/* @__PURE__ */ G("div", {
					class: "bt-confirm-head",
					children: [s ? /* @__PURE__ */ G(at, {
						file: s,
						label: "Стол",
						variant: "row",
						class: "bt-thumb-64"
					}) : /* @__PURE__ */ G("div", {
						class: "bt-thumb bt-thumb-64 bt-placeholder",
						children: /* @__PURE__ */ G(K, { name: "cube" })
					}), /* @__PURE__ */ G("div", {
						class: "bt-row-text",
						children: [/* @__PURE__ */ G("span", {
							class: "bt-confirm-title",
							children: o.title
						}), /* @__PURE__ */ G("span", {
							class: "bt-sub",
							children: o.numbers
						})]
					})]
				}),
				/* @__PURE__ */ G("div", {
					class: "bt-confirm-frame",
					children: [o.frame ? /* @__PURE__ */ G(st, { file: o.frame }) : /* @__PURE__ */ G("span", {
						class: "bt-stage-note",
						children: "Снимаю стол…"
					}), /* @__PURE__ */ G("span", {
						class: "bt-chip-over bt-frame-chip",
						children: et(o.frameAge)
					})]
				}),
				/* @__PURE__ */ G("div", {
					class: "bt-checks",
					children: [/* @__PURE__ */ G("div", {
						class: W("bt-check", o.low && "bt-check-warn"),
						children: [/* @__PURE__ */ G("span", {
							class: "bt-dot-28",
							style: o.color ? { background: o.color } : null
						}), /* @__PURE__ */ G("span", { children: o.slot })]
					}), o.plate ? /* @__PURE__ */ G("div", {
						class: "bt-check",
						children: [/* @__PURE__ */ G("span", {
							class: "bt-check-icon",
							children: /* @__PURE__ */ G(K, { name: "bed" })
						}), /* @__PURE__ */ G("span", { children: o.plate })]
					}) : null]
				})
			] }) : /* @__PURE__ */ G("div", {
				class: "bt-pre",
				children: t.text
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-confirm-actions",
				children: tt(t.labels).map((e) => /* @__PURE__ */ G(q, {
					action: "confirm",
					values: {
						message_id: String(t.message_id),
						index: String(e.index)
					},
					kind: e.primary ? "primary" : "plain",
					children: e.label
				}, e.index))
			}),
			t.kind === "start" ? /* @__PURE__ */ G("div", {
				class: "bt-confirm-foot",
				children: $e
			}) : null,
			o ? /* @__PURE__ */ G("div", {
				class: "bt-small bt-pre",
				children: t.text
			}) : null
		]
	})] });
}
function st({ file: e }) {
	let { pictures: t } = R(U), n = t.get(e.key);
	return n.status === "ready" ? /* @__PURE__ */ G("img", {
		src: n.url,
		alt: "Стол"
	}) : /* @__PURE__ */ G("span", {
		class: "bt-stage-note",
		children: n.status === "loading" ? "Загружаю снимок…" : "Снимок не загрузился"
	});
}
// src/detail/detail.js
var ct = {
	server: "сервер",
	pc: "с ПК",
	job: "задание"
};
function lt(e, t = {}) {
	return Array.isArray(e) ? e.map((e) => ({
		...e,
		badge: e.source === "pc" && e.synced_at ? `с ПК, синхронизировано ${H(e.synced_at)}` : ct[e.source] || e.source,
		next: e.source === "job" ? null : e.printable ? "job" : e.source === "pc" ? "build" : "assistant",
		task: t[e.id] || null
	})) : null;
}
function ut(e, t) {
	return t?.kind === "job" ? e.find((e) => e.id === t.id) || null : t?.kind === "model" && e.filter((e) => e.model_id === t.id).sort((e, t) => t.id - e.id)[0] || null;
}
function dt(e, t) {
	return ["sliced", "chosen"].includes(e.status) && t.buttons.length > 0 && !t.down;
}
function ft(e, t) {
	return [
		z(e.minutes),
		V(e.grams),
		B(e.cost, t)
	].filter(Boolean).join(" · ");
}
function pt(e, t) {
	return t && e.plates.some((e) => e.index === t) ? t : e.plates[0].index;
}
function mt(e, t = {}) {
	return {
		shown: {
			slot: e.slot == null ? "" : String(e.slot),
			goal: e.goal || "",
			...t
		},
		sent: {
			job_id: String(e.id),
			slot: t.slot ?? "",
			goal: t.goal ?? ""
		}
	};
}
function ht(e, t) {
	return e.ok ? [
		`${e.n}.`,
		z(e.minutes),
		V(e.grams),
		B(e.cost, t),
		e.chosen ? "✓" : ""
	].filter(Boolean).join(" · ") : `${e.n}. не нарезался`;
}
function gt(e, t) {
	return e.length <= 1 ? [] : t ? e : [0, ...e];
}
function _t(e, t) {
	let n = [];
	for (let [r, i] of Object.entries(e || {})) {
		let e = `${r}:${i.started_at}`;
		i.kind !== "build" || i.state !== "done" || t.has(e) || (t.add(e), n.push(r));
	}
	return n;
}
// src/pictures.js
function vt(e, t = null) {
	let n = (e || []).find((e) => e.name === "camera"), r = {}, i = {};
	for (let t of e || []) {
		let e = {
			key: t.key,
			at: t.at
		};
		t.name.startsWith("plate:") ? r[t.name.slice(6)] = e : t.name.startsWith("model:") ? i[t.name.slice(6)] = e : t.name.startsWith("modelpng:") ? i[`png:${t.name.slice(9)}`] = e : t.name.startsWith("toolpath:") && (i[`tp:${t.name.slice(9)}`] = e);
	}
	return {
		camera: n ? {
			key: n.key,
			at: n.at
		} : null,
		plates: r,
		modelFiles: i,
		logo: t?.key ? {
			key: t.key,
			at: t.at
		} : null
	};
}
function yt(e) {
	return new Set([
		...(e?.files || []).map((e) => e.key),
		...Object.values(e?.thumbs || {}).map((e) => e.key),
		e?.logo?.key
	].filter(Boolean));
}
function bt({ file: e, release: t = () => {}, changed: n = () => {} }) {
	let r = /* @__PURE__ */ new Map(), i = /* @__PURE__ */ new Set();
	function a(t) {
		!i.has(t) && e && (i.add(t), Promise.resolve().then(() => e(t)).then((e) => r.set(t, e), (e) => r.set(t, e?.message === "expired" || e === "expired" ? "expired" : "failed")).finally(() => {
			i.delete(t), n();
		}));
	}
	function o(e) {
		let t = r.get(e);
		return t === void 0 ? (a(e), {
			status: "loading",
			url: null
		}) : t === "expired" || t === "failed" ? {
			status: t,
			url: null
		} : {
			status: "ready",
			url: t
		};
	}
	function s(e) {
		for (let n of [...r.keys()]) e.has(n) || (r.delete(n), t(n));
	}
	return {
		get: o,
		keep: s
	};
}
// src/printer/slots.js
var xt = [
	"IDLE",
	"FINISH",
	"FAILED"
], St = /^#[0-9a-fA-F]{6}$/, Ct = [
	["low", "мало"],
	["dry_due", "пора сушить"],
	["no_calibration", "нет калибровки"],
	["no_line", "без линейки"]
], wt = ["low", "dry_due"];
function Tt(e) {
	return Array.isArray(e) ? Ct.filter(([t]) => e.includes(t)).map(([, e]) => e) : [];
}
function Et(e) {
	return Array.isArray(e) && wt.some((t) => e.includes(t));
}
var Dt = (e) => e === 0 ? "с внешней катушки" : `из слота ${e}`, Ot = (e) => Array.isArray(e.slots) ? e.slots : e.slot == null ? [] : [e.slot], kt = (e) => `${Math.round(Number(e) || 0)}`;
function At(e, t) {
	let n = (t?.trayType || "").toUpperCase();
	return (e?.spools || []).filter((e) => e.active !== !1 && e.id !== t?.spoolId).map((e) => {
		let t = Ot(e);
		return {
			id: e.id,
			number: `№${e.id}`,
			brand: e.brand || "",
			color: St.test(e.color_hex || "") ? e.color_hex : null,
			title: [e.label || e.material, e.color_name].filter(Boolean).join(" "),
			left: `${kt(e.remaining_g)} из ${kt(e.net_g)} г`,
			from: t.length ? t.map(Dt).join(" и ") : null,
			rank: t.length ? 2 : n && (e.material || "").toUpperCase() === n ? 0 : 1
		};
	}).sort((e, t) => e.rank - t.rank || t.id - e.id);
}
function jt(e, t) {
	if (e.error) return {
		kind: "error",
		error: e.error
	};
	if (!e.data) return { kind: "loading" };
	let n = At(e.data, t);
	return n.length ? {
		kind: "rows",
		rows: n
	} : { kind: "empty" };
}
function Mt(e, t, n = xt) {
	let r = n.includes(t);
	if (e.inUse) return {
		question: null,
		note: "Слот печатает сейчас",
		actions: []
	};
	let i = [], a = null;
	e.ask && (a = e.spoolId == null ? "Вставили катушку. Какая это?" : `Вставили катушку. Это №${e.spoolId} ${e.spoolTitle}?`, e.spoolId != null && i.push("same")), i.push("put"), (e.spoolId != null || e.ask) && i.push("empty"), e.differs && r && e.spoolId != null && i.push("send");
	let o = e.differs && e.spoolId != null ? r ? "Принтер не знает, что здесь" : "«Отправить на принтер» появится после печати" : null;
	return {
		question: a,
		note: o,
		actions: i
	};
}
function Nt(e) {
	let t = e?.data?.tips;
	return Array.isArray(t) && t.find((e) => typeof e == "string" && e) || null;
}
function Pt(e, t) {
	let n = /* @__PURE__ */ new Map();
	for (let [r, i] of e) t.some((e) => e.number === r && e.spoolId === i.id) && n.set(r, i);
	return n;
}
function Ft(e) {
	let t = Math.max(0, Math.round(Number(e) || 0));
	return t >= 60 ? `${Math.floor(t / 60)} ч ${t % 60} мин` : `${t} мин`;
}
var It = {
	checking: "Проверяет",
	drying: "Сушит",
	cooling: "Остывает",
	stopping: "Останавливается",
	error: "Ошибка сушки",
	runaway: "Ошибка сушки: перегрев",
	off: "Не сушит",
	unknown: "Нет данных"
};
function Lt(e, t, n = xt, r = null) {
	if (e.starting) return {
		word: "Запускаю сушку…",
		line: null,
		note: null,
		actions: []
	};
	if ([
		"checking",
		"drying",
		"cooling",
		"stopping",
		"error",
		"runaway"
	].includes(e.status) || e.minutes_left > 0) {
		let t = [
			e.filament,
			e.temp ? `${e.temp} °C` : null,
			e.minutes_left > 0 ? `ещё ${Ft(e.minutes_left)}` : null
		].filter(Boolean).join(" · ") || null;
		return {
			word: It[e.status] || "Сушит",
			line: t,
			note: null,
			actions: e.status === "stopping" ? [] : ["stop"]
		};
	}
	let i = {
		word: It.off,
		line: null
	};
	return r && r !== "connected" ? {
		...i,
		note: "Принтер не на связи",
		actions: []
	} : t === "UNKNOWN" ? {
		...i,
		note: "Нет данных от принтера",
		actions: []
	} : n.includes(t) ? e.why ? {
		...i,
		note: e.why,
		actions: []
	} : {
		...i,
		note: e.ignored || null,
		actions: ["open"]
	} : {
		...i,
		note: "Во время печати сушка недоступна",
		actions: []
	};
}
function Rt(e, t, n, r) {
	let [i, a] = t === "temp" ? [r.temp_min, r.temp_max] : [1, r.hours_max];
	return {
		...e,
		[t]: Math.min(a, Math.max(i, e[t] + n))
	};
}
function zt(e, t) {
	return {
		unit: String(e),
		temp: String(t.temp),
		hours: String(t.hours)
	};
}
var Bt = 4;
function Vt(e) {
	let t = /* @__PURE__ */ new Map(), n = null;
	for (let r of e || []) {
		if (r.number === 0) {
			n = r;
			continue;
		}
		let e = Math.ceil(r.number / Bt);
		t.has(e) || t.set(e, {
			unit: e,
			label: `AMS ${e}`,
			slots: []
		}), t.get(e).slots.push(r);
	}
	return {
		units: [...t.values()].sort((e, t) => e.unit - t.unit),
		external: n
	};
}
function Ht(e) {
	let t = Number(e?.net);
	return e?.remaining == null || e?.net == null || !(t > 0) ? null : Math.max(0, Math.min(1, Number(e.remaining) / t));
}
function Ut(e) {
	return e == null ? 26 : 9 + 17 * e;
}
var Wt = (e) => Array.isArray(e) ? e.filter((e) => e != null) : e == null ? [] : [e];
function Gt(e) {
	if (!e || typeof e != "object") return [];
	let t = (e.print_as?.rows || []).find((e) => e.key === "nozzle_temperature"), n = e.line && (e.line.verified ? e.line.values : e.line.reference) || {}, r = Wt(t?.value).length ? Wt(t.value) : Wt(n.nozzle_c), i = /^\d{4}-(\d{2})-(\d{2})/.exec(e.spool?.last_dried_on || "");
	return [r.length ? {
		label: "Сопло",
		value: `${r.join("–")}°C`
	} : null, i ? {
		label: "Последняя сушка",
		value: `${i[2]}.${i[1]}`
	} : null].filter(Boolean);
}
// src/printer/printer.js
var Kt = {
	IDLE: "Свободен",
	RUNNING: "Печатает",
	PAUSE: "На паузе",
	PREPARE: "Готовится",
	FINISH: "Готово",
	FAILED: "Ошибка",
	UNKNOWN: "Нет данных"
}, qt = {
	finished: "готово",
	failed: "ошибка",
	cancelled: "остановлено"
}, Jt = [
	"IDLE",
	"FINISH",
	"FAILED",
	"UNKNOWN"
], Yt = [
	"new",
	"sliced",
	"slice_failed"
], Xt = {
	new: "Новое",
	slicing: "Нарезается…",
	sliced: "Готово к печати",
	slice_failed: "Не нарезалось"
}, Zt = /^#[0-9a-fA-F]{6}$/;
function Qt(e, t = Date.now() / 1e3) {
	let n = e?.snapshot, r = {
		...vt(e?.files, e?.logo),
		thumbs: e?.thumbs || {},
		tasks: n?.tasks || {}
	};
	if (!n) return {
		loading: !0,
		down: e?.down || null,
		buttons: [],
		slots: [],
		jobs: [],
		history: [],
		notes: [],
		ams: [],
		...r
	};
	let i = n.status || {}, a = n.printer || {}, o = i.gcode_state || "UNKNOWN", s = n.pending || [], c = s.find((e) => e.kind === "control") || null, l = e.down || null, u = a.stoppable_states || [], d = [];
	l || (d.push("snapshot"), o === "RUNNING" && d.push("pause"), o === "PAUSE" && c && d.push("resume"), u.includes(o) && d.push("stop"));
	let f = l ? "Сервис не отвечает" : s.some((e) => e.kind === "start") ? "Подтверждение уже ждёт" : Jt.includes(o) ? null : o === "PAUSE" ? "Принтер на паузе" : i.remaining_min == null ? "Принтер занят" : `Принтер занят до ${H(t + i.remaining_min * 60)}`, p = tn(n, e, d, t), m = {
		jobId: J(i.job_id),
		plate: J(i.job_plate) ?? J(i.plate)
	};
	return {
		loading: !1,
		down: l,
		status: {
			state: o,
			link: i.link || null,
			label: Kt[o] || o
		},
		buttons: d,
		resume: c && o === "PAUSE" ? {
			message_id: c.message_id,
			index: 0
		} : null,
		confirmOpen: s.some((e) => e.kind === "start" || e.kind === "stop"),
		slots: (n.slots || []).map((e) => $t(e, u.includes(o) ? i.slot_in_use : null)),
		idleStates: a.idle_states || xt,
		ams: Array.isArray(n.ams) ? n.ams : [],
		dryRange: a.ams_drying || null,
		jobs: (n.jobs || []).map((e) => ({
			id: e.id,
			name: e.name,
			status: e.status,
			statusLabel: Xt[e.status] || e.status,
			plates: e.plates || [],
			model_id: e.model_id || null,
			slot: e.slot ?? null,
			goal: e.goal || null,
			progress: e.progress || null,
			variants: e.variants || null,
			onServer: !!e.on_server,
			toolpath: e.toolpath || null,
			toolpathFailed: !!e.toolpath_failed,
			canSlice: Yt.includes(e.status),
			canEvaluate: Yt.includes(e.status) && e.kind !== "kit",
			kind: e.kind || "part",
			printBlocked: f
		})),
		slotChoices: (n.slots || []).map((e) => ({
			value: e.slot === "external" ? "0" : String(e.slot),
			label: `${e.slot === "external" ? "Внешняя" : `Слот ${e.slot}`}: ${e.spool?.material || e.tray_type || "пусто"}`
		})),
		goals: n.goals || [],
		history: (n.history || []).map((e) => ({
			name: e.name,
			outcome: qt[e.outcome] || e.outcome || "идёт",
			grams: e.grams,
			cost: e.cost,
			gramsNote: e.grams == null && e.grams_note ? `граммы неизвестны: ${e.grams_note}` : null
		})),
		notes: (n.notes || []).map((e) => e.text),
		symbol: n.currency?.symbol || "",
		bed: Array.isArray(a.bed_mm) ? a.bed_mm.slice(0, 2) : null,
		truncated: !!n.truncated,
		hero: p,
		tiles: on(i.telemetry),
		chips: sn(i.telemetry),
		running: m,
		task: cn(i, p, m, r.thumbs, t),
		strip: ln(i, p, t),
		preparing: n.preparing && typeof n.preparing == "object" ? n.preparing : null,
		...r
	};
}
function $t(e, t) {
	let n = e.present === !1 && e.slot !== "external", r = n ? "" : e.spool?.material || e.tray_type || "", i = e.spool && !n ? V(e.spool.remaining_g) : "", a = n && e.spool ? `пусто · №${e.spool.id} вынута` : null, o = a || [e.slot === "external" && !r ? "Внешняя" : r || "пусто", i].filter(Boolean).join(" ");
	return {
		key: String(e.slot),
		number: e.slot === "external" ? 0 : e.slot,
		label: e.slot === "external" ? "Внешняя катушка" : `Слот ${e.slot}`,
		color: n ? null : en(e),
		material: a || [r || "пусто", e.spool?.color_name].filter(Boolean).join(" "),
		grams: i,
		chip: e.ask ? `❓ ${o}` : o,
		ask: !!e.ask,
		differs: !!e.differs,
		present: e.present ?? null,
		trayType: e.tray_type || null,
		remaining: n ? null : e.spool?.remaining_g ?? null,
		net: n ? null : e.spool?.net_g ?? null,
		spoolId: e.spool?.id ?? null,
		spoolTitle: [e.spool?.material, e.spool?.color_name].filter(Boolean).join(" "),
		badges: n ? [] : Tt(e.spool?.badges),
		alert: !n && Et(e.spool?.badges),
		inUse: t != null && String(t) === String(e.slot)
	};
}
function en(e) {
	let t = e.spool?.color_hex || (e.color_rgba ? `#${e.color_rgba.slice(0, 6)}` : null);
	return t && Zt.test(t) ? t : null;
}
function tn(e, t, n, r) {
	let i = e.status || {}, a = i.gcode_state || "UNKNOWN", o = i.hms || [], s = o.find((e) => e.severity === "fatal" || e.severity === "serious"), c = n.filter((e) => e === "pause" || e === "resume"), l = n.includes("stop"), u = i.layer != null && i.total_layers ? `слой ${i.layer}/${i.total_layers}` : "", d = [
		i.job_name,
		i.plate ? `стол ${i.plate}` : "",
		u
	].filter(Boolean).join(" · ") || null, f = {
		progress: null,
		line: null,
		detail: null,
		codes: [],
		actions: c,
		stop: l,
		print: null
	};
	if (t.down) {
		let e = t.updated ? `Данные на ${H(t.updated)}.` : null;
		return {
			...f,
			tone: "down",
			word: "Нет связи с сервисом принтера",
			line: e,
			actions: [],
			stop: !1
		};
	}
	if (s && a !== "PAUSE") return {
		...f,
		tone: "error",
		word: "Ошибка принтера",
		line: s.text || "принтер сообщил об ошибке",
		codes: o.map((e) => e.code),
		detail: i.job_name || null
	};
	if (a === "RUNNING" || a === "PREPARE") {
		let e = i.remaining_min;
		return {
			...f,
			tone: "run",
			word: a === "RUNNING" ? "Печатает" : "Готовится",
			progress: a === "RUNNING" && i.percent != null ? i.percent : null,
			line: a === "RUNNING" && e != null ? `ещё ${z(e)}, до ${H(r + e * 60)}` : null,
			detail: d
		};
	}
	if (a === "PAUSE") return {
		...f,
		tone: "pause",
		word: "На паузе",
		progress: i.percent ?? null,
		line: [o[0]?.text || (o.length ? "принтер остановился сам" : "на паузе"), c.includes("resume") ? "" : "продолжить можно на принтере"].filter(Boolean).join(". "),
		codes: o.map((e) => e.code),
		detail: d
	};
	if (a === "FAILED") return {
		...f,
		tone: "done",
		word: "Печать прервана",
		line: "сними деталь со стола, если она там",
		detail: i.job_name || null
	};
	if (a === "FINISH") return {
		...f,
		tone: "done",
		word: "Готово",
		line: "сними деталь со стола",
		detail: i.job_name || null
	};
	let p = (e.jobs || []).find((e) => e.status === "sliced" && e.kind !== "kit" && (e.plates || []).length);
	return {
		...f,
		tone: a === "IDLE" ? "idle" : "unknown",
		word: Kt[a] || a,
		print: p ? {
			job_id: p.id,
			plate: p.plates[0].index,
			name: p.name
		} : null
	};
}
var J = (e) => typeof e == "number" && Number.isFinite(e) ? Math.round(e) : null, nn = {
	1: "Тихий",
	2: "Стандарт",
	3: "Спорт",
	4: "Турбо"
};
function rn(e) {
	return nn[e] || null;
}
function an(e, t) {
	let n = J(e);
	if (n == null) return null;
	let r = J(t);
	return {
		value: String(n),
		unit: r ? `/${r}°C` : "°C"
	};
}
function on(e) {
	let t = e && typeof e == "object" ? e : {}, n = (e, t) => J(e) == null ? {
		value: null,
		unit: t
	} : {
		value: String(J(e)),
		unit: t
	}, r = (e, t, n) => ({
		label: e,
		value: t?.value ?? null,
		unit: t?.unit ?? n
	}), i = rn(t.speed_level);
	return [
		r("Сопло", an(t.nozzle, t.nozzle_target), "°C"),
		r("Стол", an(t.bed, t.bed_target), "°C"),
		r("Камера", an(t.chamber, null), "°C"),
		r("Обдув детали", n(t.fan_part, "%"), "%"),
		r("Боковой вентилятор", n(t.fan_aux, "%"), "%"),
		{
			label: "Скорость",
			value: i,
			unit: i && J(t.speed_percent) != null ? `${J(t.speed_percent)}%` : ""
		}
	];
}
function sn(e) {
	let t = e && typeof e == "object" ? e : {};
	return {
		nozzle: an(t.nozzle, t.nozzle_target),
		bed: an(t.bed, t.bed_target)
	};
}
function cn(e, t, n, r, i) {
	let a = t.progress != null && e.remaining_min != null && e.gcode_state === "RUNNING" ? e.remaining_min : null, o = e.layer != null && e.total_layers ? `Слой ${e.layer}/${e.total_layers}` : "", s = a == null ? "" : `до ${H(i + a * 60)}`, c = n.plate;
	return {
		thumb: n.jobId != null && c != null && r[`plate:${n.jobId}:${c}`] || null,
		title: [e.job_name, e.job_name && c ? `стол ${c}` : ""].filter(Boolean).join(" · ") || null,
		percent: t.progress,
		left: a == null ? null : `ещё ${z(a)}`,
		layer: t.progress == null ? null : [o, s].filter(Boolean).join(" · ") || null,
		word: t.word,
		tone: t.tone,
		codes: t.codes,
		line: t.progress != null && t.tone === "run" || t.line?.toLowerCase() === t.word.toLowerCase() ? null : t.line
	};
}
function ln(e, t, n) {
	let r = t.tone === "run" && e.gcode_state === "RUNNING" && e.job_name, i = t.tone === "down" ? null : t.progress, a = i != null && e.gcode_state === "RUNNING" && e.remaining_min != null ? `ещё ${z(e.remaining_min)}` : null;
	return {
		title: r ? `${t.word} · ${e.job_name}` : t.word,
		right: [i == null ? null : `${i}%`, a].filter(Boolean).join(" · ") || null,
		percent: i
	};
}
function un(e) {
	let t = (e || []).filter((e) => e.status === "sliced");
	return {
		lead: t[0] || null,
		rest: [...t.slice(1), ...(e || []).filter((e) => e.status !== "sliced")]
	};
}
function dn(e, t, n) {
	let r = e.plates;
	if (!r.length) return "";
	let i = (e) => r.reduce((t, n) => t + (Number(n[e]) || 0), 0);
	return [
		r.length > 1 ? `${r.length} стола` : "",
		z(i("minutes")),
		V(i("grams")),
		n(r.every((e) => e.cost == null) ? null : i("cost"), t)
	].filter(Boolean).join(" · ");
}
var fn = (e) => e.status === "sliced" && e.kind !== "kit" && e.plates.length > 0;
function pn(e) {
	let t = /* @__PURE__ */ new Set(), n = /* @__PURE__ */ new Set();
	function r(n) {
		n.forEach((e) => t.add(e));
		let r = () => n.forEach((e) => t.delete(e)), i;
		try {
			i = e(n);
		} catch {
			r();
			return;
		}
		Promise.resolve(i).then((e) => {
			e?.error && r();
		}, r);
	}
	function i(e) {
		for (let r of t) e.thumbs[r] ? n.add(r) : n.has(r) && (n.delete(r), t.delete(r));
		let i = e.jobs.filter((e) => e.status === "sliced" && e.plates[0]?.picture).map((e) => `plate:${e.id}:${e.plates[0].index}`).filter((n) => !t.has(n) && !e.thumbs[n]).slice(0, 12);
		i.length && r(i);
	}
	return { ask: i };
}
// src/detail/Flow.jsx
var mn = /* @__PURE__ */ new Map();
function hn({ j: e, v: t }) {
	let [, n] = F(0), r = [];
	if (e.progress && r.push(/* @__PURE__ */ G("p", {
		class: "bt-note",
		children: [
			"Варианты ",
			e.progress.done,
			"/",
			e.progress.total
		]
	}, "progress"), ...(e.progress.variants || []).map((e) => /* @__PURE__ */ G("div", {
		class: "bt-sub",
		children: ht(e, t.symbol)
	}, `p${e.n}`))), !e.canSlice) return r;
	let { shown: i, sent: a } = mt(e, mn.get(e.id) || {}), o = !!t.down, s = (t, r) => {
		mn.set(e.id, {
			...mn.get(e.id) || {},
			[t]: r
		}), n((e) => e + 1);
	}, c = (e, t, n, r) => /* @__PURE__ */ G("select", {
		class: "bt-input",
		"aria-label": t,
		disabled: o,
		value: i[e],
		onChange: (t) => s(e, t.currentTarget.value),
		children: [/* @__PURE__ */ G("option", {
			value: "",
			children: n
		}), r.map((e) => /* @__PURE__ */ G("option", {
			value: e.value,
			children: e.label
		}, e.value))]
	});
	r.push(/* @__PURE__ */ G("div", {
		class: "bt-grid2",
		children: [c("slot", "Слот", "Слот по материалу", t.slotChoices), c("goal", "Цель", "Цель задания", t.goals.map((e) => ({
			value: e.key,
			label: e.label
		})))]
	}, "selects"), /* @__PURE__ */ G("div", {
		class: W(e.canEvaluate ? "bt-grid2" : "bt-grid1"),
		children: [/* @__PURE__ */ G(q, {
			action: "slice",
			values: a,
			off: o,
			icon: "slice",
			children: "Нарезать"
		}), e.canEvaluate ? /* @__PURE__ */ G(q, {
			action: "evaluate",
			values: a,
			off: o,
			icon: "spark",
			children: "Подобрать"
		}) : null]
	}, "run"));
	for (let n of e.variants || []) r.push(/* @__PURE__ */ G("div", {
		class: "bt-line bt-wrap",
		children: [/* @__PURE__ */ G("span", {
			class: "bt-sub",
			children: ht(n, t.symbol)
		}), n.ok && !n.chosen ? /* @__PURE__ */ G(q, {
			action: "variant",
			values: {
				job_id: String(e.id),
				n: String(n.n)
			},
			off: o,
			children: "Выбрать"
		}) : null]
	}, `v${n.n}`));
	return r;
}
// src/detail/opened.js
var gn = "./viewer.js", _n = "./toolpath.js", vn = {
	bytes: (e) => fetch(e).then((e) => e.arrayBuffer()),
	module: () => import(
		/* @vite-ignore */
		gn
),
	toolpath: () => import(
		/* @vite-ignore */
		_n
)
}, yn = {
	model: {
		expired: "Модель устарела, открой её снова.",
		bad: "Не удалось прочитать модель.",
		lost: "Телефон выгрузил 3D, открой модель снова."
	},
	paths: {
		expired: "Траектории устарели, открой их снова.",
		bad: "Не удалось прочитать траектории.",
		lost: "Телефон выгрузил 3D, открой траектории снова."
	}
};
function bn({ request: e, file: t, release: n = () => {}, changed: r = () => {}, makeCanvas: i, nextFrame: a }) {
	let o = a || ((e) => (globalThis.requestAnimationFrame || ((e) => setTimeout(e, 0)))(e)), s = i || (() => globalThis.document.createElement("canvas")), c = null;
	function l() {
		c?.handle?.destroy?.(), c?.key && n(c.key);
	}
	let u = {
		key: null,
		handle: null,
		canvas: null,
		plates: [],
		error: null,
		touched: !1,
		full: !1,
		size: null
	};
	async function d(t, n, i = !1, a = {}) {
		l(), c = {
			...u,
			id: t,
			name: n,
			hasPng: i,
			mode: "model",
			stale: a[t]?.key || null,
			plate: 0
		}, r();
		let o = c, s = await e("model", { id: t });
		c === o && s?.error && (o.error = s.error, r());
	}
	async function f(t, n = {}) {
		let i = c?.plate || t.plates[0]?.index || 1;
		l();
		let a = `tp:${t.id}`;
		c = {
			...u,
			id: a,
			job: t,
			version: t.toolpath,
			name: t.name,
			mode: "paths",
			stale: n[a]?.key || null,
			plate: i,
			upTo: null,
			ghost: !0,
			hidden: /* @__PURE__ */ new Set(),
			frame: 0
		}, r();
		let o = c, s = await e("toolpath", { job_id: String(t.id) });
		c === o && s?.error && (o.error = s.error, r());
	}
	function p() {
		l(), c = null, r();
	}
	function m(e = {}, n = null) {
		if (!c) return;
		let i = e[c.id];
		if (!i || i.key === c.key || i.key === c.stale) return;
		c.key = i.key;
		let a = c.canvas = s();
		r();
		let o = c, l = i.key, u = o.mode === "paths";
		(async () => {
			try {
				let e = await t(i.key), [s, d, f] = await Promise.all([
					vn.bytes(e),
					vn.module(),
					u ? vn.toolpath() : null
				]), p = u ? {
					groups: [],
					plates: []
				} : d.parse(s), m = u ? f.parse(s) : null;
				if (c !== o || o.key !== l) return;
				if (o.handle?.destroy?.(), u) {
					let e = (o.job?.plates || []).map((e) => e.index).filter((e) => e != null), t = [.../* @__PURE__ */ new Set([...e, ...m.plates.map((e) => e.index)])].sort((e, t) => e - t);
					if (Object.assign(o, {
						tp: f,
						file: m,
						plates: t
					}), o.plates.includes(o.plate) || (o.plate = o.plates[0]), o.plate == null) throw Error("empty");
				} else o.plates = p.plates || [], o.plate = o.plates[0] || 0;
				o.error = null, o.handle = d.mount(a, p, {
					bed: n || [256, 256],
					plate: u ? 0 : o.plate,
					inline: !o.full,
					onTouch: () => {
						o.touched || (o.touched = !0, r());
					},
					onLost: () => {
						c === o && (o.error = yn[o.mode].lost, r());
					}
				}), o.size = o.handle.size?.() || null, u && g(o), r();
			} catch (e) {
				if (c !== o || o.key !== l) return;
				o.error = e?.message === "expired" ? yn[o.mode].expired : yn[o.mode].bad, r();
			}
		})();
	}
	function h(e, t = {}) {
		c?.mode === "paths" && (e?.toolpath && e.status === "sliced" && e.toolpath === c.version || (e?.model_id ? d(e.model_id, e.name, !1, t) : p()));
	}
	function g(e) {
		let t = e.file?.plates.find((t) => t.index === e.plate);
		t ? (e.upTo ??= t.layers.length - 1, e.handle?.setLines?.(e.tp.lines(t, {
			upTo: e.upTo,
			ghost: e.ghost,
			hidden: e.hidden
		})), e.size = e.handle?.size?.() || e.size) : (e.upTo = null, e.handle?.setLines?.(null));
	}
	function _(e) {
		c && (c.plate = e, c.mode === "paths" ? (c.upTo = null, g(c)) : (c.handle?.setPlate?.(e), c.size = c.handle?.size?.() || c.size), r());
	}
	function v(e) {
		c && (c.full = e, c.handle?.setInline?.(!e), r());
	}
	function y(e) {
		if (!c || c.mode !== "paths") return;
		let t = c;
		t.upTo = e, r(), t.frame ||= o(() => {
			t.frame = 0, c === t && g(t);
		}) || 1;
	}
	function b() {
		c?.mode === "paths" && (c.ghost = !c.ghost, g(c), r());
	}
	function x(e) {
		if (c?.mode === "paths") {
			for (let t of e) c.hidden.has(t) ? c.hidden.delete(t) : c.hidden.add(t);
			g(c), r();
		}
	}
	return {
		get: () => c,
		openModel: d,
		openPaths: f,
		close: p,
		sync: m,
		follow: h,
		pickPlate: _,
		fullScreen: v,
		setUpTo: y,
		toggleGhost: b,
		flip: x,
		reset: () => c?.handle?.reset?.()
	};
}
function xn(e) {
	let t = e.file.plates.find((t) => t.index === e.plate)?.layers || [], n = t[e.upTo]?.z ?? 0;
	return `слой ${t[e.upTo]?.number ?? e.upTo + 1} из ${t.at(-1)?.number ?? t.length} · ${String(Math.round(n * 100) / 100).replace(".", ",")} мм`;
}
function Sn(e) {
	return e.file?.plates.find((t) => t.index === e.plate)?.layers.length || 1;
}
function Cn(e) {
	return !e?.file || e.error || e.file.plates.some((t) => t.index === e.plate) ? null : `Траектории стола ${e.plate} не построены: его G-code слишком большой.`;
}
function wn(e) {
	return e?.size ? e.size.map((e) => Math.round(e)).join("\xA0×\xA0") + "\xA0мм" : null;
}
// src/ui/Button.jsx
function Y({ kind: e = "primary", class: t, children: n, ...r }) {
	return /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-button", `bt-button-${e}`, t),
		...r,
		children: n
	});
}
// src/detail/Viewer.jsx
function Tn({ viewer: e, job: t, model: n, v: r, children: i }) {
	let a = e.get(), o = L(null);
	Me(() => {
		let e = o.current;
		e && a?.canvas && e.firstChild !== a.canvas && e.replaceChildren(a.canvas);
	});
	let s = /* @__PURE__ */ G(En, {
		viewer: e,
		job: t,
		v: r
	});
	if (!a) return /* @__PURE__ */ G("div", {
		class: "bt-card bt-viewer",
		children: [
			s,
			/* @__PURE__ */ G("p", {
				class: "bt-note",
				children: "3D-превью для этого задания нет"
			}),
			i
		]
	});
	let c = a.mode === "paths", l = a.canvas && !a.error && a.handle, u = gt(a.plates, c), d = wn(a), f = () => c ? e.openPaths(a.job, r.modelFiles) : e.openModel(a.id, a.name, a.hasPng, r.modelFiles), p = a.error && r.modelFiles[`png:${a.id}`];
	return /* @__PURE__ */ G("div", {
		class: "bt-card bt-viewer",
		children: [
			n && !t ? /* @__PURE__ */ G("div", {
				class: "bt-title",
				children: a.name
			}) : null,
			n && !t ? /* @__PURE__ */ G("div", {
				class: "bt-sub",
				children: n.badge || ""
			}) : null,
			s,
			/* @__PURE__ */ G("div", {
				class: W("bt-frame", a.full && "bt-full"),
				children: [
					!a.error && !a.canvas ? /* @__PURE__ */ G("div", {
						class: "bt-canvas bt-loading",
						children: c ? "Загружаю траектории…" : "Загружаю модель…"
					}) : null,
					/* @__PURE__ */ G("div", {
						class: "bt-canvas-box",
						ref: o,
						hidden: !a.canvas || !!a.error
					}),
					l && !a.touched ? /* @__PURE__ */ G("div", {
						class: "bt-hint",
						children: "Крути пальцем · щипок: зум · двойной тап: сброс"
					}) : null,
					l ? /* @__PURE__ */ G("div", {
						class: "bt-tools",
						children: [/* @__PURE__ */ G("button", {
							type: "button",
							class: "bt-tool",
							"aria-label": "Сбросить вид",
							onClick: e.reset,
							children: "⟲"
						}), a.full ? /* @__PURE__ */ G("button", {
							type: "button",
							class: "bt-tool",
							onClick: () => e.fullScreen(!1),
							children: "Свернуть"
						}) : /* @__PURE__ */ G("button", {
							type: "button",
							class: "bt-tool",
							"aria-label": "Во весь экран",
							onClick: () => e.fullScreen(!0),
							children: "⤢"
						})]
					}) : null
				]
			}),
			a.error ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: a.error
			}) : null,
			a.error ? /* @__PURE__ */ G(Y, {
				kind: "plain",
				onClick: f,
				children: "Повторить"
			}) : null,
			c && Cn(a) ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: Cn(a)
			}) : null,
			c ? /* @__PURE__ */ G(Dn, {
				viewer: e,
				o: a
			}) : null,
			a.error && a.hasPng ? /* @__PURE__ */ G(q, {
				action: "modelpng",
				values: { id: a.id },
				children: "Показать картинку"
			}) : null,
			u.length ? /* @__PURE__ */ G("div", {
				class: "bt-plates-pick",
				style: { gridTemplateColumns: `repeat(${Math.min(u.length, 4)}, minmax(0, 1fr))` },
				children: u.map((n) => {
					let r = n ? z(t?.plates?.find((e) => e.index === n)?.minutes) : "";
					return /* @__PURE__ */ G("button", {
						type: "button",
						class: W("bt-plate-pick", a.plate === n && "bt-plate-pick-on"),
						"aria-pressed": String(a.plate === n),
						onClick: () => e.pickPlate(n),
						children: [/* @__PURE__ */ G("span", { children: n ? `Стол ${n}` : "Все" }), r ? /* @__PURE__ */ G("span", {
							class: "bt-sub",
							children: r
						}) : null]
					}, n);
				})
			}) : null,
			d ? /* @__PURE__ */ G("div", {
				class: "bt-sub",
				children: d
			}) : null,
			i,
			p ? /* @__PURE__ */ G(at, {
				file: p,
				label: a.name
			}) : null
		]
	});
}
function En({ viewer: e, job: t, v: n }) {
	if (t?.status !== "sliced") return null;
	if (!t.toolpath) return /* @__PURE__ */ G("p", {
		class: "bt-note",
		children: t.toolpathFailed ? "Для этой нарезки траекторий нет" : "Траектории появятся после новой нарезки"
	});
	let r = e.get()?.mode === "paths", i = (e, t, n) => /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-seg", r === t && "bt-seg-on"),
		"aria-pressed": String(r === t),
		onClick: () => r === t ? null : n(),
		children: e
	});
	return /* @__PURE__ */ G("div", {
		class: "bt-segs",
		children: [t.model_id ? i("Модель", !1, () => e.openModel(t.model_id, t.name, !1, n.modelFiles)) : null, i("Траектории", !0, () => e.openPaths(t, n.modelFiles))]
	});
}
function Dn({ viewer: e, o: t }) {
	if (!t.file || t.error || t.upTo == null) return null;
	let n = (e, t, n, r) => /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-tile", t && "bt-tile-on"),
		"aria-pressed": String(t),
		onClick: n,
		children: [/* @__PURE__ */ G(K, { name: r }), /* @__PURE__ */ G("span", { children: e })]
	});
	return /* @__PURE__ */ G("div", {
		class: "bt-group",
		children: [
			/* @__PURE__ */ G("input", {
				type: "range",
				class: "bt-range",
				min: "0",
				max: String(Sn(t) - 1),
				value: String(t.upTo),
				"aria-label": "Слой",
				onInput: (t) => e.setUpTo(Number(t.currentTarget.value))
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-sub",
				children: xn(t)
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-tiles",
				children: [
					n("Слои выше", t.ghost, e.toggleGhost, "layers"),
					n("Поддержки", !t.hidden.has("support"), () => e.flip(["support"]), "support"),
					n("Заполнение", !t.hidden.has("sparse_infill"), () => e.flip(["sparse_infill", "internal_solid_infill"]), "infill")
				]
			}),
			t.file.simplified ? /* @__PURE__ */ G("div", {
				class: "bt-sub",
				children: "упрощено"
			}) : null
		]
	});
}
// src/detail/Detail.jsx
function On({ detail: e, onClose: t }) {
	let { api: n, host: r, state: i } = R(U), [, a] = F(0), o = L(null), s = Ne(() => bn({
		request: n.request,
		file: r.file,
		release: (e) => r.file?.release?.(e),
		changed: () => a((e) => e + 1),
		makeCanvas: () => {
			let e = globalThis.document.createElement("canvas");
			return e.className = "bt-canvas", e;
		}
	}), []), c = Qt(i), l = lt(i?.models, c.tasks), u = ut(c.jobs, e), d = e.kind === "model" && (l || []).find((t) => t.id === e.id) || null;
	I(() => (e.kind === "job" ? u?.model_id && s.openModel(u.model_id, u.name, !1, c.modelFiles) : s.openModel(e.id, d?.name || "", !!d?.has_png, c.modelFiles), o.current?.scrollIntoView?.({ block: "start" }), r.back?.(() => s.get()?.full ? s.fullScreen(!1) : t()), () => {
		s.close(), r.back?.(null);
	}), [e.kind, e.id]), I(() => {
		s.sync(c.modelFiles, c.bed), s.follow(u, c.modelFiles);
	}, [i]);
	let f = s.get(), p = f?.mode === "model" && (l || []).find((e) => e.id === f.id) || null;
	return /* @__PURE__ */ G("div", {
		class: "bt-detail",
		ref: o,
		children: [
			r.back ? null : /* @__PURE__ */ G("button", {
				type: "button",
				class: "bt-link",
				onClick: t,
				children: "‹ Назад"
			}),
			/* @__PURE__ */ G(Tn, {
				viewer: s,
				job: u,
				model: d,
				v: c,
				children: p ? /* @__PURE__ */ G(jn, {
					m: p,
					v: c
				}) : null
			}),
			u ? /* @__PURE__ */ G(kn, {
				j: u,
				v: c,
				shownPlate: f?.plate
			}) : e.kind === "job" ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: "Задания больше нет в списке."
			}) : null
		]
	});
}
function kn({ j: e, v: t, shownPlate: n }) {
	let r = dt(e, t);
	return /* @__PURE__ */ G("div", {
		class: "bt-card bt-group",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-title",
				children: e.name
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-sub",
				children: [
					e.statusLabel,
					" · №",
					e.id
				]
			}),
			e.status === "sliced" && e.printBlocked ? /* @__PURE__ */ G("div", {
				class: "bt-note",
				children: e.printBlocked
			}) : null,
			e.status === "sliced" ? /* @__PURE__ */ G("div", {
				class: "bt-sub",
				children: e.onServer ? "печать без ПК" : "печать разбудит ПК"
			}) : null,
			e.plates.length ? /* @__PURE__ */ G("div", {
				class: "bt-plates",
				children: e.plates.map((n) => {
					let i = {
						job_id: String(e.id),
						plate: String(n.index)
					}, a = t.plates[`${e.id}:${n.index}`];
					return /* @__PURE__ */ G("div", { children: [/* @__PURE__ */ G("div", {
						class: "bt-plate-row",
						children: [
							/* @__PURE__ */ G("div", {
								class: "bt-plate-num",
								children: n.index
							}),
							/* @__PURE__ */ G("div", {
								class: "bt-row-text",
								children: [/* @__PURE__ */ G("span", {
									class: "bt-title",
									children: ["Стол ", n.index]
								}), /* @__PURE__ */ G("span", {
									class: "bt-sub",
									children: ft(n, t.symbol)
								})]
							}),
							n.picture ? /* @__PURE__ */ G(q, {
								action: "plate",
								values: i,
								off: !!t.down,
								icon: "image",
								aria: `Превью слайсера, стол ${n.index}`
							}) : null,
							r ? /* @__PURE__ */ G(q, {
								action: "prepare",
								values: i,
								kind: "primary",
								off: !!e.printBlocked,
								icon: "print",
								aria: `Печатать стол ${n.index}`
							}) : null
						]
					}), a ? /* @__PURE__ */ G(at, {
						file: a,
						label: "Превью слайсера",
						class: "bt-plate-picture"
					}) : null] }, n.index);
				})
			}) : null,
			/* @__PURE__ */ G(hn, {
				j: e,
				v: t
			}),
			r && e.plates.length ? /* @__PURE__ */ G(An, {
				j: e,
				v: t,
				shownPlate: n
			}) : null
		]
	});
}
function An({ j: e, v: t, shownPlate: n }) {
	let r = pt(e, n), i = e.plates.find((e) => e.index === r), a = {
		job_id: String(e.id),
		plate: String(r)
	};
	return /* @__PURE__ */ G("div", {
		class: "bt-actionbar",
		children: [i.picture ? /* @__PURE__ */ G(q, {
			action: "plate",
			values: a,
			off: !!t.down,
			icon: "image",
			aria: "Превью слайсера"
		}) : null, /* @__PURE__ */ G(q, {
			action: "prepare",
			values: a,
			kind: "primary",
			class: "bt-bar-main",
			off: !!e.printBlocked,
			icon: "print",
			children: e.plates.length > 1 ? `Печатать стол ${r}` : "Печатать"
		})]
	});
}
function jn({ m: e, v: t }) {
	if (!e.next) return null;
	let n = e.task, r = n?.state === "running", i = r || !!t.down;
	return /* @__PURE__ */ G("div", {
		class: "bt-group",
		children: [
			r ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: n.kind === "build" ? `Сборка… ${Ye(n.elapsed_s)}` : "Создаю задание…"
			}) : null,
			n?.state === "failed" ? /* @__PURE__ */ G("p", {
				class: "bt-note bt-note-warn",
				children: n.error || "не получилось"
			}) : null,
			n?.state === "failed" && n.log_tail ? /* @__PURE__ */ G("details", { children: [/* @__PURE__ */ G("summary", { children: "Подробнее" }), /* @__PURE__ */ G("pre", {
				class: "bt-log",
				children: n.log_tail
			})] }) : null,
			n?.state === "done" && n.job_id ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: [
					"Задание j",
					n.job_id,
					" создано, оно в списке заданий."
				]
			}) : null,
			e.next === "assistant" ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: "Нет файла для печати. Собрать для печати можно через ассистента."
			}) : null,
			e.next === "build" ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: "Нет файла для печати."
			}) : null,
			e.next === "build" ? /* @__PURE__ */ G(q, {
				action: "build",
				values: { model: e.id },
				off: i,
				children: "🛠 Собрать на ПК"
			}) : null,
			e.next === "job" ? /* @__PURE__ */ G(q, {
				action: "job",
				values: { model: e.id },
				kind: "primary",
				off: i,
				children: "➕ Создать задание"
			}) : null
		]
	});
}
// src/ui/Sheet.jsx
function Mn({ open: e, title: t, onClose: n, children: r }) {
	let { host: i } = R(U) || {};
	return I(() => {
		if (e && i?.back) return i.back(() => n?.()), () => i.back(null);
	}, [e]), e ? /* @__PURE__ */ G("div", {
		class: "bt-sheet-back",
		onClick: () => n?.(),
		children: /* @__PURE__ */ G("div", {
			class: "bt-sheet",
			role: "dialog",
			"aria-modal": "true",
			"aria-label": t,
			onClick: (e) => e.stopPropagation(),
			children: [
				/* @__PURE__ */ G("div", {
					class: "bt-handle",
					"aria-hidden": "true"
				}),
				/* @__PURE__ */ G("div", {
					class: "bt-sheet-head",
					children: [
						/* @__PURE__ */ G("span", {}),
						/* @__PURE__ */ G("span", {
							class: "bt-sheet-title",
							children: t
						}),
						/* @__PURE__ */ G("button", {
							type: "button",
							class: "bt-close",
							"aria-label": "Закрыть",
							onClick: () => n?.(),
							children: /* @__PURE__ */ G("svg", {
								width: "20",
								height: "20",
								viewBox: "0 0 24 24",
								fill: "none",
								stroke: "currentColor",
								"stroke-width": "2",
								"stroke-linecap": "round",
								"aria-hidden": "true",
								children: /* @__PURE__ */ G("path", { d: "M6 6l12 12M18 6L6 18" })
							})
						})
					]
				}),
				r
			]
		})
	}) : null;
}
// src/Capabilities.jsx
function Nn() {
	let { actions: e } = R(U), [t, n] = F(null);
	async function r() {
		let t = await e.ask("capabilities"), r = t?.text ? nt(t.text) : null;
		r && n(r);
	}
	return /* @__PURE__ */ G(C, { children: [/* @__PURE__ */ G(Y, {
		kind: "plain",
		disabled: e.waits("capabilities"),
		onClick: r,
		children: "Что умеет система ▸"
	}), /* @__PURE__ */ G(Mn, {
		open: !!t,
		title: "Что умеет система",
		onClose: () => n(null),
		children: t ? /* @__PURE__ */ G("div", {
			class: "bt-stock",
			children: [
				/* @__PURE__ */ G("p", {
					class: "bt-note",
					children: t.line
				}),
				t.unverified ? /* @__PURE__ */ G("p", {
					class: "bt-note",
					children: t.unverified
				}) : null,
				t.groups.map((e) => /* @__PURE__ */ G("div", {
					class: "bt-group",
					children: [/* @__PURE__ */ G("div", {
						class: "bt-title",
						children: e.title
					}), e.rows.map(([e, t]) => /* @__PURE__ */ G("div", {
						class: "bt-hist",
						children: [/* @__PURE__ */ G("code", { children: e }), /* @__PURE__ */ G("span", {
							class: "bt-sub",
							children: t
						})]
					}, e))]
				}, e.title)),
				/* @__PURE__ */ G("div", {
					class: "bt-group",
					children: [/* @__PURE__ */ G("div", {
						class: "bt-title",
						children: "Кнопки"
					}), t.buttons.map(([e, t]) => /* @__PURE__ */ G("div", {
						class: "bt-hist",
						children: [/* @__PURE__ */ G("span", { children: e }), /* @__PURE__ */ G("span", {
							class: "bt-sub",
							children: t
						})]
					}, e))]
				}),
				/* @__PURE__ */ G(Y, {
					kind: "plain",
					onClick: () => n(null),
					children: "Закрыть"
				})
			]
		}) : null
	})] });
}
// src/ui/SubTabs.jsx
function Pn({ items: e, value: t, onChange: n, label: r }) {
	return /* @__PURE__ */ G("div", {
		class: "bt-subtabs",
		role: "tablist",
		"aria-label": r,
		children: e.map((e) => /* @__PURE__ */ G("button", {
			type: "button",
			role: "tab",
			"aria-selected": String(e.id === t),
			class: W("bt-subtab", e.id === t && "bt-subtab-on"),
			onClick: () => n(e.id),
			children: [
				e.label,
				e.count ? /* @__PURE__ */ G("span", {
					class: "bt-subtab-count",
					children: e.count
				}) : null,
				e.alert ? /* @__PURE__ */ G("span", {
					class: "bt-subtab-mark",
					"aria-label": "требует внимания",
					children: "!"
				}) : null
			]
		}, e.id))
	});
}
// src/ui/Twice.jsx
var Fn = 4e3;
function In({ label: e, sure: t, run: n, off: r = !1 }) {
	let [i, a] = F(!1);
	return I(() => {
		if (!i) return;
		let e = setTimeout(() => a(!1), Fn);
		return () => clearTimeout(e);
	}, [i]), /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-button", "bt-button-plain", i && "bt-armed"),
		disabled: r,
		onClick: () => {
			i ? (a(!1), n()) : a(!0);
		},
		children: i ? t : e
	});
}
// src/printer/Dry.jsx
function Ln({ v: e }) {
	let [t, n] = rt("printer.dryPicks", {});
	if (!e.dryRange || !e.ams.length) return null;
	let r = (e, t) => n((n) => ({
		...n,
		[e]: t
	}));
	return e.ams.map((n) => /* @__PURE__ */ G(Rn, {
		a: n,
		v: e,
		pick: t[n.unit] || null,
		setPick: (e) => r(n.unit, e)
	}, n.unit));
}
function Rn({ a: e, v: t, pick: n, setPick: r }) {
	let { actions: i } = R(U), a = Lt(e, t.status.state, t.idleStates, t.status.link), o = !!t.down, s = (e, i, a) => /* @__PURE__ */ G(Y, {
		kind: "plain",
		disabled: o,
		onClick: () => r(Rt(n, i, a, t.dryRange)),
		children: e
	}), c = n && a.actions.includes("open");
	return /* @__PURE__ */ G("div", {
		class: "bt-card bt-group bt-dry",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-dry-head",
				children: [/* @__PURE__ */ G("span", {
					class: "bt-dry-icon",
					children: /* @__PURE__ */ G(K, { name: "drop" })
				}), /* @__PURE__ */ G("span", {
					class: "bt-row-text",
					children: [/* @__PURE__ */ G("span", {
						class: "bt-title",
						children: ["Сушка AMS ", e.unit]
					}), /* @__PURE__ */ G("span", {
						class: "bt-sub",
						children: a.word
					})]
				})]
			}),
			a.line ? /* @__PURE__ */ G("div", {
				class: "bt-sub",
				children: a.line
			}) : null,
			a.note ? /* @__PURE__ */ G("div", {
				class: "bt-note",
				children: a.note
			}) : null,
			a.actions.includes("open") && !n ? /* @__PURE__ */ G(Y, {
				kind: "plain",
				disabled: o,
				onClick: () => r({
					temp: e.preset.temp,
					hours: e.preset.hours
				}),
				children: "Сушка"
			}) : null,
			a.actions.includes("stop") ? /* @__PURE__ */ G(In, {
				label: "Остановить",
				sure: "Точно остановить?",
				off: o,
				run: () => i.ask("drystop", { unit: String(e.unit) })
			}) : null,
			c ? /* @__PURE__ */ G("div", {
				class: "bt-section",
				children: [
					/* @__PURE__ */ G("div", { children: [
						e.preset.type,
						" · ",
						n.temp,
						"\xA0",
						"°C · ",
						n.hours,
						"\xA0",
						"ч"
					] }),
					/* @__PURE__ */ G("div", {
						class: "bt-actions",
						children: [
							s("−5 °C", "temp", -5),
							s("+5 °C", "temp", 5),
							s("−1 ч", "hours", -1),
							s("+1 ч", "hours", 1)
						]
					}),
					/* @__PURE__ */ G("div", {
						class: "bt-actions",
						children: [/* @__PURE__ */ G(Y, {
							kind: "primary",
							disabled: o || i.waits("dry", zt(e.unit, n)),
							onClick: () => {
								let t = zt(e.unit, n);
								r(null), i.ask("dry", t);
							},
							children: "Начать сушку"
						}), /* @__PURE__ */ G(Y, {
							kind: "plain",
							onClick: () => r(null),
							children: "Отмена"
						})]
					})
				]
			}) : null
		]
	});
}
var zn = [
	"RUNNING",
	"PAUSE",
	"PREPARE"
];
function Bn(e, t = Date.now() / 1e3, n = !1) {
	let r = e?.camera || null;
	if (!r) return "empty";
	let i = !e.down && zn.includes(e.status?.state) || t - r.at < 600 ? "frame" : "empty";
	return n ? i === "frame" ? "empty" : "frame" : i;
}
// src/printer/StageBox.jsx
function Vn({ v: e, flipped: t, onFlip: n }) {
	let { actions: r, pictures: i } = R(U), a = Bn(e, Date.now() / 1e3, t), o = a === "frame" ? i.get(e.camera.key) : null, s = !!e.down;
	return /* @__PURE__ */ G("div", {
		class: "bt-stage",
		children: [
			a === "frame" && o?.status === "ready" ? /* @__PURE__ */ G("button", {
				type: "button",
				class: "bt-stage-frame",
				"aria-label": "Новый снимок",
				disabled: s || r.waits("camera"),
				onClick: () => r.ask("camera"),
				children: /* @__PURE__ */ G("img", {
					src: o.url,
					alt: "Снимок с камеры"
				})
			}) : /* @__PURE__ */ G("div", {
				class: "bt-plate",
				"aria-hidden": "true",
				children: /* @__PURE__ */ G("div", { class: "bt-plate-top" })
			}),
			a === "frame" && o && o.status !== "ready" ? /* @__PURE__ */ G("span", {
				class: "bt-stage-note",
				children: o.status === "loading" ? "Загружаю снимок…" : "Снимок не загрузился"
			}) : null,
			/* @__PURE__ */ G(Hn, {
				where: "bt-chip-nozzle",
				icon: "nozzle",
				value: e.chips?.nozzle,
				dim: s
			}),
			/* @__PURE__ */ G(Hn, {
				where: "bt-chip-bed",
				icon: "bed",
				value: e.chips?.bed,
				dim: s
			}),
			/* @__PURE__ */ G("button", {
				type: "button",
				class: W("bt-stage-cam", a === "frame" && "bt-on"),
				"aria-label": "Снимок с камеры",
				"aria-pressed": String(a === "frame"),
				disabled: s || !e.camera,
				onClick: n,
				children: /* @__PURE__ */ G(K, { name: "camera" })
			})
		]
	});
}
function Hn({ where: e, icon: t, value: n, dim: r }) {
	return n ? /* @__PURE__ */ G("span", {
		class: W("bt-chip-over", e, r && "bt-dim"),
		children: [
			/* @__PURE__ */ G(K, { name: t }),
			/* @__PURE__ */ G("b", { children: n.value }),
			/* @__PURE__ */ G("small", { children: n.unit })
		]
	}) : null;
}
// src/printer/StatusStrip.jsx
function Un({ v: e }) {
	let t = e.strip;
	return /* @__PURE__ */ G("div", {
		class: W("bt-card", "bt-strip", `bt-tone-${e.hero.tone}`),
		role: "status",
		children: [/* @__PURE__ */ G("div", {
			class: "bt-strip-row",
			children: [/* @__PURE__ */ G("span", {
				class: "bt-strip-title",
				children: t.title
			}), t.right ? /* @__PURE__ */ G("span", {
				class: "bt-strip-right",
				children: t.right
			}) : null]
		}), t.percent == null ? null : /* @__PURE__ */ G(Wn, { percent: t.percent })]
	});
}
function Wn({ percent: e, color: t }) {
	let n = `${Math.max(0, Math.min(100, e))}%`;
	return /* @__PURE__ */ G("div", {
		class: "bt-bar",
		children: /* @__PURE__ */ G("span", {
			class: "bt-bar-fill",
			style: t ? {
				width: n,
				background: t
			} : { width: n }
		})
	});
}
// src/printer/Hero.jsx
function Gn({ v: e }) {
	let [t, n] = rt("printer.stageFrame", !1), r = e.hero, i = e.task, a = e.resume ? {
		message_id: String(e.resume.message_id),
		index: String(e.resume.index)
	} : {}, o = [
		...r.actions.map((e) => e === "pause" ? {
			col: "1fr",
			el: /* @__PURE__ */ G(q, {
				action: "pause",
				kind: "primary",
				icon: "pause",
				children: "Пауза"
			}, "pause")
		} : {
			col: "1fr",
			el: /* @__PURE__ */ G(q, {
				action: "confirm",
				values: a,
				kind: "primary",
				icon: "play",
				children: "Продолжить"
			}, "resume")
		}),
		r.print ? {
			col: "1fr",
			el: /* @__PURE__ */ G(q, {
				action: "prepare",
				values: {
					job_id: String(r.print.job_id),
					plate: String(r.print.plate)
				},
				kind: "primary",
				icon: "print",
				off: e.confirmOpen,
				children: ["Печатать ", r.print.name]
			}, "print")
		} : null,
		e.down ? null : {
			col: "1fr",
			el: /* @__PURE__ */ G(q, {
				action: "camera",
				icon: "camera",
				then: () => n(Bn(e) !== "frame"),
				children: "Снимок"
			}, "camera")
		},
		r.stop ? {
			col: "64px",
			el: /* @__PURE__ */ G(q, {
				action: "stop",
				kind: "danger",
				icon: "stop",
				aria: "Стоп",
				class: "bt-stop"
			}, "stop")
		} : null
	].filter(Boolean), s = o.length === 1 ? "1fr" : o.map((e) => e.col).join(" ");
	return /* @__PURE__ */ G("div", {
		class: W("bt-card", "bt-status", `bt-tone-${r.tone}`),
		children: [
			/* @__PURE__ */ G(Vn, {
				v: e,
				flipped: t,
				onFlip: () => n(!t)
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-task",
				children: [i.thumb ? /* @__PURE__ */ G(at, {
					file: i.thumb,
					label: i.title || "Задание",
					variant: "row"
				}) : /* @__PURE__ */ G("div", {
					class: "bt-thumb bt-placeholder",
					children: /* @__PURE__ */ G(K, { name: "cube" })
				}), /* @__PURE__ */ G("div", {
					class: "bt-task-text",
					children: [
						i.title ? /* @__PURE__ */ G("span", {
							class: "bt-task-title",
							children: i.title
						}) : null,
						i.percent == null ? /* @__PURE__ */ G("span", {
							class: "bt-word",
							children: i.word
						}) : /* @__PURE__ */ G(C, { children: [/* @__PURE__ */ G("div", {
							class: "bt-task-line",
							children: [/* @__PURE__ */ G("span", {
								class: "bt-percent",
								children: [i.percent, /* @__PURE__ */ G("small", { children: "%" })]
							}), i.left ? /* @__PURE__ */ G("span", {
								class: "bt-left",
								children: i.left
							}) : null]
						}), /* @__PURE__ */ G(Wn, { percent: i.percent })] }),
						i.percent != null && i.word && r.tone !== "run" ? /* @__PURE__ */ G("span", {
							class: "bt-word-small",
							children: i.word
						}) : null,
						i.layer ? /* @__PURE__ */ G("span", {
							class: "bt-small",
							children: i.layer
						}) : null,
						i.line ? /* @__PURE__ */ G("span", {
							class: "bt-sub",
							children: i.line
						}) : null,
						r.detail && !i.title ? /* @__PURE__ */ G("span", {
							class: "bt-sub",
							children: r.detail
						}) : null,
						i.codes.length ? /* @__PURE__ */ G("span", {
							class: "bt-small bt-codes",
							children: i.codes.join(", ")
						}) : null
					]
				})]
			}),
			o.length ? /* @__PURE__ */ G("div", {
				class: "bt-actions",
				style: { gridTemplateColumns: s },
				children: o.map((e) => e.el)
			}) : null
		]
	});
}
// src/printer/JobCard.jsx
function Kn({ j: e, v: t }) {
	let { actions: n, open: r, pictures: i } = R(U), a = t.thumbs[`plate:${e.id}:${e.plates[0]?.index}`], o = a ? i.get(a.key) : null, s = dn(e, t.symbol, B), c = () => r("job", e.id), l = fn(e), u = qn(e, n, l);
	return /* @__PURE__ */ G("div", {
		class: "bt-card bt-job-card",
		children: [/* @__PURE__ */ G("button", {
			type: "button",
			class: "bt-job-picture",
			onClick: c,
			"aria-label": `Открыть ${e.name}`,
			children: o?.status === "ready" ? /* @__PURE__ */ G("img", {
				src: o.url,
				alt: ""
			}) : /* @__PURE__ */ G("div", {
				class: "bt-plate bt-plate-small",
				"aria-hidden": "true",
				children: /* @__PURE__ */ G("div", { class: "bt-plate-top" })
			})
		}), /* @__PURE__ */ G("div", {
			class: "bt-job-body",
			children: [/* @__PURE__ */ G("div", {
				class: "bt-row-text",
				children: [
					/* @__PURE__ */ G("button", {
						type: "button",
						class: "bt-row-title bt-job-name",
						onClick: c,
						children: e.name
					}),
					/* @__PURE__ */ G("span", {
						class: "bt-sub",
						children: [e.statusLabel, s].filter(Boolean).join(" · ")
					}),
					u ? /* @__PURE__ */ G("span", {
						class: "bt-reason",
						children: u
					}) : null
				]
			}), l ? /* @__PURE__ */ G(q, {
				action: "prepare",
				values: {
					job_id: String(e.id),
					plate: String(e.plates[0].index)
				},
				kind: "primary",
				icon: "print",
				off: !!e.printBlocked,
				children: "Печать"
			}) : /* @__PURE__ */ G(Y, {
				kind: "primary",
				onClick: c,
				children: "Открыть"
			})]
		})]
	});
}
function qn(e, t, n) {
	return t.preparing(e.id) ? e.onServer ? "Готовлю печать…" : "Готовлю печать… (будит ПК)" : n && e.printBlocked ? e.printBlocked : null;
}
function Jn({ j: e, v: t }) {
	let { pictures: n } = R(U), r = t.thumbs[`plate:${e.id}:${e.plates[0]?.index}`], i = r ? n.get(r.key) : null;
	return i?.status === "ready" ? /* @__PURE__ */ G("div", {
		class: "bt-thumb bt-thumb-64",
		children: /* @__PURE__ */ G("img", {
			src: i.url,
			alt: ""
		})
	}) : /* @__PURE__ */ G("div", {
		class: "bt-thumb bt-thumb-64 bt-placeholder",
		children: /* @__PURE__ */ G(K, { name: "cube" })
	});
}
// src/printer/JobRow.jsx
function Yn({ j: e, v: t }) {
	let { actions: n, open: r } = R(U), i = dn(e, t.symbol, B), a = () => r("job", e.id), o = fn(e), s = qn(e, n, o);
	return /* @__PURE__ */ G("div", {
		class: "bt-card bt-job",
		role: "button",
		tabIndex: 0,
		onClick: a,
		onKeyDown: (e) => {
			e.key === "Enter" && a();
		},
		children: [
			/* @__PURE__ */ G(Jn, {
				j: e,
				v: t
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-row-text",
				children: [
					/* @__PURE__ */ G("span", {
						class: "bt-row-title",
						children: e.name
					}),
					/* @__PURE__ */ G("span", {
						class: "bt-sub",
						children: [
							e.statusLabel,
							" · №",
							e.id
						]
					}),
					i ? /* @__PURE__ */ G("span", {
						class: "bt-sub",
						children: i
					}) : null,
					s ? /* @__PURE__ */ G("span", {
						class: "bt-reason",
						children: s
					}) : null
				]
			}),
			o ? /* @__PURE__ */ G("span", {
				class: "bt-job-act",
				onClick: (e) => e.stopPropagation(),
				children: /* @__PURE__ */ G(q, {
					action: "prepare",
					values: {
						job_id: String(e.id),
						plate: String(e.plates[0].index)
					},
					kind: "primary",
					class: "bt-compact",
					off: !!e.printBlocked,
					children: "Печать"
				})
			}) : /* @__PURE__ */ G("span", {
				class: "bt-chevron",
				"aria-hidden": "true",
				children: "›"
			})
		]
	});
}
// src/printer/Spool.jsx
function Xn({ slot: e, size: t = 56 }) {
	let n = e?.color;
	return /* @__PURE__ */ G("svg", {
		class: "bt-spool",
		width: t,
		height: t,
		viewBox: "0 0 56 56",
		"aria-hidden": "true",
		children: n ? /* @__PURE__ */ G(C, { children: [
			/* @__PURE__ */ G("circle", {
				cx: "28",
				cy: "28",
				r: "26",
				fill: n,
				opacity: "0.25"
			}),
			/* @__PURE__ */ G("circle", {
				cx: "28",
				cy: "28",
				r: Ut(Ht(e)),
				fill: n
			}),
			/* @__PURE__ */ G("circle", {
				class: "bt-spool-rim",
				cx: "28",
				cy: "28",
				r: "26",
				fill: "none",
				"stroke-width": "1.5"
			}),
			/* @__PURE__ */ G("circle", {
				class: "bt-spool-hub",
				cx: "28",
				cy: "28",
				r: "9"
			}),
			/* @__PURE__ */ G("circle", {
				class: "bt-spool-axle",
				cx: "28",
				cy: "28",
				r: "4"
			})
		] }) : /* @__PURE__ */ G("circle", {
			class: "bt-spool-empty",
			cx: "28",
			cy: "28",
			r: "25",
			fill: "none",
			"stroke-width": "1.5",
			"stroke-dasharray": "4 4"
		})
	});
}
// src/printer/Slots.jsx
function Zn({ v: e, picked: t, setPicked: n }) {
	let { actions: r, api: i } = R(U), [a, o] = F(!1), [s, c] = F({
		data: null,
		error: null
	}), l = L(0), [u, d] = rt("printer.tips", () => /* @__PURE__ */ new Map()), f = Pt(u, e.slots), p = e.slots.find((e) => e.key === t) || null;
	if (I(() => {
		t != null && !p && n(null);
	}, [t, p]), !e.slots.length) return /* @__PURE__ */ G("p", {
		class: "bt-note",
		children: "Принтер не прислал слоты."
	});
	async function m() {
		let e = ++l.current;
		c({
			data: null,
			error: null
		});
		let t;
		try {
			t = {
				data: await i.view("spools", {}),
				error: null
			};
		} catch (e) {
			t = {
				data: null,
				error: String(e)
			};
		}
		e === l.current && c(t);
	}
	async function h(e, t) {
		let n = await r.ask("slot", {
			slot: String(e),
			spool_id: String(t)
		});
		if (n === void 0) return;
		let i = Nt(n);
		d((n) => {
			let r = new Map(n);
			return i ? r.set(e, {
				id: t,
				tip: i
			}) : r.delete(e), r;
		});
	}
	function g(e) {
		n(t === e ? null : e), o(!1);
	}
	let { units: _, external: v } = Vt(e.slots), y = (t) => {
		let n = e.ams.find((e) => e.unit === t);
		return n ? Lt(n, e.status.state, e.idleStates, e.status.link).word : null;
	}, b = v ? /* @__PURE__ */ G($n, {
		slot: v,
		on: v.key === t,
		onOpen: () => g(v.key)
	}) : null;
	return /* @__PURE__ */ G(C, { children: [
		_.map((e, n) => /* @__PURE__ */ G("div", {
			class: "bt-card bt-ams",
			children: [
				/* @__PURE__ */ G("div", {
					class: "bt-ams-head",
					children: [/* @__PURE__ */ G("span", {
						class: "bt-title",
						children: e.label
					}), y(e.unit) ? /* @__PURE__ */ G("span", {
						class: "bt-small",
						children: y(e.unit)
					}) : null]
				}),
				/* @__PURE__ */ G("div", {
					class: "bt-spools",
					children: e.slots.map((e) => /* @__PURE__ */ G(Qn, {
						s: e,
						on: e.key === t,
						onOpen: () => g(e.key)
					}, e.key))
				}),
				n === _.length - 1 ? b : null
			]
		}, e.unit)),
		!_.length && b ? /* @__PURE__ */ G("div", {
			class: "bt-card bt-ams",
			children: b
		}) : null,
		/* @__PURE__ */ G(Mn, {
			open: !!p,
			title: p ? p.label : "",
			onClose: () => {
				n(null), o(!1);
			},
			children: p ? /* @__PURE__ */ G(er, {
				slot: p,
				v: e,
				tip: f.get(p.number),
				picking: a,
				stock: s,
				onPicker: () => {
					let e = !a;
					o(e), e && m();
				},
				onRetry: m,
				put: (e) => (o(!1), h(p.number, e)),
				dropTip: () => d((e) => {
					let t = new Map(e);
					return t.delete(p.number), t;
				})
			}, p.key) : null
		})
	] });
}
function Qn({ s: e, on: t, onOpen: n }) {
	let r = e.material.split(" ")[0];
	return /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-spool-button", t && "bt-picked"),
		"aria-pressed": String(t),
		title: [`${e.label}: ${e.material}`, e.badges.join(", ")].filter(Boolean).join(". "),
		onClick: n,
		children: [
			e.inUse ? /* @__PURE__ */ G("span", {
				class: "bt-badge-print",
				children: "ПЕЧАТЬ"
			}) : null,
			e.alert ? /* @__PURE__ */ G("span", {
				class: "bt-badge-alert",
				"aria-hidden": "true",
				children: "!"
			}) : null,
			/* @__PURE__ */ G(Xn, { slot: e }),
			/* @__PURE__ */ G("span", {
				class: "bt-spool-kind",
				children: [e.ask ? "❓ " : "", e.color ? r : "пусто"]
			}),
			e.grams ? /* @__PURE__ */ G("span", {
				class: "bt-small",
				children: e.grams
			}) : null
		]
	});
}
function $n({ slot: e, on: t, onOpen: n }) {
	return /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-external", t && "bt-picked"),
		"aria-pressed": String(t),
		onClick: n,
		children: [
			/* @__PURE__ */ G(Xn, {
				slot: e.color ? e : null,
				size: 28
			}),
			/* @__PURE__ */ G("span", {
				class: "bt-external-name",
				children: "Внешняя катушка"
			}),
			/* @__PURE__ */ G("span", {
				class: "bt-small",
				children: [e.ask ? "❓ " : "", e.color ? [e.material, e.grams].filter(Boolean).join(" · ") : "пусто"]
			})
		]
	});
}
function er({ slot: e, v: t, tip: n, picking: r, stock: i, onPicker: a, onRetry: o, put: s, dropTip: c }) {
	let { actions: l } = R(U), u = Mt(e, t.status.state, t.idleStates), d = String(e.number), f = !!t.down, p = {
		same: /* @__PURE__ */ G(Y, {
			kind: "primary",
			disabled: f,
			onClick: () => s(e.spoolId),
			children: "Да, она"
		}, "same"),
		put: /* @__PURE__ */ G(Y, {
			kind: u.question && e.spoolId == null ? "primary" : "plain",
			disabled: f,
			onClick: a,
			children: u.question && e.spoolId != null ? "Другая катушка" : "Поставить катушку"
		}, "put"),
		empty: /* @__PURE__ */ G(In, {
			label: "Слот пуст",
			sure: "Точно пуст?",
			off: f,
			run: () => {
				c(), l.ask("slot", {
					slot: d,
					spool_id: ""
				});
			}
		}, "empty"),
		send: /* @__PURE__ */ G(Y, {
			kind: "plain",
			disabled: f || l.waits("slotsend", { slot: d }),
			onClick: () => l.ask("slotsend", { slot: d }),
			children: "Отправить на принтер"
		}, "send")
	};
	return /* @__PURE__ */ G("div", {
		class: "bt-slot-sheet",
		children: [
			/* @__PURE__ */ G(tr, { slot: e }),
			u.question ? /* @__PURE__ */ G("p", {
				class: "bt-question",
				children: ["❓ ", u.question]
			}) : null,
			u.note ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: u.note
			}) : null,
			n ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: ["Совет: ", n.tip]
			}) : null,
			u.actions.length ? /* @__PURE__ */ G("div", {
				class: "bt-sheet-actions",
				children: u.actions.map((e) => p[e])
			}) : null,
			r && !e.inUse ? /* @__PURE__ */ G(nr, {
				slot: e,
				stock: i,
				onRetry: o,
				put: s
			}) : null
		]
	});
}
function tr({ slot: e }) {
	let { api: t } = R(U), [n, r] = F([]);
	I(() => {
		if (r([]), e.spoolId == null) return;
		let n = !0;
		return t.view("spool", { id: String(e.spoolId) }).then((e) => {
			n && r(Gt(e));
		}, () => {}), () => {
			n = !1;
		};
	}, [e.spoolId]);
	let i = Ht(e), a = e.spoolId == null ? e.material : `№${e.spoolId} ${e.spoolTitle || e.material}`, o = e.remaining != null && e.net ? `${Math.round(e.remaining)} из ${Math.round(e.net)} г` : e.grams;
	return /* @__PURE__ */ G("div", {
		class: "bt-spool-head",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ G(Xn, { slot: e }), /* @__PURE__ */ G("div", {
					class: "bt-row-text",
					children: [
						/* @__PURE__ */ G("span", {
							class: "bt-spool-name",
							children: a
						}),
						o ? /* @__PURE__ */ G("span", {
							class: "bt-sub",
							children: o
						}) : null,
						e.badges.length ? /* @__PURE__ */ G("span", {
							class: "bt-pills",
							children: e.badges.map((e) => /* @__PURE__ */ G("span", {
								class: W("bt-pill", e === "мало" && "bt-pill-warn"),
								children: e
							}, e))
						}) : null
					]
				})]
			}),
			i != null && e.color ? /* @__PURE__ */ G(Wn, {
				percent: i * 100,
				color: e.color
			}) : null,
			n.length ? /* @__PURE__ */ G("div", {
				class: "bt-info",
				children: n.map((e) => /* @__PURE__ */ G("div", {
					class: "bt-info-box",
					children: [/* @__PURE__ */ G("span", {
						class: "bt-small",
						children: e.label
					}), /* @__PURE__ */ G("b", { children: e.value })]
				}, e.label))
			}) : null
		]
	});
}
function nr({ slot: e, stock: t, onRetry: n, put: r }) {
	let i = jt(t, e);
	return i.kind === "error" ? /* @__PURE__ */ G("div", {
		class: "bt-group",
		children: [/* @__PURE__ */ G("p", {
			class: "bt-error",
			children: i.error
		}), /* @__PURE__ */ G(Y, {
			kind: "plain",
			onClick: n,
			children: "Повторить"
		})]
	}) : i.kind === "loading" ? /* @__PURE__ */ G("p", {
		class: "bt-note",
		children: "Загружаю катушки…"
	}) : i.kind === "empty" ? /* @__PURE__ */ G("p", {
		class: "bt-note",
		children: "На складе нет свободных катушек. Добавь на странице «Склад»."
	}) : /* @__PURE__ */ G("div", {
		class: "bt-picker",
		children: i.rows.map((e) => /* @__PURE__ */ G("button", {
			type: "button",
			class: "bt-row",
			onClick: () => r(e.id),
			children: [/* @__PURE__ */ G("span", {
				class: "bt-swatch",
				style: e.color ? { background: e.color } : null
			}), /* @__PURE__ */ G("span", {
				class: "bt-row-text",
				children: [/* @__PURE__ */ G("span", { children: [
					/* @__PURE__ */ G("b", { children: e.number }),
					" ",
					e.title
				] }), /* @__PURE__ */ G("span", {
					class: "bt-sub",
					children: [
						e.brand,
						e.left,
						e.from
					].filter(Boolean).join(" · ")
				})]
			})]
		}, e.id))
	});
}
// src/printer/subtabs.js
var rr = [
	{
		id: "jobs",
		label: "Задания"
	},
	{
		id: "slots",
		label: "Слоты"
	},
	{
		id: "history",
		label: "История"
	}
], ir = "bambu-tab.printer-tab", ar = "jobs";
function or(e) {
	return rr.some((t) => t.id === e) ? e : ar;
}
function sr(e = globalThis.localStorage) {
	try {
		return or(e?.getItem(ir));
	} catch {
		return ar;
	}
}
function cr(e, t = globalThis.localStorage) {
	try {
		t?.setItem(ir, e);
	} catch {}
}
function lr(e) {
	let t = e?.jobs?.length || 0, n = (e?.slots || []).some((e) => e.alert || e.ask);
	return rr.map((e) => ({
		...e,
		count: e.id === "jobs" && t ? String(t) : null,
		alert: e.id === "slots" && n
	}));
}
// src/printer/Tiles.jsx
function ur({ v: e }) {
	return /* @__PURE__ */ G("div", {
		class: W("bt-stats", e.down && "bt-dim"),
		children: e.tiles.map((e) => /* @__PURE__ */ G("div", {
			class: "bt-stat",
			children: [/* @__PURE__ */ G("span", {
				class: "bt-stat-label",
				children: e.label
			}), e.value == null ? /* @__PURE__ */ G("span", {
				class: "bt-stat-none",
				children: "нет данных"
			}) : /* @__PURE__ */ G("span", {
				class: "bt-stat-value",
				children: [e.value, e.unit ? /* @__PURE__ */ G("small", { children: e.unit }) : null]
			})]
		}, e.label))
	});
}
// src/printer/Printer.jsx
function dr() {
	let { state: e, go: t } = R(U), [n, r] = F(sr), [i, a] = F(null), [o, s] = rt("printer.allHistory", !1), c = Qt(e);
	function l(e) {
		r(e), cr(e), a(null);
	}
	return c.loading ? /* @__PURE__ */ G("div", {
		class: "bt-printer",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-card bt-skeleton",
				"aria-hidden": "true"
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-subtabs bt-skeleton-row",
				"aria-hidden": "true"
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-card bt-skeleton",
				"aria-hidden": "true"
			})
		]
	}) : /* @__PURE__ */ G("div", {
		class: "bt-printer",
		children: [
			c.notes.map((e, t) => /* @__PURE__ */ G("p", {
				class: "bt-card bt-pre",
				children: e
			}, t)),
			/* @__PURE__ */ G(Pn, {
				items: lr(c),
				value: n,
				onChange: l,
				label: "Принтер"
			}),
			n === "jobs" ? /* @__PURE__ */ G(C, { children: [
				/* @__PURE__ */ G(Gn, { v: c }),
				/* @__PURE__ */ G(ur, { v: c }),
				/* @__PURE__ */ G(fr, {
					v: c,
					go: t
				})
			] }) : /* @__PURE__ */ G(Un, { v: c }),
			n === "slots" ? /* @__PURE__ */ G(C, { children: [/* @__PURE__ */ G(Zn, {
				v: c,
				picked: i,
				setPicked: a
			}), /* @__PURE__ */ G(Ln, { v: c })] }) : null,
			n === "history" ? /* @__PURE__ */ G(pr, {
				v: c,
				all: o,
				onAll: () => s(!0)
			}) : null
		]
	});
}
function fr({ v: e, go: t }) {
	if (!e.jobs.length) return /* @__PURE__ */ G("div", {
		class: "bt-group",
		children: [/* @__PURE__ */ G("p", {
			class: "bt-note",
			children: "Нет заданий. Открой модель и нажми «Создать задание»"
		}), /* @__PURE__ */ G(Y, {
			kind: "plain",
			onClick: () => t("models"),
			children: "К моделям"
		})]
	});
	let { lead: n, rest: r } = un(e.jobs);
	return /* @__PURE__ */ G("div", {
		class: "bt-group",
		children: [n ? /* @__PURE__ */ G(Kn, {
			j: n,
			v: e
		}) : null, r.map((t) => /* @__PURE__ */ G(Yn, {
			j: t,
			v: e
		}, t.id))]
	});
}
function pr({ v: e, all: t, onAll: n }) {
	let r = t ? e.history : e.history.slice(0, 3);
	return /* @__PURE__ */ G(C, { children: [
		e.history.length ? /* @__PURE__ */ G("div", {
			class: "bt-card",
			children: [r.map((t, n) => /* @__PURE__ */ G("div", {
				class: "bt-hist",
				children: [/* @__PURE__ */ G("span", { children: t.name }), /* @__PURE__ */ G("span", {
					class: "bt-sub",
					children: [
						t.outcome,
						V(t.grams) || t.gramsNote,
						B(t.cost, e.symbol)
					].filter(Boolean).join(" · ")
				})]
			}, n)), e.history.length > 3 && !t ? /* @__PURE__ */ G("button", {
				type: "button",
				class: "bt-link",
				onClick: n,
				children: "Вся история ▸"
			}) : null]
		}) : /* @__PURE__ */ G("p", {
			class: "bt-note",
			children: "Печатей ещё не было."
		}),
		e.truncated ? /* @__PURE__ */ G("p", {
			class: "bt-note",
			children: "Старые задания не поместились."
		}) : null,
		/* @__PURE__ */ G(Nn, {})
	] });
}
// src/segment.js
var mr = [
	{
		id: "printer",
		label: "Принтер"
	},
	{
		id: "models",
		label: "Модели"
	},
	{
		id: "spools",
		label: "Склад"
	}
], hr = "bambu-tab.segment", gr = "printer";
function _r(e) {
	return mr.some((t) => t.id === e) ? e : gr;
}
function vr(e = globalThis.localStorage) {
	try {
		return _r(e?.getItem(hr));
	} catch {
		return gr;
	}
}
function yr(e, t = globalThis.localStorage) {
	try {
		t?.setItem(hr, e);
	} catch {}
}
// src/ui/Card.jsx
function br({ class: e, children: t, ...n }) {
	return /* @__PURE__ */ G("div", {
		class: W("bt-card", e),
		...n,
		children: t
	});
}
// src/stock/stock.js
var xr = [
	{
		hex: "#FFFFFF",
		name: "белый"
	},
	{
		hex: "#161616",
		name: "чёрный"
	},
	{
		hex: "#8E8E8E",
		name: "серый"
	},
	{
		hex: "#C0C0C0",
		name: "серебристый"
	},
	{
		hex: "#D32F2F",
		name: "красный"
	},
	{
		hex: "#F57C00",
		name: "оранжевый"
	},
	{
		hex: "#FBC02D",
		name: "жёлтый"
	},
	{
		hex: "#388E3C",
		name: "зелёный"
	},
	{
		hex: "#8BC34A",
		name: "салатовый"
	},
	{
		hex: "#1E4FC8",
		name: "синий"
	},
	{
		hex: "#4FC3F7",
		name: "голубой"
	},
	{
		hex: "#7B1FA2",
		name: "фиолетовый"
	},
	{
		hex: "#F330F9",
		name: "розовый"
	},
	{
		hex: "#6D4C41",
		name: "коричневый"
	},
	{
		hex: "#E8D5B0",
		name: "бежевый"
	},
	{
		hex: "#F2F2F2",
		name: "прозрачный"
	}
], X = " ", Sr = /^#[0-9a-fA-F]{6}$/, Cr = "Нет тары: укажи линейку или взвесь пустую катушку", Z = (e) => `${Math.round(Number(e) || 0)}`, wr = (e) => Array.isArray(e.slots) ? e.slots : e.slot == null ? [] : [e.slot], Tr = (e) => e === 0 ? "с внешней катушки" : `из слота ${e}`;
function Er(e) {
	let t = wr(e);
	return {
		id: e.id,
		number: `№${e.id}`,
		label: e.label || e.material || "",
		brand: e.brand || "",
		colorName: e.color_name || "",
		color: Sr.test(e.color_hex || "") ? e.color_hex : null,
		active: e.active !== !1,
		title: [e.label || e.material, e.color_name].filter(Boolean).join(" "),
		left: `${Z(e.remaining_g)} из ${Z(e.net_g)}${X}г`,
		pct: e.net_g > 0 ? Math.max(0, Math.min(100, Math.round(100 * e.remaining_g / e.net_g))) : 0,
		slotNumber: e.slot ?? null,
		slot: t.length ? t.map((e) => e === 0 ? "Внешняя" : `Слот ${e}`).join(", ") : "на складе",
		raw: e
	};
}
function Dr(e, t = "", n = "", { retired: r = !1 } = {}) {
	let i = String(t || "").trim().toLowerCase().replace(/^№/, "");
	return (e || []).map(Er).filter((e) => e.active !== r && (!n || e.label === n) && (!i || String(e.id) === i || [
		e.brand,
		e.colorName,
		e.label,
		e.title
	].some((e) => e.toLowerCase().includes(i)))).sort((e, t) => (e.slotNumber == null) - (t.slotNumber == null) || (e.slotNumber ?? 0) - (t.slotNumber ?? 0) || t.id - e.id);
}
function Or(e) {
	return [...new Set((e || []).map(Er).filter((e) => e.active && e.label).map((e) => e.label))].sort();
}
function kr(e) {
	return (e?.spools || []).filter((e) => e.key).sort((e, t) => t.id - e.id)[0]?.key || e?.materials?.[0]?.key || "";
}
function Ar(e, t) {
	let n = (e?.defaults || {})[t] || {};
	return {
		material: t || "",
		brand: n.brand || "",
		price: n.price == null ? "" : String(n.price),
		net_g: n.net_g == null ? "1000" : String(Math.round(n.net_g)),
		color_hex: "#FFFFFF",
		color_name: "белый"
	};
}
function jr(e) {
	return {
		material: e.key || "",
		brand: e.brand || "",
		color_name: e.color_name || "",
		color_hex: e.color_hex || "#FFFFFF",
		price: e.price == null ? "" : String(e.price),
		net_g: e.net_g == null ? "" : String(Math.round(e.net_g)),
		remaining_g: e.remaining_g == null ? "" : String(Math.round(e.remaining_g))
	};
}
function Mr(e) {
	return {
		...e,
		remaining_g: e.net_g
	};
}
function Nr(e, t) {
	let n = {
		brand: e.brand,
		material: e.material,
		color_name: e.color_name,
		color_hex: e.color_hex,
		price: e.price,
		net_g: e.net_g,
		remaining_g: e.remaining_g
	};
	if (!t) return delete n.remaining_g, Object.fromEntries(Object.entries(n).map(([e, t]) => [e, String(t ?? "")]));
	let r = jr(t), i = { id: String(t.id) };
	for (let [e, t] of Object.entries(n)) t != null && String(t) !== String(r[e] ?? "") && (i[e] = String(t));
	return i;
}
function Pr(e) {
	return e?.tare_g == null ? {
		line: Cr,
		disabled: !0
	} : {
		line: "",
		disabled: !1
	};
}
function Fr(e) {
	let t = e?.data?.weigh;
	if (!t) return null;
	let n = `Осталось ${Z((Vr(e.data.spool) || t.spool || {}).remaining_g)}${X}г`;
	return {
		line: t.warn && t.note ? `${n}. ${t.note}` : n,
		warn: !!t.warn
	};
}
function Ir(e, t) {
	let n = e?.data?.weigh;
	return n ? {
		...t,
		...n.spool || {},
		...Vr(e.data.spool) || {}
	} : null;
}
function Lr(e) {
	let t = Number(String(e ?? "").trim().replace(",", "."));
	return String(e ?? "").trim() && t > 0 ? t : null;
}
function Rr(e) {
	let t = wr(e);
	return t.length ? `Убрать №${e.id}? Она уйдёт ${t.map(Tr).join(" и ")}` : "Точно убрать?";
}
function zr(e) {
	let t = /№(\d+) добавлена/.exec(e || "");
	return t ? Number(t[1]) : null;
}
function Br(e) {
	return e ? { all: !0 } : {};
}
function Vr(e) {
	return e && typeof e == "object" && e.spool && typeof e.spool == "object" ? e.spool : null;
}
var Hr = {
	low: "мало",
	dry_due: "пора сушить",
	no_calibration: "нет калибровки",
	no_line: "без линейки"
}, Ur = Object.keys(Hr), Wr = (e) => {
	let t = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(e || ""));
	return t ? `${t[3]}.${t[2]}.${t[1]}` : String(e || "");
};
function Gr(e, t = null) {
	return Array.isArray(e) ? Ur.filter((t) => e.includes(t)).map((e) => ({
		key: e,
		label: e === "dry_due" && t ? `${Hr[e]}, сушили ${Wr(t)}` : Hr[e]
	})) : [];
}
var Kr = /* @__PURE__ */ new Set([
	"line",
	"colour",
	"batch",
	"spool"
]), qr = (e) => /temp|temperature/.test(e) ? " °C" : e === "filament_retraction_length" ? " мм" : e === "filament_max_volumetric_speed" ? " мм³/с" : "", Jr = (e, t) => {
	if (t == null || t === "") return "";
	let n = Array.isArray(t) ? t.join(", ") : String(t);
	return n ? `${n}${qr(e)}` : "";
}, Yr = "ручной пресет, без калибровки из базы", Xr = "калибровок нет: значения из каталога и базового пресета";
function Zr(e) {
	let t = e?.print_as;
	if (!t || typeof t != "object") return {
		preset: null,
		lead: null,
		rows: [],
		notes: []
	};
	let n = (Array.isArray(t.rows) ? t.rows : []).map((e) => ({
		key: e.key,
		label: e.label || e.key,
		value: Jr(e.key, e.value),
		source: e.source || "",
		calibrated: Kr.has(e.layer)
	})), r = (Array.isArray(t.notes) ? t.notes : []).filter((e) => typeof e == "string" && e);
	return !t.manual && n.length && !r.length && !n.some((e) => e.calibrated) && r.push(Xr), {
		preset: t.preset || null,
		lead: t.manual ? Yr : null,
		rows: n,
		notes: r
	};
}
function Qr(e, t = "") {
	let n = String(t || "").toLowerCase().split(/\s+/).filter(Boolean);
	return (Array.isArray(e) ? e : []).map((e) => ({
		...e,
		title: `${[e.brand, e.name].filter(Boolean).join(" ")}${e.local ? " (своя)" : ""}`,
		hay: [
			e.brand,
			e.name,
			e.material,
			e.id,
			...e.tags || []
		].join(" ").toLowerCase()
	})).filter((e) => n.every((t) => e.hay.includes(t)));
}
var $r = {
	low: "низкая",
	medium: "средняя",
	high: "высокая"
}, ei = (e, t) => Array.isArray(e) ? `${e.filter((e) => e != null).join("–")}${t}` : e == null ? "" : `${e}${t}`, ti = /^https?:\/\/\S+$/i;
function ni(e) {
	if (!e || typeof e != "object") return null;
	let t = e.verified ? e.values || {} : e.reference || {}, n = [
		["сопло", ei(t.nozzle_c, " °C")],
		["стол", ei(t.bed_c, " °C")],
		["плотность", t.density == null ? "" : `${t.density} г/см³`]
	].filter(([, e]) => e), r = [];
	return e.drying?.c != null && r.push(["сушка", `${e.drying.c} °C${e.drying.h == null ? "" : `, ${e.drying.h} ч`}`]), e.hygroscopic && r.push(["гигроскопичность", $r[e.hygroscopic] || e.hygroscopic]), {
		title: [e.brand, e.name].filter(Boolean).join(" ") || e.id,
		unverified: e.verified ? null : "не проверено",
		reference: !e.verified && n.length ? e.reference_label || "справка, не применяется" : null,
		facts: n,
		more: r,
		tips: (e.tips || []).filter((e) => typeof e == "string" && e),
		sources: (e.sources || []).filter((e) => typeof e == "string" && e).map((e) => ({
			href: ti.test(e) ? e : null,
			text: e
		}))
	};
}
function ri(e) {
	return (e?.spools || []).map((e) => ({
		value: e.kind,
		label: e.tare_g == null ? e.kind : `${e.kind}, тара ${Z(e.tare_g)}${X}г`
	}));
}
var ii = {
	measured: "взвешена",
	catalogue: "из линейки"
};
function ai(e) {
	if (e?.tare_g == null) return "Тары нет";
	let t = ii[e.tare_source] || e.tare_source;
	return `Тара ${Z(e.tare_g)}${X}г${t ? `, ${t}` : ""}`;
}
function oi(e) {
	return (Array.isArray(e) ? e : []).map((e) => {
		let t = Number(e.drift_g);
		return {
			at: e.at,
			date: Wr(e.date || e.at),
			left: `${Z(e.remaining_g)}${X}г`,
			drift: e.drift_g == null || !Number.isFinite(t) ? "" : `${t < 0 ? "−" : "+"}${Z(Math.abs(t))}${X}г`
		};
	});
}
var si = [
	"line_id",
	"spool_kind",
	"batch",
	"colour_slug",
	"seller",
	"bought_on",
	"low_stock_g"
];
function ci(e) {
	return Object.fromEntries(si.map((t) => [t, e?.[t] == null ? "" : String(e[t])]));
}
function li(e, t) {
	if (!e) return {};
	let n = ci(t), r = {}, i = [];
	for (let t of si) {
		let a = String(e[t] ?? "").trim();
		a !== n[t] && (a ? r[t] = a : i.push(t));
	}
	return i.includes("line_id") && (delete r.spool_kind, i.splice(0, i.length, ...i.filter((e) => e !== "spool_kind"))), i.length && (r.clear = i.join(",")), r;
}
// src/stock/Badges.jsx
var ui = /* @__PURE__ */ new Set(["low", "dry_due"]);
function di({ badges: e, lastDriedOn: t = null }) {
	let n = Gr(e, t);
	return n.length ? /* @__PURE__ */ G("span", {
		class: "bt-badges",
		"aria-label": "Отметки",
		children: n.map((e) => /* @__PURE__ */ G("span", {
			class: W("bt-badge", ui.has(e.key) && "bt-badge-warn"),
			children: e.label
		}, e.key))
	}) : null;
}
// src/stock/Form.jsx
function Q({ title: e, children: t }) {
	return /* @__PURE__ */ G("div", {
		class: "bt-group",
		role: "group",
		"aria-label": e,
		children: [/* @__PURE__ */ G("span", {
			class: "bt-field-label",
			children: e
		}), t]
	});
}
function fi({ draft: e, name: t, set: n, ...r }) {
	return /* @__PURE__ */ G("input", {
		class: "bt-input",
		value: e[t] ?? "",
		onInput: (e) => n({ [t]: e.currentTarget.value }),
		...r
	});
}
function pi({ draft: e, set: t, materials: n, existing: r, symbol: i, onMaterial: a }) {
	let o = (e.color_hex || "").toUpperCase();
	return /* @__PURE__ */ G(C, { children: [
		/* @__PURE__ */ G(Q, {
			title: "Материал",
			children: /* @__PURE__ */ G("select", {
				class: "bt-input",
				"aria-label": "Материал",
				value: e.material,
				onChange: (e) => a ? a(e.currentTarget.value) : t({ material: e.currentTarget.value }),
				children: [r && !e.material ? /* @__PURE__ */ G("option", {
					value: "",
					children: "без пресета"
				}) : null, (n || []).map((e) => /* @__PURE__ */ G("option", {
					value: e.key,
					children: e.label
				}, e.key))]
			})
		}),
		/* @__PURE__ */ G(Q, {
			title: "Цвет",
			children: [/* @__PURE__ */ G("div", {
				class: "bt-palette",
				children: xr.map((e) => /* @__PURE__ */ G("button", {
					type: "button",
					class: W("bt-pick", o === e.hex && "bt-pick-on"),
					style: { background: e.hex },
					"aria-label": e.name,
					title: e.name,
					"aria-pressed": String(o === e.hex),
					onClick: () => t({
						color_hex: e.hex,
						color_name: e.name
					})
				}, e.hex))
			}), /* @__PURE__ */ G("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ G("input", {
					type: "color",
					class: "bt-color",
					"aria-label": "Свой цвет",
					value: (e.color_hex || "#FFFFFF").toLowerCase(),
					onInput: (e) => t({ color_hex: e.currentTarget.value.toUpperCase() })
				}), /* @__PURE__ */ G(fi, {
					draft: e,
					name: "color_name",
					set: t,
					placeholder: "Название цвета",
					maxLength: 40,
					"aria-label": "Название цвета"
				})]
			})]
		}),
		/* @__PURE__ */ G(Q, {
			title: "Бренд",
			children: /* @__PURE__ */ G(fi, {
				draft: e,
				name: "brand",
				set: t,
				placeholder: "Бренд",
				maxLength: 40,
				"aria-label": "Бренд"
			})
		}),
		r ? /* @__PURE__ */ G(Q, {
			title: "Осталось, г",
			children: /* @__PURE__ */ G("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ G(fi, {
					draft: e,
					name: "remaining_g",
					set: t,
					inputMode: "numeric",
					"aria-label": "Осталось, г"
				}), /* @__PURE__ */ G("button", {
					type: "button",
					class: "bt-button bt-button-plain",
					onClick: () => t(Mr(e)),
					children: "Полная катушка"
				})]
			})
		}) : null,
		/* @__PURE__ */ G(Q, {
			title: `Цена${i ? `, ${i}` : ""}`,
			children: /* @__PURE__ */ G(fi, {
				draft: e,
				name: "price",
				set: t,
				inputMode: "decimal",
				placeholder: "0",
				"aria-label": "Цена"
			})
		}),
		/* @__PURE__ */ G(Q, {
			title: "Вес нетто, г",
			children: /* @__PURE__ */ G(fi, {
				draft: e,
				name: "net_g",
				set: t,
				inputMode: "numeric",
				placeholder: "1000",
				"aria-label": "Вес нетто, г"
			})
		})
	] });
}
// src/stock/LinePicker.jsx
var mi = 30, hi = null, gi = /* @__PURE__ */ new Map();
async function _i(e) {
	return hi ||= (await e("lines"))?.lines || [], hi;
}
async function vi(e, t) {
	return gi.has(t) || gi.set(t, await e("line", { id: t })), gi.get(t);
}
function yi({ kb: e, set: t, name: n, title: r, ...i }) {
	return /* @__PURE__ */ G("div", {
		class: "bt-group",
		role: "group",
		"aria-label": r,
		children: [/* @__PURE__ */ G("span", {
			class: "bt-field-label",
			children: r
		}), /* @__PURE__ */ G("input", {
			class: "bt-input",
			"aria-label": r,
			value: e[n] ?? "",
			onInput: (e) => t({ [n]: e.currentTarget.value }),
			...i
		})]
	});
}
function bi({ view: e, onPick: t, onClose: n }) {
	let [r, i] = F(hi), [a, o] = F(null), [s, c] = F("");
	async function l() {
		o(null);
		try {
			i(await _i(e));
		} catch (e) {
			o(String(e));
		}
	}
	if (I(() => {
		r || l();
	}, []), a) return /* @__PURE__ */ G(C, { children: [/* @__PURE__ */ G("p", {
		class: "bt-error",
		children: a
	}), /* @__PURE__ */ G(Y, {
		kind: "plain",
		onClick: l,
		children: "Повторить"
	})] });
	if (!r) return /* @__PURE__ */ G("p", {
		class: "bt-note",
		children: "Загружаю линейки…"
	});
	let u = Qr(r, s);
	return /* @__PURE__ */ G("div", {
		class: "bt-picker",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ G("input", {
					type: "search",
					class: "bt-input",
					placeholder: "Бренд, материал, название",
					"aria-label": "Поиск линейки",
					value: s,
					autoFocus: !0,
					onInput: (e) => c(e.currentTarget.value)
				}), /* @__PURE__ */ G(Y, {
					kind: "plain",
					onClick: n,
					children: "Отмена"
				})]
			}),
			u.slice(0, mi).map((e) => /* @__PURE__ */ G("button", {
				type: "button",
				class: "bt-row",
				onClick: () => t(e.id),
				children: /* @__PURE__ */ G("span", {
					class: "bt-row-text",
					children: [/* @__PURE__ */ G("span", { children: e.title }), /* @__PURE__ */ G("span", {
						class: "bt-sub",
						children: [
							e.material,
							" · ",
							e.id
						]
					})]
				})
			}, e.id)),
			u.length > mi ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: [
					"Ещё ",
					u.length - mi,
					", уточни поиск."
				]
			}) : null,
			u.length ? null : /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: "Ничего не нашлось."
			})
		]
	});
}
function xi({ kb: e, set: t, card: n, view: r, busy: i = !1 }) {
	let a = n.spool, [o, s] = F(!1), [c, l] = F(null), [u, d] = F(null), f = e.line_id && e.line_id === a.line_id, p = f && !n.line;
	I(() => {
		if (d(null), !e.line_id || f) {
			l(f ? n.line : null);
			let r = ri(n.line).map((e) => e.value);
			f && n.line && e.spool_kind && !r.includes(e.spool_kind) && t({ spool_kind: a.spool_kind || "" });
			return;
		}
		let i = !0;
		return vi(r, e.line_id).then((n) => {
			if (!i) return;
			l(n);
			let r = ri(n).map((e) => e.value);
			r.includes(e.spool_kind) || t({ spool_kind: r.length === 1 ? r[0] : "" });
		}, (e) => i && d(String(e))), () => {
			i = !1;
		};
	}, [e.line_id, n]);
	let m = e.line_id ? p ? `линейка ${e.line_id} не найдена` : (c && c.id === e.line_id ? [c.brand, c.name].filter(Boolean).join(" ") : null) || Qr(hi, "").find((t) => t.id === e.line_id)?.title || e.line_id : "без линейки", h = ri(c && c.id === e.line_id ? c : null), g = a.low_stock_default == null ? "" : `${Math.round(a.low_stock_default)}`;
	return /* @__PURE__ */ G("fieldset", {
		class: "bt-section bt-fieldset",
		disabled: i,
		"aria-label": "Линейка",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-group",
				role: "group",
				"aria-label": "Линейка",
				children: [
					/* @__PURE__ */ G("span", {
						class: "bt-field-label",
						children: "Линейка"
					}),
					/* @__PURE__ */ G("div", {
						class: "bt-line",
						children: [
							/* @__PURE__ */ G("span", {
								class: p ? "bt-line-name bt-note-warn" : "bt-line-name",
								children: m
							}),
							e.line_id ? /* @__PURE__ */ G(Y, {
								kind: "plain",
								onClick: () => t({
									line_id: "",
									spool_kind: ""
								}),
								children: "Отвязать"
							}) : null,
							o ? null : /* @__PURE__ */ G(Y, {
								kind: "plain",
								onClick: () => s(!0),
								children: e.line_id ? "Сменить" : "Выбрать"
							})
						]
					}),
					u ? /* @__PURE__ */ G("p", {
						class: "bt-error",
						children: u
					}) : null
				]
			}),
			o ? /* @__PURE__ */ G(bi, {
				view: r,
				onClose: () => s(!1),
				onPick: (n) => {
					s(!1), n !== e.line_id && t({ line_id: n });
				}
			}) : null,
			e.line_id && !p ? /* @__PURE__ */ G("div", {
				class: "bt-group",
				role: "group",
				"aria-label": "Тип катушки",
				children: [/* @__PURE__ */ G("span", {
					class: "bt-field-label",
					children: "Тип катушки"
				}), /* @__PURE__ */ G("select", {
					class: "bt-input",
					"aria-label": "Тип катушки",
					value: e.spool_kind,
					onChange: (e) => t({ spool_kind: e.currentTarget.value }),
					children: [
						/* @__PURE__ */ G("option", {
							value: "",
							children: "не указан"
						}),
						e.spool_kind && !h.some((t) => t.value === e.spool_kind) ? /* @__PURE__ */ G("option", {
							value: e.spool_kind,
							children: e.spool_kind
						}) : null,
						h.map((e) => /* @__PURE__ */ G("option", {
							value: e.value,
							children: e.label
						}, e.value))
					]
				})]
			}) : null,
			/* @__PURE__ */ G("p", {
				class: "bt-note",
				children: ai(a)
			}),
			/* @__PURE__ */ G(yi, {
				kb: e,
				set: t,
				name: "batch",
				title: "Партия",
				maxLength: 40
			}),
			/* @__PURE__ */ G(yi, {
				kb: e,
				set: t,
				name: "colour_slug",
				title: "Цвет в базе",
				placeholder: "например jet-black",
				maxLength: 40,
				autocapitalize: "off",
				spellcheck: !1
			}),
			/* @__PURE__ */ G(yi, {
				kb: e,
				set: t,
				name: "seller",
				title: "Продавец",
				maxLength: 60
			}),
			/* @__PURE__ */ G(yi, {
				kb: e,
				set: t,
				name: "bought_on",
				title: "Куплена",
				type: "date"
			}),
			/* @__PURE__ */ G(yi, {
				kb: e,
				set: t,
				name: "low_stock_g",
				title: "Порог «мало», г",
				inputMode: "numeric",
				placeholder: g ? `по умолчанию ${g}` : "0 выключает"
			})
		]
	});
}
// src/stock/LineSummary.jsx
function Si(e, t) {
	let n = globalThis.Telegram?.WebApp;
	n?.openLink && (e.preventDefault(), n.openLink(t));
}
function Ci({ line: e }) {
	let [t, n] = F(!1), r = ni(e);
	return r ? /* @__PURE__ */ G("section", {
		class: "bt-section",
		"aria-label": "Линейка в базе",
		children: [
			/* @__PURE__ */ G("span", {
				class: "bt-section-title",
				children: [r.title, r.unverified ? /* @__PURE__ */ G("span", {
					class: "bt-badge",
					children: r.unverified
				}) : null]
			}),
			r.facts.length ? /* @__PURE__ */ G(C, { children: [r.reference ? /* @__PURE__ */ G("span", {
				class: "bt-sub",
				children: r.reference
			}) : null, /* @__PURE__ */ G("dl", {
				class: "bt-kv",
				children: r.facts.map(([e, t]) => /* @__PURE__ */ G("div", {
					class: "bt-kv-row",
					children: [/* @__PURE__ */ G("dt", { children: e }), /* @__PURE__ */ G("dd", { children: t })]
				}, e))
			})] }) : null,
			r.more.length ? /* @__PURE__ */ G("dl", {
				class: "bt-kv",
				children: r.more.map(([e, t]) => /* @__PURE__ */ G("div", {
					class: "bt-kv-row",
					children: [/* @__PURE__ */ G("dt", { children: e }), /* @__PURE__ */ G("dd", { children: t })]
				}, e))
			}) : null,
			r.tips.length ? /* @__PURE__ */ G("ul", {
				class: "bt-tips",
				children: r.tips.map((e) => /* @__PURE__ */ G("li", { children: e }, e))
			}) : null,
			r.sources.length ? /* @__PURE__ */ G("div", {
				class: "bt-sources",
				children: [/* @__PURE__ */ G("button", {
					type: "button",
					class: "bt-link",
					"aria-expanded": t,
					onClick: () => n(!t),
					children: [
						"Источники (",
						r.sources.length,
						") ",
						t ? "▾" : "▸"
					]
				}), t && r.sources.map((e) => e.href ? /* @__PURE__ */ G("a", {
					class: "bt-source",
					href: e.href,
					target: "_blank",
					rel: "noopener noreferrer",
					onClick: (t) => Si(t, e.href),
					children: e.text
				}, e.text) : /* @__PURE__ */ G("span", {
					class: "bt-source",
					children: e.text
				}, e.text))]
			}) : null
		]
	}) : null;
}
// src/stock/PrintAs.jsx
function wi({ card: e }) {
	let t = Zr(e);
	return /* @__PURE__ */ G("section", {
		class: "bt-section",
		"aria-label": "Печатать будет так",
		children: [
			/* @__PURE__ */ G("span", {
				class: "bt-section-title",
				children: "Печатать будет так"
			}),
			t.preset ? /* @__PURE__ */ G("b", {
				class: "bt-preset",
				children: t.preset
			}) : null,
			t.lead ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: t.lead
			}) : null,
			t.rows.length ? /* @__PURE__ */ G("dl", {
				class: "bt-kv",
				children: t.rows.map((e) => /* @__PURE__ */ G("div", {
					class: "bt-kv-row",
					children: [/* @__PURE__ */ G("dt", { children: e.label }), /* @__PURE__ */ G("dd", { children: [e.value ? /* @__PURE__ */ G("span", {
						class: W(e.calibrated && "bt-calibrated"),
						children: e.value
					}) : null, /* @__PURE__ */ G("span", {
						class: "bt-sub",
						children: e.value ? ` · ${e.source}` : e.source
					})] })]
				}, e.key))
			}) : null,
			t.notes.map((e) => /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: e
			}, e))
		]
	});
}
// src/stock/Weighings.jsx
function Ti({ weighings: e }) {
	let t = oi(e);
	return /* @__PURE__ */ G("section", {
		class: "bt-section",
		"aria-label": "Взвешивания",
		children: [/* @__PURE__ */ G("span", {
			class: "bt-section-title",
			children: "Взвешивания"
		}), t.length ? /* @__PURE__ */ G("dl", {
			class: "bt-kv",
			children: t.map((e) => /* @__PURE__ */ G("div", {
				class: "bt-kv-row",
				children: [/* @__PURE__ */ G("dt", { children: e.date }), /* @__PURE__ */ G("dd", { children: [/* @__PURE__ */ G("span", {
					class: "bt-nowrap",
					children: ["осталось ", e.left]
				}), e.drift ? /* @__PURE__ */ G("span", {
					class: "bt-sub",
					children: [" · ", /* @__PURE__ */ G("span", {
						class: "bt-nowrap",
						children: ["расхождение ", e.drift]
					})]
				}) : null] })]
			}, e.at || e.date))
		}) : /* @__PURE__ */ G("p", {
			class: "bt-note",
			children: "ещё не взвешивали"
		})]
	});
}
// src/stock/Card.jsx
var Ei = 4e3;
function Di({ spool: e, run: t, onWeighed: n }) {
	let [r, i] = F(""), [a, o] = F(null), [s, c] = F(!1), l = Pr(e);
	async function u() {
		if (s) return;
		let i = Lr(r);
		if (i == null) {
			o({
				line: "Введи вес с катушкой в граммах.",
				warn: !1
			});
			return;
		}
		c(!0);
		let a;
		try {
			a = await t("weigh", {
				id: String(e.id),
				gross_g: String(i)
			});
		} finally {
			c(!1);
		}
		let l = Fr(a);
		l ? (o(l), n(Ir(a, e), a)) : a?.error && o({
			line: a.error,
			warn: !0
		});
	}
	let d = a || l;
	return /* @__PURE__ */ G("div", {
		class: "bt-group",
		role: "group",
		"aria-label": "Вес с катушкой, г",
		children: [
			/* @__PURE__ */ G("span", {
				class: "bt-field-label",
				children: "Вес с катушкой, г"
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ G("input", {
					class: "bt-input",
					inputMode: "decimal",
					placeholder: "0",
					"aria-label": "Вес с катушкой, г",
					value: r,
					disabled: l.disabled,
					onInput: (e) => i(e.currentTarget.value)
				}), /* @__PURE__ */ G(Y, {
					kind: "plain",
					disabled: l.disabled || s,
					onClick: u,
					children: "Взвесить"
				})]
			}),
			d.line ? /* @__PURE__ */ G("p", {
				class: W("bt-note", d.warn && "bt-note-warn"),
				children: d.line
			}) : null
		]
	});
}
function Oi({ spool: e, inv: t, symbol: n, run: r, view: i, onDone: a }) {
	let [o, s] = F(() => jr(e)), [c, l] = F(e), [u, d] = F(null), [f, p] = F(null), [m, h] = F(null), [g, _] = F(!1), [v, y] = F(!1), b = (e) => s((t) => ({
		...t,
		...e
	})), x = (e) => h((t) => ({
		...t,
		...e
	}));
	function S(e, t) {
		return Vr(e) ? (d(e), p(null), t && h(ci(e.spool)), !0) : !1;
	}
	async function w() {
		p(null);
		try {
			S(await i("spool", { id: e.id }), !0) || p("Карточка не прочиталась.");
		} catch (e) {
			p(String(e));
		}
	}
	I(() => {
		w();
	}, []), I(() => {
		if (!g) return;
		let e = setTimeout(() => _(!1), Ei);
		return () => clearTimeout(e);
	}, [g]);
	async function T(e, t = !1) {
		if (v) return;
		y(!0);
		let n;
		try {
			n = await r("spool", e);
		} finally {
			y(!1);
		}
		if (!n?.text || n.error) return;
		let i = n.data?.spool;
		t && S(i, !0) ? (l(i.spool), s(jr(i.spool))) : a();
	}
	function E() {
		let e = li(m, Vr(u)), t = {
			...Nr(o, c),
			...e
		};
		return Object.keys(t).length === 1 ? a() : T(t, Object.keys(e).length > 0);
	}
	function D() {
		return g ? (_(!1), T({
			id: String(e.id),
			active: "0"
		})) : _(!0);
	}
	let O = e.active !== !1, k = Vr(u) || e;
	return /* @__PURE__ */ G(br, {
		class: "bt-stock",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-card-head",
				children: [
					/* @__PURE__ */ G("span", {
						class: "bt-swatch",
						style: /^#[0-9a-fA-F]{6}$/.test(k.color_hex || "") ? { background: k.color_hex } : null
					}),
					/* @__PURE__ */ G("span", {
						class: "bt-title",
						children: ["Катушка №", e.id]
					}),
					/* @__PURE__ */ G(di, {
						badges: k.badges,
						lastDriedOn: k.last_dried_on
					})
				]
			}),
			u && m ? /* @__PURE__ */ G(C, { children: [
				/* @__PURE__ */ G(xi, {
					kb: m,
					set: x,
					card: u,
					view: i,
					busy: v
				}),
				/* @__PURE__ */ G(wi, { card: u }),
				/* @__PURE__ */ G(Ci, { line: u.line }),
				/* @__PURE__ */ G(Ti, { weighings: u.weighings })
			] }) : f ? /* @__PURE__ */ G("div", {
				class: "bt-group",
				children: [/* @__PURE__ */ G("p", {
					class: "bt-error",
					children: f
				}), /* @__PURE__ */ G(Y, {
					kind: "plain",
					onClick: w,
					children: "Повторить"
				})]
			}) : /* @__PURE__ */ G("p", {
				class: "bt-stock-loading",
				children: "Загружаю карточку…"
			}),
			O ? /* @__PURE__ */ G(Di, {
				spool: e,
				run: r,
				onWeighed: (e, t) => {
					l(e), b({ remaining_g: jr(e).remaining_g }), S(t?.data?.spool, !1);
				}
			}) : null,
			/* @__PURE__ */ G("fieldset", {
				class: "bt-fieldset bt-stock",
				disabled: v,
				"aria-label": "Катушка",
				children: /* @__PURE__ */ G(pi, {
					draft: o,
					set: b,
					materials: t?.materials,
					existing: !0,
					symbol: n
				})
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-actions",
				children: [/* @__PURE__ */ G(Y, {
					disabled: v,
					onClick: E,
					children: "Сохранить"
				}), O ? /* @__PURE__ */ G(Y, {
					kind: "danger",
					disabled: v,
					onClick: D,
					children: g ? Rr(e) : "Убрать со склада"
				}) : /* @__PURE__ */ G(Y, {
					kind: "plain",
					disabled: v,
					onClick: () => T({
						id: String(e.id),
						active: "1"
					}),
					children: "Вернуть на склад"
				})]
			})
		]
	});
}
// src/ui/Chip.jsx
function ki({ on: e = !1, class: t, children: n, ...r }) {
	return /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-chip", e && "bt-chip-on", t),
		"aria-pressed": String(e),
		...r,
		children: n
	});
}
// src/stock/List.jsx
function Ai({ row: e, onOpen: t }) {
	return /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-row", !e.active && "bt-row-retired"),
		onClick: () => t(e.id),
		children: [/* @__PURE__ */ G("span", {
			class: "bt-swatch",
			style: e.color ? { background: e.color } : null
		}), /* @__PURE__ */ G("span", {
			class: "bt-row-text",
			children: [
				/* @__PURE__ */ G("span", { children: [
					/* @__PURE__ */ G("b", { children: e.number }),
					" ",
					e.title,
					e.brand ? /* @__PURE__ */ G("span", {
						class: "bt-sub",
						children: [" · ", e.brand]
					}) : null
				] }),
				/* @__PURE__ */ G("span", {
					class: "bt-bar",
					children: /* @__PURE__ */ G("span", {
						class: "bt-bar-fill",
						style: { width: `${e.pct}%` }
					})
				}),
				/* @__PURE__ */ G("span", {
					class: "bt-sub",
					children: [
						e.left,
						" · ",
						e.active ? e.slot : "убрана"
					]
				}),
				/* @__PURE__ */ G(di, {
					badges: e.raw.badges,
					lastDriedOn: e.raw.last_dried_on
				})
			]
		})]
	});
}
function ji({ inv: e, all: t, query: n, material: r, onQuery: i, onMaterial: a, onToggle: o, onOpen: s, onNew: c }) {
	let l = e?.spools || [], u = Dr(l, n, t ? "" : r, { retired: t }), d = t ? [] : Or(l), f = n || r && !t ? "Ничего не нашлось." : t ? "Убранных катушек нет." : "Катушек пока нет. Добавь первую.";
	return /* @__PURE__ */ G(C, { children: [
		t ? /* @__PURE__ */ G(C, { children: [/* @__PURE__ */ G("button", {
			type: "button",
			class: "bt-link",
			onClick: o,
			children: "‹ Склад"
		}), /* @__PURE__ */ G("span", {
			class: "bt-section-title",
			children: "Убранные"
		})] }) : /* @__PURE__ */ G(Y, {
			onClick: c,
			children: "+ Новая катушка"
		}),
		/* @__PURE__ */ G("input", {
			type: "search",
			class: "bt-input",
			placeholder: "Поиск: №, бренд, цвет",
			"aria-label": "Поиск катушки",
			value: n,
			onInput: (e) => i(e.currentTarget.value)
		}),
		d.length > 1 ? /* @__PURE__ */ G("div", {
			class: "bt-chips",
			children: [/* @__PURE__ */ G(ki, {
				on: r === "",
				onClick: () => a(""),
				children: "Все"
			}), d.map((e) => /* @__PURE__ */ G(ki, {
				on: r === e,
				onClick: () => a(e),
				children: e
			}, e))]
		}) : null,
		u.length ? u.map((e) => /* @__PURE__ */ G(Ai, {
			row: e,
			onOpen: s
		}, e.id)) : /* @__PURE__ */ G("p", {
			class: "bt-note",
			children: f
		}),
		t ? null : /* @__PURE__ */ G("button", {
			type: "button",
			class: "bt-link",
			onClick: o,
			children: "Убранные ▸"
		})
	] });
}
// src/stock/NewSpool.jsx
function Mi({ inv: e, symbol: t, run: n, onDone: r }) {
	let [i, a] = F(() => Ar(e, kr(e))), [o, s] = F(null), [c, l] = F(!1), u = (e) => a((t) => ({
		...t,
		...e
	}));
	function d(t) {
		let n = Ar(e, t);
		u({
			material: t,
			brand: n.brand,
			price: n.price,
			net_g: n.net_g
		});
	}
	async function f() {
		if (c) return;
		l(!0);
		let e;
		try {
			e = await n("spool", Nr(i, null));
		} finally {
			l(!1);
		}
		if (!e?.text || e.error) return;
		let t = zr(e.text);
		t ? s(t) : r();
	}
	return o ? /* @__PURE__ */ G(br, {
		class: "bt-done",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-number",
				children: ["№", o]
			}),
			/* @__PURE__ */ G("p", { children: [
				"Напиши №",
				o,
				" на катушке."
			] }),
			/* @__PURE__ */ G(Y, {
				onClick: r,
				children: "Готово"
			})
		]
	}) : /* @__PURE__ */ G(br, {
		class: "bt-stock",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-title",
				children: "Новая катушка"
			}),
			/* @__PURE__ */ G(pi, {
				draft: i,
				set: u,
				materials: e?.materials,
				symbol: t,
				onMaterial: d
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-actions",
				children: /* @__PURE__ */ G(Y, {
					disabled: c,
					onClick: f,
					children: "Добавить"
				})
			})
		]
	});
}
// src/stock/Stock.jsx
function Ni({ api: e, host: t, toast: n, symbol: r }) {
	let [i, a] = F(null), [o, s] = F(!1), [c, l] = F(null), [u, d] = F(""), [f, p] = F(""), [m, h] = F(null), g = L(0), _ = L(null);
	async function v(t) {
		let n = ++g.current;
		try {
			let r = await e.view("spools", Br(t));
			if (n !== g.current) return;
			r && a(r), l(null);
		} catch (e) {
			n === g.current && l(String(e));
		}
	}
	I(() => {
		v(o);
	}, [o]);
	async function y(t, r) {
		let i;
		try {
			i = await e.request(t, r);
		} catch (e) {
			i = { error: `Не отправилось: ${ge(e?.message || e)}` };
		}
		return i?.error ? n(i.error) : i?.text && n(i.text), i?.data?.spools ? (g.current++, a(i.data.spools), l(null)) : i?.text && !i.error && v(o), i;
	}
	let b = () => h(null), x = m !== null;
	I(() => {
		if (x && (_.current?.scrollIntoView?.({ block: "start" }), t?.back)) return t.back(b), () => t.back(null);
	}, [x]);
	let S;
	if (!i) S = c ? /* @__PURE__ */ G(C, { children: [/* @__PURE__ */ G("p", {
		class: "bt-error",
		children: c
	}), /* @__PURE__ */ G(Y, {
		kind: "plain",
		onClick: () => v(o),
		children: "Повторить"
	})] }) : /* @__PURE__ */ G("p", {
		class: "bt-stock-loading",
		children: "Загружаю склад…"
	});
	else if (m === "new") S = /* @__PURE__ */ G(Mi, {
		inv: i,
		symbol: r,
		run: y,
		onDone: b
	});
	else if (x) {
		let t = (i.spools || []).find((e) => e.id === m);
		S = t ? /* @__PURE__ */ G(Oi, {
			spool: t,
			inv: i,
			symbol: r,
			run: y,
			view: e.view,
			onDone: b
		}, t.id) : /* @__PURE__ */ G("p", {
			class: "bt-note",
			children: "Катушки больше нет в списке."
		});
	} else S = /* @__PURE__ */ G(ji, {
		inv: i,
		all: o,
		query: u,
		material: f,
		onQuery: d,
		onMaterial: p,
		onToggle: () => s(!o),
		onOpen: h,
		onNew: () => h("new")
	});
	return /* @__PURE__ */ G("div", {
		class: "bt-stock",
		ref: _,
		children: [
			x && !t?.back ? /* @__PURE__ */ G("button", {
				type: "button",
				class: "bt-link",
				onClick: b,
				children: "‹ Назад"
			}) : null,
			i && c ? /* @__PURE__ */ G("p", {
				class: "bt-error",
				children: c
			}) : null,
			S
		]
	});
}
// src/ui/Segments.jsx
function Pi({ items: e, value: t, onChange: n, label: r }) {
	return /* @__PURE__ */ G("div", {
		class: "bt-segs",
		role: "tablist",
		"aria-label": r,
		children: e.map((e) => /* @__PURE__ */ G("button", {
			type: "button",
			role: "tab",
			"aria-selected": String(e.id === t),
			class: W("bt-seg", e.id === t && "bt-seg-on"),
			onClick: () => n(e.id),
			children: e.label
		}, e.id))
	});
}
// src/ui/Toast.jsx
function Fi({ text: e, onDone: t, ms: n = 2500 }) {
	return I(() => {
		if (!e) return;
		let r = setTimeout(() => t?.(), n);
		return () => clearTimeout(r);
	}, [e]), e ? /* @__PURE__ */ G("div", {
		class: "bt-toast",
		role: "status",
		children: e
	}) : null;
}
// src/shell.jsx
function Ii({ host: e, api: t, loadLegacy: n }) {
	let [r, i] = F(vr), [a, o] = F(null), [s, c] = F(""), [l, u] = F(null), [d, f] = F(null), [, p] = F(0), m = L(null), h = L(null), g = L(r), _ = L(null), v = L(/* @__PURE__ */ new Set()), y = Ne(() => /* @__PURE__ */ new Map(), []), b = (t) => e.toast ? e.toast(t) : c(t), x = () => p((e) => e + 1), S = Ne(() => Ge({
		request: t.request,
		toast: b,
		facts: () => ({
			preparing: Ri(_.current),
			confirmId: Ze(_.current)?.message_id ?? null
		}),
		changed: x
	}), []), C = Ne(() => bt({
		file: e.file,
		release: (t) => e.file?.release?.(t),
		changed: x
	}), []), w = Ne(() => pn((e) => t.request("thumbs", { names: e.join(",") })), []);
	function T(e) {
		g.current = e, f(null), i(e), yr(e), E(e);
	}
	function E(e) {
		Promise.resolve(h.current?.show(e)).catch(() => {});
	}
	let D = (e, t) => f({
		kind: e,
		id: t
	});
	I(() => t.onState((e) => {
		_.current = e, C.keep(yt(e)), o(e), e?.snapshot && w.ask(Qt(e)), Array.isArray(e?.models) && _t(e?.snapshot?.tasks, v.current).length && t.request("models", {});
	}), []), I(() => {
		let r = !0, i = {
			...e,
			request: t.request,
			onState: t.onState,
			view: t.view,
			toast: b
		};
		return n().then((e) => {
			r && (h.current = e.mountLegacy(m.current, i, g.current, {
				go: T,
				open: D
			}));
		}, (e) => {
			r && u(`Вкладка не загрузилась: ${e?.message || e}`);
		}), () => {
			r = !1;
		};
	}, []);
	let O = vt(null, a?.logo).logo, k = a?.down || null, ee = {
		api: t,
		host: e,
		actions: S,
		pictures: C,
		state: a,
		toast: b,
		go: T,
		open: D,
		page: y
	};
	return /* @__PURE__ */ G(U.Provider, {
		value: ee,
		children: /* @__PURE__ */ G("div", {
			class: "bt-shell",
			children: [
				/* @__PURE__ */ G("header", {
					class: "bt-header",
					children: [O ? /* @__PURE__ */ G(Li, {
						pictures: C,
						file: O
					}) : null, /* @__PURE__ */ G(Pi, {
						items: mr,
						value: r,
						onChange: T,
						label: "Разделы"
					})]
				}),
				k ? /* @__PURE__ */ G("p", {
					class: "bt-banner",
					role: "status",
					children: k
				}) : null,
				l ? /* @__PURE__ */ G("p", {
					class: "bt-error",
					children: l
				}) : null,
				d ? /* @__PURE__ */ G(On, {
					detail: d,
					onClose: () => f(null)
				}, `${d.kind}:${d.id}`) : null,
				!d && r === "printer" ? /* @__PURE__ */ G(dr, {}) : null,
				!d && r === "spools" ? /* @__PURE__ */ G(Ni, {
					api: t,
					host: e,
					toast: b,
					symbol: a?.snapshot?.currency?.symbol || ""
				}) : null,
				/* @__PURE__ */ G("div", {
					class: "bt-legacy",
					ref: m,
					hidden: !!d || r !== "models"
				}),
				/* @__PURE__ */ G(ot, {}),
				/* @__PURE__ */ G(Fi, {
					text: s,
					onDone: () => c("")
				})
			]
		})
	});
}
function Li({ pictures: e, file: t }) {
	let n = e.get(t.key);
	return n.status === "ready" ? /* @__PURE__ */ G("div", {
		class: "bt-logo",
		"aria-hidden": "true",
		children: /* @__PURE__ */ G("img", {
			src: n.url,
			alt: ""
		})
	}) : null;
}
function Ri(e) {
	let t = e?.snapshot?.preparing;
	return t && typeof t == "object" ? t : null;
}
// src/styles.css?inline
var zi = ".bambu-tab{color:var(--bt-text);--bt-r-xl:24px;--bt-r-lg:22px;--bt-r-md:18px;--bt-r-sm:14px;--bt-r-xs:11px;--bt-r-sheet:28px}.bambu-tab .bt-shell{flex-direction:column;gap:14px;display:flex}.bambu-tab .bt-header{align-items:center;gap:10px;display:flex}.bambu-tab .bt-header .bt-segs{flex:1;min-width:0}.bambu-tab .bt-logo{border-radius:var(--bt-r-sm);background:var(--bt-card);width:44px;height:44px;box-shadow:var(--bt-shadow);flex:none;justify-content:center;align-items:center;display:flex}.bambu-tab .bt-logo img{object-fit:contain;max-width:30px;max-height:37px;display:block}.bambu-tab .bt-error{color:var(--bt-danger);margin:0}.bambu-tab .bt-segs{border-radius:var(--bt-r-sm);background:var(--bt-track);grid-auto-columns:minmax(0,1fr);grid-auto-flow:column;gap:4px;padding:4px;display:grid}.bambu-tab .bt-seg,.bambu-tab .bt-chip,.bambu-tab .bt-button{appearance:none;box-sizing:border-box;border-radius:var(--bt-r-sm);min-height:44px;color:var(--bt-text);font:inherit;text-align:center;text-transform:none;letter-spacing:normal;box-shadow:none;cursor:pointer;background:0 0;border:1px solid #0000;margin:0;padding:0 14px}.bambu-tab .bt-seg{border-radius:var(--bt-r-xs);min-height:38px;color:var(--bt-hint);padding:0 6px;font-size:14px;font-weight:500}.bambu-tab .bt-seg-on{background:var(--bt-card);color:var(--bt-text);box-shadow:var(--bt-shadow);font-weight:600}.bambu-tab .bt-chip{border-color:var(--bt-line);border-radius:999px;min-height:36px;padding:0 12px}.bambu-tab .bt-chip-on{background:var(--bt-accent);border-color:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button{justify-content:center;align-items:center;min-height:48px;font-size:15px;font-weight:600;display:inline-flex}.bambu-tab .bt-button-primary{background:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button-plain{background:var(--bt-tile);color:var(--bt-accent-ink)}.bambu-tab .bt-button-danger{background:var(--bt-danger-bg);color:var(--bt-danger)}.bambu-tab .bt-seg:disabled,.bambu-tab .bt-chip:disabled,.bambu-tab .bt-button:disabled{opacity:.5;cursor:default}.bambu-tab .bt-button-primary:disabled{background:var(--bt-tile);color:var(--bt-hint);opacity:1}.bambu-tab .bt-compact{min-height:40px;padding:0 14px}.bambu-tab .bt-card{border-radius:var(--bt-r-xl);background:var(--bt-card);color:var(--bt-text);box-shadow:var(--bt-shadow);padding:14px 16px}.bambu-tab .bt-field{flex-direction:column;gap:4px;display:flex}.bambu-tab .bt-field-label,.bambu-tab .bt-field-hint{color:var(--bt-hint);font-size:13px}.bambu-tab .bt-input{appearance:none;box-sizing:border-box;border:1px solid var(--bt-line);background:var(--bt-field);width:100%;min-height:44px;color:var(--bt-text);font:inherit;box-shadow:none;border-radius:12px;margin:0;padding:0 12px}.bambu-tab select.bt-input{appearance:auto}.bambu-tab .bt-input:focus{outline:2px solid var(--bt-accent);outline-offset:-1px}.bambu-tab .bt-sheet-back{z-index:20;background:#00000059;background:var(--bt-scrim);align-items:flex-end;display:flex;position:fixed;inset:0}.bambu-tab .bt-sheet{box-sizing:border-box;width:100%;max-height:88vh;padding:10px 20px calc(28px + var(--tg-safe-area-inset-bottom,env(safe-area-inset-bottom,0px)));border-radius:var(--bt-r-sheet) var(--bt-r-sheet) 0 0;background:var(--bt-card);color:var(--bt-text);box-shadow:var(--bt-sheet-shadow);overflow-y:auto}.bambu-tab .bt-handle{background:var(--bt-line);border-radius:999px;width:40px;height:5px;margin:0 auto 6px}.bambu-tab .bt-sheet-head{grid-template-columns:44px 1fr 44px;align-items:center;margin-bottom:8px;display:grid}.bambu-tab .bt-sheet-title{text-align:center;font-size:16px;font-weight:600}.bambu-tab .bt-close{appearance:none;background:var(--bt-tile);width:44px;height:44px;color:var(--bt-hint);box-shadow:none;cursor:pointer;border:0;border-radius:50%;justify-content:center;align-items:center;margin:0;padding:0;display:inline-flex}.bambu-tab .bt-toast{z-index:30;border-radius:var(--bt-r-sm);background:var(--bt-text);color:var(--bt-card);text-align:center;padding:12px 16px;position:fixed;bottom:16px;left:16px;right:16px}.bambu-tab .bt-banner{border-radius:var(--bt-r-md);background:var(--bt-danger-bg);color:var(--bt-danger);margin:0;padding:12px 16px;font-size:14px;font-weight:600}.bambu-tab .bt-stock{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-stock-loading{color:var(--bt-hint);margin:0}.bambu-tab .bt-link{appearance:none;min-height:44px;color:var(--bt-accent);font:inherit;text-align:left;box-shadow:none;cursor:pointer;background:0 0;border:0;align-self:flex-start;margin:0;padding:0}.bambu-tab .bt-chips{flex-wrap:wrap;gap:6px;display:flex}.bambu-tab .bt-row{appearance:none;box-sizing:border-box;background:var(--bt-card);width:100%;min-height:44px;color:var(--bt-text);font:inherit;text-align:left;box-shadow:none;cursor:pointer;border:0;border-radius:12px;align-items:center;gap:10px;margin:0;padding:8px 10px;display:flex}.bambu-tab .bt-row-retired{opacity:.6}.bambu-tab .bt-row-text{overflow-wrap:anywhere;flex-direction:column;flex:1;gap:4px;min-width:0;display:flex}.bambu-tab .bt-sub{color:var(--bt-hint);font-size:.875em}.bambu-tab .bt-swatch{width:22px;height:22px;box-shadow:inset 0 0 0 1px var(--bt-hint);border-radius:50%;flex:none}.bambu-tab .bt-title{font-weight:600}.bambu-tab .bt-group{flex-direction:column;gap:4px;display:flex}.bambu-tab .bt-line{align-items:center;gap:8px;display:flex}.bambu-tab .bt-line>.bt-input{flex:1;min-width:0}.bambu-tab .bt-line>.bt-button{flex:none}.bambu-tab .bt-palette{grid-template-columns:repeat(8,1fr);gap:6px;display:grid}.bambu-tab .bt-pick{appearance:none;min-height:44px;box-shadow:inset 0 0 0 1px var(--bt-hint);cursor:pointer;border:0;border-radius:10px;margin:0;padding:0}.bambu-tab .bt-pick-on{box-shadow:0 0 0 3px var(--bt-card), 0 0 0 5px var(--bt-accent)}.bambu-tab .bt-color{appearance:none;box-sizing:border-box;border:1px solid var(--bt-hint);background:var(--bt-field);border-radius:8px;flex:none;width:52px;min-height:44px;margin:0;padding:2px}.bambu-tab .bt-note{color:var(--bt-hint);margin:0}.bambu-tab .bt-note-warn{color:var(--bt-danger)}.bambu-tab .bt-actions{flex-wrap:wrap;gap:8px;display:flex}.bambu-tab .bt-done{text-align:center;flex-direction:column;align-items:center;gap:8px;display:flex}.bambu-tab .bt-done p{margin:0}.bambu-tab .bt-number{font-size:48px;font-weight:700}.bambu-tab .bt-badges{flex-wrap:wrap;gap:4px;display:flex}.bambu-tab .bt-badge{border:1px solid var(--bt-hint);color:var(--bt-hint);white-space:nowrap;border-radius:10px;padding:1px 8px;font-size:12px;font-weight:400;line-height:16px;display:inline-block}.bambu-tab .bt-badge-warn{border-color:var(--bt-danger);color:var(--bt-danger)}.bambu-tab .bt-card-head{flex-wrap:wrap;align-items:center;gap:6px 10px;display:flex}.bambu-tab .bt-section{border-top:1px solid var(--bt-line);flex-direction:column;gap:6px;padding-top:10px;display:flex}.bambu-tab .bt-fieldset{border:0;min-width:0;margin:0;padding:0}.bambu-tab .bt-fieldset.bt-section{border-top:1px solid var(--bt-line);padding-top:10px}.bambu-tab .bt-fieldset:disabled{opacity:.6}.bambu-tab .bt-section-title{flex-wrap:wrap;align-items:center;gap:8px;font-weight:600;display:flex}.bambu-tab .bt-preset{overflow-wrap:anywhere}.bambu-tab .bt-kv{grid-template-columns:max-content minmax(0,1fr);gap:4px 12px;margin:0;display:grid}.bambu-tab .bt-kv-row{display:contents}.bambu-tab .bt-kv dt{color:var(--bt-hint)}.bambu-tab .bt-kv dd{overflow-wrap:anywhere;margin:0}.bambu-tab .bt-calibrated{font-weight:600}.bambu-tab .bt-nowrap{white-space:nowrap}.bambu-tab .bt-tips{margin:0;padding-left:20px}.bambu-tab .bt-sources{flex-wrap:wrap;gap:4px 10px;display:flex}.bambu-tab .bt-source{overflow-wrap:anywhere}.bambu-tab a.bt-source{color:var(--bt-accent)}.bambu-tab .bt-line-name{overflow-wrap:anywhere;flex:1;min-width:0}.bambu-tab .bt-picker{flex-direction:column;gap:6px;max-height:60vh;display:flex;overflow-y:auto}.bambu-tab .bt-picker .bt-row{background:var(--bt-tile)}.bambu-tab .bt-icon{vertical-align:-.2em;background:currentColor;flex:none;width:1.1em;height:1.1em;margin-right:6px;display:inline-block}.bambu-tab .bt-icon-button{flex:none;justify-content:center;align-items:center;width:44px;padding:0;display:inline-flex}.bambu-tab .bt-icon-button .bt-icon{width:20px;height:20px;margin:0}.bambu-tab .bt-armed{background:var(--bt-danger-bg);color:var(--bt-danger)}.bambu-tab .bt-pre{white-space:pre-wrap;overflow-wrap:anywhere}.bambu-tab .bt-placeholder{background:var(--bt-tile);color:var(--bt-hint);justify-content:center;align-items:center;display:flex}.bambu-tab .bt-placeholder .bt-icon{width:24px;height:24px;margin:0}.bambu-tab .bt-thumb{border-radius:var(--bt-r-sm);background:var(--bt-tile);flex:none;width:56px;height:56px;margin:0;overflow:hidden}.bambu-tab .bt-thumb img{object-fit:cover;width:100%;height:100%;display:block}.bambu-tab .bt-thumb figcaption{display:none}.bambu-tab .bt-thumb-64{width:64px;height:64px}.bambu-tab .bt-picture{margin:0}.bambu-tab .bt-picture img{border-radius:var(--bt-r-sm);width:100%;display:block}.bambu-tab .bt-picture figcaption{margin-top:4px}.bambu-tab .bt-swatch-square{border-radius:6px}.bambu-tab .bt-hist{overflow-wrap:anywhere;flex-wrap:wrap;align-items:baseline;gap:4px 8px;padding:8px 0;display:flex}.bambu-tab .bt-hist+.bt-hist{border-top:1px solid var(--bt-line)}.bambu-tab .bt-small{color:var(--bt-hint);font-size:12px}.bambu-tab .bt-dim{opacity:.55}.bambu-tab .bt-confirm-room{flex:none}.bambu-tab .bt-confirm{z-index:25;box-sizing:border-box;max-height:80vh;padding:10px 20px calc(20px + var(--tg-safe-area-inset-bottom,env(safe-area-inset-bottom,0px)));border-radius:var(--bt-r-sheet) var(--bt-r-sheet) 0 0;background:var(--bt-card);color:var(--bt-text);box-shadow:var(--bt-sheet-shadow);flex-direction:column;gap:12px;display:flex;position:fixed;bottom:0;left:0;right:0;overflow-y:auto}.bambu-tab .bt-confirm .bt-handle{margin-bottom:0}.bambu-tab .bt-confirm-head{align-items:center;gap:12px;display:flex}.bambu-tab .bt-confirm-title{font-size:20px;font-weight:700;line-height:1.2}.bambu-tab .bt-confirm-frame{border-radius:var(--bt-r-md);background:radial-gradient(120% 90% at 50% 20%, var(--bt-stage-in) 0%, var(--bt-stage-out) 75%);justify-content:center;align-items:center;height:170px;display:flex;position:relative;overflow:hidden}.bambu-tab .bt-confirm-frame img{object-fit:cover;width:100%;height:100%;display:block}.bambu-tab .bt-frame-chip{bottom:10px;left:10px}.bambu-tab .bt-checks{flex-direction:column;display:flex}.bambu-tab .bt-check{overflow-wrap:anywhere;align-items:center;gap:12px;min-height:44px;padding:8px 0;font-size:15px;display:flex}.bambu-tab .bt-check+.bt-check{border-top:1px solid var(--bt-line)}.bambu-tab .bt-check-warn{color:var(--bt-warn)}.bambu-tab .bt-dot-28{background:var(--bt-tile);width:28px;height:28px;box-shadow:inset 0 0 0 1px var(--bt-line);border-radius:50%;flex:none}.bambu-tab .bt-check-icon{width:28px;height:28px;color:var(--bt-hint);flex:none;justify-content:center;align-items:center;display:inline-flex}.bambu-tab .bt-check-icon .bt-icon{margin:0}.bambu-tab .bt-confirm-actions{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;display:grid}.bambu-tab .bt-confirm-actions .bt-button{min-height:52px}.bambu-tab .bt-confirm-actions .bt-button:only-child{grid-column:1/-1}.bambu-tab .bt-confirm-foot{color:var(--bt-hint);text-align:center;font-size:12px}.bambu-tab .bt-printer{flex-direction:column;gap:14px;display:flex}.bambu-tab .bt-skeleton{opacity:.6;min-height:120px}.bambu-tab .bt-skeleton-row{border-radius:var(--bt-r-sm);background:var(--bt-track);opacity:.6;min-height:44px}.bambu-tab .bt-bar{background:var(--bt-track);border-radius:999px;height:6px;overflow:hidden}.bambu-tab .bt-bar-fill{background:var(--bt-accent);border-radius:999px;height:100%;display:block}.bambu-tab .bt-status{padding:0;overflow:hidden}.bambu-tab .bt-stage{background:radial-gradient(120% 90% at 50% 20%, var(--bt-stage-in) 0%, var(--bt-stage-out) 75%);justify-content:center;align-items:center;height:220px;display:flex;position:relative;overflow:hidden}.bambu-tab .bt-stage-frame{appearance:none;box-shadow:none;cursor:pointer;background:0 0;border:0;margin:0;padding:0;position:absolute;inset:0}.bambu-tab .bt-stage-frame img{object-fit:cover;width:100%;height:100%;display:block}.bambu-tab .bt-stage-frame:disabled{cursor:default}.bambu-tab .bt-stage-note{color:var(--bt-hint);text-align:center;font-size:12px;position:absolute;bottom:12px;left:0;right:0}.bambu-tab .bt-plate{perspective:420px}.bambu-tab .bt-plate-top{background-color:var(--bt-plate);width:150px;height:150px;box-shadow:0 0 0 1px var(--bt-line);background-image:linear-gradient(var(--bt-grid) 1px, transparent 1px), linear-gradient(90deg, var(--bt-grid) 1px, transparent 1px);background-size:15px 15px;border-radius:10px;transform:rotateX(58deg)rotate(45deg)}.bambu-tab .bt-plate-small .bt-plate-top{width:110px;height:110px}.bambu-tab .bt-chip-over{background:var(--bt-chip);color:var(--bt-text);box-shadow:var(--bt-shadow);border-radius:999px;align-items:baseline;gap:3px;padding:6px 10px;font-size:13px;display:inline-flex;position:absolute}.bambu-tab .bt-chip-over .bt-icon{width:14px;height:14px;color:var(--bt-hint);align-self:center;margin:0 3px 0 0}.bambu-tab .bt-chip-over b{font-weight:600}.bambu-tab .bt-chip-over small{color:var(--bt-hint);font-size:11px}.bambu-tab .bt-chip-nozzle{top:12px;left:12px}.bambu-tab .bt-chip-bed{bottom:12px;right:12px}.bambu-tab .bt-stage-cam{appearance:none;background:var(--bt-chip);width:44px;height:44px;color:var(--bt-text);box-shadow:var(--bt-shadow);cursor:pointer;border:0;border-radius:50%;justify-content:center;align-items:center;margin:0;padding:0;display:inline-flex;position:absolute;top:10px;right:10px}.bambu-tab .bt-stage-cam .bt-icon{width:20px;height:20px;margin:0}.bambu-tab .bt-stage-cam.bt-on{background:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-stage-cam:disabled{opacity:.5;cursor:default}.bambu-tab .bt-task{align-items:flex-start;gap:12px;padding:14px 16px;display:flex}.bambu-tab .bt-task-text{overflow-wrap:anywhere;flex-direction:column;flex:1;gap:6px;min-width:0;display:flex}.bambu-tab .bt-task-title{color:var(--bt-hint);font-size:14px}.bambu-tab .bt-task-line{justify-content:space-between;align-items:baseline;gap:8px;display:flex}.bambu-tab .bt-percent{font-size:24px;font-weight:700;line-height:1}.bambu-tab .bt-percent small{margin-left:1px;font-size:13px;font-weight:500}.bambu-tab .bt-left{color:var(--bt-accent-ink);font-size:13px;font-weight:600}.bambu-tab .bt-word{font-size:20px;font-weight:700;line-height:1.2}.bambu-tab .bt-word-small{font-size:13px;font-weight:600}.bambu-tab .bt-codes{overflow-wrap:anywhere}.bambu-tab .bt-tone-error .bt-word,.bambu-tab .bt-tone-down .bt-word{color:var(--bt-danger)}.bambu-tab .bt-tone-pause .bt-word,.bambu-tab .bt-tone-pause .bt-word-small{color:var(--bt-warn)}.bambu-tab .bt-status .bt-actions{gap:8px;padding:0 16px 16px;display:grid}.bambu-tab .bt-status .bt-actions .bt-button{min-width:0;padding:0 10px}.bambu-tab .bt-stop{width:auto}.bambu-tab .bt-stats{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;display:grid}.bambu-tab .bt-stat{border-radius:var(--bt-r-md);background:var(--bt-card);box-shadow:var(--bt-shadow);flex-direction:column;gap:4px;padding:12px 14px;display:flex}.bambu-tab .bt-stat-label{color:var(--bt-hint);font-size:13px}.bambu-tab .bt-stat-value{font-size:20px;font-weight:600;line-height:1.2}.bambu-tab .bt-stat-value small{color:var(--bt-hint);margin-left:2px;font-size:13px;font-weight:500}.bambu-tab .bt-stat-none{color:var(--bt-hint);font-size:13px;line-height:24px}.bambu-tab .bt-strip{border-radius:var(--bt-r-lg);flex-direction:column;gap:8px;padding:12px 16px;display:flex}.bambu-tab .bt-strip-row{justify-content:space-between;align-items:baseline;gap:8px;display:flex}.bambu-tab .bt-strip-title{overflow-wrap:anywhere;min-width:0;font-size:15px;font-weight:600}.bambu-tab .bt-strip-right{color:var(--bt-accent-ink);flex:none;font-size:13px;font-weight:600}.bambu-tab .bt-tone-error .bt-strip-title,.bambu-tab .bt-tone-down .bt-strip-title{color:var(--bt-danger)}.bambu-tab .bt-tone-pause .bt-strip-title{color:var(--bt-warn)}.bambu-tab .bt-subtabs{border-bottom:1px solid var(--bt-line);gap:4px;display:flex}.bambu-tab .bt-subtab{appearance:none;min-height:44px;color:var(--bt-hint);font:inherit;box-shadow:none;cursor:pointer;background:0 0;border:0;border-bottom:2px solid #0000;flex:1;justify-content:center;align-items:center;gap:6px;margin:0 0 -1px;padding:0 8px;font-size:15px;font-weight:500;display:inline-flex}.bambu-tab .bt-subtab-on{border-bottom-color:var(--bt-accent);color:var(--bt-text);font-weight:600}.bambu-tab .bt-subtab-count{color:var(--bt-hint);font-size:12px;font-weight:400}.bambu-tab .bt-subtab-mark{color:var(--bt-warn);font-weight:700}.bambu-tab .bt-ams{flex-direction:column;gap:12px;padding:14px;display:flex}.bambu-tab .bt-ams-head{justify-content:space-between;align-items:baseline;gap:8px;padding:0 2px;display:flex}.bambu-tab .bt-ams-head .bt-title{font-size:16px}.bambu-tab .bt-spools{grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;display:grid}.bambu-tab .bt-spool-button{appearance:none;border-radius:var(--bt-r-md);background:var(--bt-tile);min-width:0;color:var(--bt-text);font:inherit;box-shadow:none;cursor:pointer;border:0;flex-direction:column;align-items:center;gap:4px;margin:0;padding:12px 4px 10px;display:flex;position:relative}.bambu-tab .bt-picked{box-shadow:inset 0 0 0 2px var(--bt-accent)}.bambu-tab .bt-spool{color:var(--bt-text);flex:none;display:block}.bambu-tab .bt-spool-rim{stroke:currentColor;stroke-opacity:.1}.bambu-tab .bt-spool-hub{fill:var(--bt-card)}.bambu-tab .bt-spool-axle{fill:var(--bt-line)}.bambu-tab .bt-spool-empty{stroke:var(--bt-hint)}.bambu-tab .bt-spool-kind{overflow-wrap:anywhere;text-align:center;max-width:100%;font-size:13px;font-weight:600}.bambu-tab .bt-badge-alert{background:var(--bt-warn);width:18px;height:18px;color:var(--bt-accent-text);border-radius:50%;justify-content:center;align-items:center;font-size:12px;font-weight:700;display:inline-flex;position:absolute;top:6px;right:6px}.bambu-tab .bt-badge-print{background:var(--bt-accent);color:var(--bt-accent-text);border-radius:999px;padding:1px 5px;font-size:10px;font-weight:700;position:absolute;top:6px;left:6px}.bambu-tab .bt-external{appearance:none;border-radius:var(--bt-r-md);background:var(--bt-tile);width:100%;min-height:48px;color:var(--bt-text);font:inherit;text-align:left;box-shadow:none;cursor:pointer;border:0;align-items:center;gap:10px;margin:0;padding:8px 10px;display:flex}.bambu-tab .bt-external-name{flex:1;min-width:0;font-weight:600}.bambu-tab .bt-slot-sheet,.bambu-tab .bt-spool-head{flex-direction:column;gap:12px;display:flex}.bambu-tab .bt-spool-head .bt-line{gap:12px}.bambu-tab .bt-spool-name{font-size:17px;font-weight:600}.bambu-tab .bt-pills{flex-wrap:wrap;gap:4px;display:flex}.bambu-tab .bt-pill{background:var(--bt-tile);color:var(--bt-hint);border-radius:999px;padding:2px 8px;font-size:12px}.bambu-tab .bt-pill-warn{background:var(--bt-warn-bg);color:var(--bt-warn);font-weight:600}.bambu-tab .bt-info{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;display:grid}.bambu-tab .bt-info-box{background:var(--bt-tile);border-radius:16px;flex-direction:column;gap:2px;padding:10px 12px;display:flex}.bambu-tab .bt-info-box b{font-size:15px;font-weight:600}.bambu-tab .bt-sheet-actions{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;display:grid}.bambu-tab .bt-sheet-actions>:only-child,.bambu-tab .bt-sheet-actions>:last-child:nth-child(odd){grid-column:1/-1}.bambu-tab .bt-wrap{flex-wrap:wrap}.bambu-tab .bt-question{margin:0;font-weight:600}.bambu-tab .bt-dry-head{align-items:center;gap:12px;display:flex}.bambu-tab .bt-dry-icon{border-radius:var(--bt-r-sm);background:var(--bt-warn-bg);width:40px;height:40px;color:var(--bt-warn);flex:none;justify-content:center;align-items:center;display:inline-flex}.bambu-tab .bt-dry-icon .bt-icon{width:20px;height:20px;margin:0}.bambu-tab .bt-dry{gap:8px}.bambu-tab .bt-printer>.bt-group{gap:10px}.bambu-tab .bt-job-card{border-radius:var(--bt-r-lg);padding:0;overflow:hidden}.bambu-tab .bt-job-picture{appearance:none;background:radial-gradient(120% 90% at 50% 20%, var(--bt-stage-in) 0%, var(--bt-stage-out) 75%);width:100%;height:150px;box-shadow:none;cursor:pointer;border:0;justify-content:center;align-items:center;margin:0;padding:0;display:flex}.bambu-tab .bt-job-picture img{object-fit:contain;max-width:100%;max-height:100%;display:block}.bambu-tab .bt-job-body{align-items:center;gap:12px;padding:14px 16px;display:flex}.bambu-tab .bt-job-name{font-size:16px}.bambu-tab .bt-reason{color:var(--bt-warn);font-size:12px}.bambu-tab .bt-job{border-radius:var(--bt-r-lg);cursor:pointer;align-items:center;gap:12px;padding:12px;display:flex}.bambu-tab .bt-job .bt-row-title{font-size:15px}.bambu-tab .bt-job-act{flex:none}.bambu-tab .bt-chevron{color:var(--bt-hint);flex:none;padding:0 4px;font-size:22px}.bambu-tab .bt-row-title{appearance:none;color:var(--bt-text);font:inherit;text-align:left;overflow-wrap:anywhere;box-shadow:none;cursor:pointer;background:0 0;border:0;align-self:flex-start;margin:0;padding:0;font-weight:600}.bambu-tab .bt-detail{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-viewer{flex-direction:column;gap:8px;display:flex}.bambu-tab .bt-frame{border-radius:var(--bt-r-md);background:radial-gradient(120% 90% at 50% 20%, var(--bt-stage-in) 0%, var(--bt-stage-out) 75%);position:relative;overflow:hidden}.bambu-tab .bt-full{z-index:22;padding-top:var(--tg-content-safe-area-inset-top,0px);border-radius:0;position:fixed;inset:0}.bambu-tab .bt-canvas{touch-action:none;width:100%;height:300px;display:block}.bambu-tab .bt-full .bt-canvas{height:100vh}.bambu-tab .bt-canvas-box{width:100%}.bambu-tab .bt-loading{color:var(--bt-hint);justify-content:center;align-items:center;display:flex}.bambu-tab .bt-hint{pointer-events:none;background:var(--bt-chip);color:var(--bt-hint);text-align:center;border-radius:8px;padding:6px 8px;font-size:12px;position:absolute;bottom:8px;left:8px;right:8px}.bambu-tab .bt-tools{gap:6px;display:flex;position:absolute;top:8px;right:8px}.bambu-tab .bt-tool{appearance:none;background:var(--bt-chip);min-width:44px;min-height:44px;color:var(--bt-text);font:inherit;box-shadow:none;cursor:pointer;border:0;border-radius:10px;margin:0;padding:0 10px}.bambu-tab .bt-plates-pick{gap:6px;display:grid}.bambu-tab .bt-plate-pick{appearance:none;border:1px solid var(--bt-hint);min-height:44px;color:var(--bt-text);font:inherit;box-shadow:none;cursor:pointer;background:0 0;border-radius:10px;flex-direction:column;justify-content:center;align-items:center;gap:2px;margin:0;padding:4px;display:flex}.bambu-tab .bt-plate-pick-on{border-color:var(--bt-accent);background:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-plate-pick-on .bt-sub{color:var(--bt-accent-text)}.bambu-tab .bt-tiles{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;display:grid}.bambu-tab .bt-tile{appearance:none;border:1px solid var(--bt-hint);min-height:44px;color:var(--bt-hint);font:inherit;box-shadow:none;cursor:pointer;background:0 0;border-radius:10px;justify-content:center;align-items:center;margin:0;padding:0 6px;font-size:13px;display:flex}.bambu-tab .bt-tile-on{border-color:var(--bt-accent);color:var(--bt-accent)}.bambu-tab .bt-range{width:100%;min-height:44px;accent-color:var(--bt-accent);margin:0}.bambu-tab .bt-plates{flex-direction:column;gap:8px;display:flex}.bambu-tab .bt-plate-row{align-items:center;gap:8px;display:flex}.bambu-tab .bt-plate-num{background:var(--bt-tile);border-radius:8px;flex:none;justify-content:center;align-items:center;width:32px;height:32px;font-weight:600;display:inline-flex}.bambu-tab .bt-plate-picture{margin-top:6px}.bambu-tab .bt-grid1{grid-template-columns:minmax(0,1fr);gap:8px;display:grid}.bambu-tab .bt-grid2{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;display:grid}.bambu-tab .bt-actionbar{border-top:1px solid var(--bt-line);gap:8px;padding-top:8px;display:flex}.bambu-tab .bt-bar-main{flex:1}.bambu-tab .bt-log{white-space:pre-wrap;max-height:200px;margin:4px 0 0;font-size:12px;overflow:auto}", Bi = {
	camera: "<path d='M4 8h3l2-3h6l2 3h3v11H4z'/><circle cx='12' cy='13' r='3.5'/>",
	print: "<path d='M7 9V3h10v6M7 17H4v-7h16v7h-3'/><rect x='7' y='14' width='10' height='7'/>",
	image: "<rect x='3' y='5' width='18' height='14' rx='2'/><path d='M3 16l5-5 4 4 3-3 6 6'/>",
	layers: "<path d='M12 3l9 5-9 5-9-5z'/><path d='M3 13l9 5 9-5'/>",
	support: "<path d='M4 20V10M10 20V4M16 20v-8M21 20H3'/>",
	infill: "<rect x='3' y='3' width='18' height='18' rx='2'/><path d='M3 9h18M3 15h18M9 3v18M15 3v18'/>",
	slice: "<circle cx='6' cy='6' r='3'/><circle cx='6' cy='18' r='3'/><path d='M20 4L8.1 15.9M14.5 14.5L20 20M8.1 8.1L12 12'/>",
	pause: "<rect x='6' y='5' width='4' height='14' rx='1'/><rect x='14' y='5' width='4' height='14' rx='1'/>",
	play: "<path d='M7 5l12 7-12 7z'/>",
	stop: "<rect x='6' y='6' width='12' height='12' rx='2'/>",
	spark: "<path d='M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6'/>",
	nozzle: "<path d='M7 3h10v6H7zM9 9h6l-2 6h-2zM12 15v3'/><path d='M8 21h8'/>",
	bed: "<rect x='3' y='12' width='18' height='4' rx='1'/><path d='M7 8c0-2 2-2 2-4M12 8c0-2 2-2 2-4M17 8c0-2 2-2 2-4'/>",
	cube: "<path d='M12 3l8 4.5v9L12 21l-8-4.5v-9z'/><path d='M4 7.5l8 4.5 8-4.5M12 12v9'/>",
	drop: "<path d='M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z'/>"
};
Object.keys(Bi);
var Vi = Object.entries(Bi).map(([e, t]) => {
	let n = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>${t}</svg>`, r = `url("data:image/svg+xml,${encodeURIComponent(n)}")`;
	return `.bambu-tab .bt-i-${e} { -webkit-mask: ${r} center / contain no-repeat; mask: ${r} center / contain no-repeat; }`;
}).join("\n"), Hi = [
	[
		"--bt-bg",
		["secondary_bg_color"],
		"#eef1f5",
		"#0f1720"
	],
	[
		"--bt-text",
		["text_color"],
		"#0e141b",
		"#eef2f6"
	],
	[
		"--bt-hint",
		["subtitle_text_color", "hint_color"],
		"#55616e",
		"#9aa8b6"
	],
	[
		"--bt-accent",
		["button_color", "link_color"],
		"#2481cc",
		"#5eb0ef"
	],
	[
		"--bt-accent-text",
		["button_text_color"],
		"#ffffff",
		"#ffffff"
	],
	[
		"--bt-accent-ink",
		[
			"accent_text_color",
			"link_color",
			"button_color"
		],
		"#2481cc",
		"#5eb0ef"
	],
	[
		"--bt-card",
		["section_bg_color", "bg_color"],
		"#ffffff",
		"#16202a"
	],
	[
		"--bt-danger",
		["destructive_text_color"],
		"#c62828",
		"#ff8f8f"
	],
	[
		"--bt-field",
		["bg_color"],
		"#ffffff",
		"#16202a"
	]
], Ui = "#d9822b", Wi = {
	light: "0 1px 3px rgba(16,24,40,.07)",
	dark: "0 0 0 1px rgba(255,255,255,.05)"
}, Gi = {
	light: "rgba(14,20,27,.36)",
	dark: "rgba(0,0,0,.5)"
}, Ki = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i;
function qi(e) {
	if (typeof e != "string" || !Ki.test(e)) return null;
	let t = e.length === 4 ? e.slice(1).split("").map((e) => e + e).join("") : e.slice(1);
	return [
		0,
		2,
		4
	].map((e) => parseInt(t.slice(e, e + 2), 16));
}
function $(e, t, n) {
	let [r, i] = [qi(e), qi(t)];
	return `#${r.map((e, t) => Math.round(e + (i[t] - e) * n).toString(16).padStart(2, "0")).join("")}`;
}
function Ji(e, t) {
	return `rgba(${qi(e).join(",")},${t})`;
}
function Yi(e, t = "light") {
	let n = t === "dark", r = {};
	for (let [t, i, a, o] of Hi) r[t] = i.map((t) => e?.[t]).find((e) => qi(e)) || (n ? o : a);
	let i = e?.section_separator_color, { "--bt-card": a, "--bt-text": o, "--bt-bg": s, "--bt-danger": c } = r;
	return Object.assign(r, {
		"--bt-line": qi(i) ? i : $(a, o, .12),
		"--bt-tile": $(a, o, .05),
		"--bt-track": $(a, o, .1),
		"--bt-plate": $(a, o, .14),
		"--bt-grid": Ji(o, .05),
		"--bt-stage-in": $(a, s, .2),
		"--bt-stage-out": $(s, o, .06),
		"--bt-chip": Ji(a, n ? .8 : .9),
		"--bt-danger-bg": $(a, c, .12),
		"--bt-warn": Ui,
		"--bt-warn-bg": $(a, Ui, .14),
		"--bt-shadow": Wi[n ? "dark" : "light"],
		"--bt-sheet-shadow": "0 -8px 30px rgba(14,20,27,.18)",
		"--bt-scrim": Gi[n ? "dark" : "light"]
	}), r;
}
function Xi(e) {
	return e?.colorScheme === "dark" ? "dark" : "light";
}
function Zi(e, t = globalThis.Telegram?.WebApp) {
	let n = () => {
		let n = Xi(t);
		for (let [r, i] of Object.entries(Yi(t?.themeParams, n))) e.style.setProperty(r, i);
		e.style.setProperty("color-scheme", n);
	};
	return n(), t?.onEvent?.("themeChanged", n), () => t?.offEvent?.("themeChanged", n);
}
// src/main.jsx
var Qi = () => import("./legacy-print.js");
function $i(e, t) {
	let n = e.ownerDocument || globalThis.document, r = n.createElement("div");
	r.className = "bambu-tab";
	let i = n.createElement("style");
	i.textContent = `${zi}
${Vi}`;
	let a = n.createElement("div");
	r.append(i, a), e.append(r), Zi(r), pe(/* @__PURE__ */ G(Ii, {
		host: t,
		api: ye(t),
		loadLegacy: Qi
	}), a);
}
export { $i as mount };
