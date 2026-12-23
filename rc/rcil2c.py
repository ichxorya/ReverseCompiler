"""rcil2c: IL0 of one function (rcil0.capture) -> flat C++ text that compiles back to the same IL0.

Every form below is the inverse of a front-end or reader rule, each confirmed with a compiled probe:
  - an expression temporary of IL0 has exactly one use, so a statement is a pure expression tree;
  - control flow is printed block by block with gotos: a branch whose inversion bit is clear is `if (<inverse>) {} else
    goto L;`, with the bit set `if (<relation>) goto L;` (parity of inversions, reader of the front end's stream);
  - operation 0x517 is a pair of parentheses around a float operation; a float operation nested in another one without
    0x517 came out of an inlined function: identity helper np();
  - an address sum `X + #c` whose result carries the flag 0x40000 is a member access whose base is not a plain variable
    (RdrOpField -> RdrSetUnionAccess); without the flag on a base the front end would fold, the base was a parameter of
    an inlined function (substituted afterwards): accessor helpers fa<c>() / fo<c>(); the flag on a plain variable is a
    member access through a reference to that variable: fr<c>();
  - a call through a slot loaded as signed is a virtual call, as unsigned a call through a function pointer;
  - the thread-local pattern [tls array + _tls_index * 8] + &x is a __declspec(thread) variable.
"""
import json, re, struct
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcil0

INV = {1: 2, 2: 1, 3: 6, 4: 5, 5: 4, 6: 3}
REL = rcil0.REL
BIN = rcil0.BINOP
LEVEL = {"*": 3, "/": 3, "%": 3, "+": 4, "-": 4, "<<": 5, ">>": 5, "&": 8, "^": 9, "|": 10}
S8, U8, S4, U4 = (1, 8), (2, 8), (1, 4), (2, 4)
TYPES = ("typedef signed char s1; typedef short s2; typedef int s4; typedef __int64 s8;\n"
         "typedef unsigned char u1; typedef unsigned short u2; typedef unsigned int u4; typedef unsigned __int64 u8;\n"
         "typedef float f4; typedef double f8; struct P_; typedef P_* P; typedef P_* __restrict PR; typedef char* PC;")
Z = "template<int N> struct Z { char p[N]; char f; }; template<> struct Z<0> { char f; };"
HELP = {"TG": "struct TG0 {}; struct TG1 { char b; TG1(bool x) : b(x) {} TG1(char x) : b(x) {} };",
        
    "Z": Z,
    "np4": "static __forceinline f4 np4(f4 x) { return x; }",
    "np8": "static __forceinline f8 np8(f8 x) { return x; }",
    "fa": "template<int N> static __forceinline s8 fa(s8 p) { return (s8)&((Z<N>*)p)->f; }",
    "fo": "template<int N> static __forceinline s8 fo(s8 p) { return p + N; }",
    "fr": "template<int N, class T> static __forceinline s8 fr(T& p) { return (s8)&((Z<N>*)p)->f; }",
    "mv": "template<class T> static __forceinline T mv(T x) { return x; }",
    "at": "template<class T> static __forceinline void at(T &) {}",
    "kk": "template<class T, __int64 N> static __forceinline T kk() { return (T)N; }",
    "cv": "template<class T, class S> static __forceinline T cv(S x) { return x; }",
    "sat": "template<int N> struct NA { char c[N]; static __forceinline void* operator new[](unsigned __int64 n) { return (void*)n; } };\n"
           "template<int N> static __forceinline u8 sat(u8 n) { return (u8)new NA<N>[n]; }",
    "VB": "template<int N> struct T_ {}; template<int N> struct VB : VB<N-1> { virtual void p(T_<N>*); }; template<> struct VB<0> {};",
}
ADDRNAME = re.compile(r"((?:FUN|DAT|PTR|LAB)_[0-9a-fA-F]{6,16})")
VCAST = {(13, 14): "_mm_castpd_si128", (12, 14): "_mm_castps_si128", (14, 12): "_mm_castsi128_ps", (12, 13): "_mm_castps_pd",
         (13, 12): "_mm_castpd_ps", (14, 13): "_mm_castsi128_pd"}
VTYPE = {"__m128": 12, "__m128d": 13, "__m128i": 14}
ALIGNED = {1: "void", 2: "s2", 4: "s4", 8: "s8", 16: "__m128"}
VARARG = ("printf", "sprintf", "_snprintf", "sprintf_s", "fprintf", "sscanf", "_snprintf_s")
FLAG = 0x40000
_INTR = None


def intrin(n):
    global _INTR
    if _INTR is None:
        _INTR = json.loads((ROOT / "data" / "intrin.json").read_text(encoding="utf-8"))
    return (_INTR.get(str(n)) or [None])[0]


def rty(r):
    return r["ty"] >> 12 & 0x1f, r["ty"] & 0xfff


class Unsupported(Exception):
    pass


class Again(Exception):
    """print once more, this parameter of an inlined function as a local"""


FORMS = ("", "loops", "flat")


def bare(t):
    """text without casts and parentheses"""
    return re.sub(r"\((?:s8|u8|P|PC)\)|[() ]", "", t)


