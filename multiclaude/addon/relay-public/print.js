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
		o.__v = n.__v + 1, t.vnode && t.vnode(o), re(e.__P, o, n, e.__n, e.__P.namespaceURI, 32 & n.__u ? [r] : null, i, r ?? T(n), !!(32 & n.__u), a), o.__v = n.__v, o.__.__k[o.__i] = o, ae(i, o, a), n.__e = n.__ = null, o.__e != r && D(o);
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
	for (c = A(n, t, y, c, b), d = 0; d < b; d++) (p = n.__k[d]) != null && (f = p.__i != -1 && y[p.__i] || h, p.__i = d, v = re(e, p, f, i, a, o, s, c, l, u), m = p.__e, p.ref && f.ref != p.ref && (f.ref && ce(f.ref, null, p), u.push(p.ref, p.__c || m, p)), _ == null && m != null && (_ = m), 4 & p.__u ? (c = te(p, c, e), f.__e && (f.__e = null)) : typeof p.type == "function" && v !== void 0 ? c = v : m && (c = m.nextSibling), p.__u &= -7);
	return n.__e = _, c;
}
function A(e, t, n, r, i) {
	var a, o, s, c, l, u = n.length, d = u, f = 0;
	for (e.__k = Array(i), a = 0; a < i; a++) (o = t[a]) != null && typeof o != "boolean" && typeof o != "function" ? (typeof o == "string" || typeof o == "number" || typeof o == "bigint" || o.constructor == String ? o = e.__k[a] = S(null, o, null, null, null) : v(o) ? o = e.__k[a] = S(C, { children: o }, null, null, null) : o.constructor === void 0 && o.__b > 0 ? o = e.__k[a] = S(o.type, o.props, o.key, o.ref ? o.ref : null, o.__v) : e.__k[a] = o, c = a + f, o.__ = e, o.__b = e.__b + 1, s = null, (l = o.__i = j(o, n, c, d)) != -1 && (d--, (s = n[l]) && (s.__u |= 2)), s == null || s.__v == null ? (l == -1 && (i > u ? f-- : i < u && f++), typeof o.type != "function" && (o.__u |= 4)) : l != c && (l == c - 1 ? f-- : l == c + 1 ? f++ : (l > c ? f-- : f++, o.__u |= 4))) : e.__k[a] = null;
	if (d) for (a = 0; a < u; a++) (s = n[a]) != null && !(2 & s.__u) && (s.__e == r && (r = T(s)), le(s, s));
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
function j(e, t, n, r) {
	var i, a, o, s = e.key, c = e.type, l = t[n], u = l != null && !(2 & l.__u);
	if (l === null && s == null || u && s == l.key && c == l.type) return n;
	if (r > +!!u) {
		for (i = n - 1, a = n + 1; i >= 0 || a < t.length;) if ((l = t[o = i >= 0 ? i-- : a++]) != null && !(2 & l.__u) && s == l.key && c == l.type) return o;
	}
	return -1;
}
function M(e, t, n) {
	t[0] == "-" ? e.setProperty(t, n ?? "") : e[t] = n == null ? "" : typeof n != "number" || _.test(t) ? n : n + "px";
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
function ne(e) {
	return function(n) {
		if (this.l) {
			var r = this.l[n.type + e];
			if (n[c] == null) n[c] = d++;
			else if (n[c] < r[l]) return;
			return r(t.event ? t.event(n) : n);
		}
	};
}
function re(e, n, r, i, a, o, s, c, l, u) {
	var d, f, p, m, h, _, x, S, E, D, O, k, A, te, j, M, N = n.type;
	if (n.constructor !== void 0) return null;
	128 & r.__u && (l = !!(32 & r.__u), o = [c = n.__e = r.__e]), (d = t.__b) && d(n);
	n: if (typeof N == "function") {
		f = s.length;
		try {
			if (E = n.props, D = N.prototype && N.prototype.render, O = (d = N.contextType) && i[d.__c], k = d ? O ? O.props.value : d.__ : i, r.__c ? S = (p = n.__c = r.__c).__ = p.__E : (D ? n.__c = p = new N(E, k) : (n.__c = p = new w(E, k), p.constructor = N, p.render = ue), O && O.sub(p), p.state || (p.state = {}), p.__n = i, m = p.__d = !0, p.__h = [], p._sb = []), D && p.__s == null && (p.__s = p.state), D && N.getDerivedStateFromProps != null && (p.__s == p.state && (p.__s = y({}, p.__s)), y(p.__s, N.getDerivedStateFromProps(E, p.__s))), h = p.props, _ = p.state, p.__v = n, m) D && N.getDerivedStateFromProps == null && p.componentWillMount != null && p.componentWillMount(), D && p.componentDidMount != null && p.__h.push(p.componentDidMount);
			else {
				if (D && N.getDerivedStateFromProps == null && E !== h && p.componentWillReceiveProps != null && p.componentWillReceiveProps(E, k), n.__v == r.__v || !p.__e && p.shouldComponentUpdate != null && !1 === p.shouldComponentUpdate(E, p.__s, k)) {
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
			p.state = p.__s, p.getChildContext != null && (i = y(y({}, i), p.getChildContext())), D && !m && p.getSnapshotBeforeUpdate != null && (x = p.getSnapshotBeforeUpdate(h, _)), j = d != null && d.type === C && d.key == null ? oe(d.props.children) : d, c = ee(e, v(j) ? j : [j], n, r, i, a, o, s, c, l, u), p.base = n.__e, n.__u &= -161, p.__h.length && s.push(p), S && (p.__E = p.__ = null);
		} catch (e) {
			if (s.length = f, n.__v = null, l || o != null) {
				if (e.then) {
					for (n.__u |= l ? 160 : 128; c && c.nodeType == 8 && c.nextSibling;) c = c.nextSibling;
					o != null && (o[o.indexOf(c)] = null), n.__e = c;
				} else if (o != null) for (M = o.length; M--;) b(o[M]);
			} else n.__e = r.__e;
			n.__k ??= r.__k || [], e.then || ie(n), t.__e(e, n, r);
		}
	} else o == null && n.__v == r.__v ? (n.__k = r.__k, n.__e = r.__e) : c = n.__e = se(r.__e, n, r, i, a, o, s, l, u);
	return (d = t.diffed) && d(n), 128 & n.__u ? void 0 : c;
}
function ie(e) {
	e && (e.__c && (e.__c.__e = !0), e.__k && e.__k.some(ie));
}
function ae(e, n, r) {
	for (var i = 0; i < r.length; i++) ce(r[i], r[++i], r[++i]);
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
function oe(e) {
	return typeof e != "object" || !e || e.__b > 0 ? e : v(e) ? e.map(oe) : e.constructor === void 0 ? y({}, e) : null;
}
function se(n, r, i, a, o, s, c, l, u) {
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
		for (d in x) g = x[d], d == "dangerouslySetInnerHTML" ? p = g : d == "children" || d in S || d == "value" && "defaultValue" in S || d == "checked" && "defaultChecked" in S || N(n, d, null, g, o);
		for (d in S) g = S[d], d == "children" ? m = g : d == "dangerouslySetInnerHTML" ? f = g : d == "value" ? _ = g : d == "checked" ? y = g : l && typeof g != "function" || x[d] === g || N(n, d, g, x[d], o);
		if (f) l || p && (f.__html == p.__html || f.__html == n.innerHTML) || (n.innerHTML = f.__html), r.__k = [];
		else if (p && (n.innerHTML = ""), ee(r.type == "template" ? n.content : n, v(m) ? m : [m], r, i, a, C == "foreignObject" ? "http://www.w3.org/1999/xhtml" : o, s, c, s ? s[0] : i.__k && T(i, 0), l, u), s != null) for (d = s.length; d--;) b(s[d]);
		l && C != "textarea" || (d = "value", C == "progress" && _ == null ? n.removeAttribute("value") : _ != null && (_ !== n[d] || C == "progress" && !_ || C == "option" && _ != x[d]) && N(n, d, _, x[d], o), d = "checked", y != null && y != n[d] && N(n, d, y, x[d], o));
	}
	return n;
}
function ce(e, n, r) {
	try {
		if (typeof e == "function") {
			var i = typeof e.__u == "function";
			i && e.__u(), i && n == null || (e.__u = e(n));
		} else e.current = n;
	} catch (e) {
		t.__e(e, r);
	}
}
function le(e, n, r) {
	var i, a;
	if (t.unmount && t.unmount(e), (i = e.ref) && (i.current && i.current != e.__e || ce(i, null, n)), (i = e.__c) != null) {
		if (i.componentWillUnmount) try {
			i.componentWillUnmount();
		} catch (e) {
			t.__e(e, n);
		}
		i.base = i.__P = i.__n = null;
	}
	if (i = e.__k) for (a = 0; a < i.length; a++) i[a] && le(i[a], n, r || typeof e.type != "function");
	r || b(e.__e), e.__c = e.__ = e.__e = void 0;
}
function ue(e, t, n) {
	return this.constructor(e, n);
}
function de(n, r, i) {
	var a, o, s, c;
	r == document && (r = document.documentElement), t.__ && t.__(n, r), o = (a = typeof i == "function") ? null : i && i.__k || r.__k, s = [], c = [], re(r, n = (!a && i || r).__k = x(C, null, [n]), o || h, h, r.namespaceURI, !a && i ? [i] : o ? null : r.firstChild ? e.call(r.childNodes) : null, s, !a && i ? i : o ? o.__e : r.firstChild, a, c), ae(s, n, c), n.props.children = null;
}
function fe(e) {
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
}, k.__r = 0, s = Math.random().toString(8), c = "__d" + s, l = "__a" + s, u = /(PointerCapture)$|Capture$/i, d = 0, f = ne(!1), p = ne(!0), m = 0;
// src/api.js
var pe = {
	"too many requests": "Слишком много запросов сразу. Повтори через пару секунд.",
	"answer too large": "Ответ слишком большой для вкладки.",
	"answer not JSON": "Ответ не прочитался.",
	"nothing came back": "Ответа нет.",
	"that add-in can't do it now": "Дополнение сейчас не может это сделать."
};
function me(e) {
	let t = String(e ?? ""), n = /^the relay answered (\d+)$/.exec(t);
	return n ? `Релей ответил ${n[1]}.` : Object.hasOwn(pe, t) ? pe[t] : t;
}
var he = (e) => `Не отправилось: ${me(e?.message || e)}`, ge = (e) => e?.error ? {
	...e,
	error: me(e.error)
} : e;
function _e(e) {
	let t = /* @__PURE__ */ new Set(), n = !1, r = null;
	async function i(t, n = {}) {
		try {
			return ge(await e.request(t, n));
		} catch (e) {
			return { error: he(e) };
		}
	}
	async function a(t, n = {}) {
		let r = { name: t };
		for (let [e, t] of Object.entries(n)) t != null && (r[e] = typeof t == "boolean" ? t : String(t));
		let i;
		try {
			i = await e.request("view", r);
		} catch (e) {
			throw he(e);
		}
		if (i?.error) throw me(i.error);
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
var P, F, ve, ye, be = 0, xe = [], I = t, Se = I.__b, Ce = I.__r, we = I.diffed, Te = I.__c, Ee = I.unmount, De = I.__;
function L(e, t) {
	I.__h && I.__h(F, e, be || t), be = 0;
	var n = F.__H || (F.__H = {
		__: [],
		__h: []
	});
	return e >= n.__.length && n.__.push({}), n.__[e];
}
function R(e) {
	return be = 1, Oe(Ie, e);
}
function Oe(e, t, n) {
	var r = L(P++, 2);
	if (r.t = e, !r.__c && (r.__ = [n ? n(t) : Ie(void 0, t), function(e) {
		var t = r.__N ? r.__N[0] : r.__[0], n = r.t(t, e);
		t !== n && (r.__N = [n, r.__[1]], r.__c.setState({}));
	}], r.__c = F, !F.__f)) {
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
		F.__f = !0;
		var a = F.shouldComponentUpdate, o = F.componentWillUpdate;
		F.componentWillUpdate = function(e, t, n) {
			if (this.__e) {
				var r = a;
				a = void 0, i(e, t, n), a = r;
			}
			o && o.call(this, e, t, n);
		}, F.shouldComponentUpdate = i;
	}
	return r.__N || r.__;
}
function z(e, t) {
	var n = L(P++, 3);
	!I.__s && Fe(n.__H, t) && (n.__ = e, n.u = t, F.__H.__h.push(n));
}
function ke(e, t) {
	var n = L(P++, 4);
	!I.__s && Fe(n.__H, t) && (n.__ = e, n.u = t, F.__h.push(n));
}
function B(e) {
	return be = 5, V(function() {
		return { current: e };
	}, []);
}
function V(e, t) {
	var n = L(P++, 7);
	return Fe(n.__H, t) && (n.__ = e(), n.__H = t, n.__h = e), n.__;
}
function H(e) {
	var t = F.context[e.__c], n = L(P++, 9);
	return n.c = e, t ? (n.__ ?? (n.__ = !0, t.sub(F)), t.props.value) : e.__;
}
function Ae() {
	for (var e; e = xe.shift();) {
		var t = e.__H;
		if (e.__P && t) try {
			t.__h.some(Ne), t.__h.some(Pe), t.__h = [];
		} catch (n) {
			t.__h = [], I.__e(n, e.__v);
		}
	}
}
I.__b = function(e) {
	F = null, Se && Se(e);
}, I.__ = function(e, t) {
	e && t.__k && t.__k.__m && (e.__m = t.__k.__m), De && De(e, t);
}, I.__r = function(e) {
	Ce && Ce(e), P = 0;
	var t = (F = e.__c).__H;
	t && (ve === F ? (t.__h = [], F.__h = [], t.__.some(function(e) {
		e.__N && (e.__ = e.__N), e.u = e.__N = void 0;
	})) : (t.__h.some(Ne), t.__h.some(Pe), t.__h = [], P = 0)), ve = F;
}, I.diffed = function(e) {
	we && we(e);
	var t = e.__c;
	t && t.__H && (t.__H.__h.length && (xe.push(t) !== 1 && ye === I.requestAnimationFrame || ((ye = I.requestAnimationFrame) || Me)(Ae)), t.__H.__.some(function(e) {
		e.u &&= (e.__H = e.u, void 0);
	})), ve = F = null;
}, I.__c = function(e, t) {
	t.some(function(e) {
		try {
			e.__h.some(Ne), e.__h = e.__h.filter(function(e) {
				return !e.__ || Pe(e);
			});
		} catch (n) {
			t.some(function(e) {
				e.__h &&= [];
			}), t = [], I.__e(n, e.__v);
		}
	}), Te && Te(e, t);
}, I.unmount = function(e) {
	Ee && Ee(e);
	var t, n = e.__c;
	n && n.__H && (n.__H.__.some(function(e) {
		try {
			Ne(e);
		} catch (e) {
			t = e;
		}
	}), n.__H = void 0, t && I.__e(t, n.__v));
};
var je = typeof requestAnimationFrame == "function";
function Me(e) {
	var t, n = function() {
		clearTimeout(r), je && cancelAnimationFrame(t), setTimeout(e);
	}, r = setTimeout(n, 35);
	je && (t = requestAnimationFrame(n));
}
function Ne(e) {
	var t = F, n = e.__c;
	typeof n == "function" && (e.__c = void 0, n()), F = t;
}
function Pe(e) {
	var t = F;
	e.__c = e.__(), F = t;
}
function Fe(e, t) {
	return !e || e.length !== t.length || t.some(function(t, n) {
		return t !== e[n];
	});
}
function Ie(e, t) {
	return typeof t == "function" ? t(e) : t;
}
// src/actions.js
var Le = ["prepare", "confirm"];
function Re(e, t = {}) {
	return [e, ...Object.keys(t).sort().map((e) => t[e])].join("|");
}
function ze(e, t = {}, n = null) {
	return e === "prepare" || e === "confirm" && (t.index === "0" || n == null || n !== t.message_id);
}
function Be(e, t = !1) {
	return t ? "⏳" : e === "prepare" ? "⏳ Готовлю…" : "⏳ …";
}
function Ve({ request: e, toast: t, facts: n, changed: r = () => {} }) {
	let i = /* @__PURE__ */ new Set();
	function a(e, t = null) {
		let r = n().preparing;
		return !!r && String(r.job_id) === String(e) && (t == null || String(r.plate) === String(t));
	}
	function o(e, t = {}) {
		if (i.has(Re(e, t))) return !0;
		let { preparing: r, confirmId: a } = n();
		return ze(e, t, a) ? !!r || [...i].some((e) => Le.includes(e.split("|")[0])) : !1;
	}
	function s(e, t = {}) {
		return i.has(Re(e, t)) || e === "prepare" && a(t.job_id, t.plate);
	}
	function c(e) {
		return a(e) || [...i].some((t) => t.startsWith(`prepare|${e}|`));
	}
	async function l(n, a = {}) {
		if (o(n, a)) return;
		let s = Re(n, a);
		i.add(s), r();
		let c;
		try {
			c = await e(n, a);
		} catch (e) {
			c = { error: he(e) };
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
var He = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }), Ue = new Intl.NumberFormat("ru-RU", {
	minimumFractionDigits: 2,
	maximumFractionDigits: 2
}), We = (e) => e != null && Number.isFinite(Number(e));
function U(e) {
	if (!We(e)) return "";
	let t = Math.round(Number(e));
	return t >= 60 ? `${Math.floor(t / 60)} ч ${t % 60} мин` : `${t} мин`;
}
function Ge(e, t) {
	if (!We(e)) return "";
	let n = Number(e);
	return `${(Number.isInteger(n) ? He : Ue).format(n)}${t ? "\xA0" + t : ""}`;
}
function W(e) {
	return We(e) ? `${Math.round(Number(e))} г` : "";
}
function Ke(e) {
	return (/* @__PURE__ */ new Date(e * 1e3)).toLocaleTimeString("ru-RU", {
		hour: "2-digit",
		minute: "2-digit"
	});
}
function qe(e) {
	let t = Math.max(0, Math.round(e || 0));
	return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
}
// src/confirm.js
var Je = /^#[0-9a-fA-F]{6}$/;
function Ye(e, t = Date.now() / 1e3) {
	let n = e?.snapshot;
	if (!n) return null;
	let r = (n.pending || []).find((e) => e.kind === "start" || e.kind === "stop");
	return r ? {
		message_id: r.message_id,
		kind: r.kind,
		text: r.text || "",
		labels: r.labels || [],
		checklist: r.kind === "start" ? Xe(r, e.files, n.currency?.symbol || "", t) : null
	} : null;
}
function Xe(e, t, n, r) {
	let i = e.facts;
	if (!i || typeof i != "object") return null;
	let a = (t || []).find((t) => t.name === `confirm:${e.message_id}`), o = a ? Math.max(0, Math.round(r - a.at)) : null, s = [`нужно ${W(i.grams)}`, i.spool_grams == null ? "" : `из ${W(i.spool_grams)}`].filter(Boolean).join(" ");
	return {
		title: `Печать ${i.name}, стол ${i.plate}`,
		thumb: `plate:${i.job_id}:${i.plate}`,
		slot: [
			i.slot === "external" ? "Внешняя катушка" : i.slot == null ? "Слот не выбран" : `Слот ${i.slot}`,
			[i.material, i.color].filter(Boolean).join(" "),
			s
		].filter(Boolean).join(" · "),
		color: Je.test(i.color_hex || "") ? i.color_hex : null,
		low: i.spool_grams != null && Number(i.grams) > Number(i.spool_grams),
		numbers: [
			U(i.minutes),
			Ge(i.cost, n),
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
function Ze(e) {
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
var G = fe(null);
function Qe(e, t) {
	let { page: n } = H(G), [, r] = R(0);
	return n.has(e) || n.set(e, typeof t == "function" ? t() : t), [n.get(e), (t) => {
		n.set(e, typeof t == "function" ? t(n.get(e)) : t), r((e) => e + 1);
	}];
}
// src/ui/cls.js
var K = (...e) => e.filter(Boolean).join(" "), $e = 0;
Array.isArray;
function q(e, n, r, i, a, o) {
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
		__v: --$e,
		__i: -1,
		__u: 0,
		__source: a,
		__self: o
	};
	if (typeof e == "function" && (s = e.defaultProps)) for (c in s) l[c] === void 0 && (l[c] = s[c]);
	return t.vnode && t.vnode(u), u;
}
// src/ui/Icon.jsx
function et({ name: e }) {
	return /* @__PURE__ */ q("span", {
		class: `bt-icon bt-i-${e}`,
		"aria-hidden": "true"
	});
}
// src/ui/Act.jsx
function J({ action: e, values: t = {}, off: n = !1, kind: r = "plain", icon: i, aria: a, class: o, children: s }) {
	let { actions: c } = H(G), l = c.mine(e, t);
	return /* @__PURE__ */ q("button", {
		type: "button",
		class: K("bt-button", `bt-button-${r}`, a && "bt-icon-button", o),
		disabled: n || c.waits(e, t),
		onClick: () => c.ask(e, t),
		"aria-label": a || void 0,
		title: a || void 0,
		children: l ? Be(e, !!a) : /* @__PURE__ */ q(C, { children: [i ? /* @__PURE__ */ q(et, { name: i }) : null, s] })
	});
}
// src/ui/Picture.jsx
function Y({ file: e, label: t, variant: n = "picture", class: r }) {
	let { pictures: i } = H(G), a = i.get(e.key);
	return n === "row" && a.status !== "ready" ? /* @__PURE__ */ q("div", { class: K("bt-thumb", "bt-placeholder", r) }) : a.status === "expired" ? /* @__PURE__ */ q("p", {
		class: "bt-note",
		children: "Картинка устарела, обнови."
	}) : a.status === "failed" ? /* @__PURE__ */ q("p", {
		class: "bt-note",
		children: "Картинка не загрузилась."
	}) : a.status === "loading" ? /* @__PURE__ */ q("p", {
		class: "bt-note",
		children: "Загружаю картинку…"
	}) : /* @__PURE__ */ q("figure", {
		class: K(n === "row" ? "bt-thumb" : "bt-picture", r),
		children: [/* @__PURE__ */ q("img", {
			src: a.url,
			alt: t
		}), /* @__PURE__ */ q("figcaption", {
			class: "bt-sub",
			children: [
				t,
				", ",
				Ke(e.at)
			]
		})]
	});
}
// src/ConfirmSheet.jsx
function tt() {
	let { state: e } = H(G), t = Ye(e), n = B(null), [r, i] = R(0), a = !!t;
	if (ke(() => {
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
	return /* @__PURE__ */ q(C, { children: [/* @__PURE__ */ q("div", {
		class: "bt-confirm-room",
		style: { height: `${r}px` }
	}), /* @__PURE__ */ q("div", {
		class: "bt-confirm",
		ref: n,
		role: "region",
		"aria-label": "Подтверждение",
		children: [
			o ? /* @__PURE__ */ q(C, { children: [
				/* @__PURE__ */ q("div", {
					class: "bt-line",
					children: [s ? /* @__PURE__ */ q(Y, {
						file: s,
						label: "Стол",
						variant: "row"
					}) : null, /* @__PURE__ */ q("div", {
						class: "bt-title",
						children: o.title
					})]
				}),
				o.frame ? /* @__PURE__ */ q(Y, {
					file: o.frame,
					label: "Стол",
					class: "bt-confirm-frame"
				}) : /* @__PURE__ */ q("p", {
					class: "bt-note",
					children: "Снимаю стол…"
				}),
				o.frameAge ? /* @__PURE__ */ q("div", {
					class: "bt-sub",
					children: o.frameAge
				}) : null,
				/* @__PURE__ */ q("div", {
					class: K("bt-line", o.low && "bt-note-warn"),
					children: [/* @__PURE__ */ q("span", {
						class: "bt-swatch bt-swatch-square",
						style: o.color ? { background: o.color } : null
					}), /* @__PURE__ */ q("span", { children: o.slot })]
				}),
				/* @__PURE__ */ q("div", { children: o.numbers }),
				o.plate ? /* @__PURE__ */ q("div", {
					class: "bt-sub",
					children: o.plate
				}) : null
			] }) : /* @__PURE__ */ q("div", {
				class: "bt-pre",
				children: t.text
			}),
			/* @__PURE__ */ q("div", {
				class: "bt-actions",
				children: t.labels.map((e, n) => /* @__PURE__ */ q(J, {
					action: "confirm",
					values: {
						message_id: String(t.message_id),
						index: String(n)
					},
					kind: n === 0 ? "primary" : "plain",
					children: e
				}, n))
			}),
			o ? /* @__PURE__ */ q("div", {
				class: "bt-sub bt-pre",
				children: t.text
			}) : null
		]
	})] });
}
// src/detail/detail.js
var nt = {
	server: "сервер",
	pc: "с ПК",
	job: "задание"
};
function rt(e, t = {}) {
	return Array.isArray(e) ? e.map((e) => ({
		...e,
		badge: e.source === "pc" && e.synced_at ? `с ПК, синхронизировано ${Ke(e.synced_at)}` : nt[e.source] || e.source,
		next: e.source === "job" ? null : e.printable ? "job" : e.source === "pc" ? "build" : "assistant",
		task: t[e.id] || null
	})) : null;
}
function it(e, t) {
	return t?.kind === "job" ? e.find((e) => e.id === t.id) || null : t?.kind === "model" && e.filter((e) => e.model_id === t.id).sort((e, t) => t.id - e.id)[0] || null;
}
function at(e, t) {
	return ["sliced", "chosen"].includes(e.status) && t.buttons.length > 0 && !t.down;
}
function ot(e, t) {
	return [
		U(e.minutes),
		W(e.grams),
		Ge(e.cost, t)
	].filter(Boolean).join(" · ");
}
function st(e, t) {
	return t && e.plates.some((e) => e.index === t) ? t : e.plates[0].index;
}
function ct(e, t = {}) {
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
function lt(e, t) {
	return e.ok ? [
		`${e.n}.`,
		U(e.minutes),
		W(e.grams),
		Ge(e.cost, t),
		e.chosen ? "✓" : ""
	].filter(Boolean).join(" · ") : `${e.n}. не нарезался`;
}
function ut(e, t) {
	return e.length <= 1 ? [] : t ? e : [0, ...e];
}
function dt(e, t) {
	let n = [];
	for (let [r, i] of Object.entries(e || {})) {
		let e = `${r}:${i.started_at}`;
		i.kind !== "build" || i.state !== "done" || t.has(e) || (t.add(e), n.push(r));
	}
	return n;
}
// src/pictures.js
function ft(e) {
	let t = (e || []).find((e) => e.name === "camera"), n = {}, r = {};
	for (let t of e || []) {
		let e = {
			key: t.key,
			at: t.at
		};
		t.name.startsWith("plate:") ? n[t.name.slice(6)] = e : t.name.startsWith("model:") ? r[t.name.slice(6)] = e : t.name.startsWith("modelpng:") ? r[`png:${t.name.slice(9)}`] = e : t.name.startsWith("toolpath:") && (r[`tp:${t.name.slice(9)}`] = e);
	}
	return {
		camera: t ? {
			key: t.key,
			at: t.at
		} : null,
		plates: n,
		modelFiles: r
	};
}
function pt(e) {
	return new Set([...(e?.files || []).map((e) => e.key), ...Object.values(e?.thumbs || {}).map((e) => e.key)].filter(Boolean));
}
function mt({ file: e, release: t = () => {}, changed: n = () => {} }) {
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
var ht = [
	"IDLE",
	"FINISH",
	"FAILED"
], gt = /^#[0-9a-fA-F]{6}$/, _t = [
	["low", "мало"],
	["dry_due", "пора сушить"],
	["no_calibration", "нет калибровки"],
	["no_line", "без линейки"]
], vt = ["low", "dry_due"];
function yt(e) {
	return Array.isArray(e) ? _t.filter(([t]) => e.includes(t)).map(([, e]) => e) : [];
}
function bt(e) {
	return Array.isArray(e) && vt.some((t) => e.includes(t));
}
var xt = (e) => e === 0 ? "с внешней катушки" : `из слота ${e}`, St = (e) => Array.isArray(e.slots) ? e.slots : e.slot == null ? [] : [e.slot], Ct = (e) => `${Math.round(Number(e) || 0)}`;
function wt(e, t) {
	let n = (t?.trayType || "").toUpperCase();
	return (e?.spools || []).filter((e) => e.active !== !1 && e.id !== t?.spoolId).map((e) => {
		let t = St(e);
		return {
			id: e.id,
			number: `№${e.id}`,
			brand: e.brand || "",
			color: gt.test(e.color_hex || "") ? e.color_hex : null,
			title: [e.label || e.material, e.color_name].filter(Boolean).join(" "),
			left: `${Ct(e.remaining_g)} из ${Ct(e.net_g)} г`,
			from: t.length ? t.map(xt).join(" и ") : null,
			rank: t.length ? 2 : n && (e.material || "").toUpperCase() === n ? 0 : 1
		};
	}).sort((e, t) => e.rank - t.rank || t.id - e.id);
}
function Tt(e, t) {
	if (e.error) return {
		kind: "error",
		error: e.error
	};
	if (!e.data) return { kind: "loading" };
	let n = wt(e.data, t);
	return n.length ? {
		kind: "rows",
		rows: n
	} : { kind: "empty" };
}
function Et(e, t, n = ht) {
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
function Dt(e) {
	let t = e?.data?.tips;
	return Array.isArray(t) && t.find((e) => typeof e == "string" && e) || null;
}
function Ot(e, t) {
	let n = /* @__PURE__ */ new Map();
	for (let [r, i] of e) t.some((e) => e.number === r && e.spoolId === i.id) && n.set(r, i);
	return n;
}
function kt(e) {
	let t = Math.max(0, Math.round(Number(e) || 0));
	return t >= 60 ? `${Math.floor(t / 60)} ч ${t % 60} мин` : `${t} мин`;
}
var At = {
	checking: "Проверяет",
	drying: "Сушит",
	cooling: "Остывает",
	stopping: "Останавливается",
	error: "Ошибка сушки",
	runaway: "Ошибка сушки: перегрев",
	off: "Не сушит",
	unknown: "Нет данных"
};
function jt(e, t, n = ht, r = null) {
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
			e.minutes_left > 0 ? `ещё ${kt(e.minutes_left)}` : null
		].filter(Boolean).join(" · ") || null;
		return {
			word: At[e.status] || "Сушит",
			line: t,
			note: null,
			actions: e.status === "stopping" ? [] : ["stop"]
		};
	}
	let i = {
		word: At.off,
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
function Mt(e, t, n, r) {
	let [i, a] = t === "temp" ? [r.temp_min, r.temp_max] : [1, r.hours_max];
	return {
		...e,
		[t]: Math.min(a, Math.max(i, e[t] + n))
	};
}
function Nt(e, t) {
	return {
		unit: String(e),
		temp: String(t.temp),
		hours: String(t.hours)
	};
}
// src/printer/printer.js
var Pt = {
	IDLE: "Свободен",
	RUNNING: "Печатает",
	PAUSE: "На паузе",
	PREPARE: "Готовится",
	FINISH: "Готово",
	FAILED: "Ошибка",
	UNKNOWN: "Нет данных"
}, Ft = {
	finished: "готово",
	failed: "ошибка",
	cancelled: "остановлено"
}, It = [
	"IDLE",
	"FINISH",
	"FAILED",
	"UNKNOWN"
], Lt = [
	"new",
	"sliced",
	"slice_failed"
], Rt = {
	new: "Новое",
	slicing: "Нарезается…",
	sliced: "Готово к печати",
	slice_failed: "Не нарезалось"
}, zt = /^#[0-9a-fA-F]{6}$/;
function Bt(e, t = Date.now() / 1e3) {
	let n = e?.snapshot, r = {
		...ft(e?.files),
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
	let f = l ? "Сервис не отвечает" : s.some((e) => e.kind === "start") ? "Подтверждение уже ждёт" : It.includes(o) ? null : o === "PAUSE" ? "Принтер на паузе" : i.remaining_min == null ? "Принтер занят" : `Принтер занят до ${Ke(t + i.remaining_min * 60)}`;
	return {
		loading: !1,
		down: l,
		status: {
			state: o,
			link: i.link || null,
			label: Pt[o] || o
		},
		buttons: d,
		resume: c && o === "PAUSE" ? {
			message_id: c.message_id,
			index: 0
		} : null,
		confirmOpen: s.some((e) => e.kind === "start" || e.kind === "stop"),
		slots: (n.slots || []).map((e) => Vt(e, u.includes(o) ? i.slot_in_use : null)),
		idleStates: a.idle_states || ht,
		ams: Array.isArray(n.ams) ? n.ams : [],
		dryRange: a.ams_drying || null,
		jobs: (n.jobs || []).map((e) => ({
			id: e.id,
			name: e.name,
			status: e.status,
			statusLabel: Rt[e.status] || e.status,
			plates: e.plates || [],
			model_id: e.model_id || null,
			slot: e.slot ?? null,
			goal: e.goal || null,
			progress: e.progress || null,
			variants: e.variants || null,
			onServer: !!e.on_server,
			toolpath: e.toolpath || null,
			toolpathFailed: !!e.toolpath_failed,
			canSlice: Lt.includes(e.status),
			canEvaluate: Lt.includes(e.status) && e.kind !== "kit",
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
			outcome: Ft[e.outcome] || e.outcome || "идёт",
			grams: e.grams,
			cost: e.cost,
			gramsNote: e.grams == null && e.grams_note ? `граммы неизвестны: ${e.grams_note}` : null
		})),
		notes: (n.notes || []).map((e) => e.text),
		symbol: n.currency?.symbol || "",
		bed: Array.isArray(a.bed_mm) ? a.bed_mm.slice(0, 2) : null,
		truncated: !!n.truncated,
		hero: Ut(n, e, d, t),
		preparing: n.preparing && typeof n.preparing == "object" ? n.preparing : null,
		...r
	};
}
function Vt(e, t) {
	let n = e.present === !1 && e.slot !== "external", r = n ? "" : e.spool?.material || e.tray_type || "", i = e.spool && !n ? W(e.spool.remaining_g) : "", a = n && e.spool ? `пусто · №${e.spool.id} вынута` : null, o = a || [e.slot === "external" && !r ? "Внешняя" : r || "пусто", i].filter(Boolean).join(" ");
	return {
		key: String(e.slot),
		number: e.slot === "external" ? 0 : e.slot,
		label: e.slot === "external" ? "Внешняя катушка" : `Слот ${e.slot}`,
		color: n ? null : Ht(e),
		material: a || [r || "пусто", e.spool?.color_name].filter(Boolean).join(" "),
		grams: i,
		chip: e.ask ? `❓ ${o}` : o,
		ask: !!e.ask,
		differs: !!e.differs,
		present: e.present ?? null,
		trayType: e.tray_type || null,
		spoolId: e.spool?.id ?? null,
		spoolTitle: [e.spool?.material, e.spool?.color_name].filter(Boolean).join(" "),
		badges: n ? [] : yt(e.spool?.badges),
		alert: !n && bt(e.spool?.badges),
		inUse: t != null && String(t) === String(e.slot)
	};
}
function Ht(e) {
	let t = e.spool?.color_hex || (e.color_rgba ? `#${e.color_rgba.slice(0, 6)}` : null);
	return t && zt.test(t) ? t : null;
}
function Ut(e, t, n, r) {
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
		let e = t.updated ? `Данные на ${Ke(t.updated)}.` : null;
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
			line: a === "RUNNING" && e != null ? `ещё ${U(e)}, до ${Ke(r + e * 60)}` : null,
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
		word: Pt[a] || a,
		print: p ? {
			job_id: p.id,
			plate: p.plates[0].index,
			name: p.name
		} : null
	};
}
function Wt(e, t, n) {
	let r = e.plates;
	if (!r.length) return "";
	let i = (e) => r.reduce((t, n) => t + (Number(n[e]) || 0), 0);
	return [
		r.length > 1 ? `${r.length} стола` : "",
		U(i("minutes")),
		W(i("grams")),
		n(r.every((e) => e.cost == null) ? null : i("cost"), t)
	].filter(Boolean).join(" · ");
}
var Gt = (e) => e.status === "sliced" && e.kind !== "kit" && e.plates.length > 0;
function Kt(e) {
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
var qt = /* @__PURE__ */ new Map();
function Jt({ j: e, v: t }) {
	let [, n] = R(0), r = [];
	if (e.progress && r.push(/* @__PURE__ */ q("p", {
		class: "bt-note",
		children: [
			"Варианты ",
			e.progress.done,
			"/",
			e.progress.total
		]
	}, "progress"), ...(e.progress.variants || []).map((e) => /* @__PURE__ */ q("div", {
		class: "bt-sub",
		children: lt(e, t.symbol)
	}, `p${e.n}`))), !e.canSlice) return r;
	let { shown: i, sent: a } = ct(e, qt.get(e.id) || {}), o = !!t.down, s = (t, r) => {
		qt.set(e.id, {
			...qt.get(e.id) || {},
			[t]: r
		}), n((e) => e + 1);
	}, c = (e, t, n, r) => /* @__PURE__ */ q("select", {
		class: "bt-input",
		"aria-label": t,
		disabled: o,
		value: i[e],
		onChange: (t) => s(e, t.currentTarget.value),
		children: [/* @__PURE__ */ q("option", {
			value: "",
			children: n
		}), r.map((e) => /* @__PURE__ */ q("option", {
			value: e.value,
			children: e.label
		}, e.value))]
	});
	r.push(/* @__PURE__ */ q("div", {
		class: "bt-grid2",
		children: [c("slot", "Слот", "Слот по материалу", t.slotChoices), c("goal", "Цель", "Цель задания", t.goals.map((e) => ({
			value: e.key,
			label: e.label
		})))]
	}, "selects"), /* @__PURE__ */ q("div", {
		class: K(e.canEvaluate ? "bt-grid2" : "bt-grid1"),
		children: [/* @__PURE__ */ q(J, {
			action: "slice",
			values: a,
			off: o,
			icon: "slice",
			children: "Нарезать"
		}), e.canEvaluate ? /* @__PURE__ */ q(J, {
			action: "evaluate",
			values: a,
			off: o,
			icon: "spark",
			children: "Подобрать"
		}) : null]
	}, "run"));
	for (let n of e.variants || []) r.push(/* @__PURE__ */ q("div", {
		class: "bt-line bt-wrap",
		children: [/* @__PURE__ */ q("span", {
			class: "bt-sub",
			children: lt(n, t.symbol)
		}), n.ok && !n.chosen ? /* @__PURE__ */ q(J, {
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
var Yt = "./viewer.js", Xt = "./toolpath.js", Zt = {
	bytes: (e) => fetch(e).then((e) => e.arrayBuffer()),
	module: () => import(
		/* @vite-ignore */
		Yt
),
	toolpath: () => import(
		/* @vite-ignore */
		Xt
)
}, Qt = {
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
function $t({ request: e, file: t, release: n = () => {}, changed: r = () => {}, makeCanvas: i, nextFrame: a }) {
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
					Zt.bytes(e),
					Zt.module(),
					u ? Zt.toolpath() : null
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
						c === o && (o.error = Qt[o.mode].lost, r());
					}
				}), o.size = o.handle.size?.() || null, u && g(o), r();
			} catch (e) {
				if (c !== o || o.key !== l) return;
				o.error = e?.message === "expired" ? Qt[o.mode].expired : Qt[o.mode].bad, r();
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
function en(e) {
	let t = e.file.plates.find((t) => t.index === e.plate)?.layers || [], n = t[e.upTo]?.z ?? 0;
	return `слой ${t[e.upTo]?.number ?? e.upTo + 1} из ${t.at(-1)?.number ?? t.length} · ${String(Math.round(n * 100) / 100).replace(".", ",")} мм`;
}
function tn(e) {
	return e.file?.plates.find((t) => t.index === e.plate)?.layers.length || 1;
}
function nn(e) {
	return !e?.file || e.error || e.file.plates.some((t) => t.index === e.plate) ? null : `Траектории стола ${e.plate} не построены: его G-code слишком большой.`;
}
function rn(e) {
	return e?.size ? e.size.map((e) => Math.round(e)).join("\xA0×\xA0") + "\xA0мм" : null;
}
// src/ui/Button.jsx
function X({ kind: e = "primary", class: t, children: n, ...r }) {
	return /* @__PURE__ */ q("button", {
		type: "button",
		class: K("bt-button", `bt-button-${e}`, t),
		...r,
		children: n
	});
}
// src/detail/Viewer.jsx
function an({ viewer: e, job: t, model: n, v: r, children: i }) {
	let a = e.get(), o = B(null);
	ke(() => {
		let e = o.current;
		e && a?.canvas && e.firstChild !== a.canvas && e.replaceChildren(a.canvas);
	});
	let s = /* @__PURE__ */ q(on, {
		viewer: e,
		job: t,
		v: r
	});
	if (!a) return /* @__PURE__ */ q("div", {
		class: "bt-card bt-viewer",
		children: [
			s,
			/* @__PURE__ */ q("p", {
				class: "bt-note",
				children: "3D-превью для этого задания нет"
			}),
			i
		]
	});
	let c = a.mode === "paths", l = a.canvas && !a.error && a.handle, u = ut(a.plates, c), d = rn(a), f = () => c ? e.openPaths(a.job, r.modelFiles) : e.openModel(a.id, a.name, a.hasPng, r.modelFiles), p = a.error && r.modelFiles[`png:${a.id}`];
	return /* @__PURE__ */ q("div", {
		class: "bt-card bt-viewer",
		children: [
			n && !t ? /* @__PURE__ */ q("div", {
				class: "bt-title",
				children: a.name
			}) : null,
			n && !t ? /* @__PURE__ */ q("div", {
				class: "bt-sub",
				children: n.badge || ""
			}) : null,
			s,
			/* @__PURE__ */ q("div", {
				class: K("bt-frame", a.full && "bt-full"),
				children: [
					!a.error && !a.canvas ? /* @__PURE__ */ q("div", {
						class: "bt-canvas bt-loading",
						children: c ? "Загружаю траектории…" : "Загружаю модель…"
					}) : null,
					/* @__PURE__ */ q("div", {
						class: "bt-canvas-box",
						ref: o,
						hidden: !a.canvas || !!a.error
					}),
					l && !a.touched ? /* @__PURE__ */ q("div", {
						class: "bt-hint",
						children: "Крути пальцем · щипок: зум · двойной тап: сброс"
					}) : null,
					l ? /* @__PURE__ */ q("div", {
						class: "bt-tools",
						children: [/* @__PURE__ */ q("button", {
							type: "button",
							class: "bt-tool",
							"aria-label": "Сбросить вид",
							onClick: e.reset,
							children: "⟲"
						}), a.full ? /* @__PURE__ */ q("button", {
							type: "button",
							class: "bt-tool",
							onClick: () => e.fullScreen(!1),
							children: "Свернуть"
						}) : /* @__PURE__ */ q("button", {
							type: "button",
							class: "bt-tool",
							"aria-label": "Во весь экран",
							onClick: () => e.fullScreen(!0),
							children: "⤢"
						})]
					}) : null
				]
			}),
			a.error ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: a.error
			}) : null,
			a.error ? /* @__PURE__ */ q(X, {
				kind: "plain",
				onClick: f,
				children: "Повторить"
			}) : null,
			c && nn(a) ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: nn(a)
			}) : null,
			c ? /* @__PURE__ */ q(sn, {
				viewer: e,
				o: a
			}) : null,
			a.error && a.hasPng ? /* @__PURE__ */ q(J, {
				action: "modelpng",
				values: { id: a.id },
				children: "Показать картинку"
			}) : null,
			u.length ? /* @__PURE__ */ q("div", {
				class: "bt-plates-pick",
				style: { gridTemplateColumns: `repeat(${Math.min(u.length, 4)}, minmax(0, 1fr))` },
				children: u.map((n) => {
					let r = n ? U(t?.plates?.find((e) => e.index === n)?.minutes) : "";
					return /* @__PURE__ */ q("button", {
						type: "button",
						class: K("bt-plate-pick", a.plate === n && "bt-plate-pick-on"),
						"aria-pressed": String(a.plate === n),
						onClick: () => e.pickPlate(n),
						children: [/* @__PURE__ */ q("span", { children: n ? `Стол ${n}` : "Все" }), r ? /* @__PURE__ */ q("span", {
							class: "bt-sub",
							children: r
						}) : null]
					}, n);
				})
			}) : null,
			d ? /* @__PURE__ */ q("div", {
				class: "bt-sub",
				children: d
			}) : null,
			i,
			p ? /* @__PURE__ */ q(Y, {
				file: p,
				label: a.name
			}) : null
		]
	});
}
function on({ viewer: e, job: t, v: n }) {
	if (t?.status !== "sliced") return null;
	if (!t.toolpath) return /* @__PURE__ */ q("p", {
		class: "bt-note",
		children: t.toolpathFailed ? "Для этой нарезки траекторий нет" : "Траектории появятся после новой нарезки"
	});
	let r = e.get()?.mode === "paths", i = (e, t, n) => /* @__PURE__ */ q("button", {
		type: "button",
		class: K("bt-seg", r === t && "bt-seg-on"),
		"aria-pressed": String(r === t),
		onClick: () => r === t ? null : n(),
		children: e
	});
	return /* @__PURE__ */ q("div", {
		class: "bt-segs",
		children: [t.model_id ? i("Модель", !1, () => e.openModel(t.model_id, t.name, !1, n.modelFiles)) : null, i("Траектории", !0, () => e.openPaths(t, n.modelFiles))]
	});
}
function sn({ viewer: e, o: t }) {
	if (!t.file || t.error || t.upTo == null) return null;
	let n = (e, t, n, r) => /* @__PURE__ */ q("button", {
		type: "button",
		class: K("bt-tile", t && "bt-tile-on"),
		"aria-pressed": String(t),
		onClick: n,
		children: [/* @__PURE__ */ q(et, { name: r }), /* @__PURE__ */ q("span", { children: e })]
	});
	return /* @__PURE__ */ q("div", {
		class: "bt-group",
		children: [
			/* @__PURE__ */ q("input", {
				type: "range",
				class: "bt-range",
				min: "0",
				max: String(tn(t) - 1),
				value: String(t.upTo),
				"aria-label": "Слой",
				onInput: (t) => e.setUpTo(Number(t.currentTarget.value))
			}),
			/* @__PURE__ */ q("div", {
				class: "bt-sub",
				children: en(t)
			}),
			/* @__PURE__ */ q("div", {
				class: "bt-tiles",
				children: [
					n("Слои выше", t.ghost, e.toggleGhost, "layers"),
					n("Поддержки", !t.hidden.has("support"), () => e.flip(["support"]), "support"),
					n("Заполнение", !t.hidden.has("sparse_infill"), () => e.flip(["sparse_infill", "internal_solid_infill"]), "infill")
				]
			}),
			t.file.simplified ? /* @__PURE__ */ q("div", {
				class: "bt-sub",
				children: "упрощено"
			}) : null
		]
	});
}
// src/detail/Detail.jsx
function cn({ detail: e, onClose: t }) {
	let { api: n, host: r, state: i } = H(G), [, a] = R(0), o = B(null), s = V(() => $t({
		request: n.request,
		file: r.file,
		release: (e) => r.file?.release?.(e),
		changed: () => a((e) => e + 1),
		makeCanvas: () => {
			let e = globalThis.document.createElement("canvas");
			return e.className = "bt-canvas", e;
		}
	}), []), c = Bt(i), l = rt(i?.models, c.tasks), u = it(c.jobs, e), d = e.kind === "model" && (l || []).find((t) => t.id === e.id) || null;
	z(() => (e.kind === "job" ? u?.model_id && s.openModel(u.model_id, u.name, !1, c.modelFiles) : s.openModel(e.id, d?.name || "", !!d?.has_png, c.modelFiles), o.current?.scrollIntoView?.({ block: "start" }), r.back?.(() => s.get()?.full ? s.fullScreen(!1) : t()), () => {
		s.close(), r.back?.(null);
	}), [e.kind, e.id]), z(() => {
		s.sync(c.modelFiles, c.bed), s.follow(u, c.modelFiles);
	}, [i]);
	let f = s.get(), p = f?.mode === "model" && (l || []).find((e) => e.id === f.id) || null;
	return /* @__PURE__ */ q("div", {
		class: "bt-detail",
		ref: o,
		children: [
			c.down ? /* @__PURE__ */ q("p", {
				class: "bt-banner",
				children: c.down
			}) : null,
			r.back ? null : /* @__PURE__ */ q("button", {
				type: "button",
				class: "bt-link",
				onClick: t,
				children: "‹ Назад"
			}),
			/* @__PURE__ */ q(an, {
				viewer: s,
				job: u,
				model: d,
				v: c,
				children: p ? /* @__PURE__ */ q(dn, {
					m: p,
					v: c
				}) : null
			}),
			u ? /* @__PURE__ */ q(ln, {
				j: u,
				v: c,
				shownPlate: f?.plate
			}) : e.kind === "job" ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: "Задания больше нет в списке."
			}) : null
		]
	});
}
function ln({ j: e, v: t, shownPlate: n }) {
	let r = at(e, t);
	return /* @__PURE__ */ q("div", {
		class: "bt-card bt-group",
		children: [
			/* @__PURE__ */ q("div", {
				class: "bt-title",
				children: e.name
			}),
			/* @__PURE__ */ q("div", {
				class: "bt-sub",
				children: [
					e.statusLabel,
					" · №",
					e.id
				]
			}),
			e.status === "sliced" && e.printBlocked ? /* @__PURE__ */ q("div", {
				class: "bt-note",
				children: e.printBlocked
			}) : null,
			e.status === "sliced" ? /* @__PURE__ */ q("div", {
				class: "bt-sub",
				children: e.onServer ? "печать без ПК" : "печать разбудит ПК"
			}) : null,
			e.plates.length ? /* @__PURE__ */ q("div", {
				class: "bt-plates",
				children: e.plates.map((n) => {
					let i = {
						job_id: String(e.id),
						plate: String(n.index)
					}, a = t.plates[`${e.id}:${n.index}`];
					return /* @__PURE__ */ q("div", { children: [/* @__PURE__ */ q("div", {
						class: "bt-plate-row",
						children: [
							/* @__PURE__ */ q("div", {
								class: "bt-plate-num",
								children: n.index
							}),
							/* @__PURE__ */ q("div", {
								class: "bt-row-text",
								children: [/* @__PURE__ */ q("span", {
									class: "bt-title",
									children: ["Стол ", n.index]
								}), /* @__PURE__ */ q("span", {
									class: "bt-sub",
									children: ot(n, t.symbol)
								})]
							}),
							n.picture ? /* @__PURE__ */ q(J, {
								action: "plate",
								values: i,
								off: !!t.down,
								icon: "image",
								aria: `Превью слайсера, стол ${n.index}`
							}) : null,
							r ? /* @__PURE__ */ q(J, {
								action: "prepare",
								values: i,
								kind: "primary",
								off: !!e.printBlocked,
								icon: "print",
								aria: `Печатать стол ${n.index}`
							}) : null
						]
					}), a ? /* @__PURE__ */ q(Y, {
						file: a,
						label: "Превью слайсера",
						class: "bt-plate-picture"
					}) : null] }, n.index);
				})
			}) : null,
			/* @__PURE__ */ q(Jt, {
				j: e,
				v: t
			}),
			r && e.plates.length ? /* @__PURE__ */ q(un, {
				j: e,
				v: t,
				shownPlate: n
			}) : null
		]
	});
}
function un({ j: e, v: t, shownPlate: n }) {
	let r = st(e, n), i = e.plates.find((e) => e.index === r), a = {
		job_id: String(e.id),
		plate: String(r)
	};
	return /* @__PURE__ */ q("div", {
		class: "bt-actionbar",
		children: [i.picture ? /* @__PURE__ */ q(J, {
			action: "plate",
			values: a,
			off: !!t.down,
			icon: "image",
			aria: "Превью слайсера"
		}) : null, /* @__PURE__ */ q(J, {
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
function dn({ m: e, v: t }) {
	if (!e.next) return null;
	let n = e.task, r = n?.state === "running", i = r || !!t.down;
	return /* @__PURE__ */ q("div", {
		class: "bt-group",
		children: [
			r ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: n.kind === "build" ? `Сборка… ${qe(n.elapsed_s)}` : "Создаю задание…"
			}) : null,
			n?.state === "failed" ? /* @__PURE__ */ q("p", {
				class: "bt-note bt-note-warn",
				children: n.error || "не получилось"
			}) : null,
			n?.state === "failed" && n.log_tail ? /* @__PURE__ */ q("details", { children: [/* @__PURE__ */ q("summary", { children: "Подробнее" }), /* @__PURE__ */ q("pre", {
				class: "bt-log",
				children: n.log_tail
			})] }) : null,
			n?.state === "done" && n.job_id ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: [
					"Задание j",
					n.job_id,
					" создано, оно в списке заданий."
				]
			}) : null,
			e.next === "assistant" ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: "Нет файла для печати. Собрать для печати можно через ассистента."
			}) : null,
			e.next === "build" ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: "Нет файла для печати."
			}) : null,
			e.next === "build" ? /* @__PURE__ */ q(J, {
				action: "build",
				values: { model: e.id },
				off: i,
				children: "🛠 Собрать на ПК"
			}) : null,
			e.next === "job" ? /* @__PURE__ */ q(J, {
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
function fn({ open: e, title: t, onClose: n, children: r }) {
	return e ? /* @__PURE__ */ q("div", {
		class: "bt-sheet-back",
		onClick: () => n?.(),
		children: /* @__PURE__ */ q("div", {
			class: "bt-sheet",
			role: "dialog",
			"aria-modal": "true",
			"aria-label": t,
			onClick: (e) => e.stopPropagation(),
			children: [t ? /* @__PURE__ */ q("div", {
				class: "bt-sheet-title",
				children: t
			}) : null, r]
		})
	}) : null;
}
// src/Capabilities.jsx
function pn() {
	let { actions: e } = H(G), [t, n] = R(null);
	async function r() {
		let t = await e.ask("capabilities"), r = t?.text ? Ze(t.text) : null;
		r && n(r);
	}
	return /* @__PURE__ */ q(C, { children: [/* @__PURE__ */ q(X, {
		kind: "plain",
		disabled: e.waits("capabilities"),
		onClick: r,
		children: "Что умеет система ▸"
	}), /* @__PURE__ */ q(fn, {
		open: !!t,
		title: "Что умеет система",
		onClose: () => n(null),
		children: t ? /* @__PURE__ */ q("div", {
			class: "bt-stock",
			children: [
				/* @__PURE__ */ q("p", {
					class: "bt-note",
					children: t.line
				}),
				t.unverified ? /* @__PURE__ */ q("p", {
					class: "bt-note",
					children: t.unverified
				}) : null,
				t.groups.map((e) => /* @__PURE__ */ q("div", {
					class: "bt-group",
					children: [/* @__PURE__ */ q("div", {
						class: "bt-title",
						children: e.title
					}), e.rows.map(([e, t]) => /* @__PURE__ */ q("div", {
						class: "bt-hist",
						children: [/* @__PURE__ */ q("code", { children: e }), /* @__PURE__ */ q("span", {
							class: "bt-sub",
							children: t
						})]
					}, e))]
				}, e.title)),
				/* @__PURE__ */ q("div", {
					class: "bt-group",
					children: [/* @__PURE__ */ q("div", {
						class: "bt-title",
						children: "Кнопки"
					}), t.buttons.map(([e, t]) => /* @__PURE__ */ q("div", {
						class: "bt-hist",
						children: [/* @__PURE__ */ q("span", { children: e }), /* @__PURE__ */ q("span", {
							class: "bt-sub",
							children: t
						})]
					}, e))]
				}),
				/* @__PURE__ */ q(X, {
					kind: "plain",
					onClick: () => n(null),
					children: "Закрыть"
				})
			]
		}) : null
	})] });
}
// src/ui/SubTabs.jsx
function mn({ items: e, value: t, onChange: n, label: r }) {
	return /* @__PURE__ */ q("div", {
		class: "bt-subtabs",
		role: "tablist",
		"aria-label": r,
		children: e.map((e) => /* @__PURE__ */ q("button", {
			type: "button",
			role: "tab",
			"aria-selected": String(e.id === t),
			class: K("bt-subtab", e.id === t && "bt-subtab-on"),
			onClick: () => n(e.id),
			children: [
				e.label,
				e.count ? /* @__PURE__ */ q("span", {
					class: "bt-subtab-count",
					children: e.count
				}) : null,
				e.alert ? /* @__PURE__ */ q("span", {
					class: "bt-subtab-mark",
					"aria-label": "требует внимания",
					children: "!"
				}) : null
			]
		}, e.id))
	});
}
// src/ui/Twice.jsx
var hn = 4e3;
function gn({ label: e, sure: t, run: n, off: r = !1 }) {
	let [i, a] = R(!1);
	return z(() => {
		if (!i) return;
		let e = setTimeout(() => a(!1), hn);
		return () => clearTimeout(e);
	}, [i]), /* @__PURE__ */ q("button", {
		type: "button",
		class: K("bt-button", "bt-button-plain", i && "bt-armed"),
		disabled: r,
		onClick: () => {
			i ? (a(!1), n()) : a(!0);
		},
		children: i ? t : e
	});
}
// src/printer/Dry.jsx
function _n({ v: e }) {
	let [t, n] = Qe("printer.dryPicks", {});
	if (!e.dryRange || !e.ams.length) return null;
	let r = (e, t) => n((n) => ({
		...n,
		[e]: t
	}));
	return e.ams.map((n) => /* @__PURE__ */ q(vn, {
		a: n,
		v: e,
		pick: t[n.unit] || null,
		setPick: (e) => r(n.unit, e)
	}, n.unit));
}
function vn({ a: e, v: t, pick: n, setPick: r }) {
	let { actions: i } = H(G), a = jt(e, t.status.state, t.idleStates, t.status.link), o = !!t.down, s = (e, i, a) => /* @__PURE__ */ q(X, {
		kind: "plain",
		disabled: o,
		onClick: () => r(Mt(n, i, a, t.dryRange)),
		children: e
	}), c = n && a.actions.includes("open");
	return /* @__PURE__ */ q("div", {
		class: "bt-card bt-group",
		children: [
			/* @__PURE__ */ q("div", {
				class: "bt-title",
				children: ["Сушка AMS ", e.unit]
			}),
			/* @__PURE__ */ q("div", { children: a.word }),
			a.line ? /* @__PURE__ */ q("div", {
				class: "bt-sub",
				children: a.line
			}) : null,
			a.note ? /* @__PURE__ */ q("div", {
				class: "bt-note",
				children: a.note
			}) : null,
			a.actions.includes("open") && !n ? /* @__PURE__ */ q(X, {
				kind: "plain",
				disabled: o,
				onClick: () => r({
					temp: e.preset.temp,
					hours: e.preset.hours
				}),
				children: "Сушка"
			}) : null,
			a.actions.includes("stop") ? /* @__PURE__ */ q(gn, {
				label: "Остановить",
				sure: "Точно остановить?",
				off: o,
				run: () => i.ask("drystop", { unit: String(e.unit) })
			}) : null,
			c ? /* @__PURE__ */ q("div", {
				class: "bt-section",
				children: [
					/* @__PURE__ */ q("div", { children: [
						e.preset.type,
						" · ",
						n.temp,
						"\xA0",
						"°C · ",
						n.hours,
						"\xA0",
						"ч"
					] }),
					/* @__PURE__ */ q("div", {
						class: "bt-actions",
						children: [
							s("−5 °C", "temp", -5),
							s("+5 °C", "temp", 5),
							s("−1 ч", "hours", -1),
							s("+1 ч", "hours", 1)
						]
					}),
					/* @__PURE__ */ q("div", {
						class: "bt-actions",
						children: [/* @__PURE__ */ q(X, {
							kind: "primary",
							disabled: o || i.waits("dry", Nt(e.unit, n)),
							onClick: () => {
								let t = Nt(e.unit, n);
								r(null), i.ask("dry", t);
							},
							children: "Начать сушку"
						}), /* @__PURE__ */ q(X, {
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
// src/printer/Hero.jsx
function yn({ v: e }) {
	let { actions: t } = H(G), n = e.hero, r = e.resume ? {
		message_id: String(e.resume.message_id),
		index: String(e.resume.index)
	} : {}, i = [
		...n.actions.map((e) => e === "pause" ? /* @__PURE__ */ q(J, {
			action: "pause",
			kind: "primary",
			icon: "pause",
			children: "Пауза"
		}, "pause") : /* @__PURE__ */ q(J, {
			action: "confirm",
			values: r,
			kind: "primary",
			icon: "play",
			children: "Продолжить"
		}, "resume")),
		n.print ? /* @__PURE__ */ q(J, {
			action: "prepare",
			values: {
				job_id: String(n.print.job_id),
				plate: String(n.print.plate)
			},
			kind: "primary",
			icon: "print",
			off: e.confirmOpen,
			children: ["Печатать ", n.print.name]
		}, "print") : null,
		e.down ? null : /* @__PURE__ */ q(J, {
			action: "camera",
			icon: "camera",
			children: "Снимок"
		}, "camera"),
		n.stop ? /* @__PURE__ */ q(J, {
			action: "stop",
			kind: "danger",
			icon: "stop",
			children: "Стоп"
		}, "stop") : null
	].filter(Boolean);
	return /* @__PURE__ */ q("div", {
		class: K("bt-card", "bt-hero", `bt-tone-${n.tone}`),
		children: [
			e.camera ? /* @__PURE__ */ q("button", {
				type: "button",
				class: "bt-frame-tap",
				"aria-label": "Новый снимок",
				disabled: !!e.down || t.waits("camera"),
				onClick: () => t.ask("camera"),
				children: /* @__PURE__ */ q(Y, {
					file: e.camera,
					label: "Снимок"
				})
			}) : null,
			/* @__PURE__ */ q("div", {
				class: "bt-hero-head",
				children: [
					/* @__PURE__ */ q("span", { class: "bt-dot" }),
					/* @__PURE__ */ q("span", {
						class: "bt-word",
						children: n.word
					}),
					n.progress == null ? null : /* @__PURE__ */ q("span", {
						class: "bt-percent",
						children: [n.progress, "%"]
					})
				]
			}),
			n.progress == null ? null : /* @__PURE__ */ q("div", {
				class: "bt-bar",
				children: /* @__PURE__ */ q("span", {
					class: "bt-bar-fill",
					style: { width: `${Math.max(0, Math.min(100, n.progress))}%` }
				})
			}),
			n.line ? /* @__PURE__ */ q("div", {
				class: "bt-hero-line",
				children: n.line
			}) : null,
			n.detail ? /* @__PURE__ */ q("div", {
				class: "bt-sub",
				children: n.detail
			}) : null,
			n.codes.length ? /* @__PURE__ */ q("div", {
				class: "bt-sub bt-codes",
				children: n.codes.join(", ")
			}) : null,
			i.length ? /* @__PURE__ */ q("div", {
				class: "bt-hero-actions",
				style: { gridTemplateColumns: `repeat(${i.length}, minmax(0, 1fr))` },
				children: i
			}) : null
		]
	});
}
// src/printer/JobRow.jsx
function bn({ j: e, v: t }) {
	let { actions: n, open: r } = H(G), i = t.thumbs[`plate:${e.id}:${e.plates[0]?.index}`], a = Wt(e, t.symbol, Ge), o = () => r("job", e.id), s = Gt(e), c = n.preparing(e.id) ? e.onServer ? "Готовлю печать…" : "Готовлю печать… (будит ПК)" : s && e.printBlocked ? e.printBlocked : null;
	return /* @__PURE__ */ q("div", {
		class: "bt-card bt-job",
		children: [/* @__PURE__ */ q("div", {
			class: "bt-line",
			children: [
				i ? /* @__PURE__ */ q(Y, {
					file: i,
					label: e.name,
					variant: "row"
				}) : /* @__PURE__ */ q("div", { class: "bt-thumb bt-placeholder" }),
				/* @__PURE__ */ q("div", {
					class: "bt-row-text",
					children: [
						/* @__PURE__ */ q("button", {
							type: "button",
							class: "bt-row-title",
							onClick: o,
							children: e.name
						}),
						/* @__PURE__ */ q("span", {
							class: "bt-sub",
							children: [
								e.statusLabel,
								" · №",
								e.id
							]
						}),
						a ? /* @__PURE__ */ q("span", {
							class: "bt-sub",
							children: a
						}) : null
					]
				}),
				s ? /* @__PURE__ */ q(J, {
					action: "prepare",
					values: {
						job_id: String(e.id),
						plate: String(e.plates[0].index)
					},
					kind: "primary",
					icon: "print",
					off: !!e.printBlocked,
					children: "Печать"
				}) : /* @__PURE__ */ q(X, {
					kind: "primary",
					onClick: o,
					children: "Открыть"
				})
			]
		}), c ? /* @__PURE__ */ q("div", {
			class: "bt-note",
			children: c
		}) : null]
	});
}
// src/printer/Slots.jsx
function xn({ v: e, picked: t, setPicked: n }) {
	let { actions: r, api: i } = H(G), [a, o] = R(!1), [s, c] = R({
		data: null,
		error: null
	}), l = B(0), [u, d] = Qe("printer.tips", () => /* @__PURE__ */ new Map()), f = Ot(u, e.slots);
	if (!e.slots.length) return /* @__PURE__ */ q("p", {
		class: "bt-note",
		children: "Принтер не прислал слоты."
	});
	let p = e.slots.find((e) => e.key === t) || null;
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
		let i = Dt(n);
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
	return /* @__PURE__ */ q(C, { children: [/* @__PURE__ */ q("div", {
		class: "bt-slot-grid",
		children: e.slots.map((e) => /* @__PURE__ */ q("button", {
			type: "button",
			class: K("bt-slot-tile", e.inUse && "bt-in-use", e.key === t && "bt-picked"),
			title: [`${e.label}: ${e.material}`, e.badges.join(", ")].filter(Boolean).join(". "),
			"aria-pressed": String(e.key === t),
			onClick: () => g(e.key),
			children: [
				/* @__PURE__ */ q("span", {
					class: "bt-swatch",
					style: e.color ? { background: e.color } : null
				}),
				e.inUse ? /* @__PURE__ */ q("span", { children: "▶" }) : null,
				/* @__PURE__ */ q("span", {
					class: "bt-slot-chip",
					children: e.chip
				}),
				e.alert ? /* @__PURE__ */ q("span", {
					class: "bt-slot-mark",
					"aria-hidden": "true",
					children: "!"
				}) : null
			]
		}, e.key))
	}), p ? /* @__PURE__ */ q(Sn, {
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
	}, p.key) : null] });
}
function Sn({ slot: e, v: t, tip: n, picking: r, stock: i, onPicker: a, onRetry: o, put: s, dropTip: c }) {
	let { actions: l } = H(G), u = Et(e, t.status.state, t.idleStates), d = String(e.number), f = !!t.down, p = {
		same: /* @__PURE__ */ q(X, {
			kind: "primary",
			disabled: f,
			onClick: () => s(e.spoolId),
			children: "Да, она"
		}, "same"),
		put: /* @__PURE__ */ q(X, {
			kind: u.question && e.spoolId == null ? "primary" : "plain",
			disabled: f,
			onClick: a,
			children: u.question && e.spoolId != null ? "Другая катушка" : "Поставить катушку"
		}, "put"),
		empty: /* @__PURE__ */ q(gn, {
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
		send: /* @__PURE__ */ q(X, {
			kind: "plain",
			disabled: f || l.waits("slotsend", { slot: d }),
			onClick: () => l.ask("slotsend", { slot: d }),
			children: "Отправить на принтер"
		}, "send")
	};
	return /* @__PURE__ */ q("div", {
		class: "bt-slot-panel",
		children: [
			/* @__PURE__ */ q("div", {
				class: "bt-line bt-wrap",
				children: [
					/* @__PURE__ */ q("span", {
						class: "bt-swatch bt-swatch-square",
						style: e.color ? { background: e.color } : null
					}),
					/* @__PURE__ */ q("span", { children: [
						e.label,
						": ",
						e.material
					] }),
					e.grams ? /* @__PURE__ */ q("span", {
						class: "bt-sub",
						children: ["· ", e.grams]
					}) : null,
					e.badges.map((e) => /* @__PURE__ */ q("span", {
						class: "bt-badge bt-badge-warn",
						children: e
					}, e))
				]
			}),
			u.question ? /* @__PURE__ */ q("p", {
				class: "bt-question",
				children: ["❓ ", u.question]
			}) : null,
			u.note ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: u.note
			}) : null,
			n ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: ["Совет: ", n.tip]
			}) : null,
			u.actions.length ? /* @__PURE__ */ q("div", {
				class: "bt-actions",
				children: u.actions.map((e) => p[e])
			}) : null,
			r && !e.inUse ? /* @__PURE__ */ q(Cn, {
				slot: e,
				stock: i,
				onRetry: o,
				put: s
			}) : null
		]
	});
}
function Cn({ slot: e, stock: t, onRetry: n, put: r }) {
	let i = Tt(t, e);
	return i.kind === "error" ? /* @__PURE__ */ q("div", {
		class: "bt-group",
		children: [/* @__PURE__ */ q("p", {
			class: "bt-error",
			children: i.error
		}), /* @__PURE__ */ q(X, {
			kind: "plain",
			onClick: n,
			children: "Повторить"
		})]
	}) : i.kind === "loading" ? /* @__PURE__ */ q("p", {
		class: "bt-note",
		children: "Загружаю катушки…"
	}) : i.kind === "empty" ? /* @__PURE__ */ q("p", {
		class: "bt-note",
		children: "На складе нет свободных катушек. Добавь на странице «Склад»."
	}) : /* @__PURE__ */ q("div", {
		class: "bt-picker",
		children: i.rows.map((e) => /* @__PURE__ */ q("button", {
			type: "button",
			class: "bt-row",
			onClick: () => r(e.id),
			children: [/* @__PURE__ */ q("span", {
				class: "bt-swatch",
				style: e.color ? { background: e.color } : null
			}), /* @__PURE__ */ q("span", {
				class: "bt-row-text",
				children: [/* @__PURE__ */ q("span", { children: [
					/* @__PURE__ */ q("b", { children: e.number }),
					" ",
					e.title
				] }), /* @__PURE__ */ q("span", {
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
var wn = [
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
], Tn = "bambu-tab.printer-tab", En = "jobs";
function Dn(e) {
	return wn.some((t) => t.id === e) ? e : En;
}
function On(e = globalThis.localStorage) {
	try {
		return Dn(e?.getItem(Tn));
	} catch {
		return En;
	}
}
function kn(e, t = globalThis.localStorage) {
	try {
		t?.setItem(Tn, e);
	} catch {}
}
function An(e) {
	let t = e?.jobs?.length || 0, n = (e?.slots || []).some((e) => e.alert || e.ask);
	return wn.map((e) => ({
		...e,
		count: e.id === "jobs" && t ? String(t) : null,
		alert: e.id === "slots" && n
	}));
}
// src/printer/Printer.jsx
function jn() {
	let { state: e, go: t } = H(G), [n, r] = R(On), [i, a] = R(null), [o, s] = Qe("printer.allHistory", !1), c = Bt(e);
	function l(e) {
		r(e), kn(e), a(null);
	}
	let u = [c.down ? /* @__PURE__ */ q("p", {
		class: "bt-banner",
		children: c.down
	}, "down") : null];
	return c.loading ? /* @__PURE__ */ q("div", {
		class: "bt-printer",
		children: [
			u,
			/* @__PURE__ */ q("div", {
				class: "bt-card bt-skeleton",
				"aria-hidden": "true"
			}),
			/* @__PURE__ */ q("div", {
				class: "bt-subtabs bt-skeleton-row",
				"aria-hidden": "true"
			}),
			/* @__PURE__ */ q("div", {
				class: "bt-card bt-skeleton",
				"aria-hidden": "true"
			})
		]
	}) : /* @__PURE__ */ q("div", {
		class: "bt-printer",
		children: [
			u,
			/* @__PURE__ */ q(yn, { v: c }),
			c.notes.map((e, t) => /* @__PURE__ */ q("p", {
				class: "bt-card bt-pre",
				children: e
			}, t)),
			/* @__PURE__ */ q(mn, {
				items: An(c),
				value: n,
				onChange: l,
				label: "Принтер"
			}),
			n === "jobs" ? /* @__PURE__ */ q(Mn, {
				v: c,
				go: t
			}) : null,
			n === "slots" ? /* @__PURE__ */ q(C, { children: [/* @__PURE__ */ q(xn, {
				v: c,
				picked: i,
				setPicked: a
			}), /* @__PURE__ */ q(_n, { v: c })] }) : null,
			n === "history" ? /* @__PURE__ */ q(Nn, {
				v: c,
				all: o,
				onAll: () => s(!0)
			}) : null
		]
	});
}
function Mn({ v: e, go: t }) {
	if (!e.jobs.length) return /* @__PURE__ */ q("div", {
		class: "bt-group",
		children: [/* @__PURE__ */ q("p", {
			class: "bt-note",
			children: "Нет заданий. Открой модель и нажми «Создать задание»"
		}), /* @__PURE__ */ q(X, {
			kind: "plain",
			onClick: () => t("models"),
			children: "К моделям"
		})]
	});
	let n = e.jobs.filter((e) => e.status === "sliced"), r = e.jobs.filter((e) => e.status !== "sliced");
	return /* @__PURE__ */ q(C, { children: [n.length ? /* @__PURE__ */ q(Pn, {
		title: "Готово к печати",
		children: n.map((t) => /* @__PURE__ */ q(bn, {
			j: t,
			v: e
		}, t.id))
	}) : null, r.length ? /* @__PURE__ */ q(Pn, {
		title: "В работе",
		children: r.map((t) => /* @__PURE__ */ q(bn, {
			j: t,
			v: e
		}, t.id))
	}) : null] });
}
function Nn({ v: e, all: t, onAll: n }) {
	let r = t ? e.history : e.history.slice(0, 3);
	return /* @__PURE__ */ q(C, { children: [
		e.history.length ? /* @__PURE__ */ q("div", {
			class: "bt-card",
			children: [r.map((t, n) => /* @__PURE__ */ q("div", {
				class: "bt-hist",
				children: [/* @__PURE__ */ q("span", { children: t.name }), /* @__PURE__ */ q("span", {
					class: "bt-sub",
					children: [
						t.outcome,
						W(t.grams) || t.gramsNote,
						Ge(t.cost, e.symbol)
					].filter(Boolean).join(" · ")
				})]
			}, n)), e.history.length > 3 && !t ? /* @__PURE__ */ q("button", {
				type: "button",
				class: "bt-link",
				onClick: n,
				children: "Вся история ▸"
			}) : null]
		}) : /* @__PURE__ */ q("p", {
			class: "bt-note",
			children: "Печатей ещё не было."
		}),
		e.truncated ? /* @__PURE__ */ q("p", {
			class: "bt-note",
			children: "Старые задания не поместились."
		}) : null,
		/* @__PURE__ */ q(pn, {})
	] });
}
function Pn({ title: e, children: t }) {
	return /* @__PURE__ */ q("div", {
		class: "bt-group",
		children: [/* @__PURE__ */ q("div", {
			class: "bt-section-head",
			children: e
		}), t]
	});
}
// src/segment.js
var Fn = [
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
], In = "bambu-tab.segment", Ln = "printer";
function Rn(e) {
	return Fn.some((t) => t.id === e) ? e : Ln;
}
function zn(e = globalThis.localStorage) {
	try {
		return Rn(e?.getItem(In));
	} catch {
		return Ln;
	}
}
function Bn(e, t = globalThis.localStorage) {
	try {
		t?.setItem(In, e);
	} catch {}
}
// src/status.js
function Vn(e) {
	let t = e?.down || null;
	if (!e?.snapshot) return {
		label: "Загрузка…",
		down: t
	};
	let n = e.snapshot.status?.gcode_state || "UNKNOWN";
	return {
		label: Pt[n] || n,
		down: t
	};
}
// src/ui/Card.jsx
function Hn({ class: e, children: t, ...n }) {
	return /* @__PURE__ */ q("div", {
		class: K("bt-card", e),
		...n,
		children: t
	});
}
// src/stock/stock.js
var Un = [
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
], Z = " ", Wn = /^#[0-9a-fA-F]{6}$/, Gn = "Нет тары: укажи линейку или взвесь пустую катушку", Q = (e) => `${Math.round(Number(e) || 0)}`, Kn = (e) => Array.isArray(e.slots) ? e.slots : e.slot == null ? [] : [e.slot], qn = (e) => e === 0 ? "с внешней катушки" : `из слота ${e}`;
function Jn(e) {
	let t = Kn(e);
	return {
		id: e.id,
		number: `№${e.id}`,
		label: e.label || e.material || "",
		brand: e.brand || "",
		colorName: e.color_name || "",
		color: Wn.test(e.color_hex || "") ? e.color_hex : null,
		active: e.active !== !1,
		title: [e.label || e.material, e.color_name].filter(Boolean).join(" "),
		left: `${Q(e.remaining_g)} из ${Q(e.net_g)}${Z}г`,
		pct: e.net_g > 0 ? Math.max(0, Math.min(100, Math.round(100 * e.remaining_g / e.net_g))) : 0,
		slotNumber: e.slot ?? null,
		slot: t.length ? t.map((e) => e === 0 ? "Внешняя" : `Слот ${e}`).join(", ") : "на складе",
		raw: e
	};
}
function Yn(e, t = "", n = "", { retired: r = !1 } = {}) {
	let i = String(t || "").trim().toLowerCase().replace(/^№/, "");
	return (e || []).map(Jn).filter((e) => e.active !== r && (!n || e.label === n) && (!i || String(e.id) === i || [
		e.brand,
		e.colorName,
		e.label,
		e.title
	].some((e) => e.toLowerCase().includes(i)))).sort((e, t) => (e.slotNumber == null) - (t.slotNumber == null) || (e.slotNumber ?? 0) - (t.slotNumber ?? 0) || t.id - e.id);
}
function Xn(e) {
	return [...new Set((e || []).map(Jn).filter((e) => e.active && e.label).map((e) => e.label))].sort();
}
function Zn(e) {
	return (e?.spools || []).filter((e) => e.key).sort((e, t) => t.id - e.id)[0]?.key || e?.materials?.[0]?.key || "";
}
function Qn(e, t) {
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
function $n(e) {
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
function er(e) {
	return {
		...e,
		remaining_g: e.net_g
	};
}
function tr(e, t) {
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
	let r = $n(t), i = { id: String(t.id) };
	for (let [e, t] of Object.entries(n)) t != null && String(t) !== String(r[e] ?? "") && (i[e] = String(t));
	return i;
}
function nr(e) {
	return e?.tare_g == null ? {
		line: Gn,
		disabled: !0
	} : {
		line: "",
		disabled: !1
	};
}
function rr(e) {
	let t = e?.data?.weigh;
	if (!t) return null;
	let n = `Осталось ${Q((lr(e.data.spool) || t.spool || {}).remaining_g)}${Z}г`;
	return {
		line: t.warn && t.note ? `${n}. ${t.note}` : n,
		warn: !!t.warn
	};
}
function ir(e, t) {
	let n = e?.data?.weigh;
	return n ? {
		...t,
		...n.spool || {},
		...lr(e.data.spool) || {}
	} : null;
}
function ar(e) {
	let t = Number(String(e ?? "").trim().replace(",", "."));
	return String(e ?? "").trim() && t > 0 ? t : null;
}
function or(e) {
	let t = Kn(e);
	return t.length ? `Убрать №${e.id}? Она уйдёт ${t.map(qn).join(" и ")}` : "Точно убрать?";
}
function sr(e) {
	let t = /№(\d+) добавлена/.exec(e || "");
	return t ? Number(t[1]) : null;
}
function cr(e) {
	return e ? { all: !0 } : {};
}
function lr(e) {
	return e && typeof e == "object" && e.spool && typeof e.spool == "object" ? e.spool : null;
}
var ur = {
	low: "мало",
	dry_due: "пора сушить",
	no_calibration: "нет калибровки",
	no_line: "без линейки"
}, dr = Object.keys(ur), fr = (e) => {
	let t = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(e || ""));
	return t ? `${t[3]}.${t[2]}.${t[1]}` : String(e || "");
};
function pr(e, t = null) {
	return Array.isArray(e) ? dr.filter((t) => e.includes(t)).map((e) => ({
		key: e,
		label: e === "dry_due" && t ? `${ur[e]}, сушили ${fr(t)}` : ur[e]
	})) : [];
}
var mr = /* @__PURE__ */ new Set([
	"line",
	"colour",
	"batch",
	"spool"
]), hr = (e) => /temp|temperature/.test(e) ? " °C" : e === "filament_retraction_length" ? " мм" : e === "filament_max_volumetric_speed" ? " мм³/с" : "", gr = (e, t) => {
	if (t == null || t === "") return "";
	let n = Array.isArray(t) ? t.join(", ") : String(t);
	return n ? `${n}${hr(e)}` : "";
}, _r = "ручной пресет, без калибровки из базы", vr = "калибровок нет: значения из каталога и базового пресета";
function yr(e) {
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
		value: gr(e.key, e.value),
		source: e.source || "",
		calibrated: mr.has(e.layer)
	})), r = (Array.isArray(t.notes) ? t.notes : []).filter((e) => typeof e == "string" && e);
	return !t.manual && n.length && !r.length && !n.some((e) => e.calibrated) && r.push(vr), {
		preset: t.preset || null,
		lead: t.manual ? _r : null,
		rows: n,
		notes: r
	};
}
function br(e, t = "") {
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
var xr = {
	low: "низкая",
	medium: "средняя",
	high: "высокая"
}, Sr = (e, t) => Array.isArray(e) ? `${e.filter((e) => e != null).join("–")}${t}` : e == null ? "" : `${e}${t}`, Cr = /^https?:\/\/\S+$/i;
function wr(e) {
	if (!e || typeof e != "object") return null;
	let t = e.verified ? e.values || {} : e.reference || {}, n = [
		["сопло", Sr(t.nozzle_c, " °C")],
		["стол", Sr(t.bed_c, " °C")],
		["плотность", t.density == null ? "" : `${t.density} г/см³`]
	].filter(([, e]) => e), r = [];
	return e.drying?.c != null && r.push(["сушка", `${e.drying.c} °C${e.drying.h == null ? "" : `, ${e.drying.h} ч`}`]), e.hygroscopic && r.push(["гигроскопичность", xr[e.hygroscopic] || e.hygroscopic]), {
		title: [e.brand, e.name].filter(Boolean).join(" ") || e.id,
		unverified: e.verified ? null : "не проверено",
		reference: !e.verified && n.length ? e.reference_label || "справка, не применяется" : null,
		facts: n,
		more: r,
		tips: (e.tips || []).filter((e) => typeof e == "string" && e),
		sources: (e.sources || []).filter((e) => typeof e == "string" && e).map((e) => ({
			href: Cr.test(e) ? e : null,
			text: e
		}))
	};
}
function Tr(e) {
	return (e?.spools || []).map((e) => ({
		value: e.kind,
		label: e.tare_g == null ? e.kind : `${e.kind}, тара ${Q(e.tare_g)}${Z}г`
	}));
}
var Er = {
	measured: "взвешена",
	catalogue: "из линейки"
};
function Dr(e) {
	if (e?.tare_g == null) return "Тары нет";
	let t = Er[e.tare_source] || e.tare_source;
	return `Тара ${Q(e.tare_g)}${Z}г${t ? `, ${t}` : ""}`;
}
function Or(e) {
	return (Array.isArray(e) ? e : []).map((e) => {
		let t = Number(e.drift_g);
		return {
			at: e.at,
			date: fr(e.date || e.at),
			left: `${Q(e.remaining_g)}${Z}г`,
			drift: e.drift_g == null || !Number.isFinite(t) ? "" : `${t < 0 ? "−" : "+"}${Q(Math.abs(t))}${Z}г`
		};
	});
}
var kr = [
	"line_id",
	"spool_kind",
	"batch",
	"colour_slug",
	"seller",
	"bought_on",
	"low_stock_g"
];
function Ar(e) {
	return Object.fromEntries(kr.map((t) => [t, e?.[t] == null ? "" : String(e[t])]));
}
function jr(e, t) {
	if (!e) return {};
	let n = Ar(t), r = {}, i = [];
	for (let t of kr) {
		let a = String(e[t] ?? "").trim();
		a !== n[t] && (a ? r[t] = a : i.push(t));
	}
	return i.includes("line_id") && (delete r.spool_kind, i.splice(0, i.length, ...i.filter((e) => e !== "spool_kind"))), i.length && (r.clear = i.join(",")), r;
}
// src/stock/Badges.jsx
var Mr = /* @__PURE__ */ new Set(["low", "dry_due"]);
function Nr({ badges: e, lastDriedOn: t = null }) {
	let n = pr(e, t);
	return n.length ? /* @__PURE__ */ q("span", {
		class: "bt-badges",
		"aria-label": "Отметки",
		children: n.map((e) => /* @__PURE__ */ q("span", {
			class: K("bt-badge", Mr.has(e.key) && "bt-badge-warn"),
			children: e.label
		}, e.key))
	}) : null;
}
// src/stock/Form.jsx
function $({ title: e, children: t }) {
	return /* @__PURE__ */ q("div", {
		class: "bt-group",
		role: "group",
		"aria-label": e,
		children: [/* @__PURE__ */ q("span", {
			class: "bt-field-label",
			children: e
		}), t]
	});
}
function Pr({ draft: e, name: t, set: n, ...r }) {
	return /* @__PURE__ */ q("input", {
		class: "bt-input",
		value: e[t] ?? "",
		onInput: (e) => n({ [t]: e.currentTarget.value }),
		...r
	});
}
function Fr({ draft: e, set: t, materials: n, existing: r, symbol: i, onMaterial: a }) {
	let o = (e.color_hex || "").toUpperCase();
	return /* @__PURE__ */ q(C, { children: [
		/* @__PURE__ */ q($, {
			title: "Материал",
			children: /* @__PURE__ */ q("select", {
				class: "bt-input",
				"aria-label": "Материал",
				value: e.material,
				onChange: (e) => a ? a(e.currentTarget.value) : t({ material: e.currentTarget.value }),
				children: [r && !e.material ? /* @__PURE__ */ q("option", {
					value: "",
					children: "без пресета"
				}) : null, (n || []).map((e) => /* @__PURE__ */ q("option", {
					value: e.key,
					children: e.label
				}, e.key))]
			})
		}),
		/* @__PURE__ */ q($, {
			title: "Цвет",
			children: [/* @__PURE__ */ q("div", {
				class: "bt-palette",
				children: Un.map((e) => /* @__PURE__ */ q("button", {
					type: "button",
					class: K("bt-pick", o === e.hex && "bt-pick-on"),
					style: { background: e.hex },
					"aria-label": e.name,
					title: e.name,
					"aria-pressed": String(o === e.hex),
					onClick: () => t({
						color_hex: e.hex,
						color_name: e.name
					})
				}, e.hex))
			}), /* @__PURE__ */ q("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ q("input", {
					type: "color",
					class: "bt-color",
					"aria-label": "Свой цвет",
					value: (e.color_hex || "#FFFFFF").toLowerCase(),
					onInput: (e) => t({ color_hex: e.currentTarget.value.toUpperCase() })
				}), /* @__PURE__ */ q(Pr, {
					draft: e,
					name: "color_name",
					set: t,
					placeholder: "Название цвета",
					maxLength: 40,
					"aria-label": "Название цвета"
				})]
			})]
		}),
		/* @__PURE__ */ q($, {
			title: "Бренд",
			children: /* @__PURE__ */ q(Pr, {
				draft: e,
				name: "brand",
				set: t,
				placeholder: "Бренд",
				maxLength: 40,
				"aria-label": "Бренд"
			})
		}),
		r ? /* @__PURE__ */ q($, {
			title: "Осталось, г",
			children: /* @__PURE__ */ q("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ q(Pr, {
					draft: e,
					name: "remaining_g",
					set: t,
					inputMode: "numeric",
					"aria-label": "Осталось, г"
				}), /* @__PURE__ */ q("button", {
					type: "button",
					class: "bt-button bt-button-plain",
					onClick: () => t(er(e)),
					children: "Полная катушка"
				})]
			})
		}) : null,
		/* @__PURE__ */ q($, {
			title: `Цена${i ? `, ${i}` : ""}`,
			children: /* @__PURE__ */ q(Pr, {
				draft: e,
				name: "price",
				set: t,
				inputMode: "decimal",
				placeholder: "0",
				"aria-label": "Цена"
			})
		}),
		/* @__PURE__ */ q($, {
			title: "Вес нетто, г",
			children: /* @__PURE__ */ q(Pr, {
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
var Ir = 30, Lr = null, Rr = /* @__PURE__ */ new Map();
async function zr(e) {
	return Lr ||= (await e("lines"))?.lines || [], Lr;
}
async function Br(e, t) {
	return Rr.has(t) || Rr.set(t, await e("line", { id: t })), Rr.get(t);
}
function Vr({ kb: e, set: t, name: n, title: r, ...i }) {
	return /* @__PURE__ */ q("div", {
		class: "bt-group",
		role: "group",
		"aria-label": r,
		children: [/* @__PURE__ */ q("span", {
			class: "bt-field-label",
			children: r
		}), /* @__PURE__ */ q("input", {
			class: "bt-input",
			"aria-label": r,
			value: e[n] ?? "",
			onInput: (e) => t({ [n]: e.currentTarget.value }),
			...i
		})]
	});
}
function Hr({ view: e, onPick: t, onClose: n }) {
	let [r, i] = R(Lr), [a, o] = R(null), [s, c] = R("");
	async function l() {
		o(null);
		try {
			i(await zr(e));
		} catch (e) {
			o(String(e));
		}
	}
	if (z(() => {
		r || l();
	}, []), a) return /* @__PURE__ */ q(C, { children: [/* @__PURE__ */ q("p", {
		class: "bt-error",
		children: a
	}), /* @__PURE__ */ q(X, {
		kind: "plain",
		onClick: l,
		children: "Повторить"
	})] });
	if (!r) return /* @__PURE__ */ q("p", {
		class: "bt-note",
		children: "Загружаю линейки…"
	});
	let u = br(r, s);
	return /* @__PURE__ */ q("div", {
		class: "bt-picker",
		children: [
			/* @__PURE__ */ q("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ q("input", {
					type: "search",
					class: "bt-input",
					placeholder: "Бренд, материал, название",
					"aria-label": "Поиск линейки",
					value: s,
					autoFocus: !0,
					onInput: (e) => c(e.currentTarget.value)
				}), /* @__PURE__ */ q(X, {
					kind: "plain",
					onClick: n,
					children: "Отмена"
				})]
			}),
			u.slice(0, Ir).map((e) => /* @__PURE__ */ q("button", {
				type: "button",
				class: "bt-row",
				onClick: () => t(e.id),
				children: /* @__PURE__ */ q("span", {
					class: "bt-row-text",
					children: [/* @__PURE__ */ q("span", { children: e.title }), /* @__PURE__ */ q("span", {
						class: "bt-sub",
						children: [
							e.material,
							" · ",
							e.id
						]
					})]
				})
			}, e.id)),
			u.length > Ir ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: [
					"Ещё ",
					u.length - Ir,
					", уточни поиск."
				]
			}) : null,
			u.length ? null : /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: "Ничего не нашлось."
			})
		]
	});
}
function Ur({ kb: e, set: t, card: n, view: r, busy: i = !1 }) {
	let a = n.spool, [o, s] = R(!1), [c, l] = R(null), [u, d] = R(null), f = e.line_id && e.line_id === a.line_id, p = f && !n.line;
	z(() => {
		if (d(null), !e.line_id || f) {
			l(f ? n.line : null);
			let r = Tr(n.line).map((e) => e.value);
			f && n.line && e.spool_kind && !r.includes(e.spool_kind) && t({ spool_kind: a.spool_kind || "" });
			return;
		}
		let i = !0;
		return Br(r, e.line_id).then((n) => {
			if (!i) return;
			l(n);
			let r = Tr(n).map((e) => e.value);
			r.includes(e.spool_kind) || t({ spool_kind: r.length === 1 ? r[0] : "" });
		}, (e) => i && d(String(e))), () => {
			i = !1;
		};
	}, [e.line_id, n]);
	let m = e.line_id ? p ? `линейка ${e.line_id} не найдена` : (c && c.id === e.line_id ? [c.brand, c.name].filter(Boolean).join(" ") : null) || br(Lr, "").find((t) => t.id === e.line_id)?.title || e.line_id : "без линейки", h = Tr(c && c.id === e.line_id ? c : null), g = a.low_stock_default == null ? "" : `${Math.round(a.low_stock_default)}`;
	return /* @__PURE__ */ q("fieldset", {
		class: "bt-section bt-fieldset",
		disabled: i,
		"aria-label": "Линейка",
		children: [
			/* @__PURE__ */ q("div", {
				class: "bt-group",
				role: "group",
				"aria-label": "Линейка",
				children: [
					/* @__PURE__ */ q("span", {
						class: "bt-field-label",
						children: "Линейка"
					}),
					/* @__PURE__ */ q("div", {
						class: "bt-line",
						children: [
							/* @__PURE__ */ q("span", {
								class: p ? "bt-line-name bt-note-warn" : "bt-line-name",
								children: m
							}),
							e.line_id ? /* @__PURE__ */ q(X, {
								kind: "plain",
								onClick: () => t({
									line_id: "",
									spool_kind: ""
								}),
								children: "Отвязать"
							}) : null,
							o ? null : /* @__PURE__ */ q(X, {
								kind: "plain",
								onClick: () => s(!0),
								children: e.line_id ? "Сменить" : "Выбрать"
							})
						]
					}),
					u ? /* @__PURE__ */ q("p", {
						class: "bt-error",
						children: u
					}) : null
				]
			}),
			o ? /* @__PURE__ */ q(Hr, {
				view: r,
				onClose: () => s(!1),
				onPick: (n) => {
					s(!1), n !== e.line_id && t({ line_id: n });
				}
			}) : null,
			e.line_id && !p ? /* @__PURE__ */ q("div", {
				class: "bt-group",
				role: "group",
				"aria-label": "Тип катушки",
				children: [/* @__PURE__ */ q("span", {
					class: "bt-field-label",
					children: "Тип катушки"
				}), /* @__PURE__ */ q("select", {
					class: "bt-input",
					"aria-label": "Тип катушки",
					value: e.spool_kind,
					onChange: (e) => t({ spool_kind: e.currentTarget.value }),
					children: [
						/* @__PURE__ */ q("option", {
							value: "",
							children: "не указан"
						}),
						e.spool_kind && !h.some((t) => t.value === e.spool_kind) ? /* @__PURE__ */ q("option", {
							value: e.spool_kind,
							children: e.spool_kind
						}) : null,
						h.map((e) => /* @__PURE__ */ q("option", {
							value: e.value,
							children: e.label
						}, e.value))
					]
				})]
			}) : null,
			/* @__PURE__ */ q("p", {
				class: "bt-note",
				children: Dr(a)
			}),
			/* @__PURE__ */ q(Vr, {
				kb: e,
				set: t,
				name: "batch",
				title: "Партия",
				maxLength: 40
			}),
			/* @__PURE__ */ q(Vr, {
				kb: e,
				set: t,
				name: "colour_slug",
				title: "Цвет в базе",
				placeholder: "например jet-black",
				maxLength: 40,
				autocapitalize: "off",
				spellcheck: !1
			}),
			/* @__PURE__ */ q(Vr, {
				kb: e,
				set: t,
				name: "seller",
				title: "Продавец",
				maxLength: 60
			}),
			/* @__PURE__ */ q(Vr, {
				kb: e,
				set: t,
				name: "bought_on",
				title: "Куплена",
				type: "date"
			}),
			/* @__PURE__ */ q(Vr, {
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
function Wr(e, t) {
	let n = globalThis.Telegram?.WebApp;
	n?.openLink && (e.preventDefault(), n.openLink(t));
}
function Gr({ line: e }) {
	let [t, n] = R(!1), r = wr(e);
	return r ? /* @__PURE__ */ q("section", {
		class: "bt-section",
		"aria-label": "Линейка в базе",
		children: [
			/* @__PURE__ */ q("span", {
				class: "bt-section-title",
				children: [r.title, r.unverified ? /* @__PURE__ */ q("span", {
					class: "bt-badge",
					children: r.unverified
				}) : null]
			}),
			r.facts.length ? /* @__PURE__ */ q(C, { children: [r.reference ? /* @__PURE__ */ q("span", {
				class: "bt-sub",
				children: r.reference
			}) : null, /* @__PURE__ */ q("dl", {
				class: "bt-kv",
				children: r.facts.map(([e, t]) => /* @__PURE__ */ q("div", {
					class: "bt-kv-row",
					children: [/* @__PURE__ */ q("dt", { children: e }), /* @__PURE__ */ q("dd", { children: t })]
				}, e))
			})] }) : null,
			r.more.length ? /* @__PURE__ */ q("dl", {
				class: "bt-kv",
				children: r.more.map(([e, t]) => /* @__PURE__ */ q("div", {
					class: "bt-kv-row",
					children: [/* @__PURE__ */ q("dt", { children: e }), /* @__PURE__ */ q("dd", { children: t })]
				}, e))
			}) : null,
			r.tips.length ? /* @__PURE__ */ q("ul", {
				class: "bt-tips",
				children: r.tips.map((e) => /* @__PURE__ */ q("li", { children: e }, e))
			}) : null,
			r.sources.length ? /* @__PURE__ */ q("div", {
				class: "bt-sources",
				children: [/* @__PURE__ */ q("button", {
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
				}), t && r.sources.map((e) => e.href ? /* @__PURE__ */ q("a", {
					class: "bt-source",
					href: e.href,
					target: "_blank",
					rel: "noopener noreferrer",
					onClick: (t) => Wr(t, e.href),
					children: e.text
				}, e.text) : /* @__PURE__ */ q("span", {
					class: "bt-source",
					children: e.text
				}, e.text))]
			}) : null
		]
	}) : null;
}
// src/stock/PrintAs.jsx
function Kr({ card: e }) {
	let t = yr(e);
	return /* @__PURE__ */ q("section", {
		class: "bt-section",
		"aria-label": "Печатать будет так",
		children: [
			/* @__PURE__ */ q("span", {
				class: "bt-section-title",
				children: "Печатать будет так"
			}),
			t.preset ? /* @__PURE__ */ q("b", {
				class: "bt-preset",
				children: t.preset
			}) : null,
			t.lead ? /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: t.lead
			}) : null,
			t.rows.length ? /* @__PURE__ */ q("dl", {
				class: "bt-kv",
				children: t.rows.map((e) => /* @__PURE__ */ q("div", {
					class: "bt-kv-row",
					children: [/* @__PURE__ */ q("dt", { children: e.label }), /* @__PURE__ */ q("dd", { children: [e.value ? /* @__PURE__ */ q("span", {
						class: K(e.calibrated && "bt-calibrated"),
						children: e.value
					}) : null, /* @__PURE__ */ q("span", {
						class: "bt-sub",
						children: e.value ? ` · ${e.source}` : e.source
					})] })]
				}, e.key))
			}) : null,
			t.notes.map((e) => /* @__PURE__ */ q("p", {
				class: "bt-note",
				children: e
			}, e))
		]
	});
}
// src/stock/Weighings.jsx
function qr({ weighings: e }) {
	let t = Or(e);
	return /* @__PURE__ */ q("section", {
		class: "bt-section",
		"aria-label": "Взвешивания",
		children: [/* @__PURE__ */ q("span", {
			class: "bt-section-title",
			children: "Взвешивания"
		}), t.length ? /* @__PURE__ */ q("dl", {
			class: "bt-kv",
			children: t.map((e) => /* @__PURE__ */ q("div", {
				class: "bt-kv-row",
				children: [/* @__PURE__ */ q("dt", { children: e.date }), /* @__PURE__ */ q("dd", { children: [/* @__PURE__ */ q("span", {
					class: "bt-nowrap",
					children: ["осталось ", e.left]
				}), e.drift ? /* @__PURE__ */ q("span", {
					class: "bt-sub",
					children: [" · ", /* @__PURE__ */ q("span", {
						class: "bt-nowrap",
						children: ["расхождение ", e.drift]
					})]
				}) : null] })]
			}, e.at || e.date))
		}) : /* @__PURE__ */ q("p", {
			class: "bt-note",
			children: "ещё не взвешивали"
		})]
	});
}
// src/stock/Card.jsx
var Jr = 4e3;
function Yr({ spool: e, run: t, onWeighed: n }) {
	let [r, i] = R(""), [a, o] = R(null), [s, c] = R(!1), l = nr(e);
	async function u() {
		if (s) return;
		let i = ar(r);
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
		let l = rr(a);
		l ? (o(l), n(ir(a, e), a)) : a?.error && o({
			line: a.error,
			warn: !0
		});
	}
	let d = a || l;
	return /* @__PURE__ */ q("div", {
		class: "bt-group",
		role: "group",
		"aria-label": "Вес с катушкой, г",
		children: [
			/* @__PURE__ */ q("span", {
				class: "bt-field-label",
				children: "Вес с катушкой, г"
			}),
			/* @__PURE__ */ q("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ q("input", {
					class: "bt-input",
					inputMode: "decimal",
					placeholder: "0",
					"aria-label": "Вес с катушкой, г",
					value: r,
					disabled: l.disabled,
					onInput: (e) => i(e.currentTarget.value)
				}), /* @__PURE__ */ q(X, {
					kind: "plain",
					disabled: l.disabled || s,
					onClick: u,
					children: "Взвесить"
				})]
			}),
			d.line ? /* @__PURE__ */ q("p", {
				class: K("bt-note", d.warn && "bt-note-warn"),
				children: d.line
			}) : null
		]
	});
}
function Xr({ spool: e, inv: t, symbol: n, run: r, view: i, onDone: a }) {
	let [o, s] = R(() => $n(e)), [c, l] = R(e), [u, d] = R(null), [f, p] = R(null), [m, h] = R(null), [g, _] = R(!1), [v, y] = R(!1), b = (e) => s((t) => ({
		...t,
		...e
	})), x = (e) => h((t) => ({
		...t,
		...e
	}));
	function S(e, t) {
		return lr(e) ? (d(e), p(null), t && h(Ar(e.spool)), !0) : !1;
	}
	async function w() {
		p(null);
		try {
			S(await i("spool", { id: e.id }), !0) || p("Карточка не прочиталась.");
		} catch (e) {
			p(String(e));
		}
	}
	z(() => {
		w();
	}, []), z(() => {
		if (!g) return;
		let e = setTimeout(() => _(!1), Jr);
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
		t && S(i, !0) ? (l(i.spool), s($n(i.spool))) : a();
	}
	function E() {
		let e = jr(m, lr(u)), t = {
			...tr(o, c),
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
	let O = e.active !== !1, k = lr(u) || e;
	return /* @__PURE__ */ q(Hn, {
		class: "bt-stock",
		children: [
			/* @__PURE__ */ q("div", {
				class: "bt-card-head",
				children: [
					/* @__PURE__ */ q("span", {
						class: "bt-swatch",
						style: /^#[0-9a-fA-F]{6}$/.test(k.color_hex || "") ? { background: k.color_hex } : null
					}),
					/* @__PURE__ */ q("span", {
						class: "bt-title",
						children: ["Катушка №", e.id]
					}),
					/* @__PURE__ */ q(Nr, {
						badges: k.badges,
						lastDriedOn: k.last_dried_on
					})
				]
			}),
			u && m ? /* @__PURE__ */ q(C, { children: [
				/* @__PURE__ */ q(Ur, {
					kb: m,
					set: x,
					card: u,
					view: i,
					busy: v
				}),
				/* @__PURE__ */ q(Kr, { card: u }),
				/* @__PURE__ */ q(Gr, { line: u.line }),
				/* @__PURE__ */ q(qr, { weighings: u.weighings })
			] }) : f ? /* @__PURE__ */ q("div", {
				class: "bt-group",
				children: [/* @__PURE__ */ q("p", {
					class: "bt-error",
					children: f
				}), /* @__PURE__ */ q(X, {
					kind: "plain",
					onClick: w,
					children: "Повторить"
				})]
			}) : /* @__PURE__ */ q("p", {
				class: "bt-stock-loading",
				children: "Загружаю карточку…"
			}),
			O ? /* @__PURE__ */ q(Yr, {
				spool: e,
				run: r,
				onWeighed: (e, t) => {
					l(e), b({ remaining_g: $n(e).remaining_g }), S(t?.data?.spool, !1);
				}
			}) : null,
			/* @__PURE__ */ q("fieldset", {
				class: "bt-fieldset bt-stock",
				disabled: v,
				"aria-label": "Катушка",
				children: /* @__PURE__ */ q(Fr, {
					draft: o,
					set: b,
					materials: t?.materials,
					existing: !0,
					symbol: n
				})
			}),
			/* @__PURE__ */ q("div", {
				class: "bt-actions",
				children: [/* @__PURE__ */ q(X, {
					disabled: v,
					onClick: E,
					children: "Сохранить"
				}), O ? /* @__PURE__ */ q(X, {
					kind: "danger",
					disabled: v,
					onClick: D,
					children: g ? or(e) : "Убрать со склада"
				}) : /* @__PURE__ */ q(X, {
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
function Zr({ on: e = !1, class: t, children: n, ...r }) {
	return /* @__PURE__ */ q("button", {
		type: "button",
		class: K("bt-chip", e && "bt-chip-on", t),
		"aria-pressed": String(e),
		...r,
		children: n
	});
}
// src/stock/List.jsx
function Qr({ row: e, onOpen: t }) {
	return /* @__PURE__ */ q("button", {
		type: "button",
		class: K("bt-row", !e.active && "bt-row-retired"),
		onClick: () => t(e.id),
		children: [/* @__PURE__ */ q("span", {
			class: "bt-swatch",
			style: e.color ? { background: e.color } : null
		}), /* @__PURE__ */ q("span", {
			class: "bt-row-text",
			children: [
				/* @__PURE__ */ q("span", { children: [
					/* @__PURE__ */ q("b", { children: e.number }),
					" ",
					e.title,
					e.brand ? /* @__PURE__ */ q("span", {
						class: "bt-sub",
						children: [" · ", e.brand]
					}) : null
				] }),
				/* @__PURE__ */ q("span", {
					class: "bt-bar",
					children: /* @__PURE__ */ q("span", {
						class: "bt-bar-fill",
						style: { width: `${e.pct}%` }
					})
				}),
				/* @__PURE__ */ q("span", {
					class: "bt-sub",
					children: [
						e.left,
						" · ",
						e.active ? e.slot : "убрана"
					]
				}),
				/* @__PURE__ */ q(Nr, {
					badges: e.raw.badges,
					lastDriedOn: e.raw.last_dried_on
				})
			]
		})]
	});
}
function $r({ inv: e, all: t, query: n, material: r, onQuery: i, onMaterial: a, onToggle: o, onOpen: s, onNew: c }) {
	let l = e?.spools || [], u = Yn(l, n, t ? "" : r, { retired: t }), d = t ? [] : Xn(l), f = n || r && !t ? "Ничего не нашлось." : t ? "Убранных катушек нет." : "Катушек пока нет. Добавь первую.";
	return /* @__PURE__ */ q(C, { children: [
		t ? /* @__PURE__ */ q(C, { children: [/* @__PURE__ */ q("button", {
			type: "button",
			class: "bt-link",
			onClick: o,
			children: "‹ Склад"
		}), /* @__PURE__ */ q("span", {
			class: "bt-section-title",
			children: "Убранные"
		})] }) : /* @__PURE__ */ q(X, {
			onClick: c,
			children: "+ Новая катушка"
		}),
		/* @__PURE__ */ q("input", {
			type: "search",
			class: "bt-input",
			placeholder: "Поиск: №, бренд, цвет",
			"aria-label": "Поиск катушки",
			value: n,
			onInput: (e) => i(e.currentTarget.value)
		}),
		d.length > 1 ? /* @__PURE__ */ q("div", {
			class: "bt-chips",
			children: [/* @__PURE__ */ q(Zr, {
				on: r === "",
				onClick: () => a(""),
				children: "Все"
			}), d.map((e) => /* @__PURE__ */ q(Zr, {
				on: r === e,
				onClick: () => a(e),
				children: e
			}, e))]
		}) : null,
		u.length ? u.map((e) => /* @__PURE__ */ q(Qr, {
			row: e,
			onOpen: s
		}, e.id)) : /* @__PURE__ */ q("p", {
			class: "bt-note",
			children: f
		}),
		t ? null : /* @__PURE__ */ q("button", {
			type: "button",
			class: "bt-link",
			onClick: o,
			children: "Убранные ▸"
		})
	] });
}
// src/stock/NewSpool.jsx
function ei({ inv: e, symbol: t, run: n, onDone: r }) {
	let [i, a] = R(() => Qn(e, Zn(e))), [o, s] = R(null), [c, l] = R(!1), u = (e) => a((t) => ({
		...t,
		...e
	}));
	function d(t) {
		let n = Qn(e, t);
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
			e = await n("spool", tr(i, null));
		} finally {
			l(!1);
		}
		if (!e?.text || e.error) return;
		let t = sr(e.text);
		t ? s(t) : r();
	}
	return o ? /* @__PURE__ */ q(Hn, {
		class: "bt-done",
		children: [
			/* @__PURE__ */ q("div", {
				class: "bt-number",
				children: ["№", o]
			}),
			/* @__PURE__ */ q("p", { children: [
				"Напиши №",
				o,
				" на катушке."
			] }),
			/* @__PURE__ */ q(X, {
				onClick: r,
				children: "Готово"
			})
		]
	}) : /* @__PURE__ */ q(Hn, {
		class: "bt-stock",
		children: [
			/* @__PURE__ */ q("div", {
				class: "bt-title",
				children: "Новая катушка"
			}),
			/* @__PURE__ */ q(Fr, {
				draft: i,
				set: u,
				materials: e?.materials,
				symbol: t,
				onMaterial: d
			}),
			/* @__PURE__ */ q("div", {
				class: "bt-actions",
				children: /* @__PURE__ */ q(X, {
					disabled: c,
					onClick: f,
					children: "Добавить"
				})
			})
		]
	});
}
// src/stock/Stock.jsx
function ti({ api: e, host: t, toast: n, symbol: r }) {
	let [i, a] = R(null), [o, s] = R(!1), [c, l] = R(null), [u, d] = R(""), [f, p] = R(""), [m, h] = R(null), g = B(0), _ = B(null);
	async function v(t) {
		let n = ++g.current;
		try {
			let r = await e.view("spools", cr(t));
			if (n !== g.current) return;
			r && a(r), l(null);
		} catch (e) {
			n === g.current && l(String(e));
		}
	}
	z(() => {
		v(o);
	}, [o]);
	async function y(t, r) {
		let i;
		try {
			i = await e.request(t, r);
		} catch (e) {
			i = { error: `Не отправилось: ${me(e?.message || e)}` };
		}
		return i?.error ? n(i.error) : i?.text && n(i.text), i?.data?.spools ? (g.current++, a(i.data.spools), l(null)) : i?.text && !i.error && v(o), i;
	}
	let b = () => h(null), x = m !== null;
	z(() => {
		if (x && (_.current?.scrollIntoView?.({ block: "start" }), t?.back)) return t.back(b), () => t.back(null);
	}, [x]);
	let S;
	if (!i) S = c ? /* @__PURE__ */ q(C, { children: [/* @__PURE__ */ q("p", {
		class: "bt-error",
		children: c
	}), /* @__PURE__ */ q(X, {
		kind: "plain",
		onClick: () => v(o),
		children: "Повторить"
	})] }) : /* @__PURE__ */ q("p", {
		class: "bt-stock-loading",
		children: "Загружаю склад…"
	});
	else if (m === "new") S = /* @__PURE__ */ q(ei, {
		inv: i,
		symbol: r,
		run: y,
		onDone: b
	});
	else if (x) {
		let t = (i.spools || []).find((e) => e.id === m);
		S = t ? /* @__PURE__ */ q(Xr, {
			spool: t,
			inv: i,
			symbol: r,
			run: y,
			view: e.view,
			onDone: b
		}, t.id) : /* @__PURE__ */ q("p", {
			class: "bt-note",
			children: "Катушки больше нет в списке."
		});
	} else S = /* @__PURE__ */ q($r, {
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
	return /* @__PURE__ */ q("div", {
		class: "bt-stock",
		ref: _,
		children: [
			x && !t?.back ? /* @__PURE__ */ q("button", {
				type: "button",
				class: "bt-link",
				onClick: b,
				children: "‹ Назад"
			}) : null,
			i && c ? /* @__PURE__ */ q("p", {
				class: "bt-error",
				children: c
			}) : null,
			S
		]
	});
}
// src/ui/Segments.jsx
function ni({ items: e, value: t, onChange: n, label: r }) {
	return /* @__PURE__ */ q("div", {
		class: "bt-segs",
		role: "tablist",
		"aria-label": r,
		children: e.map((e) => /* @__PURE__ */ q("button", {
			type: "button",
			role: "tab",
			"aria-selected": String(e.id === t),
			class: K("bt-seg", e.id === t && "bt-seg-on"),
			onClick: () => n(e.id),
			children: e.label
		}, e.id))
	});
}
// src/ui/Toast.jsx
function ri({ text: e, onDone: t, ms: n = 2500 }) {
	return z(() => {
		if (!e) return;
		let r = setTimeout(() => t?.(), n);
		return () => clearTimeout(r);
	}, [e]), e ? /* @__PURE__ */ q("div", {
		class: "bt-toast",
		role: "status",
		children: e
	}) : null;
}
// src/shell.jsx
function ii({ host: e, api: t, loadLegacy: n }) {
	let [r, i] = R(zn), [a, o] = R(null), [s, c] = R(""), [l, u] = R(null), [d, f] = R(null), [, p] = R(0), m = B(null), h = B(null), g = B(r), _ = B(null), v = B(/* @__PURE__ */ new Set()), y = V(() => /* @__PURE__ */ new Map(), []), b = (t) => e.toast ? e.toast(t) : c(t), x = () => p((e) => e + 1), S = V(() => Ve({
		request: t.request,
		toast: b,
		facts: () => ({
			preparing: ai(_.current),
			confirmId: Ye(_.current)?.message_id ?? null
		}),
		changed: x
	}), []), C = V(() => mt({
		file: e.file,
		release: (t) => e.file?.release?.(t),
		changed: x
	}), []), w = V(() => Kt((e) => t.request("thumbs", { names: e.join(",") })), []);
	function T(e) {
		g.current = e, f(null), i(e), Bn(e), E(e);
	}
	function E(e) {
		Promise.resolve(h.current?.show(e)).catch(() => {});
	}
	let D = (e, t) => f({
		kind: e,
		id: t
	});
	z(() => t.onState((e) => {
		_.current = e, C.keep(pt(e)), o(e), e?.snapshot && w.ask(Bt(e)), Array.isArray(e?.models) && dt(e?.snapshot?.tasks, v.current).length && t.request("models", {});
	}), []), z(() => {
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
	let O = Vn(a), k = {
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
	return /* @__PURE__ */ q(G.Provider, {
		value: k,
		children: /* @__PURE__ */ q("div", {
			class: "bt-shell",
			children: [
				/* @__PURE__ */ q("header", {
					class: "bt-header",
					children: [/* @__PURE__ */ q("span", {
						class: "bt-state",
						children: ["Принтер: ", O.label]
					}), O.down ? /* @__PURE__ */ q("span", {
						class: "bt-down",
						children: O.down
					}) : null]
				}),
				/* @__PURE__ */ q(ni, {
					items: Fn,
					value: r,
					onChange: T,
					label: "Разделы"
				}),
				l ? /* @__PURE__ */ q("p", {
					class: "bt-error",
					children: l
				}) : null,
				d ? /* @__PURE__ */ q(cn, {
					detail: d,
					onClose: () => f(null)
				}, `${d.kind}:${d.id}`) : null,
				!d && r === "printer" ? /* @__PURE__ */ q(jn, {}) : null,
				!d && r === "spools" ? /* @__PURE__ */ q(ti, {
					api: t,
					host: e,
					toast: b,
					symbol: a?.snapshot?.currency?.symbol || ""
				}) : null,
				/* @__PURE__ */ q("div", {
					class: "bt-legacy",
					ref: m,
					hidden: !!d || r !== "models"
				}),
				/* @__PURE__ */ q(tt, {}),
				/* @__PURE__ */ q(ri, {
					text: s,
					onDone: () => c("")
				})
			]
		})
	});
}
function ai(e) {
	let t = e?.snapshot?.preparing;
	return t && typeof t == "object" ? t : null;
}
// src/styles.css?inline
var oi = ".bambu-tab{color:var(--bt-text)}.bambu-tab .bt-shell{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-header{flex-wrap:wrap;align-items:baseline;gap:4px 12px;padding:4px 2px 0;display:flex}.bambu-tab .bt-state{font-weight:600}.bambu-tab .bt-down{color:var(--bt-danger);font-size:13px}.bambu-tab .bt-error{color:var(--bt-danger);margin:0}.bambu-tab .bt-segs{background:var(--bt-card);border-radius:10px;grid-auto-columns:minmax(0,1fr);grid-auto-flow:column;gap:2px;padding:2px;display:grid}.bambu-tab .bt-seg,.bambu-tab .bt-chip,.bambu-tab .bt-button{appearance:none;box-sizing:border-box;min-height:44px;color:var(--bt-text);font:inherit;text-align:center;text-transform:none;letter-spacing:normal;box-shadow:none;cursor:pointer;background:0 0;border:1px solid #0000;border-radius:8px;margin:0;padding:0 14px}.bambu-tab .bt-seg-on{background:var(--bt-accent);color:var(--bt-accent-text);font-weight:600}.bambu-tab .bt-chip{border-color:var(--bt-hint);border-radius:18px;min-height:36px;padding:0 12px}.bambu-tab .bt-chip-on{background:var(--bt-accent);border-color:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button-primary{background:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button-plain{border-color:var(--bt-accent);color:var(--bt-accent)}.bambu-tab .bt-button-danger{border-color:var(--bt-danger);color:var(--bt-danger)}.bambu-tab .bt-seg:disabled,.bambu-tab .bt-chip:disabled,.bambu-tab .bt-button:disabled{opacity:.5;cursor:default}.bambu-tab .bt-card{background:var(--bt-card);color:var(--bt-text);border-radius:12px;padding:12px}.bambu-tab .bt-field{flex-direction:column;gap:4px;display:flex}.bambu-tab .bt-field-label,.bambu-tab .bt-field-hint{color:var(--bt-hint);font-size:13px}.bambu-tab .bt-input{appearance:none;box-sizing:border-box;border:1px solid var(--bt-hint);background:var(--bt-field);width:100%;min-height:44px;color:var(--bt-text);font:inherit;box-shadow:none;border-radius:8px;margin:0;padding:0 12px}.bambu-tab select.bt-input{appearance:auto}.bambu-tab .bt-input:focus{outline:2px solid var(--bt-accent);outline-offset:-1px}.bambu-tab .bt-sheet-back{z-index:20;background:#00000059;background:color-mix(in srgb, var(--bt-text) 35%, transparent);align-items:flex-end;display:flex;position:fixed;inset:0}.bambu-tab .bt-sheet{box-sizing:border-box;background:var(--bt-bg);width:100%;max-height:85vh;color:var(--bt-text);border-radius:16px 16px 0 0;padding:16px;overflow-y:auto}.bambu-tab .bt-sheet-title{margin-bottom:12px;font-weight:600}.bambu-tab .bt-toast{z-index:30;background:var(--bt-text);color:var(--bt-bg);text-align:center;border-radius:10px;padding:10px 14px;position:fixed;bottom:16px;left:16px;right:16px}.bambu-tab .bt-stock{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-stock-loading{color:var(--bt-hint);margin:0}.bambu-tab .bt-link{appearance:none;min-height:44px;color:var(--bt-accent);font:inherit;text-align:left;box-shadow:none;cursor:pointer;background:0 0;border:0;align-self:flex-start;margin:0;padding:0}.bambu-tab .bt-chips{flex-wrap:wrap;gap:6px;display:flex}.bambu-tab .bt-row{appearance:none;box-sizing:border-box;background:var(--bt-card);width:100%;min-height:44px;color:var(--bt-text);font:inherit;text-align:left;box-shadow:none;cursor:pointer;border:0;border-radius:12px;align-items:center;gap:10px;margin:0;padding:8px 10px;display:flex}.bambu-tab .bt-row-retired{opacity:.6}.bambu-tab .bt-row-text{overflow-wrap:anywhere;flex-direction:column;flex:1;gap:4px;min-width:0;display:flex}.bambu-tab .bt-sub{color:var(--bt-hint);font-size:.875em}.bambu-tab .bt-swatch{width:22px;height:22px;box-shadow:inset 0 0 0 1px var(--bt-hint);border-radius:50%;flex:none}.bambu-tab .bt-bar{background:var(--bt-bg);border-radius:3px;height:6px;overflow:hidden}.bambu-tab .bt-bar-fill{background:var(--bt-accent);height:100%;display:block}.bambu-tab .bt-title{font-weight:600}.bambu-tab .bt-group{flex-direction:column;gap:4px;display:flex}.bambu-tab .bt-line{align-items:center;gap:8px;display:flex}.bambu-tab .bt-line>.bt-input{flex:1;min-width:0}.bambu-tab .bt-line>.bt-button{flex:none}.bambu-tab .bt-palette{grid-template-columns:repeat(8,1fr);gap:6px;display:grid}.bambu-tab .bt-pick{appearance:none;min-height:44px;box-shadow:inset 0 0 0 1px var(--bt-hint);cursor:pointer;border:0;border-radius:10px;margin:0;padding:0}.bambu-tab .bt-pick-on{box-shadow:0 0 0 3px var(--bt-bg), 0 0 0 5px var(--bt-accent)}.bambu-tab .bt-color{appearance:none;box-sizing:border-box;border:1px solid var(--bt-hint);background:var(--bt-bg);border-radius:8px;flex:none;width:52px;min-height:44px;margin:0;padding:2px}.bambu-tab .bt-note{color:var(--bt-hint);margin:0}.bambu-tab .bt-note-warn{color:var(--bt-danger)}.bambu-tab .bt-actions{flex-wrap:wrap;gap:8px;display:flex}.bambu-tab .bt-done{text-align:center;flex-direction:column;align-items:center;gap:8px;display:flex}.bambu-tab .bt-done p{margin:0}.bambu-tab .bt-number{font-size:48px;font-weight:700}.bambu-tab .bt-badges{flex-wrap:wrap;gap:4px;display:flex}.bambu-tab .bt-badge{border:1px solid var(--bt-hint);color:var(--bt-hint);white-space:nowrap;border-radius:10px;padding:1px 8px;font-size:12px;font-weight:400;line-height:16px;display:inline-block}.bambu-tab .bt-badge-warn{border-color:var(--bt-danger);color:var(--bt-danger)}.bambu-tab .bt-card-head{flex-wrap:wrap;align-items:center;gap:6px 10px;display:flex}.bambu-tab .bt-section{border-top:1px solid var(--bt-bg);flex-direction:column;gap:6px;padding-top:10px;display:flex}.bambu-tab .bt-fieldset{border:0;min-width:0;margin:0;padding:0}.bambu-tab .bt-fieldset.bt-section{border-top:1px solid var(--bt-bg);padding-top:10px}.bambu-tab .bt-fieldset:disabled{opacity:.6}.bambu-tab .bt-section-title{flex-wrap:wrap;align-items:center;gap:8px;font-weight:600;display:flex}.bambu-tab .bt-preset{overflow-wrap:anywhere}.bambu-tab .bt-kv{grid-template-columns:max-content minmax(0,1fr);gap:4px 12px;margin:0;display:grid}.bambu-tab .bt-kv-row{display:contents}.bambu-tab .bt-kv dt{color:var(--bt-hint)}.bambu-tab .bt-kv dd{overflow-wrap:anywhere;margin:0}.bambu-tab .bt-calibrated{font-weight:600}.bambu-tab .bt-nowrap{white-space:nowrap}.bambu-tab .bt-tips{margin:0;padding-left:20px}.bambu-tab .bt-sources{flex-wrap:wrap;gap:4px 10px;display:flex}.bambu-tab .bt-source{overflow-wrap:anywhere}.bambu-tab a.bt-source{color:var(--bt-accent)}.bambu-tab .bt-line-name{overflow-wrap:anywhere;flex:1;min-width:0}.bambu-tab .bt-picker{flex-direction:column;gap:6px;max-height:60vh;display:flex;overflow-y:auto}.bambu-tab .bt-picker .bt-row{background:var(--bt-bg)}.bambu-tab .bt-icon{vertical-align:-.2em;background:currentColor;flex:none;width:1.1em;height:1.1em;margin-right:6px;display:inline-block}.bambu-tab .bt-icon-button{flex:none;justify-content:center;align-items:center;width:44px;padding:0;display:inline-flex}.bambu-tab .bt-icon-button .bt-icon{width:20px;height:20px;margin:0}.bambu-tab .bt-armed{border-color:var(--bt-danger);color:var(--bt-danger)}.bambu-tab .bt-pre{white-space:pre-wrap;overflow-wrap:anywhere}.bambu-tab .bt-placeholder{background:var(--bt-bg);box-shadow:inset 0 0 0 1px var(--bt-hint)}.bambu-tab .bt-thumb{border-radius:8px;flex:none;width:56px;height:56px;margin:0;overflow:hidden}.bambu-tab .bt-thumb img{object-fit:cover;width:56px;height:56px;display:block}.bambu-tab .bt-thumb figcaption{display:none}.bambu-tab .bt-picture{margin:0}.bambu-tab .bt-picture img{border-radius:10px;width:100%;display:block}.bambu-tab .bt-picture figcaption{margin-top:4px}.bambu-tab .bt-swatch-square{border-radius:6px}.bambu-tab .bt-hist{overflow-wrap:anywhere;flex-wrap:wrap;align-items:baseline;gap:4px 8px;padding:4px 0;display:flex}.bambu-tab .bt-confirm-room{flex:none}.bambu-tab .bt-confirm{z-index:25;left:8px;right:8px;bottom:calc(8px + var(--tg-safe-area-inset-bottom,env(safe-area-inset-bottom,0px)));box-sizing:border-box;background:var(--bt-card);max-height:70vh;color:var(--bt-text);box-shadow:0 -2px 12px color-mix(in srgb, var(--bt-text) 25%, transparent);border-radius:14px;flex-direction:column;gap:8px;padding:12px;display:flex;position:fixed;overflow-y:auto}.bambu-tab .bt-confirm-frame img{object-fit:cover;max-height:28vh}.bambu-tab .bt-confirm-frame figcaption{display:none}.bambu-tab .bt-printer{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-banner{border:1px solid var(--bt-danger);color:var(--bt-danger);border-radius:12px;margin:0;padding:10px 12px}.bambu-tab .bt-skeleton{opacity:.6;min-height:120px}.bambu-tab .bt-skeleton-row{background:var(--bt-card);opacity:.6;border-radius:10px;min-height:44px}.bambu-tab .bt-hero{flex-direction:column;gap:8px;display:flex}.bambu-tab .bt-frame-tap{appearance:none;width:100%;box-shadow:none;cursor:pointer;background:0 0;border:0;border-radius:10px;margin:0;padding:0;display:block;overflow:hidden}.bambu-tab .bt-frame-tap:disabled{cursor:default}.bambu-tab .bt-hero-head{align-items:center;gap:8px;display:flex}.bambu-tab .bt-dot{background:var(--bt-hint);border-radius:50%;flex:none;width:10px;height:10px}.bambu-tab .bt-word{flex:1;min-width:0;font-size:18px;font-weight:600}.bambu-tab .bt-percent{font-size:18px;font-weight:600}.bambu-tab .bt-hero-line,.bambu-tab .bt-codes{overflow-wrap:anywhere}.bambu-tab .bt-hero-actions{gap:8px;display:grid}.bambu-tab .bt-tone-run .bt-dot,.bambu-tab .bt-tone-done .bt-dot{background:var(--bt-accent)}.bambu-tab .bt-tone-pause .bt-dot{background:var(--bt-text)}.bambu-tab .bt-tone-error .bt-dot,.bambu-tab .bt-tone-down .bt-dot{background:var(--bt-danger)}.bambu-tab .bt-tone-error .bt-word,.bambu-tab .bt-tone-down .bt-word{color:var(--bt-danger)}.bambu-tab .bt-subtabs{border-bottom:1px solid var(--bt-card);gap:4px;display:flex}.bambu-tab .bt-subtab{appearance:none;min-height:44px;color:var(--bt-hint);font:inherit;box-shadow:none;cursor:pointer;background:0 0;border:0;border-bottom:2px solid #0000;flex:1;justify-content:center;align-items:center;gap:6px;margin:0 0 -1px;padding:0 8px;display:inline-flex}.bambu-tab .bt-subtab-on{border-bottom-color:var(--bt-accent);color:var(--bt-text);font-weight:600}.bambu-tab .bt-subtab-count{color:var(--bt-hint);font-size:13px;font-weight:400}.bambu-tab .bt-subtab-mark,.bambu-tab .bt-slot-mark{background:var(--bt-danger);width:18px;height:18px;color:var(--bt-accent-text);border-radius:50%;justify-content:center;align-items:center;font-size:12px;font-weight:700;display:inline-flex}.bambu-tab .bt-section-head{color:var(--bt-hint);margin-top:4px;font-size:13px;font-weight:600}.bambu-tab .bt-slot-grid{grid-template-columns:repeat(auto-fill,minmax(72px,1fr));gap:6px;display:grid}.bambu-tab .bt-slot-tile{appearance:none;background:var(--bt-card);min-height:72px;color:var(--bt-text);font:inherit;box-shadow:none;cursor:pointer;border:1px solid #0000;border-radius:12px;flex-direction:column;align-items:center;gap:4px;margin:0;padding:8px 4px;display:flex;position:relative}.bambu-tab .bt-in-use{border-color:var(--bt-hint)}.bambu-tab .bt-picked{border-color:var(--bt-accent);box-shadow:inset 0 0 0 1px var(--bt-accent)}.bambu-tab .bt-slot-chip{text-align:center;overflow-wrap:anywhere;font-size:13px}.bambu-tab .bt-slot-tile .bt-slot-mark{position:absolute;top:4px;right:4px}.bambu-tab .bt-slot-panel{background:var(--bt-card);border-radius:12px;flex-direction:column;gap:8px;padding:12px;display:flex}.bambu-tab .bt-wrap{flex-wrap:wrap}.bambu-tab .bt-question{margin:0;font-weight:600}.bambu-tab .bt-job{flex-direction:column;gap:8px;display:flex}.bambu-tab .bt-row-title{appearance:none;min-height:32px;color:var(--bt-text);font:inherit;text-align:left;overflow-wrap:anywhere;box-shadow:none;cursor:pointer;background:0 0;border:0;align-self:flex-start;margin:0;padding:0;font-weight:600}.bambu-tab .bt-detail{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-viewer{flex-direction:column;gap:8px;display:flex}.bambu-tab .bt-frame{background:var(--bt-bg);border-radius:10px;position:relative;overflow:hidden}.bambu-tab .bt-full{z-index:22;padding-top:var(--tg-content-safe-area-inset-top,0px);border-radius:0;position:fixed;inset:0}.bambu-tab .bt-canvas{touch-action:none;width:100%;height:300px;display:block}.bambu-tab .bt-full .bt-canvas{height:100vh}.bambu-tab .bt-canvas-box{width:100%}.bambu-tab .bt-loading{color:var(--bt-hint);justify-content:center;align-items:center;display:flex}.bambu-tab .bt-hint{pointer-events:none;background:color-mix(in srgb, var(--bt-card) 85%, transparent);color:var(--bt-hint);text-align:center;border-radius:8px;padding:6px 8px;font-size:12px;position:absolute;bottom:8px;left:8px;right:8px}.bambu-tab .bt-tools{gap:6px;display:flex;position:absolute;top:8px;right:8px}.bambu-tab .bt-tool{appearance:none;background:color-mix(in srgb, var(--bt-card) 85%, transparent);min-width:44px;min-height:44px;color:var(--bt-text);font:inherit;box-shadow:none;cursor:pointer;border:0;border-radius:10px;margin:0;padding:0 10px}.bambu-tab .bt-plates-pick{gap:6px;display:grid}.bambu-tab .bt-plate-pick{appearance:none;border:1px solid var(--bt-hint);min-height:44px;color:var(--bt-text);font:inherit;box-shadow:none;cursor:pointer;background:0 0;border-radius:10px;flex-direction:column;justify-content:center;align-items:center;gap:2px;margin:0;padding:4px;display:flex}.bambu-tab .bt-plate-pick-on{border-color:var(--bt-accent);background:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-plate-pick-on .bt-sub{color:var(--bt-accent-text)}.bambu-tab .bt-tiles{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;display:grid}.bambu-tab .bt-tile{appearance:none;border:1px solid var(--bt-hint);min-height:44px;color:var(--bt-hint);font:inherit;box-shadow:none;cursor:pointer;background:0 0;border-radius:10px;justify-content:center;align-items:center;margin:0;padding:0 6px;font-size:13px;display:flex}.bambu-tab .bt-tile-on{border-color:var(--bt-accent);color:var(--bt-accent)}.bambu-tab .bt-range{width:100%;min-height:44px;accent-color:var(--bt-accent);margin:0}.bambu-tab .bt-plates{flex-direction:column;gap:8px;display:flex}.bambu-tab .bt-plate-row{align-items:center;gap:8px;display:flex}.bambu-tab .bt-plate-num{background:var(--bt-bg);border-radius:8px;flex:none;justify-content:center;align-items:center;width:32px;height:32px;font-weight:600;display:inline-flex}.bambu-tab .bt-plate-picture{margin-top:6px}.bambu-tab .bt-grid1{grid-template-columns:minmax(0,1fr);gap:8px;display:grid}.bambu-tab .bt-grid2{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;display:grid}.bambu-tab .bt-actionbar{border-top:1px solid var(--bt-bg);gap:8px;padding-top:8px;display:flex}.bambu-tab .bt-bar-main{flex:1}.bambu-tab .bt-log{white-space:pre-wrap;max-height:200px;margin:4px 0 0;font-size:12px;overflow:auto}", si = {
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
	spark: "<path d='M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6'/>"
};
Object.keys(si);
var ci = Object.entries(si).map(([e, t]) => {
	let n = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'>${t}</svg>`, r = `url("data:image/svg+xml,${encodeURIComponent(n)}")`;
	return `.bambu-tab .bt-i-${e} { -webkit-mask: ${r} center / contain no-repeat; mask: ${r} center / contain no-repeat; }`;
}).join("\n"), li = [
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
	],
	[
		"--bt-field",
		["bg_color"],
		"#ffffff"
	]
];
function ui(e) {
	let t = {};
	for (let [n, r, i] of li) t[n] = r.map((t) => e?.[t]).find((e) => typeof e == "string" && e) || i;
	return t;
}
function di(e) {
	return e?.colorScheme === "dark" ? "dark" : "light";
}
function fi(e, t = globalThis.Telegram?.WebApp) {
	let n = () => {
		for (let [n, r] of Object.entries(ui(t?.themeParams))) e.style.setProperty(n, r);
		e.style.setProperty("color-scheme", di(t));
	};
	return n(), t?.onEvent?.("themeChanged", n), () => t?.offEvent?.("themeChanged", n);
}
// src/main.jsx
var pi = () => import("./legacy-print.js");
function mi(e, t) {
	let n = e.ownerDocument || globalThis.document, r = n.createElement("div");
	r.className = "bambu-tab";
	let i = n.createElement("style");
	i.textContent = `${oi}
${ci}`;
	let a = n.createElement("div");
	r.append(i, a), e.append(r), fi(r), de(/* @__PURE__ */ q(ii, {
		host: t,
		api: _e(t),
		loadLegacy: pi
	}), a);
}
export { mi as mount };
