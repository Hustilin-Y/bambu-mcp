// node_modules/preact/dist/preact.module.js
var e, t, n, r, i, a, o, s, c, l, u, d, f, p, m = {}, h = [], g = /acit|ex(?:s|g|n|p|$)|rph|grid|ows|mnc|ntw|ine[ch]|zoo|^ord|itera/i, _ = Array.isArray;
function v(e, t) {
	for (var n in t) e[n] = t[n];
	return e;
}
function y(e) {
	e && e.parentNode && e.parentNode.removeChild(e);
}
function b(t, n, r) {
	var i, a, o, s = {};
	for (o in n) o == "key" ? i = n[o] : o == "ref" ? a = n[o] : s[o] = n[o];
	if (arguments.length > 2 && (s.children = arguments.length > 3 ? e.call(arguments, 2) : r), typeof t == "function" && t.defaultProps != null) for (o in t.defaultProps) s[o] === void 0 && (s[o] = t.defaultProps[o]);
	return x(t, s, i, a, null);
}
function x(e, r, i, a, o) {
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
function S(e) {
	return e.children;
}
function C(e, t) {
	this.props = e, this.context = t;
}
function w(e, t) {
	if (t == null) return e.__ ? w(e.__, e.__i + 1) : null;
	for (var n; t < e.__k.length; t++) if ((n = e.__k[t]) != null && n.__e != null) return n.__e;
	return typeof e.type == "function" ? w(e) : null;
}
function T(e) {
	if (e.__P && e.__d) {
		var n = e.__v, r = n.__e, i = [], a = [], o = v({}, n);
		o.__v = n.__v + 1, t.vnode && t.vnode(o), I(e.__P, o, n, e.__n, e.__P.namespaceURI, 32 & n.__u ? [r] : null, i, r ?? w(n), !!(32 & n.__u), a), o.__v = n.__v, o.__.__k[o.__i] = o, te(i, o, a), n.__e = n.__ = null, o.__e != r && E(o);
	}
}
function E(e) {
	if ((e = e.__) != null && e.__c != null) return e.__e = e.__c.base = null, e.__k.some(function(t) {
		if (t != null && t.__e != null) return e.__e = e.__c.base = t.__e;
	}), E(e);
}
function D(e) {
	(!e.__d && (e.__d = !0) && r.push(e) && !O.__r++ || i != t.debounceRendering) && ((i = t.debounceRendering) || a)(O);
}
function O() {
	try {
		for (var e, t = 1; r.length;) r.length > t && r.sort(o), e = r.shift(), t = r.length, T(e);
	} finally {
		r.length = O.__r = 0;
	}
}
function k(e, t, n, r, i, a, o, s, c, l, u) {
	var d, f, p, g, _, v, y = r && r.__k || h, b = t.length;
	for (c = A(n, t, y, c, b), d = 0; d < b; d++) (p = n.__k[d]) != null && (f = p.__i != -1 && y[p.__i] || m, p.__i = d, v = I(e, p, f, i, a, o, s, c, l, u), g = p.__e, p.ref && f.ref != p.ref && (f.ref && R(f.ref, null, p), u.push(p.ref, p.__c || g, p)), _ == null && g != null && (_ = g), 4 & p.__u ? (c = j(p, c, e), f.__e && (f.__e = null)) : typeof p.type == "function" && v !== void 0 ? c = v : g && (c = g.nextSibling), p.__u &= -7);
	return n.__e = _, c;
}
function A(e, t, n, r, i) {
	var a, o, s, c, l, u = n.length, d = u, f = 0;
	for (e.__k = Array(i), a = 0; a < i; a++) (o = t[a]) != null && typeof o != "boolean" && typeof o != "function" ? (typeof o == "string" || typeof o == "number" || typeof o == "bigint" || o.constructor == String ? o = e.__k[a] = x(null, o, null, null, null) : _(o) ? o = e.__k[a] = x(S, { children: o }, null, null, null) : o.constructor === void 0 && o.__b > 0 ? o = e.__k[a] = x(o.type, o.props, o.key, o.ref ? o.ref : null, o.__v) : e.__k[a] = o, c = a + f, o.__ = e, o.__b = e.__b + 1, s = null, (l = o.__i = M(o, n, c, d)) != -1 && (d--, (s = n[l]) && (s.__u |= 2)), s == null || s.__v == null ? (l == -1 && (i > u ? f-- : i < u && f++), typeof o.type != "function" && (o.__u |= 4)) : l != c && (l == c - 1 ? f-- : l == c + 1 ? f++ : (l > c ? f-- : f++, o.__u |= 4))) : e.__k[a] = null;
	if (d) for (a = 0; a < u; a++) (s = n[a]) != null && !(2 & s.__u) && (s.__e == r && (r = w(s)), z(s, s));
	return r;
}
function j(e, t, n) {
	var r, i;
	if (typeof e.type == "function") {
		for (r = e.__k, i = 0; r && i < r.length; i++) r[i] && (r[i].__ = e, t = j(r[i], t, n));
		return t;
	}
	e.__e != t && (t && e.type && !t.parentNode && (t = w(e)), t = n.insertBefore(e.__e, t || null));
	do
		t &&= t.nextSibling;
	while (t != null && t.nodeType == 8);
	return t;
}
function M(e, t, n, r) {
	var i, a, o, s = e.key, c = e.type, l = t[n], u = l != null && !(2 & l.__u);
	if (l === null && s == null || u && s == l.key && c == l.type) return n;
	if (r > +!!u) {
		for (i = n - 1, a = n + 1; i >= 0 || a < t.length;) if ((l = t[o = i >= 0 ? i-- : a++]) != null && !(2 & l.__u) && s == l.key && c == l.type) return o;
	}
	return -1;
}
function N(e, t, n) {
	t[0] == "-" ? e.setProperty(t, n ?? "") : e[t] = n == null ? "" : typeof n != "number" || g.test(t) ? n : n + "px";
}
function P(e, t, n, r, i) {
	var a, o;
	n: if (t == "style") {
		if (typeof n == "string") e.style.cssText = n;
		else {
			if (typeof r == "string" && (e.style.cssText = r = ""), r) for (t in r) n && t in n || N(e.style, t, "");
			if (n) for (t in n) r && n[t] == r[t] || N(e.style, t, n[t]);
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
function F(e) {
	return function(n) {
		if (this.l) {
			var r = this.l[n.type + e];
			if (n[c] == null) n[c] = d++;
			else if (n[c] < r[l]) return;
			return r(t.event ? t.event(n) : n);
		}
	};
}
function I(e, n, r, i, a, o, s, c, l, u) {
	var d, f, p, m, g, b, x, T, E, D, O, A, j, M, N, P, F = n.type;
	if (n.constructor !== void 0) return null;
	128 & r.__u && (l = !!(32 & r.__u), o = [c = n.__e = r.__e]), (d = t.__b) && d(n);
	n: if (typeof F == "function") {
		f = s.length;
		try {
			if (E = n.props, D = F.prototype && F.prototype.render, O = (d = F.contextType) && i[d.__c], A = d ? O ? O.props.value : d.__ : i, r.__c ? T = (p = n.__c = r.__c).__ = p.__E : (D ? n.__c = p = new F(E, A) : (n.__c = p = new C(E, A), p.constructor = F, p.render = re), O && O.sub(p), p.state || (p.state = {}), p.__n = i, m = p.__d = !0, p.__h = [], p._sb = []), D && p.__s == null && (p.__s = p.state), D && F.getDerivedStateFromProps != null && (p.__s == p.state && (p.__s = v({}, p.__s)), v(p.__s, F.getDerivedStateFromProps(E, p.__s))), g = p.props, b = p.state, p.__v = n, m) D && F.getDerivedStateFromProps == null && p.componentWillMount != null && p.componentWillMount(), D && p.componentDidMount != null && p.__h.push(p.componentDidMount);
			else {
				if (D && F.getDerivedStateFromProps == null && E !== g && p.componentWillReceiveProps != null && p.componentWillReceiveProps(E, A), n.__v == r.__v || !p.__e && p.shouldComponentUpdate != null && !1 === p.shouldComponentUpdate(E, p.__s, A)) {
					n.__v != r.__v && (p.props = E, p.state = p.__s, p.__d = !1), n.__e = r.__e, n.__k = r.__k, n.__k.some(function(e) {
						e && (e.__ = n);
					}), h.push.apply(p.__h, p._sb), p._sb = [], p.__h.length && s.push(p), c = w(r);
					break n;
				}
				p.componentWillUpdate != null && p.componentWillUpdate(E, p.__s, A), D && p.componentDidUpdate != null && p.__h.push(function() {
					p.componentDidUpdate(g, b, x);
				});
			}
			if (p.context = A, p.props = E, p.__P = e, p.__e = !1, j = t.__r, M = 0, D) p.state = p.__s, p.__d = !1, j && j(n), d = p.render(p.props, p.state, p.context), h.push.apply(p.__h, p._sb), p._sb = [];
			else do
				p.__d = !1, j && j(n), d = p.render(p.props, p.state, p.context), p.state = p.__s;
			while (p.__d && ++M < 25);
			p.state = p.__s, p.getChildContext != null && (i = v(v({}, i), p.getChildContext())), D && !m && p.getSnapshotBeforeUpdate != null && (x = p.getSnapshotBeforeUpdate(g, b)), N = d != null && d.type === S && d.key == null ? L(d.props.children) : d, c = k(e, _(N) ? N : [N], n, r, i, a, o, s, c, l, u), p.base = n.__e, n.__u &= -161, p.__h.length && s.push(p), T && (p.__E = p.__ = null);
		} catch (e) {
			if (s.length = f, n.__v = null, l || o != null) {
				if (e.then) {
					for (n.__u |= l ? 160 : 128; c && c.nodeType == 8 && c.nextSibling;) c = c.nextSibling;
					o != null && (o[o.indexOf(c)] = null), n.__e = c;
				} else if (o != null) for (P = o.length; P--;) y(o[P]);
			} else n.__e = r.__e;
			n.__k ??= r.__k || [], e.then || ee(n), t.__e(e, n, r);
		}
	} else o == null && n.__v == r.__v ? (n.__k = r.__k, n.__e = r.__e) : c = n.__e = ne(r.__e, n, r, i, a, o, s, l, u);
	return (d = t.diffed) && d(n), 128 & n.__u ? void 0 : c;
}
function ee(e) {
	e && (e.__c && (e.__c.__e = !0), e.__k && e.__k.some(ee));
}
function te(e, n, r) {
	for (var i = 0; i < r.length; i++) R(r[i], r[++i], r[++i]);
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
function L(e) {
	return typeof e != "object" || !e || e.__b > 0 ? e : _(e) ? e.map(L) : e.constructor === void 0 ? v({}, e) : null;
}
function ne(n, r, i, a, o, s, c, l, u) {
	var d, f, p, h, g, v, b, x = i.props || m, S = r.props, C = r.type;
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
		for (d in x) g = x[d], d == "dangerouslySetInnerHTML" ? p = g : d == "children" || d in S || d == "value" && "defaultValue" in S || d == "checked" && "defaultChecked" in S || P(n, d, null, g, o);
		for (d in S) g = S[d], d == "children" ? h = g : d == "dangerouslySetInnerHTML" ? f = g : d == "value" ? v = g : d == "checked" ? b = g : l && typeof g != "function" || x[d] === g || P(n, d, g, x[d], o);
		if (f) l || p && (f.__html == p.__html || f.__html == n.innerHTML) || (n.innerHTML = f.__html), r.__k = [];
		else if (p && (n.innerHTML = ""), k(r.type == "template" ? n.content : n, _(h) ? h : [h], r, i, a, C == "foreignObject" ? "http://www.w3.org/1999/xhtml" : o, s, c, s ? s[0] : i.__k && w(i, 0), l, u), s != null) for (d = s.length; d--;) y(s[d]);
		l && C != "textarea" || (d = "value", C == "progress" && v == null ? n.removeAttribute("value") : v != null && (v !== n[d] || C == "progress" && !v || C == "option" && v != x[d]) && P(n, d, v, x[d], o), d = "checked", b != null && b != n[d] && P(n, d, b, x[d], o));
	}
	return n;
}
function R(e, n, r) {
	try {
		if (typeof e == "function") {
			var i = typeof e.__u == "function";
			i && e.__u(), i && n == null || (e.__u = e(n));
		} else e.current = n;
	} catch (e) {
		t.__e(e, r);
	}
}
function z(e, n, r) {
	var i, a;
	if (t.unmount && t.unmount(e), (i = e.ref) && (i.current && i.current != e.__e || R(i, null, n)), (i = e.__c) != null) {
		if (i.componentWillUnmount) try {
			i.componentWillUnmount();
		} catch (e) {
			t.__e(e, n);
		}
		i.base = i.__P = i.__n = null;
	}
	if (i = e.__k) for (a = 0; a < i.length; a++) i[a] && z(i[a], n, r || typeof e.type != "function");
	r || y(e.__e), e.__c = e.__ = e.__e = void 0;
}
function re(e, t, n) {
	return this.constructor(e, n);
}
function ie(n, r, i) {
	var a, o, s, c;
	r == document && (r = document.documentElement), t.__ && t.__(n, r), o = (a = typeof i == "function") ? null : i && i.__k || r.__k, s = [], c = [], I(r, n = (!a && i || r).__k = b(S, null, [n]), o || m, m, r.namespaceURI, !a && i ? [i] : o ? null : r.firstChild ? e.call(r.childNodes) : null, s, !a && i ? i : o ? o.__e : r.firstChild, a, c), te(s, n, c), n.props.children = null;
}
e = h.slice, t = { __e: function(e, t, n, r) {
	for (var i, a, o; t = t.__;) if ((i = t.__c) && !i.__) try {
		if ((a = i.constructor) && a.getDerivedStateFromError != null && (i.setState(a.getDerivedStateFromError(e)), o = i.__d), i.componentDidCatch != null && (i.componentDidCatch(e, r || {}), o = i.__d), o) return i.__E = i;
	} catch (t) {
		e = t;
	}
	throw e;
} }, n = 0, C.prototype.setState = function(e, t) {
	var n = this.__s != null && this.__s != this.state ? this.__s : this.__s = v({}, this.state);
	typeof e == "function" && (e = e(v({}, n), this.props)), e && v(n, e), e != null && this.__v && (t && this._sb.push(t), D(this));
}, C.prototype.forceUpdate = function(e) {
	this.__v && (this.__e = !0, e && this.__h.push(e), D(this));
}, C.prototype.render = S, r = [], a = typeof Promise == "function" ? Promise.prototype.then.bind(Promise.resolve()) : setTimeout, o = function(e, t) {
	return e.__v.__b - t.__v.__b;
}, O.__r = 0, s = Math.random().toString(8), c = "__d" + s, l = "__a" + s, u = /(PointerCapture)$|Capture$/i, d = 0, f = F(!1), p = F(!0);
// src/api.js
var ae = (e) => `Не отправилось: ${e?.message || e}`;
function oe(e) {
	let t = /* @__PURE__ */ new Set(), n = !1, r = null;
	async function i(t, n = {}) {
		return e.request(t, n);
	}
	async function a(t, n = {}) {
		let r = { name: t };
		for (let [e, t] of Object.entries(n)) t != null && (r[e] = typeof t == "boolean" ? t : String(t));
		let i;
		try {
			i = await e.request("view", r);
		} catch (e) {
			throw ae(e);
		}
		if (i?.error) throw i.error;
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
var B, V, H, U, W = 0, G = [], K = t, se = K.__b, ce = K.__r, le = K.diffed, ue = K.__c, de = K.unmount, fe = K.__;
function q(e, t) {
	K.__h && K.__h(V, e, W || t), W = 0;
	var n = V.__H || (V.__H = {
		__: [],
		__h: []
	});
	return e >= n.__.length && n.__.push({}), n.__[e];
}
function J(e) {
	return W = 1, pe(ye, e);
}
function pe(e, t, n) {
	var r = q(B++, 2);
	if (r.t = e, !r.__c && (r.__ = [n ? n(t) : ye(void 0, t), function(e) {
		var t = r.__N ? r.__N[0] : r.__[0], n = r.t(t, e);
		t !== n && (r.__N = [n, r.__[1]], r.__c.setState({}));
	}], r.__c = V, !V.__f)) {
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
		V.__f = !0;
		var a = V.shouldComponentUpdate, o = V.componentWillUpdate;
		V.componentWillUpdate = function(e, t, n) {
			if (this.__e) {
				var r = a;
				a = void 0, i(e, t, n), a = r;
			}
			o && o.call(this, e, t, n);
		}, V.shouldComponentUpdate = i;
	}
	return r.__N || r.__;
}
function Y(e, t) {
	var n = q(B++, 3);
	!K.__s && ve(n.__H, t) && (n.__ = e, n.u = t, V.__H.__h.push(n));
}
function X(e) {
	return W = 5, me(function() {
		return { current: e };
	}, []);
}
function me(e, t) {
	var n = q(B++, 7);
	return ve(n.__H, t) && (n.__ = e(), n.__H = t, n.__h = e), n.__;
}
function he() {
	for (var e; e = G.shift();) {
		var t = e.__H;
		if (e.__P && t) try {
			t.__h.some(Z), t.__h.some(Q), t.__h = [];
		} catch (n) {
			t.__h = [], K.__e(n, e.__v);
		}
	}
}
K.__b = function(e) {
	V = null, se && se(e);
}, K.__ = function(e, t) {
	e && t.__k && t.__k.__m && (e.__m = t.__k.__m), fe && fe(e, t);
}, K.__r = function(e) {
	ce && ce(e), B = 0;
	var t = (V = e.__c).__H;
	t && (H === V ? (t.__h = [], V.__h = [], t.__.some(function(e) {
		e.__N && (e.__ = e.__N), e.u = e.__N = void 0;
	})) : (t.__h.some(Z), t.__h.some(Q), t.__h = [], B = 0)), H = V;
}, K.diffed = function(e) {
	le && le(e);
	var t = e.__c;
	t && t.__H && (t.__H.__h.length && (G.push(t) !== 1 && U === K.requestAnimationFrame || ((U = K.requestAnimationFrame) || _e)(he)), t.__H.__.some(function(e) {
		e.u &&= (e.__H = e.u, void 0);
	})), H = V = null;
}, K.__c = function(e, t) {
	t.some(function(e) {
		try {
			e.__h.some(Z), e.__h = e.__h.filter(function(e) {
				return !e.__ || Q(e);
			});
		} catch (n) {
			t.some(function(e) {
				e.__h &&= [];
			}), t = [], K.__e(n, e.__v);
		}
	}), ue && ue(e, t);
}, K.unmount = function(e) {
	de && de(e);
	var t, n = e.__c;
	n && n.__H && (n.__H.__.some(function(e) {
		try {
			Z(e);
		} catch (e) {
			t = e;
		}
	}), n.__H = void 0, t && K.__e(t, n.__v));
};
var ge = typeof requestAnimationFrame == "function";
function _e(e) {
	var t, n = function() {
		clearTimeout(r), ge && cancelAnimationFrame(t), setTimeout(e);
	}, r = setTimeout(n, 35);
	ge && (t = requestAnimationFrame(n));
}
function Z(e) {
	var t = V, n = e.__c;
	typeof n == "function" && (e.__c = void 0, n()), V = t;
}
function Q(e) {
	var t = V;
	e.__c = e.__(), V = t;
}
function ve(e, t) {
	return !e || e.length !== t.length || t.some(function(t, n) {
		return t !== e[n];
	});
}
function ye(e, t) {
	return typeof t == "function" ? t(e) : t;
}
// src/segment.js
var be = [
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
], xe = "bambu-tab.segment", Se = "printer";
function Ce(e) {
	return be.some((t) => t.id === e) ? e : Se;
}
function we(e = globalThis.localStorage) {
	try {
		return Ce(e?.getItem(xe));
	} catch {
		return Se;
	}
}
function Te(e, t = globalThis.localStorage) {
	try {
		t?.setItem(xe, e);
	} catch {}
}
// src/status.js
var Ee = {
	IDLE: "Свободен",
	RUNNING: "Печатает",
	PAUSE: "На паузе",
	PREPARE: "Готовится",
	FINISH: "Готово",
	FAILED: "Ошибка",
	UNKNOWN: "Нет данных"
};
function De(e) {
	let t = e?.down || null;
	if (!e?.snapshot) return {
		label: "Загрузка…",
		down: t
	};
	let n = e.snapshot.status?.gcode_state || "UNKNOWN";
	return {
		label: Ee[n] || n,
		down: t
	};
}
// src/ui/cls.js
var Oe = (...e) => e.filter(Boolean).join(" "), ke = 0;
Array.isArray;
function $(e, n, r, i, a, o) {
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
		__v: --ke,
		__i: -1,
		__u: 0,
		__source: a,
		__self: o
	};
	if (typeof e == "function" && (s = e.defaultProps)) for (c in s) l[c] === void 0 && (l[c] = s[c]);
	return t.vnode && t.vnode(u), u;
}
// src/ui/Segments.jsx
function Ae({ items: e, value: t, onChange: n, label: r }) {
	return /* @__PURE__ */ $("div", {
		class: "bt-segs",
		role: "tablist",
		"aria-label": r,
		children: e.map((e) => /* @__PURE__ */ $("button", {
			type: "button",
			role: "tab",
			"aria-selected": String(e.id === t),
			class: Oe("bt-seg", e.id === t && "bt-seg-on"),
			onClick: () => n(e.id),
			children: e.label
		}, e.id))
	});
}
// src/ui/Toast.jsx
function je({ text: e, onDone: t, ms: n = 2500 }) {
	return Y(() => {
		if (!e) return;
		let r = setTimeout(() => t?.(), n);
		return () => clearTimeout(r);
	}, [e]), e ? /* @__PURE__ */ $("div", {
		class: "bt-toast",
		role: "status",
		children: e
	}) : null;
}
// src/shell.jsx
function Me({ host: e, api: t, loadLegacy: n }) {
	let [r, i] = J(we), [a, o] = J(null), [s, c] = J(""), [l, u] = J(null), d = X(null), f = X(null), p = X(r);
	function m(e) {
		p.current = e, i(e), Te(e), f.current?.show(e);
	}
	Y(() => t.onState(o), []), Y(() => {
		let r = !0, i = {
			...e,
			onState: t.onState,
			toast: (t) => e.toast ? e.toast(t) : c(t)
		};
		return n().then((e) => {
			r && (f.current = e.mountLegacy(d.current, i, p.current, { go: m }));
		}, (e) => {
			r && u(`Вкладка не загрузилась: ${e?.message || e}`);
		}), () => {
			r = !1;
		};
	}, []);
	let h = De(a);
	return /* @__PURE__ */ $("div", {
		class: "bt-shell",
		children: [
			/* @__PURE__ */ $("header", {
				class: "bt-header",
				children: [/* @__PURE__ */ $("span", {
					class: "bt-state",
					children: ["Принтер: ", h.label]
				}), h.down ? /* @__PURE__ */ $("span", {
					class: "bt-down",
					children: h.down
				}) : null]
			}),
			/* @__PURE__ */ $(Ae, {
				items: be,
				value: r,
				onChange: m,
				label: "Разделы"
			}),
			l ? /* @__PURE__ */ $("p", {
				class: "bt-error",
				children: l
			}) : null,
			/* @__PURE__ */ $("div", {
				class: "bt-legacy",
				ref: d
			}),
			/* @__PURE__ */ $(je, {
				text: s,
				onDone: () => c("")
			})
		]
	});
}
// src/styles.css?inline
var Ne = ".bambu-tab{background:var(--bt-bg);color:var(--bt-text);font:15px/1.4 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}.bambu-tab .bt-shell{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-header{flex-wrap:wrap;align-items:baseline;gap:4px 12px;padding:4px 2px 0;display:flex}.bambu-tab .bt-state{font-weight:600}.bambu-tab .bt-down{color:var(--bt-danger);font-size:13px}.bambu-tab .bt-error{color:var(--bt-danger);margin:0}.bambu-tab .bt-segs{background:var(--bt-card);border-radius:10px;grid-auto-columns:minmax(0,1fr);grid-auto-flow:column;gap:2px;padding:2px;display:grid}.bambu-tab .bt-seg,.bambu-tab .bt-chip,.bambu-tab .bt-button{appearance:none;box-sizing:border-box;min-height:44px;color:var(--bt-text);font:inherit;text-align:center;text-transform:none;letter-spacing:normal;box-shadow:none;cursor:pointer;background:0 0;border:1px solid #0000;border-radius:8px;margin:0;padding:0 14px}.bambu-tab .bt-seg-on{background:var(--bt-bg);font-weight:600}.bambu-tab .bt-chip{border-color:var(--bt-hint);border-radius:18px;min-height:36px;padding:0 12px}.bambu-tab .bt-chip-on{background:var(--bt-accent);border-color:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button-primary{background:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button-plain{border-color:var(--bt-accent);color:var(--bt-accent)}.bambu-tab .bt-button-danger{border-color:var(--bt-danger);color:var(--bt-danger)}.bambu-tab .bt-seg:disabled,.bambu-tab .bt-chip:disabled,.bambu-tab .bt-button:disabled{opacity:.5;cursor:default}.bambu-tab .bt-card{background:var(--bt-card);color:var(--bt-text);border-radius:12px;padding:12px}.bambu-tab .bt-field{flex-direction:column;gap:4px;display:flex}.bambu-tab .bt-field-label,.bambu-tab .bt-field-hint{color:var(--bt-hint);font-size:13px}.bambu-tab .bt-input{appearance:none;box-sizing:border-box;border:1px solid var(--bt-hint);background:var(--bt-bg);width:100%;min-height:44px;color:var(--bt-text);font:inherit;box-shadow:none;border-radius:8px;margin:0;padding:0 12px}.bambu-tab .bt-input:focus{outline:2px solid var(--bt-accent);outline-offset:-1px}.bambu-tab .bt-sheet-back{z-index:20;background:color-mix(in srgb, var(--bt-text) 35%, transparent);align-items:flex-end;display:flex;position:fixed;inset:0}.bambu-tab .bt-sheet{box-sizing:border-box;background:var(--bt-bg);width:100%;max-height:85vh;color:var(--bt-text);border-radius:16px 16px 0 0;padding:16px;overflow-y:auto}.bambu-tab .bt-sheet-title{margin-bottom:12px;font-weight:600}.bambu-tab .bt-toast{z-index:30;background:var(--bt-text);color:var(--bt-bg);text-align:center;border-radius:10px;padding:10px 14px;position:fixed;bottom:16px;left:16px;right:16px}", Pe = [
	[
		"--bt-bg",
		["bg_color"],
		"#ffffff"
	],
	[
		"--bt-text",
		["text_color"],
		"#000000"
	],
	[
		"--bt-hint",
		["hint_color"],
		"#999999"
	],
	[
		"--bt-accent",
		["button_color", "link_color"],
		"#2481cc"
	],
	[
		"--bt-accent-text",
		["button_text_color"],
		"#ffffff"
	],
	[
		"--bt-card",
		["secondary_bg_color", "section_bg_color"],
		"#f1f1f1"
	],
	[
		"--bt-danger",
		["destructive_text_color"],
		"#e53935"
	]
];
function Fe(e) {
	let t = {};
	for (let [n, r, i] of Pe) t[n] = r.map((t) => e?.[t]).find((e) => typeof e == "string" && e) || i;
	return t;
}
function Ie(e, t = globalThis.Telegram?.WebApp) {
	let n = () => {
		for (let [n, r] of Object.entries(Fe(t?.themeParams))) e.style.setProperty(n, r);
	};
	return n(), t?.onEvent?.("themeChanged", n), () => t?.offEvent?.("themeChanged", n);
}
// src/main.jsx
var Le = () => import("./legacy-print.js");
function Re(e, t) {
	let n = e.ownerDocument || globalThis.document, r = n.createElement("div");
	r.className = "bambu-tab";
	let i = n.createElement("style");
	i.textContent = Ne;
	let a = n.createElement("div");
	r.append(i, a), e.append(r), Ie(r), ie(/* @__PURE__ */ $(Me, {
		host: t,
		api: oe(t),
		loadLegacy: Le
	}), a);
}
export { Re as mount };