class Printer:
    """form: how the flow is written. "" = blocks and loops as the setup phase had them (loop rotation undone, break
    blocks put back); "loops" = rotated loops stay as they are (test at the bottom only); "flat" = every jump as a goto
    in the order of the list.  After the optimizer the list no longer tells which of them gave it: all three are tried."""
    nobind, noearly, taken = set(), set(), set()

    def __init__(self, F, name="rt_fn", form=""):
        self.F, self.name, self.form_ = F, name, form
        self.S = rcil0.Stmts(F)
        self.syms = F["syms"]
        self.fdecl, self.gdecl, self.tdecl, self.vc = {}, {}, {}, {}
        self.cn, self.used, self.need, self.tls = {}, set(), set(), set(F.get("tls") or ())
        self.vec = self.intr = False
        self.collect()

    # ---- symbols
    def base(self, s):
        d = self.syms.get(s) or {}
        b = d.get("base") or s
        return b if b in self.syms else s

    def collect(self):
        """per object: member accesses, volatile accesses; names of parameters and locals"""
        self.acc, self.vol, self.plain = {}, {}, set()
        F = self.F
        for r in F["rows"]:
            if not r["fl"] & 1:
                continue
            ops = r.get("src", []) + r.get("dst", [])
            mem = any(o["k"] == 6 for o in ops)              # the volatile side of a 0x511 is its memory operand
            for o in ops:
                if o["k"] in (2, 3) and o.get("sym"):
                    b = self.base(o["sym"])
                    d = self.syms.get(o["sym"], {})
                    off = d.get("off", 0) if b != o["sym"] else 0
                    a = self.acc.setdefault(b, set())
                    if o["k"] == 2:
                        a.add((off, o["cls"], o["size"]))
                    elif b != o["sym"]:
                        a.add((off, d.get("cls", 6), d.get("tsize", 0)))
                    if r["op"] == 0x511 and o["k"] == 2 and not mem:
                        self.vol[b] = self.vol.get(b, 0) + 1
                    else:
                        self.plain.add(b)
                elif o["k"] in (5, 6) and o.get("msym"):
                    self.acc.setdefault(self.base(o["msym"]), set())
        self.formals = [self.base(o["sym"]) for o in F["formals"]]
        self.hidden = [b for b in self.acc if self.syms.get(b, {}).get("kind") == 5 and b not in self.formals]
        if self.hidden:                                      # the hidden pointer to a returned object
            m = None if F["name"].startswith("??") else re.match(r"^\?.*?@@([A-Z])", F["name"])
            free = m is None or m.group(1) in "YSCK"
            self.formals.insert(0 if free else 1, self.hidden[0])
        for b in self.formals:
            self.acc.setdefault(b, set())
        self.nm = {b: "a%d" % i for i, b in enumerate(self.formals)}
        self.locals = sorted((b for b in self.acc if self.syms.get(b, {}).get("kind") in (3, 4)),
                             key=lambda b: (self.syms[b]["kind"] == 3, self.syms[b].get("id", 0)))
        for i, b in enumerate(self.locals):
            self.nm[b] = ("t%d" if self.syms[b]["kind"] == 3 else "v%d") % (i + 1)

    def ptype(self, b):
        """P / PC (char*) for a parameter or local the front end declared as a pointer (symbol byte +0xb: 0x20, char 1):
        the alias analysis (EnumerateDefinitions, AllocateSymAliasInfoStructs) reads that bit"""
        d = self.syms.get(b, {})
        if d.get("kind") not in (3, 4, 5) or (d.get("cls"), d.get("tsize")) != S8 or not d.get("hex"):
            return None
        f = int(d["hex"][22:24], 16)
        return ("PC" if f & 1 else "P") if f & 0x20 else None

    def tn(self, T):
        c, n = T
        if c in ("P", "PC"):
            return c
        if c in (1, 2, 5) and n in (1, 2, 4, 8):
            return {1: "s", 2: "u", 5: "f"}[c] + str(n)
        if c == 8:
            return "void"
        if c in (12, 13, 14):
            self.vec = True
            return {12: "__m128", 13: "__m128d", 14: "__m128i"}[c]
        if c == 6 and n:
            u, k = ("s8", 8) if n % 8 == 0 else ("s4", 4) if n % 4 == 0 else ("s2", 2) if n % 2 == 0 else ("char", 1)
            self.tdecl["B%d" % n] = "struct B%d { %s q[%d]; };" % (n, u, n // k)
            return "B%d" % n
        raise Unsupported("type class %d size %d" % T)

    def cid(self, dec, pre):
        """an identifier for a decorated name (address names are kept)"""
        if dec not in self.cn:
            m = ADDRNAME.search(dec)
            nm = m.group(1) if m else None
            if nm is None or nm in self.used:
                q = re.match(r"^\??([A-Za-z_]\w*)", dec)
                nm = "%s%d_%s" % (pre, len(self.cn), (q.group(1) if q else "")[:24])
            self.used.add(nm)
            self.cn[dec] = nm
        return self.cn[dec]

    def layout(self, b, name):
        """declaration text (type before the name, suffix behind it) and the member path of every access"""
        d = self.syms[b]
        T = (d["cls"], d["tsize"])
        acc = sorted(self.acc.get(b, ()))
        if d["cls"] in (1, 2, 5, 12, 13, 14) and T[1] and all(off == 0 and n <= T[1] for off, c, n in acc):
            return self.ptype(b) or self.tn(T), "", {}
        n = d["tsize"]
        mem = [(o, c, z) for o, c, z in acc if not (o == 0 and c == 6 and z in (0, n))]
        if not mem:
            return (self.tn((6, n)), "", {}) if n else ("char", "[]", {})
        end, over = 0, False
        for o, c, z in mem:
            over = over or o < end
            end = max(end, o + max(z, 1))
        n = max(n, end)
        path, L = {}, []
        if not over:
            at = 0
            for o, c, z in mem:
                if o > at:
                    L.append("char p%d[%d];" % (at, o - at))
                L.append("%s o%d;" % (self.tn((c, z)) if z else "char", o))
                path[(o, c, z)] = ".o%d" % o
                at = o + max(z, 1)
            if n > at:
                L.append("char p%d[%d];" % (at, n - at))
            kw = "struct"
        else:
            for o, c, z in mem:
                f = "m%d_%d_%d" % (o, c, z)
                L.append("struct { %s%s f; } %s;" % ("char p[%d]; " % o if o else "", self.tn((c, z)) if z else "char", f))
                path[(o, c, z)] = ".%s.f" % f
            L.append("char all[%d];" % n)
            kw = "union"
        return "%s U_%s { %s }" % (kw, name, " ".join(L)), "", path

    def obj(self, b):
        """name of an object; globals are declared on first use"""
        if b in self.nm:
            return self.nm[b]
        d = self.syms.get(b)
        if d is None:
            raise Unsupported("unknown object")
        nm = self.nm[b] = self.cid(d.get("name") or "g?%x" % b, "g")
        ty, suf, path = self.layout(b, nm)
        if "{" in ty:
            self.tdecl["U_" + nm] = ty + ";"
            ty = "U_" + nm
        if self.vol.get(b) and b not in self.plain:
            ty = "volatile " + ty
        self.gdecl[nm] = 'extern "C" %s%s %s%s;' % ("__declspec(thread) " if b in self.tls else "", ty, nm, suf)
        self.paths[b], self.arr[b] = path, bool(suf)
        return nm

    # ---- expressions: (text, (class, size), precedence level); 1 postfix, 2 unary / cast, 3 * .. 10 |, 13 ?:
    def wrap(self, x, lim):
        """text usable as an operand that binds at least as tightly as `lim`"""
        t, T, p = x
        if p <= lim:
            return t
        if T[0] == 5:                                        # written parentheses would leave a 0x517
            self.need.add("np%d" % T[1])
            return "np%d(%s)" % (T[1], t)
        return "(%s)" % t

    def cast(self, x, want):
        t, have, p = x
        if want[0] in ("P", "PC"):
            return "(%s)%s" % (want[0], self.wrap(self.cast(x, S8), 2)), want, 2
        if (have[0], want[0]) in VCAST:
            return "%s(%s)" % (VCAST[(have[0], want[0])], t), want, 1
        if have == want or want[0] in (6, 8, 9, 12, 13, 14) or have[0] in (6, 12, 13, 14):
            return x
        return "(%s)%s" % (self.tn(want), self.wrap(x, 2)), want, 2

    def const(self, v, T):
        c, n = T
        if c == 2:
            v &= (1 << 8 * n) - 1
            return ("(%s)%d" % (self.tn(T), v), T, 2) if n < 4 else ("%d%s" % (v, "u" if n == 4 else "ui64"), T, 1)
        if n < 4:
            return "(%s)%d" % (self.tn(T), v), T, 2
        if n == 4:
            v &= 0xffffffff
            if v >= 1 << 31:
                v -= 1 << 32
            return ("%d" % v, T, 1) if v >= 0 else ("%d" % v, T, 2) if v > -(1 << 31) else ("(-2147483647 - 1)", T, 1)
        if v == -(1 << 63):
            return "(-9223372036854775807i64 - 1)", T, 1
        return "%di64" % v, T, 1 if v >= 0 else 2

    def fconst(self, hx, T):
        v = struct.unpack("<d", bytes.fromhex(hx)[:8])[0]     # kept as a double for both sizes
        if v != v or v in (float("inf"), float("-inf")):
            raise Unsupported("float constant")
        t = "%.9g" % v if T[1] == 4 and abs(v) < 3.4e38 else "%.17g" % v      # a literal above FLT_MAX is an error
        if "." not in t and "e" not in t:
            t += ".0"
        return t + ("f" if T[1] == 4 else ""), T, 2 if t.startswith("-") else 1

    def place(self, o, lhs=False):
        """a direct reference to an object or a member of it"""
        b = self.base(o["sym"])
        nm = self.obj(b)
        d = self.syms.get(b, {})
        off = self.syms.get(o["sym"], {}).get("off", 0) if b != o["sym"] else 0
        T = (o["cls"], o["size"])
        p = self.paths.get(b, {}).get((off,) + T)
        if p:
            return nm + p, T, 1
        D = (d.get("cls"), d.get("tsize"))
        if b in self.subst:
            return self.subst[b]
        if D == T and not off and self.ptype(b):
            return (nm, (self.ptype(b), 8), 1) if lhs else ("(s8)" + nm, T, 2)
        if D == T and not off:
            return (nm, T, 1) if T[0] != 6 or not self.paths.get(b) else ("*(%s*)&%s" % (self.tn(T), nm), T, 2)
        if off:
            raise Unsupported("member access")
        if D[0] in (1, 2) and T[0] in (1, 2) and not lhs:
            return "(%s)%s" % (self.tn(T), nm), T, 2
        return "*(%s*)&%s" % (self.tn(T), nm), T, 2

    def addr(self, o):
        b = self.base(o["sym"])
        if b in self.subst:                                   # member access on a returned object
            return "(s8)&%s" % self.wrap(self.subst[b], 2), S8, 2
        nm = self.obj(b)
        d = self.syms.get(o["sym"], {})
        if b != o["sym"]:
            off = d.get("off", 0)
            p = self.paths.get(b, {}).get((off, d.get("cls", 6), d.get("tsize", 0)))
            if p:
                return "(s8)&%s%s" % (nm, p), S8, 2
            if off:
                raise Unsupported("member address")
        return "(s8)%s%s" % ("" if self.arr.get(b) else "&", nm), S8, 2

    def turned(self, r):
        """operands evaluated right to left: the tree was moved by the inline expansion (MoveExpr puts the definition of
        every operand in front of the ones before it); a written expression is evaluated left to right"""
        if r["op"] == 0x552:
            r = self.defrow(r["src"][0]) or r
        if r["op"] in (0x545, 0x553):
            return False
        src, _d, by_p = self.S.tops(r)
        W = []                                                # as written: the address parts of a load at the load's place
        for o in src:
            W += [o] if o["k"] == 1 else [by_p[o[k]] for k in ("base", "index") if o["k"] in (5, 6) and o.get(k) in by_p]
        w = [q["i"] for q in map(self.defrow, W) if q is not None]
        m = [q["i"] for q in map(self.defrow, r["src"]) if q is not None]      # moved: the raw operand list from its end
        return len(w) > 1 and w != sorted(w) and m == sorted(m, reverse=True)

    def leaf(self, o, by_p, vol=False, lhs=False):
        k = o["k"]
        T = (o["cls"], o["size"])
        if k == 1:
            r = self.defrow(o)
            if r is None:
                raise Unsupported("undefined temporary")
            if not self.moving and T[0] < 6 and r["i"] not in self.plainrows and self.turned(r):
                self.moving = True
                x = self.expr(r)
                self.moving = False
                self.need.add("mv")
                x = "mv<%s>(%s)" % (self.tn(x[1]), x[0]), x[1], 1
            else:
                x = self.expr(r)
            return x if T[0] in (6, 8, 9) else self.cast(x, T)
        if k == 2:
            return self.place(o, lhs)
        if k == 3:
            return self.addr(o)
        if k == 4:
            if "label" in o:
                raise Unsupported("label address")
            return "(s8)&%s" % self.func(o["callee"], None, None), S8, 2
        if k in (5, 6):
            parts = []
            if o.get("msym"):
                parts.append(self.addr({"sym": o["msym"]}))
            for kk, sh in (("base", 0), ("index", o["scale"])):
                if o.get(kk):
                    q = by_p.get(o[kk])
                    if q is None:
                        raise Unsupported("address part")
                    x = self.cast(self.leaf(q, by_p), S8)
                    parts.append(x if not sh else ("%s * %d" % (self.wrap(x, 3), 1 << sh), S8, 3))
            if o["disp"] or not parts:
                parts.append(("%di64" % o["disp"], S8, 1))
            a = parts[0] if len(parts) == 1 else (" + ".join(self.wrap(x, 4) for x in parts), S8, 4)
            if k == 5:
                return a
            if self.widened(o, by_p):
                a = "(s8)&((%s*)%s)[0]" % (self.tn((6, T[1])), self.wrap(a, 2)), S8, 2
            return "*(%s%s*)%s" % ("volatile " if vol else "", self.tn(T), self.wrap(a, 2)), T, 2
        if k == 7:
            return self.const(o["val"], T)
        if k == 8:
            return self.fconst(o["fbytes"], T)
        raise Unsupported("leaf kind %x" % k)

    def widened(self, o, by_p):
        """the leaf claims more alignment (+0x3c: log2 + 1) than its size has: the element of an array member, whose
        index has been folded away"""
        n = {1: 1, 2: 2, 4: 3}.get(o["size"])
        if n is None or not self.F.get("opt") or o["cls"] == 6 or len(o.get("hex") or "") < 0x80:
            return False
        if struct.unpack_from("<I", bytes.fromhex(o["hex"]), 0x3c)[0] <= n:
            return False
        q = self.defrow(by_p[o["base"]]) if o.get("base") in by_p and by_p[o["base"]]["k"] == 1 else None
        if q is not None and q["op"] == 0x52c:
            x = self.S.tops(q)[0]
            for y in x:
                z = self.defrow(y) if y["k"] == 1 else None
                if z is not None and z["op"] in (0x52e, 0x530):
                    return False                              # the index is still there
        return True

    @staticmethod
    def constval(o):
        return o["val"] if o["k"] == 7 else None

    def argconst(self, o):
        """value of a constant argument (arguments go through a 0x50d temporary)"""
        r = self.defrow(o)
        return self.constval(self.S.tops(r)[0][0]) if r is not None and r["op"] == 0x50d else self.constval(o)

    def defrow(self, o):
        return self.S.defs.get(self.S.key(o["sym"])) if o["k"] == 1 else None

    def cond(self, r, rel):
        """relation of a compare tuple"""
        src, _d, by_p = self.S.tops(r)
        T = rty(r)
        a, b = (self.wrap(self.cast(self.leaf(o, by_p), T), 5) for o in src)
        return "%s %s %s" % (a, REL[rel & 0xff], b), S4, 7

    def tlsaddr(self, src):
        """&x of a thread-local x, or None"""
        q = self.defrow(src[1])
        if q is None or q["op"] != 0x514 or src[0]["k"] != 6:
            return None
        s, _d, _b = self.S.tops(q)
        if s[0]["k"] != 3:
            return None
        rows, todo, hit = 0, [src[0]], False
        while todo and rows < 12:                             # the array access holds the parameterless intrinsic 0xb9e
            o = todo.pop()
            rows += 1
            if o["k"] == 6:
                b = self.leafat(o["base"])
                if b:
                    todo.append(b)
                continue
            r = self.defrow(o)
            if r is None:
                continue
            if r["op"] == 0x553 and r.get("intr") == 0xb9e:
                hit = True
                break
            todo += self.S.tops(r)[0]
        if not hit:
            return None
        self.tls.add(self.base(s[0]["sym"]))
        return self.addr(s[0])

    def leafat(self, p):
        """an operand record by its address"""
        if not hasattr(self, "_at"):
            self._at = {o["p"]: o for r in self.F["rows"] if r["fl"] & 1 for o in r["src"] + r["dst"]}
        return self._at.get(p)

    def address_sum(self, r, src, by_p):
        """X + #c and X + #size * #index: which member / element / accessor form the front end read"""
        flag = bool(r["dst"]) and bool(r["dst"][0].get("lfl", 0) & FLAG)
        c = self.constval(src[1])
        if c is not None:
            plain = src[0]["k"] == 2
            p = self.defrow(src[0])
            nest = src[0]["k"] == 3
            if p is not None:
                q = self.S.tops(p)[0]
                nest = p["op"] == 0x52c and self.constval(q[1]) is not None or p["op"] == 0x510 and q[0]["k"] == 3
            x = self.cast(self.leaf(src[0], by_p), S8)
            if flag and c >= 0:
                if plain:
                    self.need |= {"Z", "fr"}
                    return "fr<%d>(%s)" % (c, self.leaf(src[0], by_p, lhs=True)[0]), S8, 1
                self.need.add("Z")
                return "(s8)&((Z<%d>*)%s)->f" % (c, self.wrap(x, 2)), S8, 2
            if c == 0 and plain:
                self.need.add("Z")
                return "(s8)&((Z<0>*)%s)->f" % x[0], S8, 2
            if c == 0 or nest:
                self.need |= {"Z", "fa"} if c >= 0 else {"fo"}
                return "%s<%d>(%s)" % ("fa" if c >= 0 else "fo", c, x[0]), S8, 1
            return None
        q = self.defrow(src[1])
        if q is not None and q["op"] == 0x52e:
            m = self.S.tops(q)[0]
            if all(self.constval(x) is not None for x in m) and self.constval(m[0]) > 0:
                x = self.cast(self.leaf(src[0], by_p), S8)
                return "(s8)&((%s*)%s)[%d]" % (self.tn((6, self.constval(m[0]))), self.wrap(x, 2), self.constval(m[1])), S8, 2
            if self.constval(m[1]) == 1 and self.constval(m[0]) is None:
                x = self.cast(self.leaf(src[0], by_p), S8)
                return "(s8)&((u1*)%s)[%s]" % (self.wrap(x, 2), self.leaf(m[0], self.S.tops(q)[2])[0]), S8, 2
        return self.tlsaddr(src)

    def expr(self, r):
        src, dst, by_p = self.S.tops(r)
        op, T = r["op"], rty(r)
        if op in (0x510, 0x50d, 0x524, 0x525, 0x527, 0x511) and len(src) == 1:
            return self.leaf(src[0], by_p, vol=op in (0x511, 0x527))
        if op == 0x514 and len(src) == 1 and (src[0]["cls"], T[0]) in VCAST:
            self.vec = True
            return "%s(%s)" % (VCAST[(src[0]["cls"], T[0])], self.leaf(src[0], by_p)[0]), T, 1
        if op == 0x514 and len(src) == 1:
            o, S = src[0], (src[0]["cls"], src[0]["size"])
            if o["k"] == 7:
                self.need.add("kk")
                return "(%s)kk<%s, %d>()" % (self.tn(T), self.tn(S), o["val"]), T, 2
            q = self.defrow(o)
            if q is not None and q["op"] == 0x514 and T[0] < 5 and S[0] < 5 and T[1] > S[1]:
                x = self.S.tops(q)
                W = x[0][0]["cls"], x[0][0]["size"]
                if W[0] < 5 and S[1] > W[1] and x[0][0]["k"] != 7:
                    self.need.add("cv")
                    return "(%s)cv<%s>(%s)" % (self.tn(T), self.tn(S), self.leaf(x[0][0], x[2])[0]), T, 2
            return "(%s)%s" % (self.tn(T), self.wrap(self.leaf(o, by_p), 2)), T, 2
        if op == 0x517 and len(src) == 1:
            return "(%s)" % self.leaf(src[0], by_p)[0], T, 1
        if op in rcil0.UNOP and len(src) == 1:
            t = self.wrap(self.cast(self.leaf(src[0], by_p), T), 2)
            return "%s%s%s" % (rcil0.UNOP[op], " " if t.startswith("-") else "", t), T, 2
        if op in BIN and len(src) == 2:
            if op == 0x52c and T == S8:
                x = self.address_sum(r, src, by_p)
                if x:
                    return x
            lv = LEVEL[BIN[op]]
            a = self.wrap(self.cast(self.leaf(src[0], by_p), T), lv)
            b = self.leaf(src[1], by_p)
            if op not in (0x530, 0x537):
                b = self.cast(b, T)
            x = "%s %s %s" % (a, BIN[op], self.wrap(b, lv - 1)), T, lv
            return ("(%s)(%s)" % (self.tn(T), x[0]), T, 2) if T[1] < 4 else x
        if op == 0x552 and len(src) == 3:
            return self.question(r, src, by_p, T)
        if op == 0x553:
            return self.intrinsic(r, src, by_p, T)
        if op == 0x545:
            return self.call(r)
        raise Unsupported("operation %03x" % op)

    def question(self, r, src, by_p, T):
        code = self.S.relcode(r)
        q = self.defrow(src[0])
        if q is None or q["op"] != 0x53d:
            raise Unsupported("question without a compare")
        if self.constval(src[1]) == 1 and self.constval(src[2]) == 0:
            if code & 0x100:                                  # made by the operator !
                s2, _d, by2 = self.S.tops(q)
                x = "!" + self.wrap(self.cast(self.leaf(s2[0], by2), rty(q)), 2), S4, 2
            else:
                x = self.cond(q, code)
            return "(%s)%s" % (self.tn(T), self.wrap(x, 2)), T, 2
        a = self.cast(self.leaf(src[1], by_p), T)
        b = self.cast(self.leaf(src[2], by_p), T)
        return "%s ? %s : %s" % (self.cond(q, code)[0], self.wrap(a, 12), self.wrap(b, 12)), T, 13

    def intrinsic(self, r, src, by_p, T):
        if r.get("intr") == 0xbb6 and self.argconst(src[1]) and self.argconst(src[2]) == 0x52e:
            self.need.add("sat")                              # size of a new T[n]: product with overflow check
            return "sat<%d>(%s)" % (self.argconst(src[1]), self.cast(self.leaf(src[0], by_p), U8)[0]), U8, 1
        d = intrin(r.get("intr"))
        if d is None:
            raise Unsupported("intrinsic %x" % (r.get("intr") or 0))
        args, al = d["args"], [self.argconst(o) for o in src[len(d["args"]):]]
        if al:                                                # memset / memcpy / memcmp: alignments of the pointed-to types
            np = sum(t.endswith("*") for t in args)
            if len(al) > np or len(src) < len(args) or any(x not in ALIGNED for x in al):
                raise Unsupported("intrinsic %s with %d operands" % (d["name"], len(src)))
        elif len(src) != len(args):
            raise Unsupported("intrinsic %s with %d operands" % (d["name"], len(src)))
        self.intr = True
        if not d["name"].startswith("_") or d["name"] in ("_abs64", "_alloca"):
            self.fdecl[d["name"]] = 'extern "C" %s __cdecl %s(%s);' % (d["ret"], d["name"], ", ".join(args))
        a = []
        for o, t in zip(src, args):
            x = self.leaf(o, by_p)
            if t.endswith("*") and al:
                a.append("(%s*)%s" % (ALIGNED[al.pop(0)], self.wrap(x, 2)))
            elif t in VTYPE:
                a.append(x[0] if x[1][0] == VTYPE[t] else "%s(%s)" % (VCAST[(x[1][0], VTYPE[t])], x[0]))
            else:
                a.append(x[0] if x[1][0] == 5 else "(%s)%s" % (t, self.wrap(x, 2)))
        t = "%s(%s)" % (d["name"], ", ".join(a))
        if d["ret"] in VTYPE and T[0] in (12, 13, 14) and T[0] != VTYPE[d["ret"]]:
            t = "%s(%s)" % (VCAST[(VTYPE[d["ret"]], T[0])], t)
        return ("(%s)%s" % (self.tn(T), t), T, 2) if T[0] in (1, 2) else (t, T, 1)

    def func(self, dec, ret, args, va=None):
        """identifier of a function, declared from its first call; a call with other types goes through a cast"""
        nm = self.last = self.cid(dec, "x")
        if ret is None:
            self.fdecl.setdefault(nm, 'extern "C" void %s(); /*addr*/' % nm)
            return nm
        plain = dec[6:] if dec.startswith("__imp_") else dec
        if va is not None:
            args = args[:va] + ["..."]
        var = va is None and (dec.endswith("ZZ") or plain in VARARG)
        proto = 'extern "C" %s%s %s(%s);' % ("__declspec(dllimport) " if dec.startswith("__imp_") else "", ret, nm,
                                            (args[0] + ", ..." if args else "...") if var else ", ".join(args))
        old = self.fdecl.get(nm)
        if old is None or old.endswith("/*addr*/"):
            self.fdecl[nm] = proto
        elif old != proto:
            return "((%s(*)(%s))%s)" % (ret, ", ".join(args), nm)
        return nm

    def slot(self, g, by_p):
        """(object leaf or address, slot) when the call goes through [[X] + 8 * slot] loaded as signed"""
        low = self.F.get("low")                               # lifted from the bytes: displacements are folded already
        if g["k"] != 6 or (g["cls"], g["size"]) != S8 or g.get("msym") or g.get("index") or g.get("disp") and not low:
            return None
        v, n = by_p.get(g["base"]), g.get("disp") or 0
        if n < 0 or n % 8:
            return None
        if v is None:
            return None
        r = self.defrow(v)
        if r is not None and r["op"] == 0x52c:
            s, _d, by_p = self.S.tops(r)
            n = self.constval(s[1])
            if n is None or n < 0 or n % 8 or g.get("disp"):
                return None
            v = s[0]
        q = self.defrow(v)
        if q is not None and q["op"] == 0x510:
            s, _d, by_p = self.S.tops(q)
            v = s[0]
        if v["k"] == 6 and not (v.get("msym") or v.get("index") or v.get("disp")):
            x = by_p.get(v["base"])
            return (self.cast(self.leaf(x, by_p), S8), n // 8) if x is not None else None
        if low and v["k"] == 6 and v.get("disp") and not v.get("msym") and not v.get("index"):
            x = by_p.get(v["base"])
            return (("%s + %di64" % (self.cast(self.leaf(x, by_p), S8)[0], v["disp"]), S8, 5), n // 8) if x is not None else None
        if v["k"] == 2:                                       # the vtable pointer of a named object
            return self.addr({"sym": v["sym"]} if v["sym"] == self.base(v["sym"]) else v), n // 8
        return None

    def call(self, r):
        src, dst, by_p = self.S.tops(r)
        T = rty(r)
        ret = self.tn(T)
        a, ts = [], []
        for o in src[1:]:
            x = self.leaf(o, by_p)
            q = self.defrow(o)
            W = rty(q) if q is not None and q["op"] == 0x50d else x[1]
            if W[0] in (8, 9):
                W = x[1]
            a.append(self.cast(x, W))
            ts.append(self.tn(W))
        args = [x[0] for x in a]
        for i, v in (r.get("tags") or {}).items():            # objects of one byte, handed over by value (rcvar.tagged)
            if i < len(args):
                ts[i], args[i] = ("TG1", "TG1(%s)" % ("true" if v == 1 else "(char)%d" % v)) if v else ("TG0", "TG0()")
                self.need.add("TG")
        g = src[0]
        imp = str(self.syms.get(self.base(g.get("sym") or g.get("msym")), {}).get("name") or "")
        if g["k"] == 4 and g.get("callee") == self.F.get("name") and len(args) == len(self.formals) and \
                (T[0] == 8 or any(q["op"] == 0x528 and q["src"] for q in self.F["rows"] if q["fl"] & 1)):
            # a call of the function itself: the compiler knows which registers it keeps
            P = [self.decls[b].rsplit(" ", 1)[0] for b in self.formals]
            if all(re.match(r"^\w+$", p) and not p.startswith("U_") for p in P):
                f = "%s(%s)" % (self.name, ", ".join(x[0] if self.tn(x[1]) == p else "(%s)%s" % (p, self.wrap(x, 2))
                                                     for p, x in zip(P, a)))
                return (f, T, 1) if T[0] == 8 else ("(%s)%s" % (ret, f), T, 2)
        va = r.get("var")
        if g["k"] == 4 and "callee" in g:
            f = self.func(g["callee"], ret, ts, va)
        elif g["k"] in (2, 6) and imp.startswith("__imp_"):
            f = self.func(imp, ret, ts, va)
        else:
            v = self.slot(g, by_p) if args else None
            if v and (v[0][0] == args[0] or self.F.get("low") and bare(v[0][0]) == bare(args[0])):
                key = (v[1], ret, ", ".join(ts[1:]))
                nm = self.vc.setdefault(key, "VC%d" % len(self.vc))
                self.need.add("VB")
                return "((%s*)%s)->v(%s)" % (nm, self.wrap(v[0], 2), ", ".join(args[1:])), T, 1
            f = "((%s(*)(%s))%s)" % (ret, ", ".join(ts if va is None else ts[:va] + ["..."]), self.wrap(self.leaf(g, by_p), 2))
        return "%s(%s)" % (f, ", ".join(args)), T, 1

    # ---- statements
    def temps(self):
        """struct values that go through an unnamed object: `T = value; X = T` is written `X = value`"""
        S = self.S
        occ = {}
        rows = [r for r in self.F["rows"] if r["fl"] & 1]
        for r in rows:
            for o in r["src"] + r["dst"]:
                s = o.get("sym") if o["k"] in (2, 3) else o.get("msym") if o["k"] in (5, 6) else None
                if s:
                    occ.setdefault(self.base(s), []).append(r["i"])
        self.moved, self.subst = set(), {}
        for r in rows:
            if r["op"] not in (0x525, 0x527) or not r["dst"]:
                continue
            src, dst, _b = S.tops(r)
            if dst[0]["k"] != 2:
                continue
            b = self.base(dst[0]["sym"])
            q = self.defrow(src[0])
            call = q is not None and q["op"] == 0x545
            if len(occ[b]) == 2 and occ[b][0] == r["i"] and (self.syms[b]["kind"] == 3 or call):
                self.moved.add(r["i"])

    def exits(self):
        """labels directly in front of the function's exit"""
        out, seen = set(), False
        for r in reversed(self.F["rows"]):
            if r["kind"] == 0x18:
                seen = True
            elif r["fl"] & 1:
                if seen:
                    break
            elif r["kind"] == 0x1a and seen:
                out.add(self.F["labels"][r["p"]])
        return out

    def goto(self, lab):
        self.ref.add(lab)
        return "goto L%d;" % lab

    def statement(self, r, src, dst, by_p):
        op = r["op"]
        if op in (0x545, 0x553) and not dst:
            return "%s;" % self.expr(r)[0]
        if op == 0x577 and src:                               # a struct with volatile members read for nothing
            return "%s;" % self.leaf(src[0], by_p)[0]
        if op == 0x577 and dst and dst[0]["k"] == 2:          # an aggregate declared inside a loop body
            b = self.base(dst[0]["sym"])
            self.inloop.append(b)
            return "%s;" % self.decls[b]
        if op == 0x546:
            lab = [o for o in src if o["k"] == 4]
            c = [o for o in src if o["k"] != 4]
            q = self.defrow(c[0]) if c else None
            if not lab or q is None or q["op"] != 0x53d:
                raise Unsupported("branch condition")
            rel, neg = r["cc"] & 0x1f, r["cc"] & 0x20
            form = self.form.get(r["i"], "exit")
            y, n = self.cond(q, rel)[0], self.cond(q, INV[rel])[0]
            return ["if", ["", "(%s)" % y if neg else "(!(%s))" % n, "(!(%s))" % y if neg else "(%s)" % n],
                    lab[0]["label"], form, bool(neg)]
        if op == 0x550:
            cs = []
            for lo, hi, lb in r.get("cases", []):
                if hi - lo > 300 or lb is None:
                    raise Unsupported("switch case")
                cs.append(" ".join("case %d:" % v for v in range(lo, hi + 1)) + " " + self.goto(lb))
            return "switch (%s) { %s default: %s }" % (self.leaf(src[0], by_p)[0], " ".join(cs), self.goto(r.get("default")))
        if dst:
            d = dst[0]
            vol = op == 0x511 and d["k"] == 6
            l = self.leaf(d, by_p, vol=vol, lhs=True)
            if op in (0x52c, 0x52d) and rty(r)[1] < 4 and len(src) == 2 and self.constval(src[1]) == 1 and \
                    self.leaf(src[0], by_p, lhs=True)[0] == l[0]:
                return "%s%s;" % (self.wrap(l, 1), "++" if op == 0x52c else "--")
            x = self.leaf(src[0], by_p) if vol else self.expr(r)
            y = "%s = %s;" % (l[0], self.cast(x, l[1])[0])
            if d.get("sym") in self.F.get("keep", ()) and re.match(r"^[vt]\d+$", l[0]):
                y += " %s = %s ? %s : %s;" % (l[0], l[0], l[0], l[0])
            elif r.get("keep"):
                y = "{ auto k = %s; k = k ? k : k; %s = k; }" % (self.cast(x, l[1])[0], l[0])
            return y
        raise Unsupported("operation %03x" % op)

    def early(self):
        """rows of the tests written as `if (R) return / goto`: such a jump makes a block of its own, FgJumpInvert turns
        the test over it and the emptied block goes; the arc that replaces it is put at the head of the list, so the
        way straight on stands in front of the jump. (An `if` with a body: the jump stands first.)"""
        G, out, b, test = self.F.get("cfg") or [], set(), -1, {}
        for r in self.F["rows"]:
            if r["kind"] == 0x19:
                b += 1
            elif r["op"] == 0x546 and r["kind"] == 0x11 and b < len(G):
                test[b] = r
        for b, r in test.items():
            u = G[b][1]
            if len(u) != 2 or u[0] != b + 1 or u[1] <= b + 1 or r["i"] in self.hdr or r["fl"] & 0x80 or r["i"] in self.noearly:
                continue
            k = b + 1                                         # a test right in front of a loop has that order anyway
            while len(G[k][1]) == 1 and G[k][1][0] == k + 1 and not any(p >= k for p in G[k][2]):
                k += 1
            head = k in test and test[k]["i"] in self.hdr
            if head or any(p >= k for p in G[k][2]):
                P = G[u[1]][2]
                if not (head and k in P and b in P and P.index(b) < P.index(k)):
                    continue
            out.add(r["i"])
        return out

    def unrotate(self):
        """inverse of LgZtripTest1: a loop whose header ends in an exit test and whose tail jumps back to the header gets
        the header moved in front of it and a copy of it at the tail; the copied branch is inverted, carries bit 0x80
        (set_isGcPtrRef) and is followed by a jump 0x103 to the exit.  Alias classes and reaching definitions are
        computed before that, so the text must have the loop as it was: test at the top, jump back at the bottom."""
        F, S = self.F, self.S
        self.top, self.again, self.rot, self.hdr = {}, {}, {}, set()
        if self.form_ == "loops":
            return
        st = [(k, x, r) for k, x, r in S.out]
        lab = {}
        for i, (k, x, r) in enumerate(st):
            if k == "label":
                lab[F["labels"][r["p"]]] = i
        for i, (k, x, r) in enumerate(st):
            if k != "if" or not r["fl"] & 0x80:
                continue
            h = next((o.get("label") for o in r["src"] if o["k"] == 4), None)
            g = lab.get(h, 0) - 1
            while g >= 0 and st[g][0] == "label":
                g -= 1
            if g < 0 or st[g][0] != "if" or g >= i:
                continue
            m = 0
            while g - m - 1 >= 0 and st[g - m - 1][0] not in ("if", "goto", "label", "ret", "switch") and \
                    st[g - m - 1][:2] == st[i - m - 1][:2] and i - m - 1 > g:
                m += 1
            new = 1000 + len(self.again)
            self.hdr.add(st[g][2]["i"])
            self.top[st[g - m][2]["i"]] = new
            self.again[r["i"]] = new
            for q in range(i - m, i):
                self.skip.add(st[q][2]["i"])
            nxt = st[i + 1] if i + 1 < len(st) else ("", "", None)
            if nxt[0] == "goto" and nxt[2]["op"] == 0x103:    # the jump to the exit
                self.skip.add(nxt[2]["i"])
                x = next((o.get("label") for o in nxt[2]["src"] if o["k"] == 4), None)
                if i + 2 < len(st) and st[i + 2][0] == "label" and self.adjacent(st, i + 2, x):
                    self.rot[r["i"]] = (h, x)                 # kept although the exit follows: break blocks

    def adjacent(self, st, i, lab):
        while i < len(st) and st[i][0] == "label":
            if self.F["labels"][st[i][2]["p"]] == lab:
                return True
            i += 1
        return False

    def forms(self):
        """how each conditional branch is written. `if (R) goto L;` puts a jump block in line: the setup phase pulls a
        block reached only by it up to the jump and moves a jump out of a loop behind the loop (LgRemoveBreakBlocks1),
        which then keeps the loop's last test and its jump back apart (FgFlowOpts inverts only over an adjacent jump).
        `if (NOT R) {} else goto L;` keeps the block order; a written `!` carries the parity bit 0x20."""
        F, S = self.F, self.S
        self.form, self.skip = {}, set()
        self.unrotate()
        pos, ins = {}, []
        for i, r in enumerate(F["rows"]):
            if r["kind"] == 0x1a:
                pos[F["labels"][r["p"]]] = i
            elif r["fl"] & 1 and S.tops(r) is not None:
                ins.append((i, r))
        def target(r):
            return next((o.get("label") for o in r["src"] if o["k"] == 4), None)
        br = [(k, i, r, target(r)) for k, (i, r) in enumerate(ins) if r["op"] == 0x546]
        for k, i, r, lab in br:
            if pos.get(lab, 1 << 30) < i:
                self.form[r["i"]] = "back"
        for k, i, r, lab in br:
            if r["i"] in self.rot:
                top = pos.get(self.rot[r["i"]][0], 1 << 30)
                for x in br:
                    if top < x[1] < i and pos.get(x[3], -1) > i and x[2]["cc"] & 0x20:
                        self.form[x[2]["i"]] = "break"

    def body(self):
        """statement lines; sets self.ret"""
        S, F = self.S, self.F
        ex = self.ex = self.exits()
        L, prev = [], None
        self.ret, self.ref, self.last = None, set(), None
        self.temps()
        self.forms()
        early = self.early()
        self.head, self.elabs = {}, {}
        for r in F["rows"]:
            if r["i"] in self.top:
                L.append(["lab", self.top[r["i"]]])
                self.head[self.top[r["i"]]] = r["i"]
            if r["i"] in self.again:
                L.append(["goto", self.again[r["i"]], 0x547])
                prev = None
                continue
            if r["i"] in self.skip:
                continue
            if not r["fl"] & 1:
                if r["kind"] == 0x1a:
                    L.append(["lab", F["labels"][r["p"]]])
                    self.head[F["labels"][r["p"]]] = r["i"]
                    prev = None
                elif r["op"] == 0x58d:
                    L.append(["txt", "__assume(0);"])
                continue
            src, dst, by_p = S.tops(r)
            op = r["op"]
            if op == 0x54e:                                   # control never comes back from the call before it
                if self.last and L[-1][1] != "__assume(0);":
                    self.noret.add(self.last)
                continue
            if r["i"] in self.moved:
                self.subst[self.base(dst[0]["sym"])] = self.expr(r)
                continue
            if dst and dst[0]["k"] == 1 and S.istemp(dst[0]):
                if S.uses.get(S.key(dst[0]["sym"]), 0) >= 1:
                    continue
                L.append(["txt", "%s;" % self.expr(r)[0], r])
            elif op in (0x547, 0x103):
                lab = next(o["label"] for o in src if o["k"] == 4)
                if lab in ex and (prev == "ret" or self.ret is None):
                    if prev != "ret":
                        L.append(["ret", "return;"])
                else:
                    L.append(["goto", lab, op])
            elif op == 0x528:
                x = self.leaf(src[0], by_p)
                self.ret = self.tn((src[0]["cls"], src[0]["size"]))
                L.append(["ret", "return %s;" % x[0]])
                prev = "ret"
                continue
            else:
                x = self.statement(r, src, dst, by_p)
                if r["i"] in early and x[3] == "exit":
                    x.append(r["i"])
                if op == 0x550:
                    L.append(["switch", x, [c[2] for c in r.get("cases", [])] + [r.get("default")]])
                else:
                    L.append(x if isinstance(x, list) else ["txt", x, r])
            prev = None
        out = []
        if self.form_ == "flat":
            for x in L:
                out.append(self.goto(x[1]) if x[0] == "goto" else x[1] if x[0] != "if" else
                           "if %s {} else %s" % (self.cf(x[1]), self.goto(x[2])))
        else:
            L = self.bottoms(self.shortcut(self.breaks(L)))
            self.at = self.places(L)
            self.block(L, 0, len(L), out, set(), set())
        return [x if isinstance(x, str) else "L%d: ;" % x for x in out if isinstance(x, str) or x in self.ref]

    # items: ["lab", l], ["txt", s], ["ret", s], ["switch", s, targets], ["goto", l, opcode],
    #        ["if", condition, target, form, parity bit]; condition: [comma part, text that jumps, text that goes on]
    #        or [kind, x, y]: "a" x jumps right behind y, "b" x and y have one target, "n" not x
    def cj(self, c):
        """source text that is true when the test jumps"""
        if c[0] == "a":
            return "(%s && %s)" % (self.cf(c[1]), self.cj(c[2]))
        if c[0] == "b":
            return "(%s || %s)" % (self.cj(c[1]), self.cj(c[2]))
        return self.cf(c[1]) if c[0] == "n" else "(%s%s)" % (c[0], c[1]) if c[0] else c[1]

    def cf(self, c):
        """source text that is true when control goes on behind the test"""
        if c[0] == "a":
            return "(%s || %s)" % (self.cj(c[1]), self.cf(c[2]))
        if c[0] == "b":
            return "(%s && %s)" % (self.cf(c[1]), self.cf(c[2]))
        return self.cj(c[1]) if c[0] == "n" else "(%s%s)" % (c[0], c[2]) if c[0] else c[2]

    def before(self, c, pre):
        """the condition with statements in front of its first operand; `(s, a && b)` would compute a value"""
        if not pre:
            return c
        if c[0] in ("a", "b", "n"):
            return [c[0], self.before(c[1], pre)] + c[2:]
        return [pre + c[0], c[1], c[2]]

    @staticmethod
    def places(L):
        """label -> index of the first label of its run"""
        at = {}
        for i, x in enumerate(L):
            if x[0] == "lab":
                at[x[1]] = at[L[i - 1][1]] if i and L[i - 1][0] == "lab" else i
        return at

    @staticmethod
    def users(L):
        """label -> indexes of the items that jump to it"""
        out = {}
        for i, x in enumerate(L):
            for t in [x[2]] if x[0] == "if" else [x[1]] if x[0] == "goto" else x[2] if x[0] == "switch" else []:
                out.setdefault(t, []).append(i)
        return out

    def breaks(self, L):
        """inverse of LgRemoveBreakBlocks1: a block between a loop's last jump and the place its other exits go to,
        reached by one test inside the loop, was the body of that test"""
        while True:
            at, us = self.places(L), self.users(L)
            for q, y in enumerate(L):
                if y[0] != "goto" or at.get(y[1], q) >= q:
                    continue
                p, run = at[y[1]], self.run(L, q + 1)
                u = [i for t in run for i in us.get(t, [])]
                r = q + 1 + len(run)
                if len(u) != 1 or not p < u[0] < q or L[u[0]][0] != "if" or L[u[0]][3] == "back" or L[u[0]][1][0] == "n":
                    continue
                e, tail = r, None
                while e < len(L) and tail is None:
                    x = L[e]
                    if x[0] == "lab" and any(not r <= i for i in us.get(x[1], [])):
                        tail = [["goto", x[1], 0x547]]        # falls into the place behind the loop
                    elif x[0] in ("goto", "ret") and (e + 1 == len(L) or L[e + 1][0] == "lab") and \
                            not (x[0] == "goto" and r <= at.get(x[1], -1) <= e):
                        inner = [i for i in range(r, e) if L[i][0] == "if" and at.get(L[i][2], 0) > e]
                        tail, e = [], e + 1
                        if inner:
                            tail = None
                            break
                    else:
                        e += 1
                if tail is None or not any(i for t, a in at.items() if a >= e for i in us.get(t, []) if p < i < q):
                    continue                                  # the loop's only way out is no break block
                z, new = u[0], 2000 + len(L)
                while new in at:
                    new += 1
                x = L[z]
                L = L[:z] + [["if", ["n", x[1]], new, "exit", x[4]]] + L[r:e] + tail + [["lab", new]] + \
                    L[z + 1:q + 1] + L[e:]
                break
            else:
                return L

    def shortcut(self, L):
        """`A || B`, `A && B` out of neighbouring tests: x jumps right behind y: control goes on when x jumps or y does
        not; x and y with one target: it goes on when neither jumps.  Statements between them become comma operands."""
        while True:
            us = self.users(L)
            L = [x for x in L if x[0] != "lab" or us.get(x[1])]
            for j, y in enumerate(L):
                if y[0] != "if" or y[3] == "break" or len(y) > 5:
                    continue
                i = j - 1
                while i >= 0 and self.comma(L[i]):
                    i -= 1
                if i < 0 or L[i][0] != "if" or L[i][3] == "break" or len(L[i]) > 5:
                    continue
                x, after = L[i], self.run(L, j + 1)
                pre = "".join(t[1][:-1] + ", " for t in L[i + 1:j])
                if x[2] in after:
                    L[i:j + 1] = [["if", ["a", x[1], self.before(y[1], pre)], y[2], y[3], y[4]]]
                elif x[2] == y[2] and not pre:
                    L[i:j + 1] = [["if", ["b", x[1], y[1]], y[2], y[3], y[4]]]
                else:
                    continue
                break
            else:
                return L

    def bottoms(self, L):
        """a loop's last test with the jump back behind it: the setup phase joins them unless a break block stood
        between; so it is the loop's own test, and the exits with the parity bit are breaks"""
        i = 0
        while i + 1 < len(L):
            x, y, at = L[i], L[i + 1], self.places(L)
            if x[0] == "if" and x[3] == "exit" and y[0] == "goto" and at.get(y[1], i) < i and \
                    not 1000 <= y[1] < 2000 and x[2] in self.run(L, i + 2):
                L[i:i + 2] = [["if", ["n", x[1]], y[1], "back", x[4]]]
            i += 1
        return L

    def comma(self, x):
        """a statement that can stand in a comma expression"""
        return x[0] == "txt" and x[1][:-1] not in self.decls.values() and x[1][:2] not in ("if", "__")

    def run(self, L, i):
        """the labels standing at L[i:]"""
        out = set()
        while i < len(L) and L[i][0] == "lab":
            out.add(L[i][1])
            i += 1
        return out

    def loop(self, L, i, hi):
        """the loop whose top is the label run at L[i], or None: (first body item, last jump, head text, tail text)"""
        top = self.run(L, i)
        k = i + len(top)
        q = max((z for z in range(k, hi) if L[z][0] == "goto" and L[z][1] in top or L[z][0] == "if" and L[z][2] in top), default=-1)
        if q < 0:
            return None
        if L[q][0] == "if":
            return k, q, "do {", "} while %s;" % self.cj(L[q][1])
        end, z = self.run(L, q + 1), k
        while z < q and self.comma(L[z]):
            z += 1
        w = self.step(L, k, q, top)
        inc = ", ".join(t[1][:-1] for t in L[w:q])
        if z < w and L[z][0] == "if" and L[z][3] == "exit" and L[z][2] in end:
            pre = "".join(t[1][:-1] + ", " for t in L[k:z])
            c = self.cf(self.before(L[z][1], pre))
            return z + 1, w, "for (; %s; %s) {" % (c, inc) if inc else "while %s {" % c, "}"
        if any(t[0] == "if" and t[3] == "exit" and t[2] in end for t in L[k:q]):
            return None                                       # leaves in the middle without a jump block: no break
        return k, w, "for (;; %s) {" % inc, "}"

    def ids(self, r):
        """numbers of the expression temporaries a statement is made of"""
        out, S, st = [], self.S, [r]
        while st:
            for o in st.pop().get("src", []):
                if o["k"] == 1 and S.istemp(o):
                    d = S.defs.get(S.key(o["sym"]))
                    d = d[0] if isinstance(d, list) else d
                    if d is not None and self.F["syms"][o["sym"]].get("id", 0) not in out:
                        out.append(self.F["syms"][o["sym"]].get("id", 0))
                        st.append(d)
        return out

    @staticmethod
    def number(r):
        """number of the variable definition a statement makes (EnumerateDefinitions: in the order of the raw list)"""
        for o in r.get("dst", []):
            if o["k"] == 2 and o.get("hex"):
                return struct.unpack_from("<I", bytes.fromhex(o["hex"]), 0x18)[0]
        return 0

    def step(self, L, k, q, top):
        """first item of the third part of a written `for`: the front end puts it in front of the test, the block order
        walk of the setup phase behind the body; definitions and temporaries are numbered before that, so its numbers
        are lower than those of the body and of the test"""
        w = q
        while w > k and self.comma(L[w - 1]) and len(L[w - 1]) > 2:
            w -= 1
        h = min((self.head[t] for t in top if t in self.head), default=None)
        test = []
        for r in self.F["rows"]:
            if h is not None and r["i"] >= h and r["kind"] == 0x11 and r["op"] == 0x546:
                test = self.ids(r)
                break
        num = [self.number(t[2]) if t[0] == "txt" and len(t) > 2 else 0 for t in L[k:q]]
        for w in range(w, q):
            mine, rest = [n for n in num[w - k:] if n], [n for n in num[:w - k] if n]
            if mine and rest:
                ok = num[w - k] and max(mine) < min(rest)
            else:                                             # only temporaries tell
                got = [self.ids(t[2]) for t in L[w:q]]
                ok = got[0] and test and max(n for g in got for n in g) < min(test)
            if ok:
                return w
        return q

    def jump(self, lab, brk, cont):
        if lab in self.ex and self.ret is None and self.F.get("low") and lab not in brk:
            return "return;"
        return "break;" if lab in brk else "continue;" if lab in cont else self.goto(lab)

    def block(self, L, lo, hi, out, brk, cont, after=()):
        """L[lo:hi] with real blocks: a forward test whose target lies in this block is an if, with an else when the
        first part ends in a jump over the second (the parts change places when the compiler made that jump: 0x103);
        a label jumped back to from this block is a loop; other jumps stay goto (each written one makes jump blocks,
        which the setup phase does not always remove).
        after: labels control reaches at the end of this block (used for lists lifted from bytes only)."""
        low = bool(self.F.get("low"))
        i = lo
        if low and hi > lo and L[hi - 1][0] == "goto" and L[hi - 1][1] in after:
            hi -= 1
        while i < hi:
            x = L[i]
            if x[0] == "lab":
                top = self.run(L, i)
                out.extend(top)
                lp = self.loop(L, i, hi)
                i += len(top)
                if lp:
                    k, q, head, tail = lp
                    out.append(head)
                    c, e = q, q
                    while e < hi and not (L[e][0] == "goto" or L[e][0] == "if"):
                        e += 1                                # the jump back stands behind the third part of a for
                    while c > k and L[c - 1][0] == "lab":
                        c -= 1
                    cl = self.run(L, c) if tail != "}" or e > q else top
                    self.block(L, k, q, out, self.run(L, e + 1), cl, cl)
                    out.append(tail)
                    i = e + 1
                continue
            i += 1
            if x[0] == "goto":
                out.append(self.jump(x[1], brk, cont))
            elif x[0] != "if":
                out.append(x[1])
            else:
                t = self.at.get(x[2], -1)
                if low and x[2] in after and not i <= t <= hi and x[2] not in brk:
                    t = hi
                if len(x) > 5 and x[2] in self.ex and self.ret is None:
                    out.append("if %s return;" % self.cj(x[1]))
                    continue
                if x[3] != "exit" or not i <= t <= hi or len(x) > 5:
                    if len(x) > 5:
                        self.elabs.setdefault(x[2], []).append(x[5])
                    out.append("if %s %s" % (self.cj(x[1]), self.jump(x[2], brk, cont)))
                    continue
                e = self.at.get(L[t - 1][1], -1) if t > i and L[t - 1][0] == "goto" else -1
                e = e if t < e <= hi else 0
                if low and not e and i < t < hi and L[t - 1][0] == "goto" and L[t - 1][1] in after:
                    e = hi

                def then(p):
                    """labels behind the end of a part"""
                    return set(self.run(L, p)) | (set(after) if all(y[0] == "lab" for y in L[p:hi]) else set())
                parts = [(i, t - 1 if e else t)] + ([(t, e)] if e else [])
                if e and L[t - 1][2] == 0x103:
                    parts.reverse()
                    out.append("if %s {" % self.cj(x[1]))
                else:
                    out.append("if %s {" % self.cf(x[1]))
                self.block(L, parts[0][0], parts[0][1], out, brk, cont, then(e or t))
                if e:
                    out.append("} else {")
                    self.block(L, parts[1][0], parts[1][1], out, brk, cont, then(e))
                out.append("}")
                i = e or t

    def scoped(self, L):
        """locals of inner scopes are declared in a block around the lines that use them. The compiler keeps the front
        end's scopes until the alias analysis (ItfRemoveScopes); an address-taken local is alive only inside its scope,
        which decides shared frame slots, tail calls and stores that may be dropped"""
        S = self.F.get("scopes") or []
        of = {self.base(b): i for i, s in enumerate(S) for b in s["syms"] if not s["whole"]}
        mine = {}
        for b in self.locals:
            if b in of and b not in self.subst and b not in self.inloop:
                mine.setdefault(of[b], []).append(b)
        if not mine:
            return L, set()
        lev, d = [], 0
        for x in L:
            y = x.strip()
            d -= y.startswith("}")
            lev.append(d)
            d += y.endswith("{")

        def shut(i):
            return L[i].strip().startswith("}")

        def hull(lo, hi):
            m = min(lev[lo:hi + 1])
            while True:
                while lev[lo] != m or shut(lo):
                    lo -= 1
                while lev[hi] != m or L[hi].strip().endswith("{"):
                    hi += 1
                k = min(lev[lo:hi + 1])
                if k == m:
                    return lo, hi
                m = k
        use = {}
        for i, x in enumerate(L):
            for w in set(re.findall(r"\b[vt]\d+\b", x)):
                use.setdefault(w, []).append(i)

        def under(i, j):
            while i is not None and i != j:
                i = S[i]["up"]
            return i == j
        span = {}
        for i in sorted(mine):
            u = [k for j in mine if under(j, i) for b in mine[j] for k in use.get(self.nm[b], [])]
            if u:
                span[i] = hull(min(u), max(u))
        ok = []
        for i in sorted(span, key=lambda i: span[i][0] - span[i][1]):          # the widest first; no partial overlaps
            a, z = span[i]
            if all(z < p or a > q or (a >= p and z <= q) for p, q in (span[j] for j in ok)):
                ok.append(i)
        if not ok:
            return L, set()
        out, inner = [], set()
        for k, x in enumerate(L):
            for i in ok:
                if span[i][0] == k:
                    out.append("{ " + " ".join(self.decls[b] + ";" for b in mine[i]))
                    inner |= set(mine[i])
            out.append(x)
            out += ["}" for i in ok if span[i][1] == k]
        return out, inner

    def tree(self, r):
        """rows of the expression tree a statement is made of"""
        out, st = {r["i"]}, [r]
        while st:
            for o in st.pop().get("src", []):
                q = self.defrow(o)
                if q is not None and q["i"] not in out:
                    out.add(q["i"])
                    st.append(q)
        return out

    def bindings(self):
        """parameters of inlined functions the compiler bound to a variable (symbol byte +9 bit 0): only these have no
        name, and only into a variable without a name GoptCanCopyValue puts the common subexpression it was given; a
        local of the text keeps its own copy. {variable: (row that binds it, rows from there to its last use)}"""
        S, st = self.S, []
        for k, _x, r in self.S.out:
            t, seen = self.tree(r), set()
            for i in t:
                q = self.F["rows"][i]
                seen |= {self.base(o["sym"]) for o in q.get("src", []) + (q.get("dst", []) if q is r else [])
                         if o["k"] in (2, 3) and o.get("sym")}
                seen |= {self.base(o["msym"]) for o in q.get("src", []) + q.get("dst", []) if o["k"] in (5, 6) and o.get("msym")}
            st.append((k, r, t, seen))
        lab = {self.F["labels"][r["p"]]: j for j, (k, r, _t, _s) in enumerate(st) if r["kind"] == 0x1a}
        back = []
        for j, (k, r, _t, _s) in enumerate(st):
            for o in r.get("src", []):
                if o["k"] == 4 and lab.get(o.get("label"), 1 << 30) < j:
                    back.append((lab[o["label"]], j))
        out = {}
        for b in self.locals:
            d = self.syms[b]
            if d["kind"] != 4 or not d["f9"] & 1 or d["cls"] > 5 or b in self.nobind:
                continue
            u = [j for j, x in enumerate(st) if b in x[3]]
            r = st[u[0]][1] if u else None
            if not u or r["op"] != 0x510 or not r["dst"] or r["dst"][0]["k"] != 2 or self.base(r["dst"][0]["sym"]) != b:
                continue
            lo, hi = u[0], u[-1]
            for a, z in back:                                 # a loop belongs to the region as a whole
                if lo <= a <= hi < z:
                    hi = z
            out[b] = (r["i"], {i for x in st[lo:hi + 1] for i in x[2]})
        return out

    def outlined(self, L, inner):
        """the text from the binding of an inlined function's parameter to its last use becomes a helper called with the
        bound value: variables only read there are passed by value (the inliner puts the caller's variable back in),
        written ones by reference; a jump right behind the region is the helper's return"""
        of = {b: i for i, s in enumerate(self.F.get("scopes") or []) for b in map(self.base, s["syms"]) if not s["whole"]}
        name = {self.nm[b]: b for b in self.locals + self.formals}
        done, rx = set(), re.compile(r"(?<![\w.])[avt]\d+\b")
        self.taken |= {name[n] for x in L for n in re.findall(r"(?<!&)&([avt]\d+)\b", x) if n in name}

        def words(x):
            return set(rx.findall(x))

        def writes(n, x):
            return re.search(r"(?<![\w.])%s(?:\.\w+|\[[^\]]*\])*\s*(?:=(?!=)|\+\+|--)" % n, x) or \
                re.search(r"&%s\b" % n, x) or any(n in self.hout[h] for h in re.findall(r"\bh\d+(?=\()", x))
        def levels():
            lev, d = [], 0
            for x in L:
                y = x.strip()
                d -= y.startswith("}")
                lev.append(d)
                d += y.endswith("{") + (y.startswith("{ ") and not y.endswith("{"))
            return lev

        def where():
            return {int(x[1:x.index(":")]): i for i, x in enumerate(L) if re.match(r"L\d+: ;$", x)}
        todo = [(len(self.bind[b][1]), 0, b) for b in self.bind]
        todo += [(len(L), 1, g) for g in self.elabs]
        for _n, kind, b in sorted(todo, key=lambda t: t[:2]):
            lev = levels()
            if kind:                                          # early exits to one place: returns of an inlined function
                have, v = where(), None
                use = [i for i, x in enumerate(L) if re.search(r"goto L%d;" % b, x)]
                if not use:
                    continue
                lo, hi = use[0], have.get(b, 0) - 1
                while lo >= 0 and lev[lo] > lev[hi + 1]:
                    lo -= 1
                if lo < 0 or hi < use[-1]:
                    raise Again(self.elabs[b])
            else:
                v = self.nm[b]
                head = [i for i, x in enumerate(L) if x.startswith(v + " = ")]
                use = [i for i, x in enumerate(L) if v in words(x) and not x.startswith("{ ")]
                if not head or not use or use[0] != head[0]:
                    raise Again(b)
                lo, hi = head[0], use[-1]
            fail = Again(self.elabs[b] if kind else b)

            def close(hi):
                while hi < len(L) and (lev[hi] > lev[lo] or L[hi].strip().endswith("{") or L[hi].startswith("{ ")):
                    hi += 1
                if hi >= len(L):
                    raise fail
                return hi
            if min(lev[lo:hi + 1]) < lev[lo]:
                raise fail
            hi = close(hi)
            while True:                                       # jumps out of the region: to the label behind it only
                got = {int(m) for x in L[lo:hi + 1] for m in re.findall(r"goto L(\d+);", x)}
                have = where()
                out = {g for g in got if not lo <= have.get(g, -1) <= hi}
                nxt = hi + 1
                behind = set()
                while nxt < len(L) and (re.match(r"L\d+: ;$", L[nxt]) or L[nxt] == "}"):
                    if L[nxt] != "}":
                        behind.add(int(L[nxt][1:L[nxt].index(":")]))
                    nxt += 1
                if out <= behind:
                    break
                far = max(have.get(g, -1) for g in out)
                if far <= hi or lev[far] != lev[lo] or min(lev[lo:far]) < lev[lo] or any(g not in have for g in out):
                    raise fail
                was, hi = hi, close(far - 1)
                if hi <= was:
                    raise fail
            for g, i in have.items():                         # nobody from outside jumps in
                if lo <= i <= hi and any("goto L%d;" % g in x for j, x in enumerate(L) if not lo <= j <= hi):
                    raise fail
            R = L[lo + (not kind):hi + 1]
            if self.leaves(R) or any(re.search(r"\breturn\b", x) for x in R):
                raise fail
            # a parameter read once and never written is put in directly; it stays a variable when the function also
            # returns it (a constructor returns this): the second read, gone with the unused result
            once = not kind and sum(len(re.findall(r"(?<![\w.])%s\b" % v, x)) for x in R) == 1 and not any(writes(v, x) for x in R)
            for g in out:
                R = [x.replace("goto L%d;" % g, "return %s;" % v if once else "return;") for x in R]
            if once:
                R = R + ["return %s;" % v]
            rest = L[:lo] + L[hi + 1:]
            res = None
            if not once:
                w = [n for n in set().union(*map(words, R)) - {v} if name.get(n) and any(writes(n, x) for x in R) and
                     not any(self.decls[name[n]] + ";" in x for x in R) and any(n in words(x) for x in rest)] if R else []
                if len(w) == 1 and self.syms[name[w[0]]]["cls"] <= 5 and self.decls[name[w[0]]].endswith(" " + w[0]):
                    q = self.result(R, w[0])
                    if q:
                        R, res = q, w[0]
            # a variable given to a parameter that is only read is put in directly, unless its address is taken
            # somewhere (BuildArgMap: leaf flag 0x100): then the parameter is a copy
            m = None if kind or once or any(writes(v, x) for x in R) else \
                re.match(r"(?:\(\w+\))?([avt]\d+)(?:\.\w+)*$", L[lo][len(v) + 3:-1])
            if m:
                if name[m.group(1)] not in self.taken:
                    raise Again((name[m.group(1)],))
                self.at_.add(m.group(1))
            pr, wr, own = [] if kind else [self.decls[b]], set(), []
            arg = [] if kind else [L[lo][len(v) + 3:-1]]
            for n in sorted(set().union(*map(words, R)) - {v} if R else [], key=lambda n: (n[0], int(n[1:]))):
                c = name.get(n)
                if c is None:
                    raise fail
                if any(self.decls[c] + ";" in x for x in R):
                    continue                                  # declared in the region
                if not any(n in words(x) for x in rest + ([] if kind else [L[lo]])) and n[0] != "a" and \
                        (c in of or not self.F.get("scopes") or self.syms[c]["cls"] <= 5):
                    own.append(self.decls[c] + ";")
                    done.add(c)
                    continue
                w = any(writes(n, x) for x in R)
                t = self.decls[c]
                if w or self.syms[c]["cls"] > 5 or self.arr.get(c) or c in self.taken:
                    if self.arr.get(c) or self.syms[c]["cls"] > 5 or not t.endswith(" " + n):
                        raise fail
                    if c not in self.taken:                   # by reference its address is taken
                        raise Again((c,))
                    pr.append(t[:-len(n)] + "&" + n)
                    wr.add(n)
                else:
                    pr.append(t)
                arg.append(n)
            h = "h%d" % (len(self.helpers) + 1)
            self.hout[h] = wr
            self.helpers.append("static __forceinline %s %s(%s)\n{\n%s}" % (
                self.decls[b][:-len(v) - 1] if once else self.decls[name[res]][:-len(res) - 1] if res else "void", h, ", ".join(pr),
                "".join((x if re.match(r"L\d+: ;$", x) else "    " + x) + "\n" for x in own + R)))
            L = L[:lo] + ["%s%s(%s);" % (res + " = " if res else "", h, ", ".join(arg))] + L[hi + 1:]
            if kind:
                continue
            for i, x in enumerate(L):                         # its declaration goes
                if x.startswith("{ ") and self.decls[b] + ";" in x:
                    L[i] = x.replace(" " + self.decls[b] + ";", "", 1)
                    if L[i] == "{":
                        L[i] = "{ ;"
            done.add(b)
        left = {int(m) for x in L for m in re.findall(r"goto L(\d+);", x)}
        L = [x for x in L if not re.match(r"L\d+: ;$", x) or int(x[1:x.index(":")]) in left or x.startswith("L20")]
        if self.at_:
            self.need.add("at")
            for n in sorted(self.at_):
                i = next((i for i, x in enumerate(L) if x.startswith("{ ") and " " + self.decls[name[n]] + ";" in x), -1)
                L.insert(i + 1, "at(%s);" % n)
        return L, inner | done

    @staticmethod
    def result(R, n):
        """the lines with every `n = e;` as `return e;`, when these stand at the ends of the region and at all of them;
        else None. (By reference the variable would count as address-taken: BuildArgMap then copies it for the next
        helper that gets it by value.)"""
        st, close = [], {}
        for i, x in enumerate(R):
            y = x.strip()
            if y.startswith("}") and st:
                close[i] = st.pop()
            if y.endswith("{") or y.startswith("{ "):
                st.append(i)
        end = {}
        for i, o in close.items():
            end[o] = i

        def after(i):
            j = i + 1
            while j < len(R):
                y = R[j].strip()
                if j in close:
                    if re.match(r"(?:for|while|do|switch)\b", R[close[j]].strip()):
                        return -1
                    while y.endswith("{"):                    # } else {: that branch is not for this path
                        j = end.get(j, len(R))
                        y = R[j].strip() if j < len(R) else ""
                    j += 1
                    continue
                return j
            return j
        out, drop = list(R), set()
        for i, x in enumerate(R):
            y = x.strip()
            m = re.match(r"%s = (.*);$" % n, y)
            a = after(i)
            if m:
                if a < 0 or (a < len(R) and R[a].strip() != "return;"):
                    return None
                if a < len(R) and a == i + 1:
                    drop.add(a)
                out[i] = "return %s;" % m.group(1)
            elif re.search(r"(?<![\w.])%s\b" % n, y):
                return None
            elif a == len(R) and not y.endswith("{") and i not in close and not y.startswith(("{ ", "return", "goto ")):
                return None                                   # the end is reached without a value
            elif i in close and not y.endswith("{") and a == len(R):
                o = R[close[i]].strip()
                if o.startswith("if ") or re.match(r"(?:for|while|do|switch)\b", o):
                    return None
        out = [x for i, x in enumerate(out) if i not in drop]
        return None if any(x.strip() == "return;" for x in out) else out

    @staticmethod
    def leaves(R):
        """a break or continue that belongs to a loop or switch around these lines"""
        st = []
        for x in R:
            y = x.strip()
            if y.startswith("}") and st:
                st.pop()
            loop = re.match(r"(?:for|while|do)\b.*\{$", y)
            for m in re.findall(r"\b(break|continue);", y):
                if not any(z in ("loop", "switch") if m == "break" else z == "loop" for z in st) and "switch (" not in y:
                    return True
            if y.endswith("{") or (y.startswith("{ ")):
                st.append("loop" if loop else "switch" if y.startswith("switch") else "")
        return False

    def text(self):
        self.nobind, self.noearly, self.taken = set(), set(), set()
        while True:
            try:
                return self.text1()
            except Again as e:
                if isinstance(e.args[0], list):               # tests that are no early exits after all
                    self.noearly |= set(e.args[0])
                elif isinstance(e.args[0], tuple):            # a variable whose address the text takes
                    self.taken.add(e.args[0][0])
                else:
                    self.nobind.add(e.args[0])
                self.__init__(self.F, self.name)

    def text1(self):
        self.paths, self.arr, self.subst, self.moving = {}, {}, {}, False
        self.helpers, self.hout, self.plainrows, self.at_ = [], {}, set(), set()
        self.bind = self.bindings()
        for _r, rows in self.bind.values():
            self.plainrows |= rows
        self.decls, self.inloop, self.noret = {}, [], set()
        for b in self.formals + self.locals:
            nm = self.nm[b]
            ty, suf, path = self.layout(b, nm)
            self.paths[b], self.arr[b] = path, bool(suf)
            if "{" in ty:
                self.tdecl["U_" + nm] = ty + ";"
                ty = "U_" + nm
            if self.vol.get(b) and b not in self.plain:
                ty = "volatile " + ty
            self.decls[b] = "%s %s%s" % (ty, nm, suf)
        L = self.body()
        L, inner = self.scoped(L)
        L, inner = self.outlined(L, inner)
        for nm in self.noret:
            self.fdecl[nm] = self.fdecl[nm].replace('extern "C" ', 'extern "C" __declspec(noreturn) ')
        out = ["#include <intrin.h>"] if self.vec or self.intr else []
        out.append(TYPES)
        out += [HELP[k] for k in HELP if k in self.need]
        out += [self.tdecl[k] for k in sorted(self.tdecl, key=lambda k: (k[0] != "B", k))]
        out += ["struct %s : VB<%d> { virtual %s v(%s); };" % (v, k[0], k[1], k[2]) for k, v in self.vc.items()]
        out += list(self.fdecl.values()) + list(self.gdecl.values())
        fr = [(o, self.nm[b], self.syms[b]["size"]) for b, o in self.F.get("frame", {}).items() if b in self.nm]
        out += ["// frame " + " ".join("%s:%d:%d" % (nm, o, n) for o, nm, n in sorted(fr))] if fr else []
        out += ["// result"] if self.F.get("result") else []       # an object returned by value (rcobj)
        out += (["#pragma inline_depth(255)"] if self.helpers else []) + self.helpers
        out.append('extern "C" %s %s(%s)\n{' % (self.ret or "void", self.name, ", ".join(self.decls[b] for b in self.formals)))
        out += ["    %s;" % self.decls[b] for b in self.locals if b not in self.inloop and b not in self.subst and b not in inner]
        out += ["    for (;;) {"] if self.inloop else []
        out += [x if re.match(r"L\d+: ;$", x) else "    " + x for x in L] + (["    }"] if self.inloop else []) + ["}"]
        return "\n".join(out) + "\n"
