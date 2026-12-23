"""C++ emission for rc/rcdec.py: types, expression trees, statements, structured control flow.

The text is built so that the compiler's natural translation is the instruction the value came from: widths and
signedness are spelled with casts where an instruction depends on them (shr / sar, movzx / movsx / movsxd, signed
and unsigned conditions, float / double), everything else is left to the compiler.
"""
import collections
import struct
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcfn  # noqa: E402
from rcfn import Unsupported, ARG_G, ARG_X  # noqa: E402
from rcsem import V, const, sval, is_const, trunc, zext, sext, mask  # noqa: E402,F401

NOMINAL = ("phi", "init", "ret", "undef")
LEAF = ("const", "fconst", "ga", "stk", "init", "phi", "undef")
ITYPE = {(8, True): "signed char", (8, False): "unsigned char", (16, True): "short", (16, False): "unsigned short",
         (32, True): "int", (32, False): "unsigned int", (64, True): "__int64", (64, False): "unsigned __int64"}
BINOP = {"add": ("+", 3), "sub": ("-", 3), "mul": ("*", 2), "and": ("&", 7), "or": ("|", 9), "xor": ("^", 8),
         "shl": ("<<", 4), "shr": (">>", 4), "sar": (">>", 4), "fadd": ("+", 3), "fsub": ("-", 3), "fmul": ("*", 2),
         "fdiv": ("/", 2), "div": ("/", 2), "udiv": ("/", 2), "mod": ("%", 2), "umod": ("%", 2)}
CMP = {"e": "==", "ne": "!=", "l": "<", "ge": ">=", "le": "<=", "g": ">", "b": "<", "ae": ">=", "be": "<=", "a": ">"}
SIGNED_CC = ("l", "ge", "le", "g", "s", "ns")
UNSIGNED_CC = ("b", "ae", "be", "a")


def core(v):
    """the value under transfer-free wrappers (a narrower read, the implicit zero extension of a 32-bit write)"""
    while v.op == "trunc" or (v.op == "zext" and v.x == "imp") or v.op in ("asf", "vlow"):
        v = v.a[0]
    return v


def P(t, lim):
    """parenthesise the expression (text, type, precedence) when it binds looser than lim"""
    return "(%s)" % t[0] if t[2] > lim else t[0]


def fnum(raw):
    """shortest C literal of a float / double given its bytes"""
    if len(raw) == 4:
        x = struct.unpack("<f", raw)[0]
        if x != x or x in (float("inf"), float("-inf")):
            raise Unsupported("float constant inf / nan")
        for p in range(1, 18):
            s = "%.*g" % (p, x)
            try:
                # the text must not exceed FLT_MAX even where it would round back to it (the compiler rejects
                # such a literal: C2177)
                if struct.pack("<f", float(s)) == raw and abs(float(s)) <= 3.4028234663852886e+38:
                    break
            except OverflowError:                      # the rounded text is past FLT_MAX: more digits
                continue
        if "e" not in s and "." not in s and "n" not in s:
            s += ".0"
        return s + "f"
    x = struct.unpack("<d", raw)[0]
    if x != x or x in (float("inf"), float("-inf")):
        raise Unsupported("double constant inf / nan")
    s = repr(x)
    if "e" not in s and "." not in s:
        s += ".0"
    return s


