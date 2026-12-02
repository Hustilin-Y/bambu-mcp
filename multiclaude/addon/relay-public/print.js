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
		o.__v = n.__v + 1, t.vnode && t.vnode(o), te(e.__P, o, n, e.__n, e.__P.namespaceURI, 32 & n.__u ? [r] : null, i, r ?? w(n), !!(32 & n.__u), a), o.__v = n.__v, o.__.__k[o.__i] = o, re(i, o, a), n.__e = n.__ = null, o.__e != r && E(o);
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
	for (c = A(n, t, y, c, b), d = 0; d < b; d++) (p = n.__k[d]) != null && (f = p.__i != -1 && y[p.__i] || m, p.__i = d, v = te(e, p, f, i, a, o, s, c, l, u), g = p.__e, p.ref && f.ref != p.ref && (f.ref && oe(f.ref, null, p), u.push(p.ref, p.__c || g, p)), _ == null && g != null && (_ = g), 4 & p.__u ? (c = j(p, c, e), f.__e && (f.__e = null)) : typeof p.type == "function" && v !== void 0 ? c = v : g && (c = g.nextSibling), p.__u &= -7);
	return n.__e = _, c;
}
function A(e, t, n, r, i) {
	var a, o, s, c, l, u = n.length, d = u, f = 0;
	for (e.__k = Array(i), a = 0; a < i; a++) (o = t[a]) != null && typeof o != "boolean" && typeof o != "function" ? (typeof o == "string" || typeof o == "number" || typeof o == "bigint" || o.constructor == String ? o = e.__k[a] = x(null, o, null, null, null) : _(o) ? o = e.__k[a] = x(S, { children: o }, null, null, null) : o.constructor === void 0 && o.__b > 0 ? o = e.__k[a] = x(o.type, o.props, o.key, o.ref ? o.ref : null, o.__v) : e.__k[a] = o, c = a + f, o.__ = e, o.__b = e.__b + 1, s = null, (l = o.__i = ee(o, n, c, d)) != -1 && (d--, (s = n[l]) && (s.__u |= 2)), s == null || s.__v == null ? (l == -1 && (i > u ? f-- : i < u && f++), typeof o.type != "function" && (o.__u |= 4)) : l != c && (l == c - 1 ? f-- : l == c + 1 ? f++ : (l > c ? f-- : f++, o.__u |= 4))) : e.__k[a] = null;
	if (d) for (a = 0; a < u; a++) (s = n[a]) != null && !(2 & s.__u) && (s.__e == r && (r = w(s)), se(s, s));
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
function ee(e, t, n, r) {
	var i, a, o, s = e.key, c = e.type, l = t[n], u = l != null && !(2 & l.__u);
	if (l === null && s == null || u && s == l.key && c == l.type) return n;
	if (r > +!!u) {
		for (i = n - 1, a = n + 1; i >= 0 || a < t.length;) if ((l = t[o = i >= 0 ? i-- : a++]) != null && !(2 & l.__u) && s == l.key && c == l.type) return o;
	}
	return -1;
}
function M(e, t, n) {
	t[0] == "-" ? e.setProperty(t, n ?? "") : e[t] = n == null ? "" : typeof n != "number" || g.test(t) ? n : n + "px";
}
function N(e, t, n, r, i) {
	var a, o;
	n: if (t == "style") {
		if (typeof n == "string") e.style.cssText = n;
		else {
			if (typeof r == "string" && (e.style.cssText = r = ""), r) for (t in r) n && t in n || M(e.style, t, "");
			if (n) for (t in n) r && n[t] == r[t] || M(e.style, t, n[t]);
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
function P(e) {
	return function(n) {
		if (this.l) {
			var r = this.l[n.type + e];
			if (n[c] == null) n[c] = d++;
			else if (n[c] < r[l]) return;
			return r(t.event ? t.event(n) : n);
		}
	};
}
function te(e, n, r, i, a, o, s, c, l, u) {
	var d, f, p, m, g, b, x, T, E, D, O, A, j, ee, M, N, P = n.type;
	if (n.constructor !== void 0) return null;
	128 & r.__u && (l = !!(32 & r.__u), o = [c = n.__e = r.__e]), (d = t.__b) && d(n);
	n: if (typeof P == "function") {
		f = s.length;
		try {
			if (E = n.props, D = P.prototype && P.prototype.render, O = (d = P.contextType) && i[d.__c], A = d ? O ? O.props.value : d.__ : i, r.__c ? T = (p = n.__c = r.__c).__ = p.__E : (D ? n.__c = p = new P(E, A) : (n.__c = p = new C(E, A), p.constructor = P, p.render = ce), O && O.sub(p), p.state || (p.state = {}), p.__n = i, m = p.__d = !0, p.__h = [], p._sb = []), D && p.__s == null && (p.__s = p.state), D && P.getDerivedStateFromProps != null && (p.__s == p.state && (p.__s = v({}, p.__s)), v(p.__s, P.getDerivedStateFromProps(E, p.__s))), g = p.props, b = p.state, p.__v = n, m) D && P.getDerivedStateFromProps == null && p.componentWillMount != null && p.componentWillMount(), D && p.componentDidMount != null && p.__h.push(p.componentDidMount);
			else {
				if (D && P.getDerivedStateFromProps == null && E !== g && p.componentWillReceiveProps != null && p.componentWillReceiveProps(E, A), n.__v == r.__v || !p.__e && p.shouldComponentUpdate != null && !1 === p.shouldComponentUpdate(E, p.__s, A)) {
					n.__v != r.__v && (p.props = E, p.state = p.__s, p.__d = !1), n.__e = r.__e, n.__k = r.__k, n.__k.some(function(e) {
						e && (e.__ = n);
					}), h.push.apply(p.__h, p._sb), p._sb = [], p.__h.length && s.push(p), c = w(r);
					break n;
				}
				p.componentWillUpdate != null && p.componentWillUpdate(E, p.__s, A), D && p.componentDidUpdate != null && p.__h.push(function() {
					p.componentDidUpdate(g, b, x);
				});
			}
			if (p.context = A, p.props = E, p.__P = e, p.__e = !1, j = t.__r, ee = 0, D) p.state = p.__s, p.__d = !1, j && j(n), d = p.render(p.props, p.state, p.context), h.push.apply(p.__h, p._sb), p._sb = [];
			else do
				p.__d = !1, j && j(n), d = p.render(p.props, p.state, p.context), p.state = p.__s;
			while (p.__d && ++ee < 25);
			p.state = p.__s, p.getChildContext != null && (i = v(v({}, i), p.getChildContext())), D && !m && p.getSnapshotBeforeUpdate != null && (x = p.getSnapshotBeforeUpdate(g, b)), M = d != null && d.type === S && d.key == null ? ie(d.props.children) : d, c = k(e, _(M) ? M : [M], n, r, i, a, o, s, c, l, u), p.base = n.__e, n.__u &= -161, p.__h.length && s.push(p), T && (p.__E = p.__ = null);
		} catch (e) {
			if (s.length = f, n.__v = null, l || o != null) {
				if (e.then) {
					for (n.__u |= l ? 160 : 128; c && c.nodeType == 8 && c.nextSibling;) c = c.nextSibling;
					o != null && (o[o.indexOf(c)] = null), n.__e = c;
				} else if (o != null) for (N = o.length; N--;) y(o[N]);
			} else n.__e = r.__e;
			n.__k ??= r.__k || [], e.then || ne(n), t.__e(e, n, r);
		}
	} else o == null && n.__v == r.__v ? (n.__k = r.__k, n.__e = r.__e) : c = n.__e = ae(r.__e, n, r, i, a, o, s, l, u);
	return (d = t.diffed) && d(n), 128 & n.__u ? void 0 : c;
}
function ne(e) {
	e && (e.__c && (e.__c.__e = !0), e.__k && e.__k.some(ne));
}
function re(e, n, r) {
	for (var i = 0; i < r.length; i++) oe(r[i], r[++i], r[++i]);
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
function ie(e) {
	return typeof e != "object" || !e || e.__b > 0 ? e : _(e) ? e.map(ie) : e.constructor === void 0 ? v({}, e) : null;
}
function ae(n, r, i, a, o, s, c, l, u) {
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
		for (d in x) g = x[d], d == "dangerouslySetInnerHTML" ? p = g : d == "children" || d in S || d == "value" && "defaultValue" in S || d == "checked" && "defaultChecked" in S || N(n, d, null, g, o);
		for (d in S) g = S[d], d == "children" ? h = g : d == "dangerouslySetInnerHTML" ? f = g : d == "value" ? v = g : d == "checked" ? b = g : l && typeof g != "function" || x[d] === g || N(n, d, g, x[d], o);
		if (f) l || p && (f.__html == p.__html || f.__html == n.innerHTML) || (n.innerHTML = f.__html), r.__k = [];
		else if (p && (n.innerHTML = ""), k(r.type == "template" ? n.content : n, _(h) ? h : [h], r, i, a, C == "foreignObject" ? "http://www.w3.org/1999/xhtml" : o, s, c, s ? s[0] : i.__k && w(i, 0), l, u), s != null) for (d = s.length; d--;) y(s[d]);
		l && C != "textarea" || (d = "value", C == "progress" && v == null ? n.removeAttribute("value") : v != null && (v !== n[d] || C == "progress" && !v || C == "option" && v != x[d]) && N(n, d, v, x[d], o), d = "checked", b != null && b != n[d] && N(n, d, b, x[d], o));
	}
	return n;
}
function oe(e, n, r) {
	try {
		if (typeof e == "function") {
			var i = typeof e.__u == "function";
			i && e.__u(), i && n == null || (e.__u = e(n));
		} else e.current = n;
	} catch (e) {
		t.__e(e, r);
	}
}
function se(e, n, r) {
	var i, a;
	if (t.unmount && t.unmount(e), (i = e.ref) && (i.current && i.current != e.__e || oe(i, null, n)), (i = e.__c) != null) {
		if (i.componentWillUnmount) try {
			i.componentWillUnmount();
		} catch (e) {
			t.__e(e, n);
		}
		i.base = i.__P = i.__n = null;
	}
	if (i = e.__k) for (a = 0; a < i.length; a++) i[a] && se(i[a], n, r || typeof e.type != "function");
	r || y(e.__e), e.__c = e.__ = e.__e = void 0;
}
function ce(e, t, n) {
	return this.constructor(e, n);
}
function le(n, r, i) {
	var a, o, s, c;
	r == document && (r = document.documentElement), t.__ && t.__(n, r), o = (a = typeof i == "function") ? null : i && i.__k || r.__k, s = [], c = [], te(r, n = (!a && i || r).__k = b(S, null, [n]), o || m, m, r.namespaceURI, !a && i ? [i] : o ? null : r.firstChild ? e.call(r.childNodes) : null, s, !a && i ? i : o ? o.__e : r.firstChild, a, c), re(s, n, c), n.props.children = null;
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
}, O.__r = 0, s = Math.random().toString(8), c = "__d" + s, l = "__a" + s, u = /(PointerCapture)$|Capture$/i, d = 0, f = P(!1), p = P(!0);
// src/api.js
var ue = {
	"too many requests": "Слишком много запросов сразу. Повтори через пару секунд.",
	"answer too large": "Ответ слишком большой для вкладки.",
	"answer not JSON": "Ответ не прочитался.",
	"nothing came back": "Ответа нет.",
	"that add-in can't do it now": "Дополнение сейчас не может это сделать."
};
function F(e) {
	let t = String(e ?? ""), n = /^the relay answered (\d+)$/.exec(t);
	return n ? `Релей ответил ${n[1]}.` : Object.hasOwn(ue, t) ? ue[t] : t;
}
var de = (e) => `Не отправилось: ${F(e?.message || e)}`, fe = (e) => e?.error ? {
	...e,
	error: F(e.error)
} : e;
function pe(e) {
	let t = /* @__PURE__ */ new Set(), n = !1, r = null;
	async function i(t, n = {}) {
		return fe(await e.request(t, n));
	}
	async function a(t, n = {}) {
		let r = { name: t };
		for (let [e, t] of Object.entries(n)) t != null && (r[e] = typeof t == "boolean" ? t : String(t));
		let i;
		try {
			i = await e.request("view", r);
		} catch (e) {
			throw de(e);
		}
		if (i?.error) throw F(i.error);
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
var I, L, me, he, R = 0, ge = [], z = t, _e = z.__b, ve = z.__r, ye = z.diffed, be = z.__c, xe = z.unmount, Se = z.__;
function Ce(e, t) {
	z.__h && z.__h(L, e, R || t), R = 0;
	var n = L.__H || (L.__H = {
		__: [],
		__h: []
	});
	return e >= n.__.length && n.__.push({}), n.__[e];
}
function B(e) {
	return R = 1, we(je, e);
}
function we(e, t, n) {
	var r = Ce(I++, 2);
	if (r.t = e, !r.__c && (r.__ = [n ? n(t) : je(void 0, t), function(e) {
		var t = r.__N ? r.__N[0] : r.__[0], n = r.t(t, e);
		t !== n && (r.__N = [n, r.__[1]], r.__c.setState({}));
	}], r.__c = L, !L.__f)) {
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
		L.__f = !0;
		var a = L.shouldComponentUpdate, o = L.componentWillUpdate;
		L.componentWillUpdate = function(e, t, n) {
			if (this.__e) {
				var r = a;
				a = void 0, i(e, t, n), a = r;
			}
			o && o.call(this, e, t, n);
		}, L.shouldComponentUpdate = i;
	}
	return r.__N || r.__;
}
function V(e, t) {
	var n = Ce(I++, 3);
	!z.__s && Ae(n.__H, t) && (n.__ = e, n.u = t, L.__H.__h.push(n));
}
function H(e) {
	return R = 5, Te(function() {
		return { current: e };
	}, []);
}
function Te(e, t) {
	var n = Ce(I++, 7);
	return Ae(n.__H, t) && (n.__ = e(), n.__H = t, n.__h = e), n.__;
}
function Ee() {
	for (var e; e = ge.shift();) {
		var t = e.__H;
		if (e.__P && t) try {
			t.__h.some(U), t.__h.some(ke), t.__h = [];
		} catch (n) {
			t.__h = [], z.__e(n, e.__v);
		}
	}
}
z.__b = function(e) {
	L = null, _e && _e(e);
}, z.__ = function(e, t) {
	e && t.__k && t.__k.__m && (e.__m = t.__k.__m), Se && Se(e, t);
}, z.__r = function(e) {
	ve && ve(e), I = 0;
	var t = (L = e.__c).__H;
	t && (me === L ? (t.__h = [], L.__h = [], t.__.some(function(e) {
		e.__N && (e.__ = e.__N), e.u = e.__N = void 0;
	})) : (t.__h.some(U), t.__h.some(ke), t.__h = [], I = 0)), me = L;
}, z.diffed = function(e) {
	ye && ye(e);
	var t = e.__c;
	t && t.__H && (t.__H.__h.length && (ge.push(t) !== 1 && he === z.requestAnimationFrame || ((he = z.requestAnimationFrame) || Oe)(Ee)), t.__H.__.some(function(e) {
		e.u &&= (e.__H = e.u, void 0);
	})), me = L = null;
}, z.__c = function(e, t) {
	t.some(function(e) {
		try {
			e.__h.some(U), e.__h = e.__h.filter(function(e) {
				return !e.__ || ke(e);
			});
		} catch (n) {
			t.some(function(e) {
				e.__h &&= [];
			}), t = [], z.__e(n, e.__v);
		}
	}), be && be(e, t);
}, z.unmount = function(e) {
	xe && xe(e);
	var t, n = e.__c;
	n && n.__H && (n.__H.__.some(function(e) {
		try {
			U(e);
		} catch (e) {
			t = e;
		}
	}), n.__H = void 0, t && z.__e(t, n.__v));
};
var De = typeof requestAnimationFrame == "function";
function Oe(e) {
	var t, n = function() {
		clearTimeout(r), De && cancelAnimationFrame(t), setTimeout(e);
	}, r = setTimeout(n, 35);
	De && (t = requestAnimationFrame(n));
}
function U(e) {
	var t = L, n = e.__c;
	typeof n == "function" && (e.__c = void 0, n()), L = t;
}
function ke(e) {
	var t = L;
	e.__c = e.__(), L = t;
}
function Ae(e, t) {
	return !e || e.length !== t.length || t.some(function(t, n) {
		return t !== e[n];
	});
}
function je(e, t) {
	return typeof t == "function" ? t(e) : t;
}
// src/segment.js
var Me = [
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
], Ne = "bambu-tab.segment", Pe = "printer";
function Fe(e) {
	return Me.some((t) => t.id === e) ? e : Pe;
}
function Ie(e = globalThis.localStorage) {
	try {
		return Fe(e?.getItem(Ne));
	} catch {
		return Pe;
	}
}
function Le(e, t = globalThis.localStorage) {
	try {
		t?.setItem(Ne, e);
	} catch {}
}
// src/status.js
var Re = {
	IDLE: "Свободен",
	RUNNING: "Печатает",
	PAUSE: "На паузе",
	PREPARE: "Готовится",
	FINISH: "Готово",
	FAILED: "Ошибка",
	UNKNOWN: "Нет данных"
};
function ze(e) {
	let t = e?.down || null;
	if (!e?.snapshot) return {
		label: "Загрузка…",
		down: t
	};
	let n = e.snapshot.status?.gcode_state || "UNKNOWN";
	return {
		label: Re[n] || n,
		down: t
	};
}
// src/ui/cls.js
var W = (...e) => e.filter(Boolean).join(" "), Be = 0;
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
		__v: --Be,
		__i: -1,
		__u: 0,
		__source: a,
		__self: o
	};
	if (typeof e == "function" && (s = e.defaultProps)) for (c in s) l[c] === void 0 && (l[c] = s[c]);
	return t.vnode && t.vnode(u), u;
}
// src/ui/Button.jsx
function K({ kind: e = "primary", class: t, children: n, ...r }) {
	return /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-button", `bt-button-${e}`, t),
		...r,
		children: n
	});
}
// src/ui/Card.jsx
function Ve({ class: e, children: t, ...n }) {
	return /* @__PURE__ */ G("div", {
		class: W("bt-card", e),
		...n,
		children: t
	});
}
// src/stock/stock.js
var He = [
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
], q = " ", Ue = /^#[0-9a-fA-F]{6}$/, We = "Нет тары: укажи линейку или взвесь пустую катушку", J = (e) => `${Math.round(Number(e) || 0)}`, Ge = (e) => Array.isArray(e.slots) ? e.slots : e.slot == null ? [] : [e.slot], Ke = (e) => e === 0 ? "с внешней катушки" : `из слота ${e}`;
function qe(e) {
	let t = Ge(e);
	return {
		id: e.id,
		number: `№${e.id}`,
		label: e.label || e.material || "",
		brand: e.brand || "",
		colorName: e.color_name || "",
		color: Ue.test(e.color_hex || "") ? e.color_hex : null,
		active: e.active !== !1,
		title: [e.label || e.material, e.color_name].filter(Boolean).join(" "),
		left: `${J(e.remaining_g)} из ${J(e.net_g)}${q}г`,
		pct: e.net_g > 0 ? Math.max(0, Math.min(100, Math.round(100 * e.remaining_g / e.net_g))) : 0,
		slotNumber: e.slot ?? null,
		slot: t.length ? t.map((e) => e === 0 ? "Внешняя" : `Слот ${e}`).join(", ") : "на складе",
		raw: e
	};
}
function Je(e, t = "", n = "", { retired: r = !1 } = {}) {
	let i = String(t || "").trim().toLowerCase().replace(/^№/, "");
	return (e || []).map(qe).filter((e) => e.active !== r && (!n || e.label === n) && (!i || String(e.id) === i || [
		e.brand,
		e.colorName,
		e.label,
		e.title
	].some((e) => e.toLowerCase().includes(i)))).sort((e, t) => (e.slotNumber == null) - (t.slotNumber == null) || (e.slotNumber ?? 0) - (t.slotNumber ?? 0) || t.id - e.id);
}
function Ye(e) {
	return [...new Set((e || []).map(qe).filter((e) => e.active && e.label).map((e) => e.label))].sort();
}
function Xe(e) {
	return (e?.spools || []).filter((e) => e.key).sort((e, t) => t.id - e.id)[0]?.key || e?.materials?.[0]?.key || "";
}
function Ze(e, t) {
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
function Y(e) {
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
function Qe(e) {
	return {
		...e,
		remaining_g: e.net_g
	};
}
function $e(e, t) {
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
	let r = Y(t), i = { id: String(t.id) };
	for (let [e, t] of Object.entries(n)) t != null && String(t) !== String(r[e] ?? "") && (i[e] = String(t));
	return i;
}
function et(e) {
	return e?.tare_g == null ? {
		line: We,
		disabled: !0
	} : {
		line: "",
		disabled: !1
	};
}
function tt(e) {
	let t = e?.data?.weigh;
	if (!t) return null;
	let n = `Осталось ${J((X(e.data.spool) || t.spool || {}).remaining_g)}${q}г`;
	return {
		line: t.warn && t.note ? `${n}. ${t.note}` : n,
		warn: !!t.warn
	};
}
function nt(e, t) {
	let n = e?.data?.weigh;
	return n ? {
		...t,
		...n.spool || {},
		...X(e.data.spool) || {}
	} : null;
}
function rt(e) {
	let t = Number(String(e ?? "").trim().replace(",", "."));
	return String(e ?? "").trim() && t > 0 ? t : null;
}
function it(e) {
	let t = Ge(e);
	return t.length ? `Убрать №${e.id}? Она уйдёт ${t.map(Ke).join(" и ")}` : "Точно убрать?";
}
function at(e) {
	let t = /№(\d+) добавлена/.exec(e || "");
	return t ? Number(t[1]) : null;
}
function ot(e) {
	return e ? { all: !0 } : {};
}
function X(e) {
	return e && typeof e == "object" && e.spool && typeof e.spool == "object" ? e.spool : null;
}
var st = {
	low: "мало",
	dry_due: "пора сушить",
	no_calibration: "нет калибровки",
	no_line: "без линейки"
}, ct = Object.keys(st), lt = (e) => {
	let t = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(e || ""));
	return t ? `${t[3]}.${t[2]}.${t[1]}` : String(e || "");
};
function ut(e, t = null) {
	return Array.isArray(e) ? ct.filter((t) => e.includes(t)).map((e) => ({
		key: e,
		label: e === "dry_due" && t ? `${st[e]}, сушили ${lt(t)}` : st[e]
	})) : [];
}
var dt = /* @__PURE__ */ new Set([
	"line",
	"colour",
	"batch",
	"spool"
]), ft = (e) => /temp|temperature/.test(e) ? " °C" : e === "filament_retraction_length" ? " мм" : e === "filament_max_volumetric_speed" ? " мм³/с" : "", pt = (e, t) => {
	if (t == null || t === "") return "";
	let n = Array.isArray(t) ? t.join(", ") : String(t);
	return n ? `${n}${ft(e)}` : "";
}, mt = "ручной пресет, без калибровки из базы", ht = "калибровок нет: значения из каталога и базового пресета";
function gt(e) {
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
		value: pt(e.key, e.value),
		source: e.source || "",
		calibrated: dt.has(e.layer)
	})), r = (Array.isArray(t.notes) ? t.notes : []).filter((e) => typeof e == "string" && e);
	return !t.manual && n.length && !r.length && !n.some((e) => e.calibrated) && r.push(ht), {
		preset: t.preset || null,
		lead: t.manual ? mt : null,
		rows: n,
		notes: r
	};
}
function _t(e, t = "") {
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
var vt = {
	low: "низкая",
	medium: "средняя",
	high: "высокая"
}, yt = (e, t) => Array.isArray(e) ? `${e.filter((e) => e != null).join("–")}${t}` : e == null ? "" : `${e}${t}`, bt = /^https?:\/\/\S+$/i;
function xt(e) {
	if (!e || typeof e != "object") return null;
	let t = e.verified ? e.values || {} : e.reference || {}, n = [
		["сопло", yt(t.nozzle_c, " °C")],
		["стол", yt(t.bed_c, " °C")],
		["плотность", t.density == null ? "" : `${t.density} г/см³`]
	].filter(([, e]) => e), r = [];
	return e.drying?.c != null && r.push(["сушка", `${e.drying.c} °C${e.drying.h == null ? "" : `, ${e.drying.h} ч`}`]), e.hygroscopic && r.push(["гигроскопичность", vt[e.hygroscopic] || e.hygroscopic]), {
		title: [e.brand, e.name].filter(Boolean).join(" ") || e.id,
		unverified: e.verified ? null : "не проверено",
		reference: !e.verified && n.length ? e.reference_label || "справка, не применяется" : null,
		facts: n,
		more: r,
		tips: (e.tips || []).filter((e) => typeof e == "string" && e),
		sources: (e.sources || []).filter((e) => typeof e == "string" && e).map((e) => ({
			href: bt.test(e) ? e : null,
			text: e
		}))
	};
}
function St(e) {
	return (e?.spools || []).map((e) => ({
		value: e.kind,
		label: e.tare_g == null ? e.kind : `${e.kind}, тара ${J(e.tare_g)}${q}г`
	}));
}
var Ct = {
	measured: "взвешена",
	catalogue: "из линейки"
};
function wt(e) {
	if (e?.tare_g == null) return "Тары нет";
	let t = Ct[e.tare_source] || e.tare_source;
	return `Тара ${J(e.tare_g)}${q}г${t ? `, ${t}` : ""}`;
}
function Tt(e) {
	return (Array.isArray(e) ? e : []).map((e) => {
		let t = Number(e.drift_g);
		return {
			at: e.at,
			date: lt(e.date || e.at),
			left: `${J(e.remaining_g)}${q}г`,
			drift: e.drift_g == null || !Number.isFinite(t) ? "" : `${t < 0 ? "−" : "+"}${J(Math.abs(t))}${q}г`
		};
	});
}
var Et = [
	"line_id",
	"spool_kind",
	"batch",
	"colour_slug",
	"seller",
	"bought_on",
	"low_stock_g"
];
function Dt(e) {
	return Object.fromEntries(Et.map((t) => [t, e?.[t] == null ? "" : String(e[t])]));
}
function Ot(e, t) {
	if (!e) return {};
	let n = Dt(t), r = {}, i = [];
	for (let t of Et) {
		let a = String(e[t] ?? "").trim();
		a !== n[t] && (a ? r[t] = a : i.push(t));
	}
	return i.includes("line_id") && (delete r.spool_kind, i.splice(0, i.length, ...i.filter((e) => e !== "spool_kind"))), i.length && (r.clear = i.join(",")), r;
}
// src/stock/Badges.jsx
var kt = /* @__PURE__ */ new Set(["low", "dry_due"]);
function At({ badges: e, lastDriedOn: t = null }) {
	let n = ut(e, t);
	return n.length ? /* @__PURE__ */ G("span", {
		class: "bt-badges",
		"aria-label": "Отметки",
		children: n.map((e) => /* @__PURE__ */ G("span", {
			class: W("bt-badge", kt.has(e.key) && "bt-badge-warn"),
			children: e.label
		}, e.key))
	}) : null;
}
// src/stock/Form.jsx
function Z({ title: e, children: t }) {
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
function Q({ draft: e, name: t, set: n, ...r }) {
	return /* @__PURE__ */ G("input", {
		class: "bt-input",
		value: e[t] ?? "",
		onInput: (e) => n({ [t]: e.currentTarget.value }),
		...r
	});
}
function jt({ draft: e, set: t, materials: n, existing: r, symbol: i, onMaterial: a }) {
	let o = (e.color_hex || "").toUpperCase();
	return /* @__PURE__ */ G(S, { children: [
		/* @__PURE__ */ G(Z, {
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
		/* @__PURE__ */ G(Z, {
			title: "Цвет",
			children: [/* @__PURE__ */ G("div", {
				class: "bt-palette",
				children: He.map((e) => /* @__PURE__ */ G("button", {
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
				}), /* @__PURE__ */ G(Q, {
					draft: e,
					name: "color_name",
					set: t,
					placeholder: "Название цвета",
					maxLength: 40,
					"aria-label": "Название цвета"
				})]
			})]
		}),
		/* @__PURE__ */ G(Z, {
			title: "Бренд",
			children: /* @__PURE__ */ G(Q, {
				draft: e,
				name: "brand",
				set: t,
				placeholder: "Бренд",
				maxLength: 40,
				"aria-label": "Бренд"
			})
		}),
		r ? /* @__PURE__ */ G(Z, {
			title: "Осталось, г",
			children: /* @__PURE__ */ G("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ G(Q, {
					draft: e,
					name: "remaining_g",
					set: t,
					inputMode: "numeric",
					"aria-label": "Осталось, г"
				}), /* @__PURE__ */ G("button", {
					type: "button",
					class: "bt-button bt-button-plain",
					onClick: () => t(Qe(e)),
					children: "Полная катушка"
				})]
			})
		}) : null,
		/* @__PURE__ */ G(Z, {
			title: `Цена${i ? `, ${i}` : ""}`,
			children: /* @__PURE__ */ G(Q, {
				draft: e,
				name: "price",
				set: t,
				inputMode: "decimal",
				placeholder: "0",
				"aria-label": "Цена"
			})
		}),
		/* @__PURE__ */ G(Z, {
			title: "Вес нетто, г",
			children: /* @__PURE__ */ G(Q, {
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
var Mt = 30, Nt = null, Pt = /* @__PURE__ */ new Map();
async function Ft(e) {
	return Nt ||= (await e("lines"))?.lines || [], Nt;
}
async function It(e, t) {
	return Pt.has(t) || Pt.set(t, await e("line", { id: t })), Pt.get(t);
}
function $({ kb: e, set: t, name: n, title: r, ...i }) {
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
function Lt({ view: e, onPick: t, onClose: n }) {
	let [r, i] = B(Nt), [a, o] = B(null), [s, c] = B("");
	async function l() {
		o(null);
		try {
			i(await Ft(e));
		} catch (e) {
			o(String(e));
		}
	}
	if (V(() => {
		r || l();
	}, []), a) return /* @__PURE__ */ G(S, { children: [/* @__PURE__ */ G("p", {
		class: "bt-error",
		children: a
	}), /* @__PURE__ */ G(K, {
		kind: "plain",
		onClick: l,
		children: "Повторить"
	})] });
	if (!r) return /* @__PURE__ */ G("p", {
		class: "bt-note",
		children: "Загружаю линейки…"
	});
	let u = _t(r, s);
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
				}), /* @__PURE__ */ G(K, {
					kind: "plain",
					onClick: n,
					children: "Отмена"
				})]
			}),
			u.slice(0, Mt).map((e) => /* @__PURE__ */ G("button", {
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
			u.length > Mt ? /* @__PURE__ */ G("p", {
				class: "bt-note",
				children: [
					"Ещё ",
					u.length - Mt,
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
function Rt({ kb: e, set: t, card: n, view: r, busy: i = !1 }) {
	let a = n.spool, [o, s] = B(!1), [c, l] = B(null), [u, d] = B(null), f = e.line_id && e.line_id === a.line_id, p = f && !n.line;
	V(() => {
		if (d(null), !e.line_id || f) {
			l(f ? n.line : null);
			let r = St(n.line).map((e) => e.value);
			f && n.line && e.spool_kind && !r.includes(e.spool_kind) && t({ spool_kind: a.spool_kind || "" });
			return;
		}
		let i = !0;
		return It(r, e.line_id).then((n) => {
			if (!i) return;
			l(n);
			let r = St(n).map((e) => e.value);
			r.includes(e.spool_kind) || t({ spool_kind: r.length === 1 ? r[0] : "" });
		}, (e) => i && d(String(e))), () => {
			i = !1;
		};
	}, [e.line_id, n]);
	let m = e.line_id ? p ? `линейка ${e.line_id} не найдена` : (c && c.id === e.line_id ? [c.brand, c.name].filter(Boolean).join(" ") : null) || _t(Nt, "").find((t) => t.id === e.line_id)?.title || e.line_id : "без линейки", h = St(c && c.id === e.line_id ? c : null), g = a.low_stock_default == null ? "" : `${Math.round(a.low_stock_default)}`;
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
							e.line_id ? /* @__PURE__ */ G(K, {
								kind: "plain",
								onClick: () => t({
									line_id: "",
									spool_kind: ""
								}),
								children: "Отвязать"
							}) : null,
							o ? null : /* @__PURE__ */ G(K, {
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
			o ? /* @__PURE__ */ G(Lt, {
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
				children: wt(a)
			}),
			/* @__PURE__ */ G($, {
				kb: e,
				set: t,
				name: "batch",
				title: "Партия",
				maxLength: 40
			}),
			/* @__PURE__ */ G($, {
				kb: e,
				set: t,
				name: "colour_slug",
				title: "Цвет в базе",
				placeholder: "например jet-black",
				maxLength: 40,
				autocapitalize: "off",
				spellcheck: !1
			}),
			/* @__PURE__ */ G($, {
				kb: e,
				set: t,
				name: "seller",
				title: "Продавец",
				maxLength: 60
			}),
			/* @__PURE__ */ G($, {
				kb: e,
				set: t,
				name: "bought_on",
				title: "Куплена",
				type: "date"
			}),
			/* @__PURE__ */ G($, {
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
function zt(e, t) {
	let n = globalThis.Telegram?.WebApp;
	n?.openLink && (e.preventDefault(), n.openLink(t));
}
function Bt({ line: e }) {
	let [t, n] = B(!1), r = xt(e);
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
			r.facts.length ? /* @__PURE__ */ G(S, { children: [r.reference ? /* @__PURE__ */ G("span", {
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
					onClick: (t) => zt(t, e.href),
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
function Vt({ card: e }) {
	let t = gt(e);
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
function Ht({ weighings: e }) {
	let t = Tt(e);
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
var Ut = 4e3;
function Wt({ spool: e, run: t, onWeighed: n }) {
	let [r, i] = B(""), [a, o] = B(null), [s, c] = B(!1), l = et(e);
	async function u() {
		if (s) return;
		let i = rt(r);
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
		let l = tt(a);
		l ? (o(l), n(nt(a, e), a)) : a?.error && o({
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
				}), /* @__PURE__ */ G(K, {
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
function Gt({ spool: e, inv: t, symbol: n, run: r, view: i, onDone: a }) {
	let [o, s] = B(() => Y(e)), [c, l] = B(e), [u, d] = B(null), [f, p] = B(null), [m, h] = B(null), [g, _] = B(!1), [v, y] = B(!1), b = (e) => s((t) => ({
		...t,
		...e
	})), x = (e) => h((t) => ({
		...t,
		...e
	}));
	function C(e, t) {
		return X(e) ? (d(e), p(null), t && h(Dt(e.spool)), !0) : !1;
	}
	async function w() {
		p(null);
		try {
			C(await i("spool", { id: e.id }), !0) || p("Карточка не прочиталась.");
		} catch (e) {
			p(String(e));
		}
	}
	V(() => {
		w();
	}, []), V(() => {
		if (!g) return;
		let e = setTimeout(() => _(!1), Ut);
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
		t && C(i, !0) ? (l(i.spool), s(Y(i.spool))) : a();
	}
	function E() {
		let e = Ot(m, X(u)), t = {
			...$e(o, c),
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
	let O = e.active !== !1, k = X(u) || e;
	return /* @__PURE__ */ G(Ve, {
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
					/* @__PURE__ */ G(At, {
						badges: k.badges,
						lastDriedOn: k.last_dried_on
					})
				]
			}),
			u && m ? /* @__PURE__ */ G(S, { children: [
				/* @__PURE__ */ G(Rt, {
					kb: m,
					set: x,
					card: u,
					view: i,
					busy: v
				}),
				/* @__PURE__ */ G(Vt, { card: u }),
				/* @__PURE__ */ G(Bt, { line: u.line }),
				/* @__PURE__ */ G(Ht, { weighings: u.weighings })
			] }) : f ? /* @__PURE__ */ G("div", {
				class: "bt-group",
				children: [/* @__PURE__ */ G("p", {
					class: "bt-error",
					children: f
				}), /* @__PURE__ */ G(K, {
					kind: "plain",
					onClick: w,
					children: "Повторить"
				})]
			}) : /* @__PURE__ */ G("p", {
				class: "bt-stock-loading",
				children: "Загружаю карточку…"
			}),
			O ? /* @__PURE__ */ G(Wt, {
				spool: e,
				run: r,
				onWeighed: (e, t) => {
					l(e), b({ remaining_g: Y(e).remaining_g }), C(t?.data?.spool, !1);
				}
			}) : null,
			/* @__PURE__ */ G("fieldset", {
				class: "bt-fieldset bt-stock",
				disabled: v,
				"aria-label": "Катушка",
				children: /* @__PURE__ */ G(jt, {
					draft: o,
					set: b,
					materials: t?.materials,
					existing: !0,
					symbol: n
				})
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-actions",
				children: [/* @__PURE__ */ G(K, {
					disabled: v,
					onClick: E,
					children: "Сохранить"
				}), O ? /* @__PURE__ */ G(K, {
					kind: "danger",
					disabled: v,
					onClick: D,
					children: g ? it(e) : "Убрать со склада"
				}) : /* @__PURE__ */ G(K, {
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
function Kt({ on: e = !1, class: t, children: n, ...r }) {
	return /* @__PURE__ */ G("button", {
		type: "button",
		class: W("bt-chip", e && "bt-chip-on", t),
		"aria-pressed": String(e),
		...r,
		children: n
	});
}
// src/stock/List.jsx
function qt({ row: e, onOpen: t }) {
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
				/* @__PURE__ */ G(At, {
					badges: e.raw.badges,
					lastDriedOn: e.raw.last_dried_on
				})
			]
		})]
	});
}
function Jt({ inv: e, all: t, query: n, material: r, onQuery: i, onMaterial: a, onToggle: o, onOpen: s, onNew: c }) {
	let l = e?.spools || [], u = Je(l, n, t ? "" : r, { retired: t }), d = t ? [] : Ye(l), f = n || r && !t ? "Ничего не нашлось." : t ? "Убранных катушек нет." : "Катушек пока нет. Добавь первую.";
	return /* @__PURE__ */ G(S, { children: [
		t ? /* @__PURE__ */ G(S, { children: [/* @__PURE__ */ G("button", {
			type: "button",
			class: "bt-link",
			onClick: o,
			children: "‹ Склад"
		}), /* @__PURE__ */ G("span", {
			class: "bt-section-title",
			children: "Убранные"
		})] }) : /* @__PURE__ */ G(K, {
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
			children: [/* @__PURE__ */ G(Kt, {
				on: r === "",
				onClick: () => a(""),
				children: "Все"
			}), d.map((e) => /* @__PURE__ */ G(Kt, {
				on: r === e,
				onClick: () => a(e),
				children: e
			}, e))]
		}) : null,
		u.length ? u.map((e) => /* @__PURE__ */ G(qt, {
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
function Yt({ inv: e, symbol: t, run: n, onDone: r }) {
	let [i, a] = B(() => Ze(e, Xe(e))), [o, s] = B(null), [c, l] = B(!1), u = (e) => a((t) => ({
		...t,
		...e
	}));
	function d(t) {
		let n = Ze(e, t);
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
			e = await n("spool", $e(i, null));
		} finally {
			l(!1);
		}
		if (!e?.text || e.error) return;
		let t = at(e.text);
		t ? s(t) : r();
	}
	return o ? /* @__PURE__ */ G(Ve, {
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
			/* @__PURE__ */ G(K, {
				onClick: r,
				children: "Готово"
			})
		]
	}) : /* @__PURE__ */ G(Ve, {
		class: "bt-stock",
		children: [
			/* @__PURE__ */ G("div", {
				class: "bt-title",
				children: "Новая катушка"
			}),
			/* @__PURE__ */ G(jt, {
				draft: i,
				set: u,
				materials: e?.materials,
				symbol: t,
				onMaterial: d
			}),
			/* @__PURE__ */ G("div", {
				class: "bt-actions",
				children: /* @__PURE__ */ G(K, {
					disabled: c,
					onClick: f,
					children: "Добавить"
				})
			})
		]
	});
}
// src/stock/Stock.jsx
function Xt({ api: e, host: t, toast: n, symbol: r }) {
	let [i, a] = B(null), [o, s] = B(!1), [c, l] = B(null), [u, d] = B(""), [f, p] = B(""), [m, h] = B(null), g = H(0), _ = H(null);
	async function v(t) {
		let n = ++g.current;
		try {
			let r = await e.view("spools", ot(t));
			if (n !== g.current) return;
			r && a(r), l(null);
		} catch (e) {
			n === g.current && l(String(e));
		}
	}
	V(() => {
		v(o);
	}, [o]);
	async function y(t, r) {
		let i;
		try {
			i = await e.request(t, r);
		} catch (e) {
			i = { error: `Не отправилось: ${F(e?.message || e)}` };
		}
		return i?.error ? n(i.error) : i?.text && n(i.text), i?.data?.spools ? (g.current++, a(i.data.spools), l(null)) : i?.text && !i.error && v(o), i;
	}
	let b = () => h(null), x = m !== null;
	V(() => {
		if (x && (_.current?.scrollIntoView?.({ block: "start" }), t?.back)) return t.back(b), () => t.back(null);
	}, [x]);
	let C;
	if (!i) C = c ? /* @__PURE__ */ G(S, { children: [/* @__PURE__ */ G("p", {
		class: "bt-error",
		children: c
	}), /* @__PURE__ */ G(K, {
		kind: "plain",
		onClick: () => v(o),
		children: "Повторить"
	})] }) : /* @__PURE__ */ G("p", {
		class: "bt-stock-loading",
		children: "Загружаю склад…"
	});
	else if (m === "new") C = /* @__PURE__ */ G(Yt, {
		inv: i,
		symbol: r,
		run: y,
		onDone: b
	});
	else if (x) {
		let t = (i.spools || []).find((e) => e.id === m);
		C = t ? /* @__PURE__ */ G(Gt, {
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
	} else C = /* @__PURE__ */ G(Jt, {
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
			C
		]
	});
}
// src/ui/Segments.jsx
function Zt({ items: e, value: t, onChange: n, label: r }) {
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
function Qt({ text: e, onDone: t, ms: n = 2500 }) {
	return V(() => {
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
function $t({ host: e, api: t, loadLegacy: n }) {
	let [r, i] = B(Ie), [a, o] = B(null), [s, c] = B(""), [l, u] = B(null), d = H(null), f = H(null), p = H(r);
	function m(e) {
		p.current = e, i(e), Le(e), h(e);
	}
	function h(e) {
		Promise.resolve(f.current?.show(e)).catch(() => {});
	}
	let g = (t) => e.toast ? e.toast(t) : c(t);
	V(() => t.onState(o), []), V(() => {
		let r = !0, i = {
			...e,
			request: t.request,
			onState: t.onState,
			view: t.view,
			toast: g
		};
		return n().then((e) => {
			r && (f.current = e.mountLegacy(d.current, i, p.current, { go: m }));
		}, (e) => {
			r && u(`Вкладка не загрузилась: ${e?.message || e}`);
		}), () => {
			r = !1;
		};
	}, []);
	let _ = ze(a);
	return /* @__PURE__ */ G("div", {
		class: "bt-shell",
		children: [
			/* @__PURE__ */ G("header", {
				class: "bt-header",
				children: [/* @__PURE__ */ G("span", {
					class: "bt-state",
					children: ["Принтер: ", _.label]
				}), _.down ? /* @__PURE__ */ G("span", {
					class: "bt-down",
					children: _.down
				}) : null]
			}),
			/* @__PURE__ */ G(Zt, {
				items: Me,
				value: r,
				onChange: m,
				label: "Разделы"
			}),
			l ? /* @__PURE__ */ G("p", {
				class: "bt-error",
				children: l
			}) : null,
			r === "spools" ? /* @__PURE__ */ G(Xt, {
				api: t,
				host: e,
				toast: g,
				symbol: a?.snapshot?.currency?.symbol || ""
			}) : null,
			/* @__PURE__ */ G("div", {
				class: "bt-legacy",
				ref: d
			}),
			/* @__PURE__ */ G(Qt, {
				text: s,
				onDone: () => c("")
			})
		]
	});
}
// src/styles.css?inline
var en = ".bambu-tab{color:var(--bt-text)}.bambu-tab .bt-shell{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-header{flex-wrap:wrap;align-items:baseline;gap:4px 12px;padding:4px 2px 0;display:flex}.bambu-tab .bt-state{font-weight:600}.bambu-tab .bt-down{color:var(--bt-danger);font-size:13px}.bambu-tab .bt-error{color:var(--bt-danger);margin:0}.bambu-tab .bt-segs{background:var(--bt-card);border-radius:10px;grid-auto-columns:minmax(0,1fr);grid-auto-flow:column;gap:2px;padding:2px;display:grid}.bambu-tab .bt-seg,.bambu-tab .bt-chip,.bambu-tab .bt-button{appearance:none;box-sizing:border-box;min-height:44px;color:var(--bt-text);font:inherit;text-align:center;text-transform:none;letter-spacing:normal;box-shadow:none;cursor:pointer;background:0 0;border:1px solid #0000;border-radius:8px;margin:0;padding:0 14px}.bambu-tab .bt-seg-on{background:var(--bt-accent);color:var(--bt-accent-text);font-weight:600}.bambu-tab .bt-chip{border-color:var(--bt-hint);border-radius:18px;min-height:36px;padding:0 12px}.bambu-tab .bt-chip-on{background:var(--bt-accent);border-color:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button-primary{background:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button-plain{border-color:var(--bt-accent);color:var(--bt-accent)}.bambu-tab .bt-button-danger{border-color:var(--bt-danger);color:var(--bt-danger)}.bambu-tab .bt-seg:disabled,.bambu-tab .bt-chip:disabled,.bambu-tab .bt-button:disabled{opacity:.5;cursor:default}.bambu-tab .bt-card{background:var(--bt-card);color:var(--bt-text);border-radius:12px;padding:12px}.bambu-tab .bt-field{flex-direction:column;gap:4px;display:flex}.bambu-tab .bt-field-label,.bambu-tab .bt-field-hint{color:var(--bt-hint);font-size:13px}.bambu-tab .bt-input{appearance:none;box-sizing:border-box;border:1px solid var(--bt-hint);background:var(--bt-bg);width:100%;min-height:44px;color:var(--bt-text);font:inherit;box-shadow:none;border-radius:8px;margin:0;padding:0 12px}.bambu-tab select.bt-input{appearance:auto}.bambu-tab .bt-input:focus{outline:2px solid var(--bt-accent);outline-offset:-1px}.bambu-tab .bt-sheet-back{z-index:20;background:#00000059;background:color-mix(in srgb, var(--bt-text) 35%, transparent);align-items:flex-end;display:flex;position:fixed;inset:0}.bambu-tab .bt-sheet{box-sizing:border-box;background:var(--bt-bg);width:100%;max-height:85vh;color:var(--bt-text);border-radius:16px 16px 0 0;padding:16px;overflow-y:auto}.bambu-tab .bt-sheet-title{margin-bottom:12px;font-weight:600}.bambu-tab .bt-toast{z-index:30;background:var(--bt-text);color:var(--bt-bg);text-align:center;border-radius:10px;padding:10px 14px;position:fixed;bottom:16px;left:16px;right:16px}.bambu-tab .bt-stock{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-stock-loading{color:var(--bt-hint);margin:0}.bambu-tab .bt-link{appearance:none;min-height:44px;color:var(--bt-accent);font:inherit;text-align:left;box-shadow:none;cursor:pointer;background:0 0;border:0;align-self:flex-start;margin:0;padding:0}.bambu-tab .bt-chips{flex-wrap:wrap;gap:6px;display:flex}.bambu-tab .bt-row{appearance:none;box-sizing:border-box;background:var(--bt-card);width:100%;min-height:44px;color:var(--bt-text);font:inherit;text-align:left;box-shadow:none;cursor:pointer;border:0;border-radius:12px;align-items:center;gap:10px;margin:0;padding:8px 10px;display:flex}.bambu-tab .bt-row-retired{opacity:.6}.bambu-tab .bt-row-text{overflow-wrap:anywhere;flex-direction:column;flex:1;gap:4px;min-width:0;display:flex}.bambu-tab .bt-sub{color:var(--bt-hint);font-size:.875em}.bambu-tab .bt-swatch{width:22px;height:22px;box-shadow:inset 0 0 0 1px var(--bt-hint);border-radius:50%;flex:none}.bambu-tab .bt-bar{background:var(--bt-bg);border-radius:3px;height:6px;overflow:hidden}.bambu-tab .bt-bar-fill{background:var(--bt-accent);height:100%;display:block}.bambu-tab .bt-title{font-weight:600}.bambu-tab .bt-group{flex-direction:column;gap:4px;display:flex}.bambu-tab .bt-line{align-items:center;gap:8px;display:flex}.bambu-tab .bt-line>.bt-input{flex:1;min-width:0}.bambu-tab .bt-line>.bt-button{flex:none}.bambu-tab .bt-palette{grid-template-columns:repeat(8,1fr);gap:6px;display:grid}.bambu-tab .bt-pick{appearance:none;min-height:44px;box-shadow:inset 0 0 0 1px var(--bt-hint);cursor:pointer;border:0;border-radius:10px;margin:0;padding:0}.bambu-tab .bt-pick-on{box-shadow:0 0 0 3px var(--bt-bg), 0 0 0 5px var(--bt-accent)}.bambu-tab .bt-color{appearance:none;box-sizing:border-box;border:1px solid var(--bt-hint);background:var(--bt-bg);border-radius:8px;flex:none;width:52px;min-height:44px;margin:0;padding:2px}.bambu-tab .bt-note{color:var(--bt-hint);margin:0}.bambu-tab .bt-note-warn{color:var(--bt-danger)}.bambu-tab .bt-actions{flex-wrap:wrap;gap:8px;display:flex}.bambu-tab .bt-done{text-align:center;flex-direction:column;align-items:center;gap:8px;display:flex}.bambu-tab .bt-done p{margin:0}.bambu-tab .bt-number{font-size:48px;font-weight:700}.bambu-tab .bt-badges{flex-wrap:wrap;gap:4px;display:flex}.bambu-tab .bt-badge{border:1px solid var(--bt-hint);color:var(--bt-hint);white-space:nowrap;border-radius:10px;padding:1px 8px;font-size:12px;font-weight:400;line-height:16px;display:inline-block}.bambu-tab .bt-badge-warn{border-color:var(--bt-danger);color:var(--bt-danger)}.bambu-tab .bt-card-head{flex-wrap:wrap;align-items:center;gap:6px 10px;display:flex}.bambu-tab .bt-section{border-top:1px solid var(--bt-bg);flex-direction:column;gap:6px;padding-top:10px;display:flex}.bambu-tab .bt-fieldset{border:0;min-width:0;margin:0;padding:0}.bambu-tab .bt-fieldset.bt-section{border-top:1px solid var(--bt-bg);padding-top:10px}.bambu-tab .bt-fieldset:disabled{opacity:.6}.bambu-tab .bt-section-title{flex-wrap:wrap;align-items:center;gap:8px;font-weight:600;display:flex}.bambu-tab .bt-preset{overflow-wrap:anywhere}.bambu-tab .bt-kv{grid-template-columns:max-content minmax(0,1fr);gap:4px 12px;margin:0;display:grid}.bambu-tab .bt-kv-row{display:contents}.bambu-tab .bt-kv dt{color:var(--bt-hint)}.bambu-tab .bt-kv dd{overflow-wrap:anywhere;margin:0}.bambu-tab .bt-calibrated{font-weight:600}.bambu-tab .bt-nowrap{white-space:nowrap}.bambu-tab .bt-tips{margin:0;padding-left:20px}.bambu-tab .bt-sources{flex-wrap:wrap;gap:4px 10px;display:flex}.bambu-tab .bt-source{overflow-wrap:anywhere}.bambu-tab a.bt-source{color:var(--bt-accent)}.bambu-tab .bt-line-name{overflow-wrap:anywhere;flex:1;min-width:0}.bambu-tab .bt-picker{flex-direction:column;gap:6px;max-height:60vh;display:flex;overflow-y:auto}.bambu-tab .bt-picker .bt-row{background:var(--bt-bg)}", tn = [
	[
		"--bt-bg",
		["secondary_bg_color"],
		"#efeff4"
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
		["section_bg_color", "bg_color"],
		"#ffffff"
	],
	[
		"--bt-danger",
		["destructive_text_color"],
		"#e53935"
	]
];
function nn(e) {
	let t = {};
	for (let [n, r, i] of tn) t[n] = r.map((t) => e?.[t]).find((e) => typeof e == "string" && e) || i;
	return t;
}
function rn(e) {
	return e?.colorScheme === "dark" ? "dark" : "light";
}
function an(e, t = globalThis.Telegram?.WebApp) {
	let n = () => {
		for (let [n, r] of Object.entries(nn(t?.themeParams))) e.style.setProperty(n, r);
		e.style.setProperty("color-scheme", rn(t));
	};
	return n(), t?.onEvent?.("themeChanged", n), () => t?.offEvent?.("themeChanged", n);
}
// src/main.jsx
var on = () => import("./legacy-print.js");
function sn(e, t) {
	let n = e.ownerDocument || globalThis.document, r = n.createElement("div");
	r.className = "bambu-tab";
	let i = n.createElement("style");
	i.textContent = en;
	let a = n.createElement("div");
	r.append(i, a), e.append(r), an(r), le(/* @__PURE__ */ G($t, {
		host: t,
		api: pe(t),
		loadLegacy: on
	}), a);
}
export { sn as mount };
