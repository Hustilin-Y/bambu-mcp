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
function ee(e) {
	if (e.__P && e.__d) {
		var n = e.__v, r = n.__e, i = [], a = [], o = v({}, n);
		o.__v = n.__v + 1, t.vnode && t.vnode(o), P(e.__P, o, n, e.__n, e.__P.namespaceURI, 32 & n.__u ? [r] : null, i, r ?? w(n), !!(32 & n.__u), a), o.__v = n.__v, o.__.__k[o.__i] = o, re(i, o, a), n.__e = n.__ = null, o.__e != r && T(o);
	}
}
function T(e) {
	if ((e = e.__) != null && e.__c != null) return e.__e = e.__c.base = null, e.__k.some(function(t) {
		if (t != null && t.__e != null) return e.__e = e.__c.base = t.__e;
	}), T(e);
}
function E(e) {
	(!e.__d && (e.__d = !0) && r.push(e) && !D.__r++ || i != t.debounceRendering) && ((i = t.debounceRendering) || a)(D);
}
function D() {
	try {
		for (var e, t = 1; r.length;) r.length > t && r.sort(o), e = r.shift(), t = r.length, ee(e);
	} finally {
		r.length = D.__r = 0;
	}
}
function te(e, t, n, r, i, a, o, s, c, l, u) {
	var d, f, p, g, _, v, y = r && r.__k || h, b = t.length;
	for (c = O(n, t, y, c, b), d = 0; d < b; d++) (p = n.__k[d]) != null && (f = p.__i != -1 && y[p.__i] || m, p.__i = d, v = P(e, p, f, i, a, o, s, c, l, u), g = p.__e, p.ref && f.ref != p.ref && (f.ref && F(f.ref, null, p), u.push(p.ref, p.__c || g, p)), _ == null && g != null && (_ = g), 4 & p.__u ? (c = k(p, c, e), f.__e && (f.__e = null)) : typeof p.type == "function" && v !== void 0 ? c = v : g && (c = g.nextSibling), p.__u &= -7);
	return n.__e = _, c;
}
function O(e, t, n, r, i) {
	var a, o, s, c, l, u = n.length, d = u, f = 0;
	for (e.__k = Array(i), a = 0; a < i; a++) (o = t[a]) != null && typeof o != "boolean" && typeof o != "function" ? (typeof o == "string" || typeof o == "number" || typeof o == "bigint" || o.constructor == String ? o = e.__k[a] = x(null, o, null, null, null) : _(o) ? o = e.__k[a] = x(S, { children: o }, null, null, null) : o.constructor === void 0 && o.__b > 0 ? o = e.__k[a] = x(o.type, o.props, o.key, o.ref ? o.ref : null, o.__v) : e.__k[a] = o, c = a + f, o.__ = e, o.__b = e.__b + 1, s = null, (l = o.__i = A(o, n, c, d)) != -1 && (d--, (s = n[l]) && (s.__u |= 2)), s == null || s.__v == null ? (l == -1 && (i > u ? f-- : i < u && f++), typeof o.type != "function" && (o.__u |= 4)) : l != c && (l == c - 1 ? f-- : l == c + 1 ? f++ : (l > c ? f-- : f++, o.__u |= 4))) : e.__k[a] = null;
	if (d) for (a = 0; a < u; a++) (s = n[a]) != null && !(2 & s.__u) && (s.__e == r && (r = w(s)), oe(s, s));
	return r;
}
function k(e, t, n) {
	var r, i;
	if (typeof e.type == "function") {
		for (r = e.__k, i = 0; r && i < r.length; i++) r[i] && (r[i].__ = e, t = k(r[i], t, n));
		return t;
	}
	e.__e != t && (t && e.type && !t.parentNode && (t = w(e)), t = n.insertBefore(e.__e, t || null));
	do
		t &&= t.nextSibling;
	while (t != null && t.nodeType == 8);
	return t;
}
function A(e, t, n, r) {
	var i, a, o, s = e.key, c = e.type, l = t[n], u = l != null && !(2 & l.__u);
	if (l === null && s == null || u && s == l.key && c == l.type) return n;
	if (r > +!!u) {
		for (i = n - 1, a = n + 1; i >= 0 || a < t.length;) if ((l = t[o = i >= 0 ? i-- : a++]) != null && !(2 & l.__u) && s == l.key && c == l.type) return o;
	}
	return -1;
}
function j(e, t, n) {
	t[0] == "-" ? e.setProperty(t, n ?? "") : e[t] = n == null ? "" : typeof n != "number" || g.test(t) ? n : n + "px";
}
function M(e, t, n, r, i) {
	var a, o;
	n: if (t == "style") {
		if (typeof n == "string") e.style.cssText = n;
		else {
			if (typeof r == "string" && (e.style.cssText = r = ""), r) for (t in r) n && t in n || j(e.style, t, "");
			if (n) for (t in n) r && n[t] == r[t] || j(e.style, t, n[t]);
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
function N(e) {
	return function(n) {
		if (this.l) {
			var r = this.l[n.type + e];
			if (n[c] == null) n[c] = d++;
			else if (n[c] < r[l]) return;
			return r(t.event ? t.event(n) : n);
		}
	};
}
function P(e, n, r, i, a, o, s, c, l, u) {
	var d, f, p, m, g, b, x, ee, T, E, D, O, k, A, j, M, N = n.type;
	if (n.constructor !== void 0) return null;
	128 & r.__u && (l = !!(32 & r.__u), o = [c = n.__e = r.__e]), (d = t.__b) && d(n);
	n: if (typeof N == "function") {
		f = s.length;
		try {
			if (T = n.props, E = N.prototype && N.prototype.render, D = (d = N.contextType) && i[d.__c], O = d ? D ? D.props.value : d.__ : i, r.__c ? ee = (p = n.__c = r.__c).__ = p.__E : (E ? n.__c = p = new N(T, O) : (n.__c = p = new C(T, O), p.constructor = N, p.render = se), D && D.sub(p), p.state || (p.state = {}), p.__n = i, m = p.__d = !0, p.__h = [], p._sb = []), E && p.__s == null && (p.__s = p.state), E && N.getDerivedStateFromProps != null && (p.__s == p.state && (p.__s = v({}, p.__s)), v(p.__s, N.getDerivedStateFromProps(T, p.__s))), g = p.props, b = p.state, p.__v = n, m) E && N.getDerivedStateFromProps == null && p.componentWillMount != null && p.componentWillMount(), E && p.componentDidMount != null && p.__h.push(p.componentDidMount);
			else {
				if (E && N.getDerivedStateFromProps == null && T !== g && p.componentWillReceiveProps != null && p.componentWillReceiveProps(T, O), n.__v == r.__v || !p.__e && p.shouldComponentUpdate != null && !1 === p.shouldComponentUpdate(T, p.__s, O)) {
					n.__v != r.__v && (p.props = T, p.state = p.__s, p.__d = !1), n.__e = r.__e, n.__k = r.__k, n.__k.some(function(e) {
						e && (e.__ = n);
					}), h.push.apply(p.__h, p._sb), p._sb = [], p.__h.length && s.push(p), c = w(r);
					break n;
				}
				p.componentWillUpdate != null && p.componentWillUpdate(T, p.__s, O), E && p.componentDidUpdate != null && p.__h.push(function() {
					p.componentDidUpdate(g, b, x);
				});
			}
			if (p.context = O, p.props = T, p.__P = e, p.__e = !1, k = t.__r, A = 0, E) p.state = p.__s, p.__d = !1, k && k(n), d = p.render(p.props, p.state, p.context), h.push.apply(p.__h, p._sb), p._sb = [];
			else do
				p.__d = !1, k && k(n), d = p.render(p.props, p.state, p.context), p.state = p.__s;
			while (p.__d && ++A < 25);
			p.state = p.__s, p.getChildContext != null && (i = v(v({}, i), p.getChildContext())), E && !m && p.getSnapshotBeforeUpdate != null && (x = p.getSnapshotBeforeUpdate(g, b)), j = d != null && d.type === S && d.key == null ? ie(d.props.children) : d, c = te(e, _(j) ? j : [j], n, r, i, a, o, s, c, l, u), p.base = n.__e, n.__u &= -161, p.__h.length && s.push(p), ee && (p.__E = p.__ = null);
		} catch (e) {
			if (s.length = f, n.__v = null, l || o != null) {
				if (e.then) {
					for (n.__u |= l ? 160 : 128; c && c.nodeType == 8 && c.nextSibling;) c = c.nextSibling;
					o != null && (o[o.indexOf(c)] = null), n.__e = c;
				} else if (o != null) for (M = o.length; M--;) y(o[M]);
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
	for (var i = 0; i < r.length; i++) F(r[i], r[++i], r[++i]);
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
		for (d in x) g = x[d], d == "dangerouslySetInnerHTML" ? p = g : d == "children" || d in S || d == "value" && "defaultValue" in S || d == "checked" && "defaultChecked" in S || M(n, d, null, g, o);
		for (d in S) g = S[d], d == "children" ? h = g : d == "dangerouslySetInnerHTML" ? f = g : d == "value" ? v = g : d == "checked" ? b = g : l && typeof g != "function" || x[d] === g || M(n, d, g, x[d], o);
		if (f) l || p && (f.__html == p.__html || f.__html == n.innerHTML) || (n.innerHTML = f.__html), r.__k = [];
		else if (p && (n.innerHTML = ""), te(r.type == "template" ? n.content : n, _(h) ? h : [h], r, i, a, C == "foreignObject" ? "http://www.w3.org/1999/xhtml" : o, s, c, s ? s[0] : i.__k && w(i, 0), l, u), s != null) for (d = s.length; d--;) y(s[d]);
		l && C != "textarea" || (d = "value", C == "progress" && v == null ? n.removeAttribute("value") : v != null && (v !== n[d] || C == "progress" && !v || C == "option" && v != x[d]) && M(n, d, v, x[d], o), d = "checked", b != null && b != n[d] && M(n, d, b, x[d], o));
	}
	return n;
}
function F(e, n, r) {
	try {
		if (typeof e == "function") {
			var i = typeof e.__u == "function";
			i && e.__u(), i && n == null || (e.__u = e(n));
		} else e.current = n;
	} catch (e) {
		t.__e(e, r);
	}
}
function oe(e, n, r) {
	var i, a;
	if (t.unmount && t.unmount(e), (i = e.ref) && (i.current && i.current != e.__e || F(i, null, n)), (i = e.__c) != null) {
		if (i.componentWillUnmount) try {
			i.componentWillUnmount();
		} catch (e) {
			t.__e(e, n);
		}
		i.base = i.__P = i.__n = null;
	}
	if (i = e.__k) for (a = 0; a < i.length; a++) i[a] && oe(i[a], n, r || typeof e.type != "function");
	r || y(e.__e), e.__c = e.__ = e.__e = void 0;
}
function se(e, t, n) {
	return this.constructor(e, n);
}
function ce(n, r, i) {
	var a, o, s, c;
	r == document && (r = document.documentElement), t.__ && t.__(n, r), o = (a = typeof i == "function") ? null : i && i.__k || r.__k, s = [], c = [], P(r, n = (!a && i || r).__k = b(S, null, [n]), o || m, m, r.namespaceURI, !a && i ? [i] : o ? null : r.firstChild ? e.call(r.childNodes) : null, s, !a && i ? i : o ? o.__e : r.firstChild, a, c), re(s, n, c), n.props.children = null;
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
	typeof e == "function" && (e = e(v({}, n), this.props)), e && v(n, e), e != null && this.__v && (t && this._sb.push(t), E(this));
}, C.prototype.forceUpdate = function(e) {
	this.__v && (this.__e = !0, e && this.__h.push(e), E(this));
}, C.prototype.render = S, r = [], a = typeof Promise == "function" ? Promise.prototype.then.bind(Promise.resolve()) : setTimeout, o = function(e, t) {
	return e.__v.__b - t.__v.__b;
}, D.__r = 0, s = Math.random().toString(8), c = "__d" + s, l = "__a" + s, u = /(PointerCapture)$|Capture$/i, d = 0, f = N(!1), p = N(!0);
// src/api.js
var le = {
	"too many requests": "Слишком много запросов сразу. Повтори через пару секунд.",
	"answer too large": "Ответ слишком большой для вкладки.",
	"answer not JSON": "Ответ не прочитался.",
	"nothing came back": "Ответа нет.",
	"that add-in can't do it now": "Дополнение сейчас не может это сделать."
};
function I(e) {
	let t = String(e ?? ""), n = /^the relay answered (\d+)$/.exec(t);
	return n ? `Релей ответил ${n[1]}.` : Object.hasOwn(le, t) ? le[t] : t;
}
var ue = (e) => `Не отправилось: ${I(e?.message || e)}`, de = (e) => e?.error ? {
	...e,
	error: I(e.error)
} : e;
function fe(e) {
	let t = /* @__PURE__ */ new Set(), n = !1, r = null;
	async function i(t, n = {}) {
		return de(await e.request(t, n));
	}
	async function a(t, n = {}) {
		let r = { name: t };
		for (let [e, t] of Object.entries(n)) t != null && (r[e] = typeof t == "boolean" ? t : String(t));
		let i;
		try {
			i = await e.request("view", r);
		} catch (e) {
			throw ue(e);
		}
		if (i?.error) throw I(i.error);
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
var L, R, pe, me, z = 0, he = [], B = t, ge = B.__b, _e = B.__r, ve = B.diffed, ye = B.__c, be = B.unmount, xe = B.__;
function V(e, t) {
	B.__h && B.__h(R, e, z || t), z = 0;
	var n = R.__H || (R.__H = {
		__: [],
		__h: []
	});
	return e >= n.__.length && n.__.push({}), n.__[e];
}
function H(e) {
	return z = 1, Se(Oe, e);
}
function Se(e, t, n) {
	var r = V(L++, 2);
	if (r.t = e, !r.__c && (r.__ = [n ? n(t) : Oe(void 0, t), function(e) {
		var t = r.__N ? r.__N[0] : r.__[0], n = r.t(t, e);
		t !== n && (r.__N = [n, r.__[1]], r.__c.setState({}));
	}], r.__c = R, !R.__f)) {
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
		R.__f = !0;
		var a = R.shouldComponentUpdate, o = R.componentWillUpdate;
		R.componentWillUpdate = function(e, t, n) {
			if (this.__e) {
				var r = a;
				a = void 0, i(e, t, n), a = r;
			}
			o && o.call(this, e, t, n);
		}, R.shouldComponentUpdate = i;
	}
	return r.__N || r.__;
}
function U(e, t) {
	var n = V(L++, 3);
	!B.__s && De(n.__H, t) && (n.__ = e, n.u = t, R.__H.__h.push(n));
}
function W(e) {
	return z = 5, Ce(function() {
		return { current: e };
	}, []);
}
function Ce(e, t) {
	var n = V(L++, 7);
	return De(n.__H, t) && (n.__ = e(), n.__H = t, n.__h = e), n.__;
}
function we() {
	for (var e; e = he.shift();) {
		var t = e.__H;
		if (e.__P && t) try {
			t.__h.some(G), t.__h.some(K), t.__h = [];
		} catch (n) {
			t.__h = [], B.__e(n, e.__v);
		}
	}
}
B.__b = function(e) {
	R = null, ge && ge(e);
}, B.__ = function(e, t) {
	e && t.__k && t.__k.__m && (e.__m = t.__k.__m), xe && xe(e, t);
}, B.__r = function(e) {
	_e && _e(e), L = 0;
	var t = (R = e.__c).__H;
	t && (pe === R ? (t.__h = [], R.__h = [], t.__.some(function(e) {
		e.__N && (e.__ = e.__N), e.u = e.__N = void 0;
	})) : (t.__h.some(G), t.__h.some(K), t.__h = [], L = 0)), pe = R;
}, B.diffed = function(e) {
	ve && ve(e);
	var t = e.__c;
	t && t.__H && (t.__H.__h.length && (he.push(t) !== 1 && me === B.requestAnimationFrame || ((me = B.requestAnimationFrame) || Ee)(we)), t.__H.__.some(function(e) {
		e.u &&= (e.__H = e.u, void 0);
	})), pe = R = null;
}, B.__c = function(e, t) {
	t.some(function(e) {
		try {
			e.__h.some(G), e.__h = e.__h.filter(function(e) {
				return !e.__ || K(e);
			});
		} catch (n) {
			t.some(function(e) {
				e.__h &&= [];
			}), t = [], B.__e(n, e.__v);
		}
	}), ye && ye(e, t);
}, B.unmount = function(e) {
	be && be(e);
	var t, n = e.__c;
	n && n.__H && (n.__H.__.some(function(e) {
		try {
			G(e);
		} catch (e) {
			t = e;
		}
	}), n.__H = void 0, t && B.__e(t, n.__v));
};
var Te = typeof requestAnimationFrame == "function";
function Ee(e) {
	var t, n = function() {
		clearTimeout(r), Te && cancelAnimationFrame(t), setTimeout(e);
	}, r = setTimeout(n, 35);
	Te && (t = requestAnimationFrame(n));
}
function G(e) {
	var t = R, n = e.__c;
	typeof n == "function" && (e.__c = void 0, n()), R = t;
}
function K(e) {
	var t = R;
	e.__c = e.__(), R = t;
}
function De(e, t) {
	return !e || e.length !== t.length || t.some(function(t, n) {
		return t !== e[n];
	});
}
function Oe(e, t) {
	return typeof t == "function" ? t(e) : t;
}
// src/segment.js
var ke = [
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
], Ae = "bambu-tab.segment", je = "printer";
function Me(e) {
	return ke.some((t) => t.id === e) ? e : je;
}
function Ne(e = globalThis.localStorage) {
	try {
		return Me(e?.getItem(Ae));
	} catch {
		return je;
	}
}
function Pe(e, t = globalThis.localStorage) {
	try {
		t?.setItem(Ae, e);
	} catch {}
}
// src/status.js
var Fe = {
	IDLE: "Свободен",
	RUNNING: "Печатает",
	PAUSE: "На паузе",
	PREPARE: "Готовится",
	FINISH: "Готово",
	FAILED: "Ошибка",
	UNKNOWN: "Нет данных"
};
function Ie(e) {
	let t = e?.down || null;
	if (!e?.snapshot) return {
		label: "Загрузка…",
		down: t
	};
	let n = e.snapshot.status?.gcode_state || "UNKNOWN";
	return {
		label: Fe[n] || n,
		down: t
	};
}
// src/ui/cls.js
var q = (...e) => e.filter(Boolean).join(" "), Le = 0;
Array.isArray;
function J(e, n, r, i, a, o) {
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
		__v: --Le,
		__i: -1,
		__u: 0,
		__source: a,
		__self: o
	};
	if (typeof e == "function" && (s = e.defaultProps)) for (c in s) l[c] === void 0 && (l[c] = s[c]);
	return t.vnode && t.vnode(u), u;
}
// src/ui/Button.jsx
function Y({ kind: e = "primary", class: t, children: n, ...r }) {
	return /* @__PURE__ */ J("button", {
		type: "button",
		class: q("bt-button", `bt-button-${e}`, t),
		...r,
		children: n
	});
}
// src/ui/Card.jsx
function X({ class: e, children: t, ...n }) {
	return /* @__PURE__ */ J("div", {
		class: q("bt-card", e),
		...n,
		children: t
	});
}
// src/stock/stock.js
var Re = [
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
], ze = " ", Be = /^#[0-9a-fA-F]{6}$/, Ve = "Нет тары: укажи линейку или взвесь пустую катушку", He = (e) => `${Math.round(Number(e) || 0)}`, Ue = (e) => Array.isArray(e.slots) ? e.slots : e.slot == null ? [] : [e.slot], We = (e) => e === 0 ? "с внешней катушки" : `из слота ${e}`;
function Ge(e) {
	let t = Ue(e);
	return {
		id: e.id,
		number: `№${e.id}`,
		label: e.label || e.material || "",
		brand: e.brand || "",
		colorName: e.color_name || "",
		color: Be.test(e.color_hex || "") ? e.color_hex : null,
		active: e.active !== !1,
		title: [e.label || e.material, e.color_name].filter(Boolean).join(" "),
		left: `${He(e.remaining_g)} из ${He(e.net_g)}${ze}г`,
		pct: e.net_g > 0 ? Math.max(0, Math.min(100, Math.round(100 * e.remaining_g / e.net_g))) : 0,
		slotNumber: e.slot ?? null,
		slot: t.length ? t.map((e) => e === 0 ? "Внешняя" : `Слот ${e}`).join(", ") : "на складе",
		raw: e
	};
}
function Ke(e, t = "", n = "", { retired: r = !1 } = {}) {
	let i = String(t || "").trim().toLowerCase().replace(/^№/, "");
	return (e || []).map(Ge).filter((e) => (e.active || r) && (!n || e.label === n) && (!i || String(e.id) === i || [
		e.brand,
		e.colorName,
		e.label,
		e.title
	].some((e) => e.toLowerCase().includes(i)))).sort((e, t) => (e.slotNumber == null) - (t.slotNumber == null) || (e.slotNumber ?? 0) - (t.slotNumber ?? 0) || t.id - e.id);
}
function qe(e) {
	return [...new Set((e || []).map(Ge).filter((e) => e.active && e.label).map((e) => e.label))].sort();
}
function Je(e) {
	return (e?.spools || []).filter((e) => e.key).sort((e, t) => t.id - e.id)[0]?.key || e?.materials?.[0]?.key || "";
}
function Ye(e, t) {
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
function Z(e) {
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
function Xe(e) {
	return {
		...e,
		remaining_g: e.net_g
	};
}
function Ze(e, t) {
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
	let r = Z(t), i = { id: String(t.id) };
	for (let [e, t] of Object.entries(n)) t != null && String(t) !== String(r[e] ?? "") && (i[e] = String(t));
	return i;
}
function Qe(e) {
	return e?.tare_g == null ? {
		line: Ve,
		disabled: !0
	} : {
		line: "",
		disabled: !1
	};
}
function $e(e) {
	let t = e?.data?.weigh;
	if (!t) return null;
	let n = `Осталось ${He((e.data.spool || t.spool || {}).remaining_g)}${ze}г`;
	return {
		line: t.warn && t.note ? `${n}. ${t.note}` : n,
		warn: !!t.warn
	};
}
function et(e, t) {
	let n = e?.data?.weigh;
	return n ? {
		...t,
		...n.spool || {},
		...e.data.spool || {}
	} : null;
}
function tt(e) {
	let t = Number(String(e ?? "").trim().replace(",", "."));
	return String(e ?? "").trim() && t > 0 ? t : null;
}
function nt(e) {
	let t = Ue(e);
	return t.length ? `Убрать №${e.id}? Она уйдёт ${t.map(We).join(" и ")}` : "Точно убрать?";
}
function rt(e) {
	let t = /№(\d+) добавлена/.exec(e || "");
	return t ? Number(t[1]) : null;
}
function it(e) {
	return e ? { all: !0 } : {};
}
// src/stock/Form.jsx
function Q({ title: e, children: t }) {
	return /* @__PURE__ */ J("div", {
		class: "bt-group",
		role: "group",
		"aria-label": e,
		children: [/* @__PURE__ */ J("span", {
			class: "bt-field-label",
			children: e
		}), t]
	});
}
function $({ draft: e, name: t, set: n, ...r }) {
	return /* @__PURE__ */ J("input", {
		class: "bt-input",
		value: e[t] ?? "",
		onInput: (e) => n({ [t]: e.currentTarget.value }),
		...r
	});
}
function at({ draft: e, set: t, materials: n, existing: r, symbol: i, onMaterial: a }) {
	let o = (e.color_hex || "").toUpperCase();
	return /* @__PURE__ */ J(S, { children: [
		/* @__PURE__ */ J(Q, {
			title: "Материал",
			children: /* @__PURE__ */ J("select", {
				class: "bt-input",
				"aria-label": "Материал",
				value: e.material,
				onChange: (e) => a ? a(e.currentTarget.value) : t({ material: e.currentTarget.value }),
				children: [r && !e.material ? /* @__PURE__ */ J("option", {
					value: "",
					children: "без пресета"
				}) : null, (n || []).map((e) => /* @__PURE__ */ J("option", {
					value: e.key,
					children: e.label
				}, e.key))]
			})
		}),
		/* @__PURE__ */ J(Q, {
			title: "Цвет",
			children: [/* @__PURE__ */ J("div", {
				class: "bt-palette",
				children: Re.map((e) => /* @__PURE__ */ J("button", {
					type: "button",
					class: q("bt-pick", o === e.hex && "bt-pick-on"),
					style: { background: e.hex },
					"aria-label": e.name,
					title: e.name,
					"aria-pressed": String(o === e.hex),
					onClick: () => t({
						color_hex: e.hex,
						color_name: e.name
					})
				}, e.hex))
			}), /* @__PURE__ */ J("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ J("input", {
					type: "color",
					class: "bt-color",
					"aria-label": "Свой цвет",
					value: (e.color_hex || "#FFFFFF").toLowerCase(),
					onInput: (e) => t({ color_hex: e.currentTarget.value.toUpperCase() })
				}), /* @__PURE__ */ J($, {
					draft: e,
					name: "color_name",
					set: t,
					placeholder: "Название цвета",
					maxLength: 40,
					"aria-label": "Название цвета"
				})]
			})]
		}),
		/* @__PURE__ */ J(Q, {
			title: "Бренд",
			children: /* @__PURE__ */ J($, {
				draft: e,
				name: "brand",
				set: t,
				placeholder: "Бренд",
				maxLength: 40,
				"aria-label": "Бренд"
			})
		}),
		r ? /* @__PURE__ */ J(Q, {
			title: "Осталось, г",
			children: /* @__PURE__ */ J("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ J($, {
					draft: e,
					name: "remaining_g",
					set: t,
					inputMode: "numeric",
					"aria-label": "Осталось, г"
				}), /* @__PURE__ */ J("button", {
					type: "button",
					class: "bt-button bt-button-plain",
					onClick: () => t(Xe(e)),
					children: "Полная катушка"
				})]
			})
		}) : null,
		/* @__PURE__ */ J(Q, {
			title: `Цена${i ? `, ${i}` : ""}`,
			children: /* @__PURE__ */ J($, {
				draft: e,
				name: "price",
				set: t,
				inputMode: "decimal",
				placeholder: "0",
				"aria-label": "Цена"
			})
		}),
		/* @__PURE__ */ J(Q, {
			title: "Вес нетто, г",
			children: /* @__PURE__ */ J($, {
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
// src/stock/Card.jsx
var ot = 4e3;
function st({ spool: e, run: t, onWeighed: n }) {
	let [r, i] = H(""), [a, o] = H(null), [s, c] = H(!1), l = Qe(e);
	async function u() {
		if (s) return;
		let i = tt(r);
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
		let l = $e(a);
		l ? (o(l), n(et(a, e))) : a?.error && o({
			line: a.error,
			warn: !0
		});
	}
	let d = a || l;
	return /* @__PURE__ */ J("div", {
		class: "bt-group",
		role: "group",
		"aria-label": "Вес с катушкой, г",
		children: [
			/* @__PURE__ */ J("span", {
				class: "bt-field-label",
				children: "Вес с катушкой, г"
			}),
			/* @__PURE__ */ J("div", {
				class: "bt-line",
				children: [/* @__PURE__ */ J("input", {
					class: "bt-input",
					inputMode: "decimal",
					placeholder: "0",
					"aria-label": "Вес с катушкой, г",
					value: r,
					disabled: l.disabled,
					onInput: (e) => i(e.currentTarget.value)
				}), /* @__PURE__ */ J(Y, {
					kind: "plain",
					disabled: l.disabled || s,
					onClick: u,
					children: "Взвесить"
				})]
			}),
			d.line ? /* @__PURE__ */ J("p", {
				class: q("bt-note", d.warn && "bt-note-warn"),
				children: d.line
			}) : null
		]
	});
}
function ct({ spool: e, inv: t, symbol: n, run: r, onDone: i }) {
	let [a, o] = H(() => Z(e)), [s, c] = H(e), [l, u] = H(!1), [d, f] = H(!1), p = (e) => o((t) => ({
		...t,
		...e
	}));
	U(() => {
		if (!l) return;
		let e = setTimeout(() => u(!1), ot);
		return () => clearTimeout(e);
	}, [l]);
	async function m(e) {
		if (d) return;
		f(!0);
		let t;
		try {
			t = await r("spool", e);
		} finally {
			f(!1);
		}
		t?.text && !t.error && i();
	}
	function h() {
		let e = Ze(a, s);
		return Object.keys(e).length === 1 ? i() : m(e);
	}
	function g() {
		return l ? (u(!1), m({
			id: String(e.id),
			active: "0"
		})) : u(!0);
	}
	let _ = e.active !== !1;
	return /* @__PURE__ */ J(X, {
		class: "bt-stock",
		children: [
			/* @__PURE__ */ J("div", {
				class: "bt-title",
				children: ["Катушка №", e.id]
			}),
			_ ? /* @__PURE__ */ J(st, {
				spool: e,
				run: r,
				onWeighed: (e) => {
					c(e), p({ remaining_g: Z(e).remaining_g });
				}
			}) : null,
			/* @__PURE__ */ J(at, {
				draft: a,
				set: p,
				materials: t?.materials,
				existing: !0,
				symbol: n
			}),
			/* @__PURE__ */ J("div", {
				class: "bt-actions",
				children: [/* @__PURE__ */ J(Y, {
					disabled: d,
					onClick: h,
					children: "Сохранить"
				}), _ ? /* @__PURE__ */ J(Y, {
					kind: "danger",
					disabled: d,
					onClick: g,
					children: l ? nt(e) : "Убрать со склада"
				}) : /* @__PURE__ */ J(Y, {
					kind: "plain",
					disabled: d,
					onClick: () => m({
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
function lt({ on: e = !1, class: t, children: n, ...r }) {
	return /* @__PURE__ */ J("button", {
		type: "button",
		class: q("bt-chip", e && "bt-chip-on", t),
		"aria-pressed": String(e),
		...r,
		children: n
	});
}
// src/stock/List.jsx
function ut({ row: e, onOpen: t }) {
	return /* @__PURE__ */ J("button", {
		type: "button",
		class: q("bt-row", !e.active && "bt-row-retired"),
		onClick: () => t(e.id),
		children: [/* @__PURE__ */ J("span", {
			class: "bt-swatch",
			style: e.color ? { background: e.color } : null
		}), /* @__PURE__ */ J("span", {
			class: "bt-row-text",
			children: [
				/* @__PURE__ */ J("span", { children: [
					/* @__PURE__ */ J("b", { children: e.number }),
					" ",
					e.title,
					e.brand ? /* @__PURE__ */ J("span", {
						class: "bt-sub",
						children: [" · ", e.brand]
					}) : null
				] }),
				/* @__PURE__ */ J("span", {
					class: "bt-bar",
					children: /* @__PURE__ */ J("span", {
						class: "bt-bar-fill",
						style: { width: `${e.pct}%` }
					})
				}),
				/* @__PURE__ */ J("span", {
					class: "bt-sub",
					children: [
						e.left,
						" · ",
						e.active ? e.slot : "убрана"
					]
				})
			]
		})]
	});
}
function dt({ inv: e, all: t, query: n, material: r, onQuery: i, onMaterial: a, onToggle: o, onOpen: s, onNew: c }) {
	let l = e?.spools || [], u = Ke(l, n, r, { retired: t }), d = qe(l);
	return /* @__PURE__ */ J(S, { children: [
		/* @__PURE__ */ J(Y, {
			onClick: c,
			children: "+ Новая катушка"
		}),
		/* @__PURE__ */ J("input", {
			type: "search",
			class: "bt-input",
			placeholder: "Поиск: №, бренд, цвет",
			"aria-label": "Поиск катушки",
			value: n,
			onInput: (e) => i(e.currentTarget.value)
		}),
		d.length > 1 ? /* @__PURE__ */ J("div", {
			class: "bt-chips",
			children: [/* @__PURE__ */ J(lt, {
				on: r === "",
				onClick: () => a(""),
				children: "Все"
			}), d.map((e) => /* @__PURE__ */ J(lt, {
				on: r === e,
				onClick: () => a(e),
				children: e
			}, e))]
		}) : null,
		u.length ? u.map((e) => /* @__PURE__ */ J(ut, {
			row: e,
			onOpen: s
		}, e.id)) : /* @__PURE__ */ J("p", {
			class: "bt-note",
			children: n || r ? "Ничего не нашлось." : "Катушек пока нет. Добавь первую."
		}),
		/* @__PURE__ */ J("button", {
			type: "button",
			class: "bt-link",
			onClick: o,
			children: t ? "Скрыть убранные" : "Показать убранные ▸"
		})
	] });
}
// src/stock/NewSpool.jsx
function ft({ inv: e, symbol: t, run: n, onDone: r }) {
	let [i, a] = H(() => Ye(e, Je(e))), [o, s] = H(null), [c, l] = H(!1), u = (e) => a((t) => ({
		...t,
		...e
	}));
	function d(t) {
		let n = Ye(e, t);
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
			e = await n("spool", Ze(i, null));
		} finally {
			l(!1);
		}
		if (!e?.text || e.error) return;
		let t = rt(e.text);
		t ? s(t) : r();
	}
	return o ? /* @__PURE__ */ J(X, {
		class: "bt-done",
		children: [
			/* @__PURE__ */ J("div", {
				class: "bt-number",
				children: ["№", o]
			}),
			/* @__PURE__ */ J("p", { children: [
				"Напиши №",
				o,
				" на катушке."
			] }),
			/* @__PURE__ */ J(Y, {
				onClick: r,
				children: "Готово"
			})
		]
	}) : /* @__PURE__ */ J(X, {
		class: "bt-stock",
		children: [
			/* @__PURE__ */ J("div", {
				class: "bt-title",
				children: "Новая катушка"
			}),
			/* @__PURE__ */ J(at, {
				draft: i,
				set: u,
				materials: e?.materials,
				symbol: t,
				onMaterial: d
			}),
			/* @__PURE__ */ J("div", {
				class: "bt-actions",
				children: /* @__PURE__ */ J(Y, {
					disabled: c,
					onClick: f,
					children: "Добавить"
				})
			})
		]
	});
}
// src/stock/Stock.jsx
function pt({ api: e, host: t, toast: n, symbol: r }) {
	let [i, a] = H(null), [o, s] = H(!1), [c, l] = H(null), [u, d] = H(""), [f, p] = H(""), [m, h] = H(null), g = W(0), _ = W(null);
	async function v(t) {
		let n = ++g.current;
		try {
			let r = await e.view("spools", it(t));
			if (n !== g.current) return;
			r && a(r), l(null);
		} catch (e) {
			n === g.current && l(String(e));
		}
	}
	U(() => {
		v(o);
	}, [o]);
	async function y(t, r) {
		let i;
		try {
			i = await e.request(t, r);
		} catch (e) {
			i = { error: `Не отправилось: ${I(e?.message || e)}` };
		}
		return i?.error ? n(i.error) : i?.text && n(i.text), i?.data?.spools ? (g.current++, a(i.data.spools), l(null)) : i?.text && !i.error && v(o), i;
	}
	let b = () => h(null), x = m !== null;
	U(() => {
		if (x && (_.current?.scrollIntoView?.({ block: "start" }), t?.back)) return t.back(b), () => t.back(null);
	}, [x]);
	let C;
	if (!i) C = c ? /* @__PURE__ */ J(S, { children: [/* @__PURE__ */ J("p", {
		class: "bt-error",
		children: c
	}), /* @__PURE__ */ J(Y, {
		kind: "plain",
		onClick: () => v(o),
		children: "Повторить"
	})] }) : /* @__PURE__ */ J("p", {
		class: "bt-stock-loading",
		children: "Загружаю склад…"
	});
	else if (m === "new") C = /* @__PURE__ */ J(ft, {
		inv: i,
		symbol: r,
		run: y,
		onDone: b
	});
	else if (x) {
		let e = (i.spools || []).find((e) => e.id === m);
		C = e ? /* @__PURE__ */ J(ct, {
			spool: e,
			inv: i,
			symbol: r,
			run: y,
			onDone: b
		}, e.id) : /* @__PURE__ */ J("p", {
			class: "bt-note",
			children: "Катушки больше нет в списке."
		});
	} else C = /* @__PURE__ */ J(dt, {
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
	return /* @__PURE__ */ J("div", {
		class: "bt-stock",
		ref: _,
		children: [
			x && !t?.back ? /* @__PURE__ */ J("button", {
				type: "button",
				class: "bt-link",
				onClick: b,
				children: "‹ Назад"
			}) : null,
			i && c ? /* @__PURE__ */ J("p", {
				class: "bt-error",
				children: c
			}) : null,
			C
		]
	});
}
// src/ui/Segments.jsx
function mt({ items: e, value: t, onChange: n, label: r }) {
	return /* @__PURE__ */ J("div", {
		class: "bt-segs",
		role: "tablist",
		"aria-label": r,
		children: e.map((e) => /* @__PURE__ */ J("button", {
			type: "button",
			role: "tab",
			"aria-selected": String(e.id === t),
			class: q("bt-seg", e.id === t && "bt-seg-on"),
			onClick: () => n(e.id),
			children: e.label
		}, e.id))
	});
}
// src/ui/Toast.jsx
function ht({ text: e, onDone: t, ms: n = 2500 }) {
	return U(() => {
		if (!e) return;
		let r = setTimeout(() => t?.(), n);
		return () => clearTimeout(r);
	}, [e]), e ? /* @__PURE__ */ J("div", {
		class: "bt-toast",
		role: "status",
		children: e
	}) : null;
}
// src/shell.jsx
function gt({ host: e, api: t, loadLegacy: n }) {
	let [r, i] = H(Ne), [a, o] = H(null), [s, c] = H(""), [l, u] = H(null), d = W(null), f = W(null), p = W(r);
	function m(e) {
		p.current = e, i(e), Pe(e), h(e);
	}
	function h(e) {
		Promise.resolve(f.current?.show(e)).catch(() => {});
	}
	let g = (t) => e.toast ? e.toast(t) : c(t);
	U(() => t.onState(o), []), U(() => {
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
	let _ = Ie(a);
	return /* @__PURE__ */ J("div", {
		class: "bt-shell",
		children: [
			/* @__PURE__ */ J("header", {
				class: "bt-header",
				children: [/* @__PURE__ */ J("span", {
					class: "bt-state",
					children: ["Принтер: ", _.label]
				}), _.down ? /* @__PURE__ */ J("span", {
					class: "bt-down",
					children: _.down
				}) : null]
			}),
			/* @__PURE__ */ J(mt, {
				items: ke,
				value: r,
				onChange: m,
				label: "Разделы"
			}),
			l ? /* @__PURE__ */ J("p", {
				class: "bt-error",
				children: l
			}) : null,
			r === "spools" ? /* @__PURE__ */ J(pt, {
				api: t,
				host: e,
				toast: g,
				symbol: a?.snapshot?.currency?.symbol || ""
			}) : null,
			/* @__PURE__ */ J("div", {
				class: "bt-legacy",
				ref: d
			}),
			/* @__PURE__ */ J(ht, {
				text: s,
				onDone: () => c("")
			})
		]
	});
}
// src/styles.css?inline
var _t = ".bambu-tab{color:var(--bt-text)}.bambu-tab .bt-shell{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-header{flex-wrap:wrap;align-items:baseline;gap:4px 12px;padding:4px 2px 0;display:flex}.bambu-tab .bt-state{font-weight:600}.bambu-tab .bt-down{color:var(--bt-danger);font-size:13px}.bambu-tab .bt-error{color:var(--bt-danger);margin:0}.bambu-tab .bt-segs{background:var(--bt-card);border-radius:10px;grid-auto-columns:minmax(0,1fr);grid-auto-flow:column;gap:2px;padding:2px;display:grid}.bambu-tab .bt-seg,.bambu-tab .bt-chip,.bambu-tab .bt-button{appearance:none;box-sizing:border-box;min-height:44px;color:var(--bt-text);font:inherit;text-align:center;text-transform:none;letter-spacing:normal;box-shadow:none;cursor:pointer;background:0 0;border:1px solid #0000;border-radius:8px;margin:0;padding:0 14px}.bambu-tab .bt-seg-on{background:var(--bt-accent);color:var(--bt-accent-text);font-weight:600}.bambu-tab .bt-chip{border-color:var(--bt-hint);border-radius:18px;min-height:36px;padding:0 12px}.bambu-tab .bt-chip-on{background:var(--bt-accent);border-color:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button-primary{background:var(--bt-accent);color:var(--bt-accent-text)}.bambu-tab .bt-button-plain{border-color:var(--bt-accent);color:var(--bt-accent)}.bambu-tab .bt-button-danger{border-color:var(--bt-danger);color:var(--bt-danger)}.bambu-tab .bt-seg:disabled,.bambu-tab .bt-chip:disabled,.bambu-tab .bt-button:disabled{opacity:.5;cursor:default}.bambu-tab .bt-card{background:var(--bt-card);color:var(--bt-text);border-radius:12px;padding:12px}.bambu-tab .bt-field{flex-direction:column;gap:4px;display:flex}.bambu-tab .bt-field-label,.bambu-tab .bt-field-hint{color:var(--bt-hint);font-size:13px}.bambu-tab .bt-input{appearance:none;box-sizing:border-box;border:1px solid var(--bt-hint);background:var(--bt-bg);width:100%;min-height:44px;color:var(--bt-text);font:inherit;box-shadow:none;border-radius:8px;margin:0;padding:0 12px}.bambu-tab select.bt-input{appearance:auto}.bambu-tab .bt-input:focus{outline:2px solid var(--bt-accent);outline-offset:-1px}.bambu-tab .bt-sheet-back{z-index:20;background:#00000059;background:color-mix(in srgb, var(--bt-text) 35%, transparent);align-items:flex-end;display:flex;position:fixed;inset:0}.bambu-tab .bt-sheet{box-sizing:border-box;background:var(--bt-bg);width:100%;max-height:85vh;color:var(--bt-text);border-radius:16px 16px 0 0;padding:16px;overflow-y:auto}.bambu-tab .bt-sheet-title{margin-bottom:12px;font-weight:600}.bambu-tab .bt-toast{z-index:30;background:var(--bt-text);color:var(--bt-bg);text-align:center;border-radius:10px;padding:10px 14px;position:fixed;bottom:16px;left:16px;right:16px}.bambu-tab .bt-stock{flex-direction:column;gap:10px;display:flex}.bambu-tab .bt-stock-loading{color:var(--bt-hint);margin:0}.bambu-tab .bt-link{appearance:none;min-height:44px;color:var(--bt-accent);font:inherit;text-align:left;box-shadow:none;cursor:pointer;background:0 0;border:0;align-self:flex-start;margin:0;padding:0}.bambu-tab .bt-chips{flex-wrap:wrap;gap:6px;display:flex}.bambu-tab .bt-row{appearance:none;box-sizing:border-box;background:var(--bt-card);width:100%;min-height:44px;color:var(--bt-text);font:inherit;text-align:left;box-shadow:none;cursor:pointer;border:0;border-radius:12px;align-items:center;gap:10px;margin:0;padding:8px 10px;display:flex}.bambu-tab .bt-row-retired{opacity:.6}.bambu-tab .bt-row-text{overflow-wrap:anywhere;flex-direction:column;flex:1;gap:4px;min-width:0;display:flex}.bambu-tab .bt-sub{color:var(--bt-hint);font-size:.875em}.bambu-tab .bt-swatch{width:22px;height:22px;box-shadow:inset 0 0 0 1px var(--bt-hint);border-radius:50%;flex:none}.bambu-tab .bt-bar{background:var(--bt-bg);border-radius:3px;height:6px;overflow:hidden}.bambu-tab .bt-bar-fill{background:var(--bt-accent);height:100%;display:block}.bambu-tab .bt-title{font-weight:600}.bambu-tab .bt-group{flex-direction:column;gap:4px;display:flex}.bambu-tab .bt-line{align-items:center;gap:8px;display:flex}.bambu-tab .bt-line>.bt-input{flex:1;min-width:0}.bambu-tab .bt-line>.bt-button{flex:none}.bambu-tab .bt-palette{grid-template-columns:repeat(8,1fr);gap:6px;display:grid}.bambu-tab .bt-pick{appearance:none;min-height:44px;box-shadow:inset 0 0 0 1px var(--bt-hint);cursor:pointer;border:0;border-radius:10px;margin:0;padding:0}.bambu-tab .bt-pick-on{box-shadow:0 0 0 3px var(--bt-bg), 0 0 0 5px var(--bt-accent)}.bambu-tab .bt-color{appearance:none;box-sizing:border-box;border:1px solid var(--bt-hint);background:var(--bt-bg);border-radius:8px;flex:none;width:52px;min-height:44px;margin:0;padding:2px}.bambu-tab .bt-note{color:var(--bt-hint);margin:0}.bambu-tab .bt-note-warn{color:var(--bt-danger)}.bambu-tab .bt-actions{flex-wrap:wrap;gap:8px;display:flex}.bambu-tab .bt-done{text-align:center;flex-direction:column;align-items:center;gap:8px;display:flex}.bambu-tab .bt-done p{margin:0}.bambu-tab .bt-number{font-size:48px;font-weight:700}", vt = [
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
function yt(e) {
	let t = {};
	for (let [n, r, i] of vt) t[n] = r.map((t) => e?.[t]).find((e) => typeof e == "string" && e) || i;
	return t;
}
function bt(e, t = globalThis.Telegram?.WebApp) {
	let n = () => {
		for (let [n, r] of Object.entries(yt(t?.themeParams))) e.style.setProperty(n, r);
	};
	return n(), t?.onEvent?.("themeChanged", n), () => t?.offEvent?.("themeChanged", n);
}
// src/main.jsx
var xt = () => import("./legacy-print.js");
function St(e, t) {
	let n = e.ownerDocument || globalThis.document, r = n.createElement("div");
	r.className = "bambu-tab";
	let i = n.createElement("style");
	i.textContent = _t;
	let a = n.createElement("div");
	r.append(i, a), e.append(r), bt(r), ce(/* @__PURE__ */ J(gt, {
		host: t,
		api: fe(t),
		loadLegacy: xt
	}), a);
}
export { St as mount };