class Emit:
    # ================================================================== names and types
    def _setup_names(self):
        self.vname, self.vty = {}, {}
        self.globals = {}
        self.callees = {}
        self.decl_order = []
        self.need_intrin = False
        self.need_math = False
        self.need_xmm = False
        self.need_xmm2 = False
        self.undef_used = False
        self.labels = set()
        self.boolvars = set()
        self.pweb_join, self.pweb_asg = {}, {}
        self._votes()
        # parameters
        self.pname, self.pty = {}, {}
        used_names = set()
        for i, (kind, pt, nm) in enumerate(self.params):
            name = "a%d" % (i + 1)
            if i < 4:
                loc = ARG_G[i] if kind == "r" else ARG_X[i]
            else:
                loc = ("s", 0x28 + 8 * (i - 4))
            v = self._inits.get(loc)
            ty = None
            if kind == "x":
                ty = ("f", pt[1] if pt and pt[0] == "f" else 32)
                if v is not None and v.t == "f":
                    ty = ("f", v.w)
            else:
                w = v.w if v is not None and v.id in self.live and v.t == "i" else None
                if pt and pt[0] == "i":
                    ty = ("i", max(pt[1], w or 0) if w else pt[1], pt[2])
                    if w and w > pt[1]:
                        ty = ("i", w, pt[2])
                elif pt and pt[0] == "p":
                    ty = ("i", 64, True)
                else:
                    ty = ("i", w or 64, self.sign_of(v) if v is not None else True)
                if v is not None and v.id in self.live and v.t == "i" and ty[1] != v.w:
                    ty = ("i", v.w, ty[2])
            self.pname[i] = name
            self.pty[i] = ty
            if v is not None:
                self.vname[v.id] = name
                self.vty[v.id] = ty
        # parameters the PDB does not list but the code reads
        for loc, v in list(self._inits.items()):
            if v.op != "init" or v.id not in self.live or v.id in self.vname:
                continue
            if isinstance(loc, tuple):
                i = 4 + (loc[1] - 0x28) // 8
            elif loc in ARG_G:
                i = ARG_G.index(loc)
            elif loc in ARG_X:
                i = ARG_X.index(loc)
            else:
                raise Unsupported("value of %s at entry is used" % (loc,))
            self.notes.append("parameter %d is read but not in the PDB signature" % (i + 1))
            while len(self.params) <= i:
                j = len(self.params)
                self.params.append(["r", ("?",), None])
                self.pname[j] = "a%d" % (j + 1)
                self.pty[j] = ("i", 64, True)
            if v.t == "f":
                self.params[i][0] = "x"
                self.pty[i] = ("f", v.w)
            else:
                self.params[i][0] = "r"
                self.pty[i] = ("i", v.w, self.sign_of(v))
            self.vname[v.id] = self.pname[i]
            self.vty[v.id] = self.pty[i]
        # webs
        n = 0
        self.webname, self.webty = {}, {}
        pweb = self._parm_webs()
        for r, ps in self.webs.items():
            n += 1
            p0 = ps[0]
            name = "v%d" % n
            # site parmweb (_parm_webs): the edges assign the parameters, the variable copies them at the join
            if p0.t == "f":
                ty = ("f", p0.w)
            elif p0.t == "v":
                ty = ("v", 128)
            else:
                s = [self.sign_of(p) for p in ps]
                ty = ("i", p0.w, self._web_sign(ps))
            pos0 = min(self._first_pos(p) for p in ps)
            wrapped = self._wrap_site(ty, pos0, p0.x[1], [q for p in ps for q in self._positions(p)])
            self.decl_order.append((pos0, name, ty, wrapped))
            if wrapped:
                name += ".v"
            self.webname[r] = name
            self.webty[r] = ty
            for p in ps:
                self.vname[p.id] = name
                self.vty[p.id] = ty
        self._nv = n
        for vid, r in self.bound.items():
            self.vname[vid] = self.webname[r]
            self.vty[vid] = self.webty[r]
        for vid in sorted((i for i in self.named if not isinstance(i, tuple)), key=lambda i: (self.live[i].ins or 0, i)):
            v = self.live[vid]
            self._nv += 1
            name = "v%d" % self._nv
            self.vty[vid] = self.ty_of(v)
            x = self.fn.ins[v.ins] if v.ins is not None else None
            reg = x.ops[0].reg if x is not None and x.ops and x.ops[0].k == "r" else None
            wrapped = v.ins is not None and self._wrap_site(self.vty[vid], v.ins, reg, self._positions(v))
            self.decl_order.append((v.ins or 0, name, self.vty[vid], wrapped))
            self.vname[vid] = name + ".v" if wrapped else name
            if v.op == "cond" and not wrapped:
                # site "boolvar" (agent 4, census 0x14000f080): a comparison result kept in a variable typed bool
                # (a helper's bool return) against unsigned char
                key = ("boolvar", v.ins)
                self.sites[key] = "comparison result at ins %s in a bool variable" % v.ins
                if key in self.flip:
                    self.boolvars.add(name)
        self._accum_chain()

    _ACC = ("add", "sub", "mul", "and", "or", "xor", "fadd", "fsub", "fmul")

    def _accum_chain(self):
        """site "accum" (agent 4, census 0x141fc1080): a named value whose first operand is another named value
        read nowhere else continues that variable (`sum = sum + x`, one accumulator) against a new local per
        partial result. Chains flip link by link, in instruction order."""
        for vid in sorted((i for i in self.named if not isinstance(i, tuple) and i in self.live),
                          key=lambda i: (self.live[i].ins or 0, i)):
            u = self.live[vid]
            if u.op not in self._ACC or len(u.a) != 2 or u.ins is None or vid not in self.vname:
                continue
            v = core(u.a[0])
            if v.id not in self.named or v.id not in self.vname or self.vty.get(v.id) != self.vty.get(vid) or \
                    v.op == "ret":
                continue                                   # (a call result is no accumulator)
            us = self.uses.get(v.id, ())
            if len(us) != 1 or us[0][0] is not u or self.vname[v.id].endswith(".v") or self.vname[vid].endswith(".v"):
                continue
            key = ("accum", u.ins)
            self.sites[key] = "value at ins %d continues the variable of its first operand" % u.ins
            self.site_pos[key] = [u.ins]
            if key in self.flip:
                old = self.vname[vid]
                self.vname[vid] = self.vname[v.id]
                self.decl_order = [d for d in self.decl_order if d[1] != old]

    def _parm_webs(self):
        """site "parmweb" (agent 4, census 0x14228d860): a variable joined at block J that holds a register
        parameter's entry value on the edge from J's immediate dominator is that parameter, updated in place
        (`if (b < a) { t = a; a = b; b = t; }`), against a new local per variable (`lo = a; hi = b; if (b < a)
        { lo = b; hi = a; }`). Offered when the entry value is read nowhere after the join (only in blocks that
        dominate it, as a join operand there, or by the home store) and the parameter's home address does not
        escape. One site per join block (the variables of one join flip together).
        -> {web root: parameter index} of the flipped sites"""
        out = {}
        if not self.webs:
            return out
        inits = {}
        for i in range(min(4, len(self.params))):
            if self.params[i][0] != "r":
                continue
            v = self._inits.get(ARG_G[i])
            if v is not None and v.id in self.live:
                inits[v.id] = i
        if not inits:
            return out
        idom = self._idoms()
        homes = set(self.sem.homes)
        esc = set()
        for v in self.live.values():
            for k, a in enumerate(v.a):
                c = core(a)
                if c.op == "stk" and c.x in homes and not (v.op in ("load", "store") and k == 0):
                    esc.add(self.sem.homes[c.x])
            if v.op == "call":
                for raw, _k, _t in v.x.get("args") or ():
                    c = core(raw)
                    if c.op == "stk" and c.x in homes:
                        esc.add(self.sem.homes[c.x])

        def used_after(vid, J, depth=0):
            for u in self._users.get(vid, ()):
                if u.id not in self.live:
                    continue
                if u.op == "phi":
                    if u.x[0] != J:
                        return True
                    continue
                if u.op == "store" and core(u.a[0]).op == "stk" and core(u.a[0]).x in homes:
                    continue
                if u.ins is None or u.op in ("trunc", "zext", "sext"):
                    if depth > 4 or used_after(u.id, J, depth + 1):
                        return True
                    continue
                ub = self.blk_of.get(u.ins)
                if ub is None or ub == J or not self._dominates(idom, ub, J):
                    return True
            return False
        byJ = collections.defaultdict(list)
        for r, ps in self.webs.items():
            if len(ps) != 1 or ps[0].t != "i":
                continue
            p = ps[0]
            J = p.x[0]
            dJ = idom.get(J)
            if dJ is None or dJ == J:
                continue
            pick = None
            for j, o in enumerate(p.a):
                c = core(o)
                if c.id in inits and j < len(self.B[J].pred) and self.B[J].pred[j] == dJ:
                    pick = inits[c.id]
            if pick is None or pick in esc or self.pty[pick][0] != "i" or self.pty[pick][1] != p.w:
                continue
            byJ[J].append((r, pick))
        for J, lst in byJ.items():
            ps_ = [i for _r, i in lst]
            if len(set(ps_)) != len(ps_):
                continue
            vids = {vid for vid, i in inits.items() if i in ps_}
            if any(used_after(vid, J) for vid in vids):
                continue
            key = ("parmweb", self.B[J].start)
            self.sites[key] = "variables joined at ins %d: the parameters themselves, or new locals" % self.B[J].start
            self.site_pos[key] = [self.B[J].start]
            if key in self.flip:
                out.update(dict(lst))
                self.pweb_join[J] = list(lst)
        self.pweb_asg = out
        return out

    _CALLEE_SAVED = ("rbx", "rdi", "rsi", "rbp", "r12", "r13", "r14", "r15")

    def _positions(self, v):
        out = [v.ins] if v.ins is not None else []
        if v.op == "phi":
            out.append(self._first_pos(v))
        return out + [pos for _u, _b, pos in self.uses.get(v.id, ()) if pos is not None]

    def _wrap_site(self, ty, pos, reg, positions):
        """site dimension "wrap": the local is a class object with one member (a handle, a smart pointer, a scope
        guard) instead of a scalar. NColPrioritizeCandidates puts a lifetime whose type class is not one of the
        integer classes into the first two processing classes, so such a local takes its register before every
        integer lifetime: the same instructions with the callee-saved registers handed out in another order."""
        if ty[0] != "i" or reg not in self._CALLEE_SAVED:
            return False
        key = ("wrap", pos)
        self.sites[key] = "local at ins %s in %s: scalar or one-member struct" % (pos, reg)
        self.site_pos[key] = [q for q in positions if isinstance(q, (int, float))]
        return (self.opt["wrap"] == "struct") != (key in self.flip)

    def _first_pos(self, p):
        return self.B[p.x[0]].start

    def _votes(self):
        """signedness evidence per value: [signed uses, unsigned uses]"""
        votes = {}

        def vote(x, signed):
            if x.op == "trunc" or x.op == "const":
                return
            c = x
            if c.op == "zext" and c.x == "imp":
                return
            d = votes.setdefault(c.id, [0, 0])
            d[0 if signed else 1] += 1
        for u in self.live.values():
            op = u.op
            if op == "sext":
                vote(u.a[0], True)
            elif op == "zext":
                vote(u.a[0], False)
            elif op == "sar":
                vote(u.a[0], True)
            elif op == "shr":
                vote(u.a[0], False)
            elif op in ("div", "mod"):
                vote(u.a[0], True)
                vote(u.a[1], True)
            elif op in ("udiv", "umod"):
                vote(u.a[0], False)
                vote(u.a[1], False)
            elif op == "i2f":
                vote(u.a[0], True)
            elif op in ("add", "sub") and u.w == 16 and u.a[1].op == "const":
                # 16-bit -1 (probe 2026-12-22, agent 4): the compiler decrements an unsigned short with
                # `add m16, 0xffff` (0xffff does not fit a signed byte as an unsigned 16-bit operand, so it is put
                # in a register) and a signed short with `dec`; increments are `inc` for both, bytes `dec` for both
                c = u.a[1].x & 0xffff
                if op == "add" and c == 0xffff:
                    vote(u.a[0], False)
                    vote(u, False)
                elif op == "sub" and c == 1:
                    vote(u.a[0], True)
                    vote(u, True)
            elif op == "cond":
                f = u.a[0]
                if f.op == "flags" and f.x in ("cmp", "test", "res"):
                    if u.x in ("l", "ge", "le", "g") or (u.x in ("s", "ns")):
                        for a in f.a[:2]:
                            vote(a, True)
                    elif u.x in UNSIGNED_CC and f.x == "cmp":
                        for a in f.a[:2]:
                            vote(a, False)
        self.votes = votes

    def sign_of(self, v):
        d = self.votes.get(v.id)
        if d:
            if d[0] and not d[1]:
                return True
            if d[1] and not d[0]:
                return False
            if d[0] or d[1]:
                return d[0] >= d[1]
        if v.t == "i" and v.w == 8:
            return False
        return self.opt["sign"] == "signed"

    def _web_sign(self, ps):
        s = u = 0
        for p in ps:
            d = self.votes.get(p.id)
            if d:
                s += d[0]
                u += d[1]
            for a in p.a:
                d = self.votes.get(a.id)
                if d and a.op not in LEAF:
                    s += d[0]
                    u += d[1]
        if s or u:
            return s >= u
        return self.sign_of(ps[0])

    def ty_of(self, v):
        if v.t == "f":
            return ("f", v.w)
        if v.t == "v":
            return ("v", 128)
        if v.op == "cond":
            return ("i", 8, False)
        return ("i", v.w, self.sign_of(v))

    @staticmethod
    def tname(ty):
        if ty[0] == "f":
            return "float" if ty[1] == 32 else "double"
        if ty[0] == "v":
            return "__m128"
        return ITYPE[(ty[1], bool(ty[2]))]

    def cast(self, t, ty):
        """the expression t converted to the integer / float type ty (no text when it has that type already)"""
        if t[1] == ty:
            return t
        if t[1][0] == "i" and ty[0] == "i" and t[1][1] == ty[1] and t[1][2] == ty[2]:
            return t
        return ("(%s)%s" % (self.tname(ty), P(t, 1)), ty, 1)

    # ================================================================== literals
    def lit(self, v, want=None, typed=False):
        """integer constant: (text, type, precedence). typed: the context gives the width (no i64 suffix needed)"""
        w, x = v.w, v.x
        s = sval(v)
        if w == 64:
            if -0x80000000 <= s <= 0x7fffffff:
                t = self.num(s)
                if not typed:
                    t = t + "i64" if s >= 0 else "(%si64)" % t
                return (t, ("i", 64, True), 0 if s >= 0 or not typed else 1)
            if want is False or x >= 0x8000000000000000:
                return ("0x%xui64" % x, ("i", 64, False), 0)
            return ("0x%xi64" % x, ("i", 64, True), 0)
        if w == 32:
            if x < 0x80000000:
                return (self.num(x), ("i", 32, True), 0)
            if want is False or s < -0x10000 or x == 0x80000000:
                return ("0x%xu" % x, ("i", 32, False), 0)
            return (self.num(s), ("i", 32, True), 1)
        if want is True or (want is None and False):
            return (self.num(s), ("i", w, True), 0 if s >= 0 else 1)
        return (self.num(x), ("i", w, False), 0)

    @staticmethod
    def num(s):
        if -1024 < s < 1024:
            return str(s)
        return "0x%x" % s if s >= 0 else "-0x%x" % -s

    @staticmethod
    def hexnum(x):
        return str(x) if x < 10 else "0x%x" % x

    # ================================================================== expressions
    def var(self, v):
        n = self.vname.get(v.id)
        if n is not None:
            return (n, self.vty[v.id], 0)
        return None

    def ex(self, v, want=None, typed=False, top=False):
        """(text, type, precedence) of a value; top: print the value's own expression even if it has a name"""
        if not top:
            n = self.var(v)
            if n is not None and v.id not in getattr(self, "_nt_now", ()):
                return n
        op = v.op
        if op == "const":
            return self.lit(v, want, typed)
        if op == "undef":
            self.undef_used = True
            self.notes.append("an undefined value is used (ins %s)" % (v.ins,))
            return ("rc_undef", ("i", 64, True), 0)
        if op == "trunc":
            x = self.ex(v.a[0], want)
            if x[1][0] != "i":
                raise Unsupported("integer view of a float")
            if x[1][1] == v.w:
                return x
            s = want if want is not None else (False if v.w < 32 else x[1][2])
            return ("(%s)%s" % (ITYPE[(v.w, bool(s))], P(x, 1)), ("i", v.w, bool(s)), 1)
        if op == "zext":
            wide = self._and64(v)
            if wide is not None:
                return wide
            x = self.ex(v.a[0], False)
            if x[1][2]:
                x = self.cast(x, ("i", x[1][1], False))
            if v.w == 32:
                return (x[0], ("i", 32, True), x[2])            # integer promotion does it
            return ("(unsigned __int64)%s" % P(x, 1), ("i", 64, False), 1)
        if op == "sext":
            x = self.ex(v.a[0], True)
            if not x[1][2]:
                x = self.cast(x, ("i", x[1][1], True))
            if v.w == 32:
                return (x[0], ("i", 32, True), x[2])
            if x[1][1] < 32:
                return ("(__int64)%s" % P(x, 1), ("i", 64, True), 1)
            return ("(__int64)%s" % P(x, 1), ("i", 64, True), 1)
        if op == "load":
            if v.t == "v" and v.x in ("movups", "movdqu", "movupd"):
                self.need_xmm = True
                return ("_mm_loadu_ps((float *)%s)" % self._ptr_of(v.a[0]), ("v", 128), 0)
            r = self.lval(v.a[0], v.w, v.t, want if want is not None else self._load_sign(v), v.x)
            return self.memform(r, v.a[0], v.ins)
        if op in ("vop", "vint", "vss", "vlo", "vlow", "vset1"):
            return self.vex(v)
        if op == "xor":
            r = self._bitmerge(v)
            if r is not None:
                return r
        if op == "and" and v.id in getattr(self, "_ringmask", ()):
            # agent 6 (form ringmask, rcdec._ringmask_names): the select keeps the add out of the mask's reach
            t = P(self.ex(v.a[0], False), 1)
            mk = P(self.ex(v.a[1], False), 1)
            return ("(%s & %s ? %s : %s) & %s" % (t, mk, t, t, mk), ("i", 32, False), 7)
        if op in ("add", "sub", "mul", "and", "or", "xor"):
            return self.binop(v, want)
        if op == "ea":
            return self.ea_int(v)
        if op in ("shl", "shr", "sar"):
            a = self.ex(v.a[0], True if op == "sar" else False if op == "shr" else want)
            if op == "sar" and not a[1][2]:
                a = self.cast(a, ("i", a[1][1], True))
            if op == "shr" and a[1][2]:
                a = self.cast(a, ("i", a[1][1], False))
            if a[1][1] < 32 and v.w >= 32:
                a = self.cast(a, ("i", v.w, a[1][2]))
            if v.a[0].op == "const" and v.w == 64 and "i64" not in a[0]:
                a = (a[0] + "i64", a[1], a[2])
            n = v.a[1]
            nt = (str(n.x), None, 0) if n.op == "const" else self.ex(n)
            ty = ("i", max(v.w, 32), a[1][2])
            if op == "shl" and n.op == "const" and 0 < n.x < 31:
                # x * 2^n and x << n give the same `shl`; the scheduler orders their neighbours differently
                # (measured), so the form is a site decision
                key = ("shift", v.ins)
                self.sites.setdefault(key, "shl by %d at ins %s: << or *" % (n.x, v.ins))
                if (self.opt["shift"] == "mul") != (key in self.flip):
                    r = ("%s * %d" % (P(a, 2), 1 << n.x), ty, 2)
                    return self._narrow_result(r, v.w)
            r = ("%s %s %s" % (P(a, 3), BINOP[op][0], P(nt, 3)), ty, 4)
            return self._narrow_result(r, v.w)
        if op == "neg":
            a = self.ex(v.a[0], want)
            return self._narrow_result(("-%s" % P(a, 1), ("i", max(v.w, 32), a[1][2]), 1), v.w)
        if op == "not":
            a = self.ex(v.a[0], want)
            return self._narrow_result(("~%s" % P(a, 1), ("i", max(v.w, 32), a[1][2]), 1), v.w)
        if op == "cond":
            return self.cond(v.a[0], v.x)
        if op == "select":
            c = self.ex(v.a[0])
            a, b = self.ex(v.a[1], want, True), self.ex(v.a[2], want, True)
            ty = a[1] if a[1] == b[1] else ("i", v.w, a[1][2] and b[1][2]) if v.t == "i" else a[1]
            return ("%s ? %s : %s" % (P(c, 11), P(a, 11), P(b, 12)), ty, 12)
        if op == "ret":
            return self.call_text(v.a[0])
        if op == "ilock":
            return self.ilock_text(v)
        if op == "intrin":
            self.need_intrin = True
            return ("%s()" % v.x, ("i", 64, False), 0)
        if op in ("div", "mod", "udiv", "umod"):
            lo, dv, hi = v.a
            signed = op in ("div", "mod")
            if signed and not (hi.op == "signof" and core(hi.a[0]) is core(lo)):
                raise Unsupported("idiv without cdq")
            if not signed and not is_const(hi, 0):
                raise Unsupported("div with a non-zero high part")
            a, b = self.ex(lo, signed), self.ex(dv, signed, True)
            a = self.cast(a, ("i", v.w, signed))
            b = self.cast(b, ("i", v.w, signed)) if dv.op != "const" else b
            return ("%s %s %s" % (P(a, 2), BINOP[op][0], P(b, 1)), ("i", v.w, signed), 2)
        if op == "fconst":
            if v.t == "v":
                self.need_xmm = True
                if v.x[0] == b"\0" * 16:
                    return ("_mm_setzero_ps()", ("v", 128), 0)
                if v.x[1] is None:
                    raise Unsupported("128-bit constant")
                g = self.glob(v.x[1], ("v", 128))          # a 16-byte constant in read-only data
                if g["ty"] == ("v", 128):
                    return (g["name"], ("v", 128), 0)
                return ("*(__m128 *)&%s" % g["name"], ("v", 128), 1)
            if v.x[0] == b"\0" * len(v.x[0]):
                return ("0.0f" if v.w == 32 else "0.0", ("f", v.w), 0)
            return (fnum(v.x[0]), ("f", v.w), 0 if v.x[0][-1] < 0x80 else 1)
        if op in ("fadd", "fsub", "fmul", "fdiv"):
            a, b = self.ex(v.a[0]), self.ex(v.a[1])
            sym, pr = BINOP[op]
            return ("%s %s %s" % (P(a, pr), sym, P(b, pr - 1)), ("f", v.w), pr)
        if op == "fneg":
            a = self.ex(v.a[0])
            return ("-%s" % P(a, 1), ("f", v.w), 1)
        if op == "fabs":
            self.need_math = True
            a = self.ex(v.a[0])
            return ("%s(%s)" % ("fabsf" if v.w == 32 else "fabs", a[0]), ("f", v.w), 0)
        if op == "fsqrt":
            self.need_math = True
            a = self.ex(v.a[0])
            return ("%s(%s)" % ("sqrtf" if v.w == 32 else "sqrt", a[0]), ("f", v.w), 0)
        if op in ("fmin", "fmax"):
            a, b = self.ex(v.a[0]), self.ex(v.a[1])
            # minss a, b = a < b ? a : b ; maxss a, b = a > b ? a : b (the second operand on equal / unordered)
            return ("%s %s %s ? %s : %s" % (P(a, 5), "<" if op == "fmin" else ">", P(b, 4), P(a, 11), P(b, 12)),
                    ("f", v.w), 12)
        if op == "i2f":
            x = v.a[0]
            if x.op == "zext" and x.w == 64 and x.a[0].w == 32:
                a = self.ex(x.a[0], False)
                a = self.cast(a, ("i", 32, False))
            else:
                a = self.ex(x, True)
                if a[1][0] == "i" and not a[1][2]:
                    a = self.cast(a, ("i", a[1][1], True))
            return ("(%s)%s" % ("float" if v.w == 32 else "double", P(a, 1)), ("f", v.w), 1)
        if op == "f2i":
            a = self.ex(v.a[0])
            return ("(%s)%s" % (ITYPE[(v.w, True)], P(a, 1)), ("i", v.w, True), 1)
        if op == "f2f":
            a = self.ex(v.a[0])
            return ("(%s)%s" % ("float" if v.w == 32 else "double", P(a, 1)), ("f", v.w), 1)
        if op == "ga":
            return self.gaddr(v.x)
        if op == "stk":
            return self.laddr(v.x)
        if op == "cell":
            return self.ex(v.a[0], want)
        if op == "ibits" or (op == "fbits" and v.x == "mem"):
            n = self.var(v.a[0])
            if n is None:
                raise Unsupported("type-punned value without a memory cell")
            if op == "ibits":
                return ("*(%s *)&%s" % ("float" if v.w == 32 else "double", n[0]), ("f", v.w), 1)
            return ("*(%s *)&%s" % (ITYPE[(v.w, True)], n[0]), ("i", v.w, True), 1)
        if op == "fbits":
            # movd / movq from an xmm register: the low bits of the register
            self.need_xmm = self.need_xmm2 = True
            x = v.a[0]
            t = self.ex(x)
            if t[1][0] == "f":
                t = ("_mm_set_ss(%s)" % t[0] if t[1][1] == 32 else "_mm_castpd_ps(_mm_set_sd(%s))" % t[0], ("v", 128), 0)
            if t[1][0] != "v":
                raise Unsupported("bit cast of an integer")
            return ("%s(%s)" % ("_mm_cvtsi128_si32" if v.w == 32 else "_mm_cvtsi128_si64", self.vdom(t[0], "i")),
                    ("i", v.w, True), 0)
        if op == "mulhi":
            raise Unsupported("multiply high (division by a constant)")
        if op == "signof":
            a = self.ex(v.a[0], True)
            a = self.cast(a, ("i", v.w, True))
            return ("%s >> %d" % (P(a, 3), v.w - 1), ("i", v.w, True), 4)
        if op == "hi32":
            a = self.ex(v.a[0], False)
            return ("(unsigned int)(%s >> 32)" % P(a, 3), ("i", 32, False), 1)
        if op == "part":
            return self.ex(v.a[0], want)
        if op == "movd":
            self.need_xmm = self.need_xmm2 = True
            a = self.ex(v.a[0], True)
            if a[1][0] != "i":
                raise Unsupported("movd of a float")
            a = self.cast(a, ("i", v.x, True))
            return (self.vres("%s(%s)" % ("_mm_cvtsi32_si128" if v.x == 32 else "_mm_cvtsi64_si128", a[0]), "i"),
                    ("v", 128), 0)
        raise Unsupported("expression %s" % op)

    # ---- 128-bit values: every vector expression has type __m128; integer and double intrinsics get casts
    @staticmethod
    def _wrapped(text, fn):
        """the argument of text when text is exactly fn(argument)"""
        if not (text.startswith(fn + "(") and text.endswith(")")):
            return None
        depth = 0
        for i, ch in enumerate(text):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0 and i != len(text) - 1:
                    return None
        return text[len(fn) + 1:-1]

    def vdom(self, text, dom):
        """a __m128 expression as the operand type of an intrinsic of that domain"""
        if dom == "f":
            return text
        self.need_xmm2 = True
        back, to = ("_mm_castsi128_ps", "_mm_castps_si128") if dom == "i" else ("_mm_castpd_ps", "_mm_castps_pd")
        inner = self._wrapped(text, back)
        return inner if inner is not None else "%s(%s)" % (to, text)

    def vres(self, text, dom):
        if dom == "f":
            return text
        self.need_xmm2 = True
        return "%s(%s)" % ("_mm_castsi128_ps" if dom == "i" else "_mm_castpd_ps", text)

    def vtext(self, v):
        t = self.ex(v)
        if t[1][0] != "v":
            raise Unsupported("scalar where a 128-bit value is needed")
        return t[0]

    def svec(self, s):
        """text of a vector whose low element is the scalar s"""
        if s.op == "vlow":
            return self.vtext(s.a[0])
        t = self.ex(s)
        if t[1][0] != "f":
            raise Unsupported("integer in an xmm element")
        if t[1][1] == 32:
            return "_mm_set_ss(%s)" % t[0]
        self.need_xmm2 = True
        return "_mm_castpd_ps(_mm_set_sd(%s))" % t[0]

    SS_OPS = {"fadd": "_mm_add_ss", "fsub": "_mm_sub_ss", "fmul": "_mm_mul_ss", "fdiv": "_mm_div_ss",
              "fmin": "_mm_min_ss", "fmax": "_mm_max_ss"}

    def vex(self, v):
        self.need_xmm = True
        op = v.op
        V128 = ("v", 128)
        if op == "vop":
            name, imm, sig, din, dout = v.x
            args = []
            for a, k in zip(v.a, sig):
                if k == "v":
                    args.append(self.vdom(self.vtext(a), din))
                else:
                    t = self.ex(a, True)
                    if t[1][0] != "i":
                        raise Unsupported("float where an integer is needed")
                    args.append(self.cast(t, ("i", 32, True))[0])
            if imm is not None:
                args.append(str(imm))
            return (self.vres("%s(%s)" % (name, ", ".join(args)), dout), V128, 0)
        if op == "vint":
            name, imm, dom = v.x
            args = [self.vdom(self.vtext(v.a[0]), dom)]
            if imm is not None:
                args.append(str(imm))
            return ("%s(%s)" % (name, ", ".join(args)), ("i", 32, True), 0)
        if op == "vss":
            return (self.svec(v.a[0]), V128, 0)
        if op == "vset1":
            t = self.ex(v.a[0])
            if t[1] != ("f", 32):
                raise Unsupported("broadcast of a non-float")
            return ("_mm_set1_ps(%s)" % t[0], V128, 0)
        if op == "vlow":
            t = self.vtext(v.a[0])
            if v.w == 32:
                return ("_mm_cvtss_f32(%s)" % t, ("f", 32), 0)
            self.need_xmm2 = True
            return ("_mm_cvtsd_f64(%s)" % self.vdom(t, "d"), ("f", 64), 0)
        if op == "vlo":
            # the low element replaced: _mm_<op>_ss(U, b) when the scalar was computed from U's own low element
            U, sc = v.a
            if sc.w != 32:
                raise Unsupported("double scalar merged into a vector")
            u = self.vtext(U)
            if sc.op in self.SS_OPS and sc.id not in self.vname and sc.a[0].op == "vlow" and sc.a[0].a[0] is U:
                return ("%s(%s, %s)" % (self.SS_OPS[sc.op], u, self.svec(sc.a[1])), V128, 0)
            return ("_mm_move_ss(%s, %s)" % (u, self.svec(sc)), V128, 0)
        raise Unsupported("expression %s" % op)

    def _bitmerge(self, v):
        """`((a ^ b) & M) ^ b` is what the compiler makes of `(b & ~M) | (a & M)`: the masked bits of a put into
        b (a 16-bit count kept in the low half of a word). Read back as the instructions stand it compiles to
        another order (movzx ahead of the second xor); 3 matched and 3 development functions."""
        if v.w not in (32, 64) or len(v.a) != 2:
            return None
        for inner, b in ((v.a[0], v.a[1]), (v.a[1], v.a[0])):
            m, q = None, inner
            if q.op == "zext" and q.a[0].op == "trunc" and q.a[0].w in (8, 16):
                m = (1 << q.a[0].w) - 1
                q = q.a[0].a[0]
            elif q.op == "and" and q.a[1].op == "const":
                m = q.a[1].x
                q = q.a[0]
            if m is None or q.op != "xor" or len(q.a) != 2 or self.var(q) is not None:
                continue
            if q.a[1] is b:
                a = q.a[0]
            elif q.a[0] is b:
                a = q.a[1]
            else:
                continue
            tb, ta = self.ex(b), self.ex(a)
            if tb[1][0] != "i" or ta[1][0] != "i":
                continue
            full = (1 << v.w) - 1
            return ("(%s & %#x) | (%s & %#x)" % (P(tb, 2), full & ~m, P(ta, 2), m), ("i", v.w, False), 9)
        return None

    def _narrow_result(self, r, w):
        """an 8 / 16-bit operation computes in int in C: cast the result back"""
        if w >= 32:
            return r
        return ("(%s)(%s)" % (ITYPE[(w, False)], r[0]), ("i", w, False), 1)

    def _load_sign(self, v):
        d = self.votes.get(v.id)
        if d and (d[0] or d[1]):
            return d[0] >= d[1] if d[0] != d[1] else True
        return None

    def _and64(self, v):
        """a 64-bit AND with a mask below 2^31 is computed in the 32-bit register and read through the implicit
        zero extension (measured: `inc rdx; and edx, 0xfff; lea rbx, [rcx+rdx*8]`): when the masked operand is a
        64-bit computation, the source AND was 64 bits wide (a 32-bit source AND narrows that computation too)"""
        if v.w != 64 or v.x != "imp":
            return None
        n = v.a[0]
        if n.op != "and" or n.w != 32 or n.id in self.vname or n.a[1].op != "const" or n.a[1].x >= 0x80000000:
            return None
        t = n.a[0]
        if t.op != "trunc" or t.id in self.vname:
            return None
        x = t.a[0]
        if x.w != 64 or x.op not in ("add", "sub", "mul", "ea", "shl", "shr", "sar", "neg", "not", "ilock"):
            return None
        tx = self.ex(x, False)
        if tx[1][0] != "i" or tx[1][1] != 64:
            return None
        return ("%s & %s" % (P(tx, 7), self.hexnum(n.a[1].x)), ("i", 64, tx[1][2]), 7)

    def binop(self, v, want=None):
        op = v.op
        a, b = v.a
        w = v.w
        if op == "add" and b.op == "const" and sval(b) < 0 and b.x != (1 << (w - 1)):
            op, b = "sub", const(-sval(b), w)
        elif op == "sub" and b.op == "const" and sval(b) < 0 and b.x != (1 << (w - 1)):
            op, b = "add", const(-sval(b), w)
        if op == "add" and a.op == "const" and b.op != "const":
            a, b = b, a
        if op in ("add", "mul", "and", "or", "xor") and b.op != "const" and a.op != "const":
            key = ("commute", v.ins)
            self.sites.setdefault(key, "operand order of %s at ins %s" % (op, v.ins))
            if (self.opt["commute"] == "swap") != (key in self.flip):
                a, b = b, a
        sym, pr = BINOP[op]
        ta = self.ex(a, want)
        if b.op == "const":
            if op in ("and", "or", "xor"):
                x = b.x
                if w >= 32 and sval(b) < 0 and sval(b) >= -0x10000 and op == "and":
                    tb = ("~%s" % self.hexnum(~x & mask(w)), ("i", w, True), 1)
                else:
                    sfx = "" if w < 64 or x < 0x80000000 else "ui64"
                    if w == 32 and x >= 0x80000000:
                        sfx = "u"
                    tb = (self.hexnum(x) + sfx, ("i", w, not sfx), 0)
            else:
                tb = self.lit(b, ta[1][2] if ta[1][0] == "i" else None, True)
        else:
            tb = self.ex(b, want)
        if ta[1][0] != "i" or tb[1][0] != "i":
            raise Unsupported("integer operation on a float value")
        # both operands at the operation's width (C would otherwise compute in int or convert with a sign)
        ww = max(w, 32)
        if ta[1][1] < ww and a.op != "const":
            ta = self.cast(ta, ("i", ww, ta[1][2])) if ta[1][1] >= 32 or ww == 64 else ta
        if tb[1][1] < ww and b.op != "const":
            tb = self.cast(tb, ("i", ww, tb[1][2])) if tb[1][1] >= 32 or ww == 64 else tb
        if a.op == "const" and b.op == "const" and w == 64:
            ta = self.lit(a, None, False)
        s = ta[1][2] and tb[1][2]
        r = ("%s %s %s" % (P(ta, pr), sym, P(tb, pr - 1 if op in ("sub",) else pr - (0 if op in ("add", "mul", "and", "or", "xor") else 1))),
             ("i", ww, s), pr)
        return self._narrow_result(r, w)

    def ea_int(self, v):
        """a lea-shaped value base + index * scale + disp as integer arithmetic"""
        hb, hi, sc, disp = v.x
        w = v.w
        terms = []
        k = 0
        base = index = None
        if hb:
            base = v.a[0]
            k = 1
        if hi:
            index = v.a[k]
        if base is not None and index is not None and core(base) is core(index):
            t = self.ex(base)
            t = self._w(t, w)
            r = ("%s * %d" % (P(t, 2), sc + 1), ("i", w, t[1][2]), 2)
        else:
            r = None
            if base is not None:
                r = self._w(self.ex(base), w)
            if index is not None:
                t = self._w(self.ex(index), w)
                if sc != 1:
                    t = ("%s * %d" % (P(t, 2), sc), t[1], 2)
                r = t if r is None else ("%s + %s" % (P(r, 3), P(t, 2)), ("i", w, r[1][2] and t[1][2]), 3)
        if disp:
            d = disp
            if w == 32:
                d = d & 0xffffffff
                if d >= 0x80000000:
                    d -= 1 << 32
            r = ("%s %s %s" % (P(r, 3), "+" if d > 0 else "-", self.num(abs(d))), r[1], 3)
        return r

    def _w(self, t, w):
        if t[1][0] != "i":
            raise Unsupported("address arithmetic on a float")
        if t[1][1] != w and not (t[1][1] < 32 and w == 32):
            return self.cast(t, ("i", w, t[1][2]))
        return t

    # ---- conditions
    def cond(self, f, cc, neg=False):
        """(text, bool type, precedence) of condition cc over the flags value f; neg: the opposite"""
        bt = ("i", 8, False)
        if f.op != "flags":
            raise Unsupported("condition on %s" % f.op)
        k = f.x
        if k == "fcmp":
            a, b = self.ex(f.a[0]), self.ex(f.a[1])
            if cc in ("p", "np"):
                raise Unsupported("parity jump (unordered compare)")
            sym = {"a": ">", "ae": ">=", "b": "<", "be": "<=", "e": "==", "ne": "!="}.get(cc)
            if sym is None:
                raise Unsupported("float condition %s" % cc)
            t = ("%s %s %s" % (P(a, 4), sym, P(b, 4)), bt, 6 if cc in ("e", "ne") else 5)
            return ("!(%s)" % t[0], bt, 1) if neg else t
        if neg:
            cc = rcfn.NEG[cc]
        if k == "cmp":
            a, b = f.a[0], f.a[1]
            if len(f.a) == 3 and cc in ("e", "ne", "s", "ns"):
                # flags of a sub / dec: the source tests the result (`x - 1 == 0`), also when nothing else uses
                # it; `x == 1` compiles to cmp (compiled probes dec0 / eq1; 3 sample functions, none exact before)
                return self._cmp0(f.a[2], cc)
            if cc in ("s", "ns"):
                # sign of the difference
                d = V("sub", [a, b], f.w, "i", None, f.ins)
                return self._cmp0(d, cc)
            return self._cmp(a, b, cc, f.w)
        if k == "test":
            a, b = f.a
            if a is b:
                return self._cmp0(a, cc)
            m = V("and", [a, b], f.w, "i", None, f.ins)
            return self._cmp0(m, cc)
        if k == "res":
            return self._cmp0(f.a[0], cc)
        if k == "neg":
            if cc in ("e", "ne"):
                return self._cmp0(f.a[1], cc)
            if cc in ("b", "ae"):
                return self._cmp0(f.a[1], "ne" if cc == "b" else "e")
            return self._cmp0(f.a[0], cc)
        if k == "bt":
            a, n = f.a
            if cc not in ("b", "ae") or n.op != "const":
                raise Unsupported("bt condition %s" % cc)
            m = V("and", [a, const(1 << n.x, f.w)], f.w, "i", None, f.ins)
            return self._cmp0(m, "ne" if cc == "b" else "e")
        raise Unsupported("flags of %s" % k)

    def _cmp(self, a, b, cc, w):
        bt = ("i", 8, False)
        want = True if cc in SIGNED_CC else False if cc in UNSIGNED_CC else None
        # compare shortening (SmdShortenReplace / PpCanShortenTest): a compare of a masked wide value with a
        # constant is done on the low byte / word when the mask and the constant fit. The AND stays wide in the
        # game, so the source compared the wide value (a narrow source compare narrows the AND as well).
        if w < 32 and b.op == "const" and a.op == "trunc" and a.id not in self.vname:
            inner = a.a[0]
            while inner.op == "trunc" and inner.id not in self.vname:
                inner = inner.a[0]
            if inner.op == "and" and inner.w >= 32 and inner.a[1].op == "const" and inner.id not in self.vname:
                m = inner.a[1].x & mask(inner.w)
                lim = (1 << (w - 1)) - 1 if cc in SIGNED_CC else (1 << w) - 1
                if m <= lim and (b.x & mask(w)) <= lim:
                    a, b, w = inner, const(b.x & mask(w), inner.w), inner.w
        if a.op == "const" and b.op != "const":
            tb = self.ex(b, want)
            ta = self.lit(a, tb[1][2] if want is None else want, True)
        else:
            ta = self.ex(a, want)
            tb = self.lit(b, ta[1][2] if want is None else want, True) if b.op == "const" else self.ex(b, want)
        if ta[1][0] != "i" or tb[1][0] != "i":
            raise Unsupported("integer compare of a float value")
        if want is not None:
            if ta[1][2] != want and a.op != "const":
                ta = self.cast(ta, ("i", ta[1][1], want))
            if tb[1][2] != want and b.op != "const":
                tb = self.cast(tb, ("i", tb[1][1], want))
            if b.op == "const" and tb[1][2] != want:
                tb = self.lit(b, want, True)
        elif b.op != "const" and a.op != "const" and ta[1][2] != tb[1][2] and ta[1][1] < 32:
            tb = self.cast(tb, ta[1])
        if w >= 32:
            if ta[1][1] < w and a.op != "const":
                ta = self.cast(ta, ("i", w, ta[1][2]))
            if tb[1][1] < w and b.op != "const":
                tb = self.cast(tb, ("i", w, tb[1][2]))
        return ("%s %s %s" % (P(ta, 4), CMP[cc], P(tb, 4)), bt, 6 if cc in ("e", "ne") else 5)

    def _cmp0(self, a, cc):
        bt = ("i", 8, False)
        if cc in ("e", "ne"):
            t = self.ex(a)
            if t[1][0] != "i":
                raise Unsupported("integer test of a float value")
            if a.op == "cond" or (core(a).op == "cond" and a.op in ("zext",)):
                return t if cc == "ne" else ("!%s" % P(t, 1), bt, 1)
            if self.opt["cmpzero"] == "plain":
                return (t[0], bt, t[2]) if cc == "ne" else ("!%s" % P(t, 1), bt, 1)
            return ("%s %s 0" % (P(t, 4), CMP[cc]), bt, 6)
        if cc in ("s", "l"):
            sym = "<"
        elif cc in ("ns", "ge"):
            sym = ">="
        elif cc == "le":
            sym = "<="
        elif cc == "g":
            sym = ">"
        elif cc in ("b",):
            return ("false", bt, 0)
        elif cc in ("ae",):
            return ("true", bt, 0)
        elif cc == "be":
            return self._cmp0(a, "e")
        elif cc == "a":
            return self._cmp0(a, "ne")
        else:
            raise Unsupported("condition %s on a result" % cc)
        t = self.ex(a, True)
        if not t[1][2]:
            t = self.cast(t, ("i", t[1][1], True))
        return ("%s %s 0" % (P(t, 4), sym), bt, 5)

    # ---- memory
    def memty(self, w, t, want):
        if t == "f":
            return ("f", w)
        if t == "v":
            return ("v", 128)
        s = want if want is not None else (w != 8 and self.opt["sign"] == "signed")
        return ("i", w, bool(s))

    def lval(self, a, w, t, want=None, kind=None):
        """agent 6 (form nulltest, rcdec._nulltest_vals): inside a dereference's address a pointer that is tested
        for null later is written as its own expression, not its variable"""
        nt = getattr(self, "_nulltest", None)
        if not nt:
            return self._lval0(a, w, t, want, kind)
        old = getattr(self, "_nt_now", frozenset())
        self._nt_now = nt
        try:
            return self._lval0(a, w, t, want, kind)
        finally:
            self._nt_now = old

    def _lval0(self, a, w, t, want=None, kind=None):
        ty = self.memty(w, t, want)
        if ty[0] == "v":
            self.need_xmm = True
        T = self.tname(ty)
        if a.op == "ga":
            g = self.glob(a.x, ty)
            if g["ty"] == ty:
                return (g["name"], ty, 0)
            return ("*(%s *)&%s" % (T, g["name"]), ty, 1)
        if a.op == "stk":
            if a.x in self.sem.volslots:           # a scalar the function keeps in memory: a volatile access
                return ("*(volatile %s *)%s" % (T, self.lptr(a.x)), ty, 1)
            return ("*(%s *)%s" % (T, self.lptr(a.x)), ty, 1)
        if a.op == "ea":
            hb, hi, sc, disp = a.x
            base = core(a.a[0]) if hb else None
            if base is not None and base.op in ("ga", "stk") and base.id not in self.vname:
                ptr = self.lptr(base.x, True) if base.op == "stk" else "(char *)&%s" % self.glob(base.x, None)["name"]
                rest = ""
                if hi:
                    it = self._w(self.ex(a.a[1]), 64)
                    rest += " + %s" % (P(it, 2) if sc == 1 else "%s * %d" % (P(it, 2), sc))
                if disp:
                    rest += " %s %s" % ("+" if disp > 0 else "-", self.num(abs(disp)))
                return ("*(%s *)(%s%s)" % (T, ptr, rest), ty, 1)
            it = self.ea_int(a)
            return ("*(%s *)(%s)" % (T, it[0]), ty, 1)
        it = self.ex(a)
        if it[1][0] != "i":
            raise Unsupported("address is a float")
        it = self._w(it, 64)
        return ("*(%s *)%s" % (T, P(it, 0)), ty, 1)

    def memform(self, r, a, ins):
        """site decision "memform": the access written as a direct dereference `*(T *)(p + c)` or through an
        element access `((T *)(p + c))[0]`. The front end gives the two forms different alias information; the
        scheduler (DagChkMemrefDefs -> ItfPasInterf) may move a direct access past other accesses to the same
        base, an element access keeps its place."""
        if a.op == "stk" or (a.op == "ea" and a.x[0] and core(a.a[0]).op == "stk") or r[1][0] == "v":
            return r
        key = ("memform", ins)
        self.sites.setdefault(key, "memory access at ins %s: direct or element form" % (ins,))
        if (self.opt["memform"] == "element") == (key in self.flip):
            return r
        t = r[0]
        if t.startswith("*("):
            return ("(%s)[0]" % t[1:], r[1], 0)
        return ("(&%s)[0]" % t, r[1], 0)

    def glob(self, va, ty):
        g = self.globals.get(va)
        if g is None:
            g = self.globals[va] = {"name": "DAT_%x" % va, "ty": ty, "va": va}
        elif g["ty"] is None and ty is not None:
            g["ty"] = ty
        return g

    def gaddr(self, va):
        """the address of a global / function / string literal as an integer expression"""
        im = self.fn.im
        rva = va - im.base
        sec = None
        for name, r, vsz, raw, rsz in im.secs:
            if r <= rva < r + max(vsz, rsz):
                sec = name
        if sec == ".text":
            c = self.callees.get(va)
            if c is None:
                c = self.callees[va] = {"name": "FUN_%x" % va, "ret": None, "params": [], "addr_only": True}
            return ("(__int64)&%s" % c["name"], ("i", 64, True), 1)
        if sec == ".rdata" and va not in self.globals:
            s = self._cstring(va)
            if s is not None:
                return ("(__int64)%s" % s, ("i", 64, True), 1)
        g = self.glob(va, None)
        return ("(__int64)&%s" % g["name"], ("i", 64, True), 1)

    def _cstring(self, va):
        im = self.fn.im
        try:
            raw = im.read(va, 512)
        except ValueError:
            return None
        n = raw.find(b"\0")
        if n < 2 and not (n == 1 and 0x20 <= raw[0] < 0x7f):
            return None
        s = raw[:n]
        if any(c < 0x20 and c not in (9, 10, 13) or c >= 0x7f for c in s):
            return None
        out = []
        for c in s:
            ch = chr(c)
            if ch == "\\":
                out.append("\\\\")
            elif ch == '"':
                out.append('\\"')
            elif c == 10:
                out.append("\\n")
            elif c == 13:
                out.append("\\r")
            elif c == 9:
                out.append("\\t")
            elif ch == "?":
                out.append("\\?")
            else:
                out.append(ch)
        return '"%s"' % "".join(out)

    def local(self, off):
        o = self._obj(off)
        if o is None:
            raise Unsupported("stack address outside a known local (%+#x)" % off)
        name = self.lname.get(o[0])
        if name is None:
            if o[0] in self.sem.homes and self.sem.homes[o[0]] < len(self.params):
                i = self.sem.homes[o[0]]
                name = self.pname[i]
                self.param_mem.add(i)
            elif o[0] >= 0x28 and (o[0] - 8) // 8 < len(self.params):
                i = (o[0] - 8) // 8                        # a stack parameter whose address is taken
                name = self.pname[i]
                self.param_mem.add(i)
            elif o[0] >= 8:
                name = "loc_h%x" % o[0]                    # a local the compiler put into the home area
            else:
                name = "loc_%x" % -o[0]
            self.lname[o[0]] = name
        return o, name

    def lptr(self, off, as_char=False):
        o, name = self.local(off)
        d = off - o[0]
        if d or as_char:
            return "((char *)&%s + %d)" % (name, d) if d else "(char *)&%s" % name
        return "&%s" % name

    def laddr(self, off):
        o, name = self.local(off)
        d = off - o[0]
        if d:
            return ("(__int64)&%s + %d" % (name, d), ("i", 64, True), 3)
        return ("(__int64)&%s" % name, ("i", 64, True), 1)

    # ---- calls
    def callee(self, c):
        tgt = c.x["target"]
        args = c.x["args"]
        sig = c.x.get("sig")
        ptys = []
        sw = c.x.get("sw") or {}
        for i, (val, kind, pt) in enumerate(args):
            if kind == "r" and val.t == "i" and sw.get(i) in (8, 16, 32, 64) and sw[i] != val.w:
                # a stack argument: the parameter has the width of the store into the argument slot
                w = sw[i]
                ptys.append(("i", w, pt[2] if pt and pt[0] == "i" and pt[1] == w else self._arg_sign(val)))
                continue
            if kind == "x":
                w = val.w if val.t == "f" else (pt[1] if pt and pt[0] == "f" else 32)
                ptys.append(("f", w))
            elif val.t == "f":
                ptys.append(("f", val.w))
            elif val.t == "v":
                ptys.append(("v", 128))
            else:
                s = pt[2] if pt and pt[0] == "i" and pt[1] == val.w else self._arg_sign(val)
                ptys.append(("i", val.w, s))
        rty = self._call_ret_ty(c)
        if tgt is None:
            return {"name": None, "ret": rty, "params": ptys}
        d = self.callees.get(tgt)
        if d is None or d.get("addr_only"):
            d = self.callees[tgt] = {"name": "FUN_%x" % tgt, "ret": rty, "params": ptys, "noreturn": False}
        else:
            # one declaration for every call site: the widest reading wins, constants adapt
            for i, t in enumerate(ptys):
                if i >= len(d["params"]):
                    d["params"].append(t)
                elif d["params"][i] != t:
                    o = d["params"][i]
                    if o[0] == "i" and t[0] == "i" and t[1] > o[1] and args[i][0].op != "const":
                        d["params"][i] = t
            if d["ret"] is None and rty is not None:
                d["ret"] = rty
        return d

    def _arg_sign(self, val):
        c = core(val)
        if c.id in self.vty and self.vty[c.id][0] == "i":
            return self.vty[c.id][2]
        return True

    def _call_ret_ty(self, c):
        for which in ("rax", "xmm0"):
            for u in self._users.get(c.id, ()):
                if u.op == "ret" and u.x == which and u.id in self.live:
                    if u.t == "f":
                        return ("f", u.w)
                    if u.t == "v":
                        return ("v", 128)
                    sig = c.x.get("sig")
                    rt = sig["ret"] if sig else None
                    s = rt[2] if rt and rt[0] == "i" and rt[1] == u.w else self.sign_of(u)
                    return ("i", u.w, s)
        return None

    def call_text(self, c):
        d = self.callee(c)
        args = c.x["args"]
        texts = []
        for i, (val, kind, pt) in enumerate(args):
            want = d["params"][i] if i < len(d["params"]) else None
            t = self.ex(val, want[2] if want and want[0] == "i" else None, True)
            if want and want[0] != t[1][0]:
                raise Unsupported("argument kind mismatch (float / integer)")
            if want and want[0] == "f" and t[1][1] != want[1]:
                t = self.cast(t, want)
            if want and want[0] == "i" and t[1][1] > want[1]:
                t = self.cast(t, want)
            texts.append(t[0])
        rty = d["ret"]
        if d["name"] is None:
            fv = self.ex(c.a[0])
            fv = self._w(fv, 64)
            proto = "%s (*)(%s)" % (self.tname(rty) if rty else "void", ", ".join(self.tname(p) for p in d["params"]))
            return ("((%s)%s)(%s)" % (proto, P(fv, 1), ", ".join(texts)), rty or ("i", 64, True), 0)
        return ("%s(%s)" % (d["name"], ", ".join(texts)), rty or ("i", 64, True), 0)

    def ilock_text(self, v):
        self.need_intrin = True
        k = v.x
        w = v.w
        if w not in (32, 64):
            raise Unsupported("interlocked operation on %d bits" % w)
        sfx = "64" if w == 64 else ""
        pt = "__int64" if w == 64 else "long"
        ty = ("i", w, True)
        ptr = "(%s *)%s" % (pt, self._ptr_of(v.a[0]))
        if k == "inc":
            return ("_InterlockedIncrement%s(%s)" % (sfx, ptr), ty, 0)
        if k == "dec":
            return ("_InterlockedDecrement%s(%s)" % (sfx, ptr), ty, 0)
        if k == "xadd":
            a = self.ex(v.a[1], True, True)
            return ("_InterlockedExchangeAdd%s(%s, %s)" % (sfx, ptr, a[0]), ty, 0)
        if k == "xchg":
            a = self.ex(v.a[1], True, True)
            return ("_InterlockedExchange%s(%s, %s)" % (sfx, ptr, a[0]), ty, 0)
        if k == "cmpxchg":
            a, b = self.ex(v.a[1], True, True), self.ex(v.a[2], True, True)
            return ("_InterlockedCompareExchange%s(%s, %s, %s)" % (sfx, ptr, a[0], b[0]), ty, 0)
        if k in ("or", "and", "xor"):
            a = self.ex(v.a[1], True, True)
            return ("_Interlocked%s%s(%s, %s)" % (k.capitalize(), sfx, ptr, a[0]), ty, 0)
        if k in ("add", "sub"):
            a = self.ex(v.a[1], True, True)
            if k == "sub":
                a = ("-%s" % P(a, 1), a[1], 1)
            return ("_InterlockedExchangeAdd%s(%s, %s)" % (sfx, ptr, a[0]), ty, 0)
        if k in ("bts", "btr"):
            return ("_interlockedbittest%s%s(%s, %d)" % ("andset" if k == "bts" else "andreset", sfx, ptr, v.a[1].x),
                    ("i", 8, False), 0)
        raise Unsupported("lock %s" % k)

    def _ptr_of(self, a):
        """pointer-typed text for an address node"""
        if a.op == "ga":
            return "&%s" % self.glob(a.x, None)["name"]
        if a.op == "stk":
            return self.lptr(a.x)
        if a.op == "ea":
            hb, hi, sc, disp = a.x
            base = core(a.a[0]) if hb else None
            if base is not None and base.op in ("ga", "stk") and base.id not in self.vname:
                t = self.lval(a, 8, "i")
                return "&%s" % t[0][1:] if t[0].startswith("*(") else "&" + t[0]
            return "(%s)" % self.ea_int(a)[0]
        t = self._w(self.ex(a), 64)
        return P(t, 0)
