"""Statements, structured control flow and the final text for rc/rcdec.py.

Blocks are taken in the game's layout order (the compiler lays blocks out in source order; a rotated loop is a
do-while under a guard). A forward conditional jump over a region that nothing else enters is `if`, with `else`
when the region ends in a jump over the next closed region; a backward jump closes a loop; whatever does not fit
stays a goto, so every control flow graph has an emission.
"""
import re
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcfn  # noqa: E402
import rcsig  # noqa: E402
from rcfn import Unsupported, ARG_G, ARG_X  # noqa: E402
from rcsem import V, const, sval, is_const  # noqa: E402,F401
from rcemit import core, P, ITYPE, LEAF, fnum  # noqa: E402


class Flow:
    # ================================================================== statements
    def stmt(self, it):
        k = it["k"]
        if k == "eff":
            e = it["e"]
            if e.op == "store":
                return self._store(e)
            if e.op == "call":
                r = self._ret_node(e)
                if r is not None and r.id not in self.vname:
                    if len(self.uses.get(r.id, ())) == 1:
                        return None                        # folded into its one user
                t = self.call_text(e)
                if r is not None and r.id in self.vname:
                    name, ty = self.vname[r.id], self.vty[r.id]
                    if t[1][0] != ty[0]:
                        raise Unsupported("call result kind mismatch")
                    return "%s = %s;" % (name, t[0])
                return "%s;" % t[0]
            if e.op == "ilock":
                if e.id in self.live and e.id not in self.vname and len(self.uses.get(e.id, ())) == 1:
                    return None
                t = self.ilock_text(e)
                if e.id in self.vname:
                    return "%s = %s;" % (self.vname[e.id], t[0])
                return "%s;" % t[0]
            if e.op == "vread":
                ld = e.a[0]
                lv = self.lval(ld.a[0], ld.w, "i")
                return "(void)*(volatile %s *)&%s;" % (self.tname(lv[1]), lv[0])
            if e.op == "repstr":
                # rep stos / rep movs: the string intrinsics (they compile back to the rep instruction)
                self.need_intrin = True
                name, n = e.x
                et = {8: "unsigned char", 16: "unsigned short", 32: "unsigned long", 64: "unsigned __int64"}[n]
                cnt = self.ex(e.a[2], False)
                dst = "(%s *)%s" % (et, self._ptr_of(e.a[0]))
                if name.startswith("__stos"):
                    val = self.cast(self.ex(e.a[1], False), ("i", n, False))
                    return "%s(%s, %s, %s);" % (name, dst, val[0], cnt[0])
                return "%s(%s, (const %s *)%s, %s);" % (name, dst, et, self._ptr_of(e.a[1]), cnt[0])
            if e.op == "intrin" and isinstance(e.x, str) and "|" in e.x:
                self.need_xmm = True
                name, hint = e.x.split("|")
                return "%s((char *)%s, %s);" % (name, self._ptr_of(e.a[0]), hint)
            if e.op == "intrin":
                self.need_intrin = True
                if e.w and e.id not in self.vname and len(self.uses.get(e.id, ())) == 1:
                    return None
                if e.a:
                    return "%s((char *)%s);" % (e.x, self._ptr_of(e.a[0]))
                if e.id in self.vname:
                    return "%s = %s();" % (self.vname[e.id], e.x)
                return "%s();" % e.x
            raise Unsupported("statement %s" % e.op)
        if k == "def":
            v = it["v"]
            name, ty = self.vname[v.id], self.vty[v.id]
            s = self._cond_assign(v, name, ty)
            if s is not None:
                return s
            t = self.ex(v, ty[2] if ty[0] == "i" else None, True, top=True)
            return "%s = %s;" % (name, self._conv(t, ty)[0])
        if k == "asg":
            name, ty = self.webname[it["web"]], self.webty[it["web"]]
            if it["web"] in self.pweb_asg:                 # site parmweb: the edge assigns the parameter
                i = self.pweb_asg[it["web"]]
                name, ty = self.pname[i], self.pty[i]
            s = self._cond_assign(it["v"], name, ty)
            if s is not None:
                return s
            t = self.ex(it["v"], ty[2] if ty[0] == "i" else None, True)
            rhs = self._conv(t, ty)[0]
            if rhs == name and name in self.pname.values():
                return None                                # a parameter that keeps its value (site parmweb)
            return "%s = %s;" % (name, rhs)
        raise Unsupported("item %s" % k)

    def _cond_assign(self, v, name, ty):
        """`x = c ? y : x` (a cmov that keeps the old value) is the conditional assignment `if (c) x = y;`.
        Written as a conditional expression the compiler adds `or reg, reg` ahead of the compare (compiled probes
        selfsel / ifsel). Site ("condasg", ins): the flip keeps the conditional expression."""
        if v.op != "select" or v.ins is None:
            return None
        want = ty[2] if ty[0] == "i" else None
        a, b = self.ex(v.a[1], want, True), self.ex(v.a[2], want, True)
        c = v.a[0]
        if b[0] == name and a[0] != name:
            ct, val = self.ex(c), a
        elif a[0] == name and b[0] != name and c.op == "cond":
            ct, val = self.cond(c.a[0], c.x, True), b
        else:
            return None
        key = ("condasg", v.ins)
        self.sites[key] = "cmov at ins %d keeps the old value: conditional assignment or conditional expression" % v.ins
        if key in self.flip:
            return None
        return "if (%s) %s = %s;" % (ct[0], name, self._conv(val, ty)[0])

    def _case_range(self, b):
        """(text of the switch value, first case value, last - first, condition code) when the branch of block b
        is the bound check of a switch whose cases are one run of values: `add reg, -c ; cmp reg, n ; ja / jbe`.
        The subtraction written out (`x - c > n`, `x < c || x > c + n`) compiles to `sub reg, c` instead (compiled
        probes sw_range / sw_hi against if_range / if_rng2 / if_rng3); for c = 1 both give `dec`, so that stays
        an `if`. Site ("caserange", ins): the flip keeps the `if`."""
        for e in self.sem.eff[b.idx]:
            if e.op != "jcc":
                continue
            c = e.a[0]
            f = c.a[0]
            if c.x not in ("a", "be") or f.op != "flags" or f.x != "cmp" or len(f.a) != 2:
                return None
            s, lim = f.a
            if s.op not in ("add", "sub") or s.ins is None or lim.op != "const" or not (0 < lim.x <= 63):
                return None
            x = self.fn.ins[s.ins]
            if x.mn != "add" or len(x.ops) != 2 or x.ops[1].k != "i" or s.w not in (32, 64):
                return None
            m = (1 << s.w) - 1
            iv = x.ops[1].val & m
            first = (-iv) & m
            if not (iv >> (s.w - 1)) or first < 2 or first + lim.x >= 1 << 31:
                return None
            if any(u is not f for u in self._users.get(s.id, ())):
                return None
            key = ("caserange", s.ins)
            self.sites[key] = "add of -%d and bound %d at ins %d: switch with a run of cases or a range test" % (
                first, lim.x, s.ins)
            if key in self.flip:
                return None
            t = self.ex(s.a[0], None, True)
            if t[1][0] != "i":
                return None
            if t[1][2]:
                t = self.cast(t, ("i", t[1][1], False))
            return (t[0], first, lim.x, c.x)
        return None

    @staticmethod
    def _case_switch(cr, inside, outside):
        """the switch statement for a case run: `inside` are the statements of the cases, `outside` those of the
        default (None: nothing); the part the game falls into comes first"""
        xt, first, n, cc = cr
        lab = " ".join("case %s:" % (v if v < 4096 else hex(v)) for v in range(first, first + n + 1))
        def body(lines):
            lines = list(lines)
            if not lines or not lines[-1].lstrip().startswith(("return", "goto ", "continue;")) or \
                    lines[-1].startswith(" "):
                lines.append("break;")
            return ["    " + s for s in lines]
        cases = [lab] + body(inside)
        dflt = (["default:"] + body(outside)) if outside is not None else []
        out = ["switch (%s)" % xt, "{"]
        out += (cases + dflt) if cc == "a" else (dflt + cases)      # ja: the cases are the fall-through part
        out.append("}")
        return out

    def _conv(self, t, ty):
        """an expression assigned to a variable of type ty: the kinds must agree, a narrower integer is extended
        by its own signedness in C, so make the extension explicit when the signs differ"""
        if t[1][0] != ty[0]:
            raise Unsupported("assignment between float and integer")
        if ty[0] == "i" and t[1][1] > ty[1]:
            return self.cast(t, ty)
        if ty[0] == "f" and t[1][1] != ty[1]:
            raise Unsupported("assignment between float and double")
        return t

    def _ret_node(self, c):
        for u in self._users.get(c.id, ()):
            if u.op == "ret" and u.id in self.live and (u.id in self.vname or self.uses.get(u.id)):
                return u
        return None

    def _store(self, e):
        a, val = e.a
        # a parameter stored to its own home slot in the prologue is the parameter itself
        if a.op == "stk" and a.x in self.sem.homes and core(val).op == "init":
            self.local(a.x)
            return None
        if e.t == "v":
            self.need_xmm = True
            rv = self.ex(val)
            if rv[1][0] != "v":
                raise Unsupported("128-bit store of a scalar")
            if e.x in ("movups", "movdqu", "movupd"):
                return "_mm_storeu_ps((float *)%s, %s);" % (self._ptr_of(a), rv[0])
            lv = self.lval(a, 128, "v")
            return "%s = %s;" % (lv[0], rv[0])
        if e.t == "i" and e.w == 32 and a.op == "stk" and core(val).op == "const" and \
                a.x not in self.sem.volslots and self.fn.ins[e.ins].ops[1].k == "i" and self._float_local(a.x):
            # a float constant stored to memory is an integer immediate of its bits; the compiler keeps float
            # zeros as immediates while int zeros share a zero register (probe 2026-12-22, agent 4): an
            # immediate store into a float local is the float assignment
            import struct
            return "%s = %s;" % (self.local(a.x)[1], fnum(struct.pack("<I", core(val).x & 0xffffffff)))
        want = None
        if val.t == "i" and core(val).id in self.vty and self.vty[core(val).id][0] == "i" and \
                self.vty[core(val).id][1] == e.w:
            want = self.vty[core(val).id][2]
        if want is None and e.w == 16 and e.t == "i" and core(val).op in ("add", "sub") and core(val).id in self.votes:
            want = self._load_sign(core(val))      # the store of a 16-bit +-1 has the sign its form shows
        if e.w == 16 and e.t == "i" and val.op == "const" and self.fn.ins[e.ins].ops[1].k == "i":
            # A 16-bit constant operand is moved to a 32-bit register by the compiler (SmdWidenImmediate), so a
            # `mov word ptr [m], imm16` in the game was made later: two adjacent byte stores merged into one.
            site = ("imm16", e.ins)
            self.sites[site] = "16-bit immediate store at ins %d: two byte stores or one word store" % e.ins
            if (self.opt["imm16"] == "bytes") != (site in self.flip):
                out = []
                for n in (0, 1):
                    an = self._addr_plus(a, n)
                    lb = self.memform(self.lval(an, 8, "i", None), an, e.ins)
                    out.append("%s = %d;" % (lb[0], (val.x >> (8 * n)) & 0xff))
                return " ".join(out)
        lv = self.memform(self.lval(a, e.w, e.t, want), a, e.ins)
        if e.ins in self._unmerged_zeros():
            lv = self._volatile_lv(lv)
        rv = self.ex(val, lv[1][2] if lv[1][0] == "i" else None, True)
        if rv[1][0] != lv[1][0]:
            raise Unsupported("store between float and integer")
        if lv[1][0] == "f" and rv[1][1] != lv[1][1]:
            raise Unsupported("store between float and double")
        return "%s = %s;" % (lv[0], rv[0])

    def _param_copies(self):
        """A register parameter whose home slot's address escapes is re-read from that slot after the escape
        (the callee may write it); a later use of the entry register value (kept in a callee-saved register)
        means the source read a copy made before the escape (probe 2026-12-22, agent 4: `o = x; g(&x); use(o)`
        keeps o in rbx, `g(&x); use(x)` reloads x; uses before the escape are the same either way).
        -> [(param index, copy name)]; the entry value of such a parameter prints as the copy."""
        out = []
        homes = {off: i for off, i in self.sem.homes.items() if i < 4}
        if not homes:
            return out
        esc = set()

        def look(a, user, addr_ok):
            c = core(a)
            if c.op == "stk" and c.x in homes and not addr_ok:
                esc.add(homes[c.x])
        for v in self.live.values():
            for k, a in enumerate(v.a):
                look(a, v, v.op in ("load", "store") and k == 0)
            if v.op == "call":
                for raw, _k, _t in v.x.get("args") or ():
                    look(raw, v, False)
        for i in sorted(esc):
            if i >= len(self.params):
                continue
            kind = self.params[i][0]
            v = self._inits.get(ARG_G[i] if kind == "r" else ARG_X[i])
            if v is None or v.id not in self.live or self.vname.get(v.id) != self.pname[i]:
                continue
            if not any(u.op != "store" or core(u.a[0]).op != "stk" or core(u.a[0]).x not in homes
                       for u in self._users.get(v.id, ()) if u.id in self.live):
                continue
            name = "%s_c" % self.pname[i]
            self.vname[v.id] = name
            self.decl_order.append((-1, name, self.vty[v.id], False))
            out.append((i, name))
        return out

    def _unmerged_zeros(self):
        """Two adjacent 4-byte zero stores to one base, both from one zero register and with no other memory
        effect between them, are merged by the compiler into one 8-byte store; a volatile access to either one
        prevents it, as does a store in between (probe 2026-12-22, agent 4; constants other than zero are not
        merged). Such a pair in the bytes is a pair of volatile accesses. -> instruction indices of those stores"""
        if hasattr(self, "_uz"):
            return self._uz
        out = set()
        for b in self.fn.blocks:
            prev = None
            for e in self.sem.eff[b.idx]:
                if e.op != "store":
                    prev = None
                    continue
                cur = None
                a, val = e.a
                x = self.fn.ins[e.ins]
                if e.w == 32 and e.t == "i" and core(val).op == "const" and core(val).x == 0 and \
                        len(x.ops) == 2 and x.ops[1].k == "r" and a.op == "ea" and a.x[0] and not a.x[1]:
                    cur = (core(a.a[0]).id, a.x[3], x.ops[1].reg, e.ins)
                if prev is not None and cur is not None and prev[0] == cur[0] and prev[2] == cur[2] and \
                        abs(prev[1] - cur[1]) == 4:
                    out.add(prev[3])
                    out.add(cur[3])
                prev = cur
        self._uz = out
        return out

    @staticmethod
    def _volatile_lv(lv):
        t = lv[0]
        if t.startswith("*(") and not t.startswith("*(volatile"):
            return ("*(volatile " + t[2:], lv[1], lv[2])
        if t.startswith("((") and not t.startswith("((volatile"):
            return ("((volatile " + t[2:], lv[1], lv[2])
        return lv

    def _float_local(self, off):
        """the 4-byte frame object starting at off is declared float"""
        fc = self.__dict__.setdefault("_flocal", {})
        if off not in fc:
            o = self._obj(off)
            ok = o is not None and o[0] == off and o[1] - o[0] == 4 and not (off in self.sem.homes or off >= 0x28)
            if ok:
                self.local(off)
                ok = self._local_decl(off).startswith("float ")
            fc[off] = ok
        return fc[off]

    @staticmethod
    def _addr_plus(a, n):
        """the address value a + n bytes"""
        if n == 0:
            return a
        if a.op in ("stk", "ga"):
            return V(a.op, (), 64, "i", a.x + n, a.ins)
        if a.op == "ea":
            hb, hi, sc, disp = a.x
            return V("ea", list(a.a), 64, "i", (hb, hi, sc, disp + n), a.ins)
        return V("ea", [a], 64, "i", (True, False, 1, n), a.ins)

    _LIT = re.compile(r'^(-?(0x[0-9a-fA-F]+|\d+)(u|i64|ui64)?|\(__int64\)"[^"]*"|"[^"]*")$')

    def _sel_form(self, b, out, bstart, then, T, inner=()):
        """Two readings of `X = A; if (c) { X = B; }` (the then part only assigns joined variables) that the
        compiler merges into one branch (agent 4):
        site "sel2" (census 0x140bfca20): every assignment as a select, `X = c ? B : A;`, defaults A constant;
        site "splitcall" (census 0x140b80020): X is read once, by the call that starts the join block: the
        compiler merged two calls of the paths into one with the chosen argument (late tail merge), so the call
        is printed on both paths, `if (c) f(.., B, ..); else f(.., A, ..);`.
        -> the new `out` lines, or None"""
        ms = [re.match(r"^(\w+) = (.+);$", s) for s in then]
        if not then or not all(ms):
            return None
        names = [m.group(1) for m in ms]
        webn = {nm: r for r, nm in self.webname.items()}
        if len(set(names)) != len(names) or any(n not in webn for n in names):
            return None
        word = lambda n: re.compile(r"(?<![A-Za-z0-9_.])%s(?![A-Za-z0-9_])" % re.escape(n))  # noqa: E731
        # agent 5 (census 0x141c10940, probe scratch a5/t1.cpp): `x = A; if (c) x = K;` (K constant, 32 / 64-bit)
        # compiles to a cmov; `if (!c) x = A; else x = K;` and `x = c ? K : A` keep the branch over `mov r, K`.
        # A then part that is one constant assignment whose computed default is the statement right before the
        # `if` is therefore printed as if / else. Site "selelse" (key = the if's jcc): the default + if form.
        if len(names) == 1 and self._LIT.match(ms[0].group(2)):
            n0 = names[0]
            hit0 = [j for j in range(bstart, len(out)) if word(n0).search(out[j])]
            m0 = re.match(r"^%s = (.+);$" % re.escape(n0), out[hit0[-1]]) if hit0 else None
            ty0 = self.webty.get(webn[n0])
            if m0 is not None and len(hit0) == 1 and hit0[-1] == len(out) - 1 and not self._LIT.match(m0.group(1)) \
                    and not word(n0).search(m0.group(1)) and not word(n0).search(self.jcond(b, True)[0]) and \
                    ty0 is not None and ty0[0] in ("i", "p") and (ty0[0] == "p" or ty0[1] in (32, 64)) and \
                    "(" not in m0.group(1).replace("(__int64", "").replace("(unsigned", "").replace("(int", ""):
                key = ("selelse", b.end - 1)
                self.sites[key] = "if at ins %d over one constant assignment: if / else, or default + if" % (b.end - 1)
                self.site_pos[key] = [b.end - 1]
                if key not in self.flip:
                    return out[:-1] + ["if (%s)" % self.jcond(b)[0], "{", "    %s = %s;" % (n0, m0.group(1)), "}",
                                       "else", "{", "    " + then[0], "}"]
        dflt = {}
        for n in names:
            pat = word(n)
            hit = [j for j in range(bstart, len(out)) if pat.search(out[j])]
            if not hit:
                return None
            m = re.match(r"^%s = (.+);$" % re.escape(n), out[hit[-1]])
            if m is None or len(hit) != 1 or not self._LIT.match(m.group(1)):
                return None
            dflt[n] = (hit[-1], m.group(1))
        cond = self.jcond(b, True)[0]
        if any(word(n).search(cond) for n in names):
            return None
        key = ("sel2", b.end - 1)
        self.sites[key] = "if at ins %d that only assigns %d variable(s): one branch or selects" % (b.end - 1, len(names))
        self.site_pos[key] = [b.end - 1]
        keep = [s for j, s in enumerate(out) if j not in {d[0] for d in dflt.values()}]
        if key in self.flip:
            return self._sel_texts(b, out, bstart, names, ms, dflt, inner, word)
        if len(names) != 1 or not self.items.get(T.idx):
            return None
        n = names[0]
        r = webn[n]
        us = [u for p in self.webs.get(r, ()) for u in self._users.get(p.id, ())
              if u.id in self.live and u.op != "phi"]
        it0 = self.items[T.idx][0]
        if len(us) != 1 or it0["k"] != "eff" or it0["e"].op != "call" or us[0] is not it0["e"]:
            return None
        call = self.stmt(it0)
        if call is None or len(word(n).findall(call)) != 1:
            return None
        key = ("splitcall", b.end - 1)
        self.sites[key] = "call at ins %d with an argument chosen by the if at ins %d: one call or one per path" % (
            it0["e"].ins, b.end - 1)
        self.site_pos[key] = [b.end - 1, it0["e"].ins]
        if key not in self.flip:
            return None
        self._skip_first.add(T.idx)
        # the path that keeps the default first (the census source: `if (a) f(.., A, ..); else f(.., B, ..);`)
        return keep + ["if (%s)" % self.jcond(b)[0], "{", "    " + word(n).sub(lambda _m: dflt[n][1], call), "}",
                       "else", "{", "    " + word(n).sub(lambda _m: ms[0].group(2), call), "}"]

    def _sel_texts(self, b, out, bstart, names, ms, dflt, inner, word):
        """sel2: `X = c ? A : B` per variable, the condition that keeps the default first (`empty ? 0 : p`).
        Values named in this block only for the if (read nowhere outside it and only by the selects) are written
        out in them, and a later select repeats an earlier variable's expression (the census source recomputes
        both: `c ? 0 : p` / `c ? 0 : p + n`)"""
        region = {b.idx} | set(inner)
        inv = {}
        for vid, nm in self.vname.items():
            inv.setdefault(nm, set()).add(vid)
        drop = {d[0] for d in dflt.values()}
        sub = {}
        jc0 = self.jcond(b)[0]
        for j in range(bstart, len(out)):
            m = re.match(r"^(\w+) = (.+);$", out[j])
            if not m or m.group(1) in names or j in drop or not word(m.group(1)).search(jc0):
                continue
            vids = inv.get(m.group(1), set())
            if len(vids) != 1 or not all(v in self.named for v in vids):
                continue
            us = self.uses.get(next(iter(vids)), ())
            if not us or any(ub not in region for _u, ub, _p in us):
                continue
            sub[m.group(1)] = (j, m.group(2) if re.match(r"^[\w.]+$", m.group(2)) else "(%s)" % m.group(2))
        while True:                                        # a name still read by a kept line keeps its definition
            kept = [s for j, s in enumerate(out[bstart:], bstart) if j not in drop and
                    not any(j == sj for sj, _t in sub.values())]
            bad = [n for n in sub if any(word(n).search(s) for s in kept)]
            if not bad:
                break
            for n in bad:
                del sub[n]

        # a kept named address `p = a + i * 8;` is the base of the selects' accesses `*(T *)(a + i * 8 + c)`
        bases = []
        for j in range(bstart, len(out)):
            m = re.match(r"^(\w+) = ([^=;?]+ \+ [^=;?]+);$", out[j])
            if m and j not in drop and m.group(1) not in sub and m.group(1) not in names:
                bases.append((m.group(2) + " + ", m.group(1) + " + "))

        def expand(t):
            for _ in range(6):
                t2 = t
                for n, (_j, x) in sub.items():
                    t2 = word(n).sub(lambda _m, x=x: x, t2)
                if t2 == t:
                    break
                t = t2
            for e, nm in bases:
                t = t.replace("(" + e, "(" + nm)
            return t
        jc = expand(self.jcond(b)[0])
        jc = "(%s)" % jc if "?" in jc else jc
        lines, thenx = [], {}
        for n, m in zip(names, ms):
            e = expand(m.group(2))
            for n0, x0 in thenx.items():
                e = word(n0).sub(lambda _m, x0=x0: x0, e)
            thenx[n] = "(%s)" % e if not re.match(r"^[\w.]+$", e) else e
            lines.append("%s = %s ? %s : %s;" % (n, jc, dflt[n][1], e))
        gone = drop | {j for j, _t in sub.values()}
        return [s for j, s in enumerate(out) if j not in gone] + lines

    def block_stmts(self, b):
        # site parmweb: the joined variables take the (possibly swapped) parameters at the join
        out = ["%s = %s;" % (self.webname[r], self.pname[i]) for r, i in self.pweb_join.get(b.idx, ())]
        skip = b.idx in self._skip_first
        for it in self.items[b.idx]:
            if skip:
                skip = False
                continue
            s = self.stmt(it)
            if s:
                out.append(s)
        # parameters bound to joined variables (site parmweb) that trade values on one edge: `a = b; b = a;`
        # is a swap through a temporary
        pn = set(self.pname.values())
        for k in range(len(out) - 1):
            m1 = re.match(r"^(\w+) = (\w+);$", out[k])
            m2 = re.match(r"^(\w+) = (\w+);$", out[k + 1])
            if m1 and m2 and m1.group(1) in pn and m1.group(2) in pn and m2.group(1) == m1.group(2) and \
                    m2.group(2) == m1.group(1):
                x, y = m1.group(1), m1.group(2)
                i = [j for j, nm in self.pname.items() if nm == x][0]
                if "rc_swap" not in [d[1] for d in self.decl_order]:
                    self.decl_order.append((-1, "rc_swap", self.pty[i], False))
                out[k:k + 2] = ["rc_swap = %s;" % x, "%s = %s;" % (x, y), "%s = rc_swap;" % y]
                break
        return out

    # ================================================================== returns
    def is_pure_ret(self, b):
        # the synthetic exit of returns=merged is a join (the code after an `if`), not a return at each jump
        return b.term == "ret" and b.idx != getattr(self, "xret", None) and \
            [e.op for e in self.sem.eff[b.idx]] == ["retn"]

    def _retn(self, b):
        for e in self.sem.eff[b.idx]:
            if e.op == "retn":
                return e
        return None

    def ret_text(self, b, pred=None):
        """`return ...;` of return block b reached from block pred (None: by its own flow)"""
        e = self._retn(b)
        val = e.x.get("val")
        if val is None or self.ret_ty is None:
            return "return;"
        if pred is not None and b.idx in self.retphi:
            p = self.retphi[b.idx]
            val = self.fit(p.a[b.pred.index(pred.idx)], val.w) if p.t == "i" else p.a[b.pred.index(pred.idx)]
        t = self.ex(val, self.ret_cty[2] if self.ret_cty[0] == "i" else None, True)
        if t[1][0] != self.ret_cty[0]:
            raise Unsupported("return kind mismatch")
        if t[1][0] == "i" and t[1][1] > self.ret_cty[1]:
            t = self.cast(t, self.ret_cty)
        acc = self._ret_accum(val, e)
        if acc is not None:
            return "%s = %s; return (&%s)[0];" % (acc, t[0], acc)
        return "return %s;" % t[0]

    def _ret_accum(self, val, e):
        """site "retelem" (agent 4, census 0x141fc1080): a returned `x op y` whose x is a named accumulator read
        nowhere else is the accumulator's last update, returned through an element access `(&sum)[0]` (it decides
        the operand order of the last operation), against the folded `return x op y;`"""
        v = core(val)
        if v.id in self.vname or v.op not in self._ACC or len(v.a) != 2 or v.ins is None:
            return None
        x = core(v.a[0])
        n = self.vname.get(x.id)
        if n is None or n.endswith(".v") or x.id not in self.named or self.vty.get(x.id) != self.ty_of(v):
            return None
        us = self.uses.get(x.id, ())
        if len(us) != 1 or us[0][0].id != v.id:
            return None
        key = ("retelem", v.ins)
        self.sites[key] = "returned value at ins %d: the accumulator's last update returned through (&x)[0]" % v.ins
        return n if key in self.flip else None

    # ================================================================== structure
    def closed(self, lo, hi, entry):
        """nothing outside order[lo:hi] enters it except through order[lo] from position `entry`"""
        for k in range(lo, hi):
            b = self.order[k]
            if self.is_pure_ret(b):
                continue
            for p in b.pred:
                pp = self.pos[p]
                if lo <= pp < hi:
                    continue
                if k == lo and pp == entry:
                    continue
                return False
        return True

    def loop_end(self, k, hi, skip):
        """the last block of the outermost loop headed by order[k] inside [k, hi), or None"""
        head = self.order[k]
        best = None
        if head.idx == self._xret:
            return None                                    # the synthetic exit heads no loop
        for p in head.pred:
            pp = self.pos[p]
            if k <= pp < hi and (k, pp) not in skip:
                if best is None or pp > best:
                    best = pp
        while best is not None:
            ok = True
            for j in range(k + 1, best + 1):
                b = self.order[j]
                if self.is_pure_ret(b):
                    continue
                for p in b.pred:
                    if not k <= self.pos[p] <= best:
                        ok = False
            if ok:
                return best
            cands = [self.pos[p] for p in head.pred if k <= self.pos[p] < best and (k, self.pos[p]) not in skip]
            best = max(cands) if cands else None
        return None

    def jcond(self, b, neg=False):
        t = self._sc.get(b.idx)
        if t is not None:                                  # conds=compound: `a && b`, `a || b`
            s, pr = self._sc_text(t, neg)
            return (s, ("i", 8, False), pr)
        return self._jcond1(b, neg)

    def _jcond1(self, b, neg=False):
        for e in self.sem.eff[b.idx]:
            if e.op == "jcc":
                c = e.a[0]
                return self.cond(c.a[0], c.x, neg)
        raise Unsupported("block without its condition")

    # ================================================================== compound conditions (conds=compound)
    _sc = {}                                               # block idx -> condition tree of its branch

    def _sc_text(self, t, neg):
        """(text, precedence) of a condition tree: ("leaf", block) | (op, left, right); neg by De Morgan"""
        if t[0] == "leaf":
            c = self._jcond1(self.B[t[1]], neg)
            return c[0], c[2]
        if t[0] == "not":
            return self._sc_text(t[1], not neg)
        op = t[0]
        if neg:
            op = "&&" if op == "||" else "||"
        mine = 10 if op == "&&" else 11
        parts = []
        for k in t[1:]:
            s, pr = self._sc_text(k, neg)
            if pr > 9 and pr != mine:
                s = "(%s)" % s
            parts.append(s)
        return (" %s " % op).join(parts), mine

    def _sc_pair(self, X):
        """(Y, new successors of X, tree) when X's branch and the branch of Y (entered only from X, no statement of
        its own) share a target: one compound condition. Forward edges only; no switch bound checks or case runs."""
        pos, B = self.pos, self.B
        if X.term != "jcc" or X.succ[0] == X.succ[1] or X.idx in self.sw_guard or X.idx in self._xthru:
            return None
        if any(pos.get(s, -1) <= pos[X.idx] for s in X.succ):
            return None
        for i in (1, 0):
            Y = B[X.succ[i]]
            S = X.succ[1 - i]
            if Y.term != "jcc" or Y.pred != [X.idx] or Y.succ[0] == Y.succ[1] or Y.idx in self.sw_guard or \
                    Y.idx == self._xret or Y.idx in self._xthru or S not in Y.succ:
                continue
            if any(pos.get(s, -1) <= pos[Y.idx] or pos.get(s, -1) <= pos[X.idx] for s in Y.succ):
                continue
            if i == 1 and pos[Y.idx] != pos[X.idx] + 1:
                continue
            if self._case_range(X) is not None or self._case_range(Y) is not None:
                continue
            if self.block_stmts(Y):
                continue
            # a return block reached from both with its own value per edge stays two tests
            if S in getattr(self, "retphi", {}):
                continue
            lx = self._sc.get(X.idx, ("leaf", X.idx))
            ly = self._sc.get(Y.idx, ("leaf", Y.idx))
            nx = ("not", lx)
            ny = ("not", ly)
            if i == 1:                                     # X falls into Y; X jumps to S
                if S == Y.succ[0]:
                    return Y, [S, Y.succ[1]], ("||", lx, ly)
                return Y, [Y.succ[0], S], ("&&", nx, ly)
            if S == Y.succ[1]:                             # X jumps to Y; X falls into S
                return Y, [Y.succ[0], S], ("&&", lx, ly)
            return Y, [Y.succ[1], S], ("&&", lx, ny)
        return None

    def _sc_collapse(self, apply):
        """conds=compound: condition chains become one branch with a compound condition (repeated until no pair
        is left). apply False: only count the pairs (rcdec._plans offers conds=compound when there is one)"""
        n = 0
        while True:
            hit = None
            for X in self.order:
                r = self._sc_pair(X)
                if r is not None:
                    hit = (X, r)
                    break
            if hit is None:
                return n
            n += 1
            if not apply:
                return n
            X, (Y, succ, tree) = hit
            for s in Y.succ:
                sb = self.B[s]
                if X.idx in sb.pred:
                    sb.pred = [q for q in sb.pred if q != Y.idx]
                else:
                    sb.pred = [X.idx if q == Y.idx else q for q in sb.pred]
            for s in X.succ:
                if s != Y.idx and s not in succ:
                    self.B[s].pred = [q for q in self.B[s].pred if q != X.idx]
            X.succ = list(succ)
            self._sc[X.idx] = tree
            self.order = [b for b in self.order if b.idx != Y.idx]
            self.pos = {b.idx: k for k, b in enumerate(self.order)}
            for i in self._xthru:
                self.pos[i] = self.pos[self._xret]

    _xret = None                                           # returns=merged: the synthetic exit block (rcdec)
    _xthru = frozenset()                                   # empty blocks that only go on to it, left out of order

    def _exit_thru(self):
        """returns=merged: blocks with no statements whose only way on is the exit. They leave the layout order and
        jumps to them count as jumps to the exit (then early exits nest as `if` bodies). A block that is entered by
        falling into it may go only when nothing but such blocks stands between it and the exit"""
        X = self._xret
        blocks = self.fn.blocks
        if blocks[-1].idx != X:
            return frozenset()
        first = blocks[0].idx

        def empty(b):
            return b.idx not in (first, X) and b.term == "jmp" and b.succ == [X] and not self.items.get(b.idx)

        def falls_in(b):
            for q in b.pred:
                p = self.B[q]
                if (p.term == "fall" and p.succ and p.succ[0] == b.idx) or (p.term == "jcc" and p.succ[1] == b.idx):
                    return True
            return False
        out = set()
        j = len(blocks) - 2
        while j > 0 and empty(blocks[j]):
            out.add(blocks[j].idx)
            j -= 1
        for b in blocks[1:-1]:
            if b.idx not in out and empty(b) and not falls_in(b):
                out.add(b.idx)
        return frozenset(out)

    def _ret_tail(self, t):
        """a block without statements whose only way on is a return block: a jump to it is that return (the source
        returned there; the compiler put the value's register move in a block of its own)"""
        if t.term not in ("fall", "jmp") or len(t.succ) != 1 or self.block_stmts(t):
            return None
        r = self.B.get(t.succ[0])
        if r is None or not self.is_pure_ret(r):
            return None
        return r

    def _thru(self, t):
        """returns=merged: an empty block that only goes on to the exit stands for the exit"""
        return self.B[self._xret] if t.idx in self._xthru else t

    def jump(self, b, t, ctx):
        """the statement for control leaving block b to block t when it is not the natural flow"""
        t = self._thru(t)
        if self.is_pure_ret(t):
            return self.ret_text(t, b)
        r = self._ret_tail(t) if self.opt["flow"] != "goto" else None
        if r is not None:
            return self.ret_text(r, t)
        lp = ctx.get("loop")
        if lp is not None:
            if self.pos[t.idx] == lp[1] + 1 and lp[2] == "exit":
                return "break;"
            if lp[3] is not None and t.idx == lp[3]:
                return "continue;"
        self.labels.add(t.idx)
        return "goto L_%x;" % t.addr

    def seq(self, lo, hi, ctx):
        """statements of order[lo:hi]; ctx: follow (position control reaches after the region), loop, skip"""
        out = []
        order = self.order
        n = len(order)
        k = lo
        goto_mode = self.opt["flow"] == "goto"
        while k < hi:
            b = order[k]
            if not goto_mode:
                m = self.loop_end(k, hi, ctx["skip"])
                if m is not None:
                    out += self.loop(k, m, ctx)
                    k = m + 1
                    continue
            if b.idx in self.labels and k != ctx.get("nolabel"):
                out.append("L_%x:;" % b.addr)
            if self.is_pure_ret(b):
                # reached by falling in from the block before it (jumps to it became returns at their source)
                prev = order[k - 1] if k > 0 else None
                falls = prev is not None and b.idx in prev.succ and (prev.term == "fall" or (
                    prev.term == "jcc" and prev.succ[1] == b.idx))
                # the function's first block is reached by the call itself (a function that is only a return)
                first = b.idx == self.fn.blocks[0].idx
                if falls or first or b.idx in self.labels or b.idx in self._need_ret:
                    if not (k == n - 1 and self.ret_ty is None):
                        out.append(self.ret_text(b, prev if falls else None))
                k += 1
                continue
            bstart = len(out)
            out += self.block_stmts(b)
            if k == ctx.get("latch"):
                k += 1
                continue                                  # the loop statement prints this block's branch
            t = b.term
            if t == "jcc" and b.idx in self.sw_guard:
                k += 1                                     # the bound check of the switch in the next block
                continue
            if t == "switch":
                out += self.switch_text(b, ctx)
            elif t == "jcc":
                T = self._thru(self.B[b.succ[0]])
                tp = self.pos[T.idx]
                done = False
                lp = ctx.get("loop")
                # a jump to the block behind the enclosing loop leaves the loop: the blocks up to there include
                # the latch, so they are no `if` body (the jump is a `break`)
                leaves = lp is not None and tp == lp[1] + 1
                tfol = None
                if tp == ctx["follow"] and tp > hi and k + 1 < hi and not leaves and \
                        (T.idx == self._xret or not self._latch_in(ctx, k + 1, hi)):
                    # a jump to where control goes after this region anyway (the synthetic exit of returns=merged,
                    # or the code after the enclosing if / else): the rest of the region is the `if` body
                    tp, tfol = hi, tp
                if not goto_mode and not leaves and k + 1 < tp <= hi and self.closed(k + 1, tp, k) and \
                        not self._ret_differs(T, b, k + 1, tp):
                    last = order[tp - 1]
                    e = None
                    fol = None
                    if last.term == "jmp" and tp < hi:
                        E = self._thru(self.B[last.succ[0]])
                        ep = self.pos[E.idx]
                        if tp < ep <= hi and not self.is_pure_ret(E) and self.closed(tp, ep, k) and \
                                not self._enters(tp, ep, k + 1, tp):
                            e = fol = ep
                        elif ep == ctx["follow"] and ep >= hi and hi > tp and \
                                (E.idx == self._xret or not (lp is not None and ep == lp[1] + 1)) and \
                                self.closed(tp, hi, k) and not self._enters(tp, hi, k + 1, tp):
                            # a `then` part that leaves for where control goes after the region anyway (the exit of
                            # returns=merged, or the code after the enclosing if / else) makes the rest of the
                            # region the `else`
                            e, fol = hi, ep
                    sub = dict(ctx)
                    sub["latch"] = None
                    sub["nolabel"] = None
                    cr = self._case_range(b)
                    if cr is not None and lp is not None:
                        sub["loop"] = (lp[0], lp[1], "inner", lp[3])    # `break` would leave the switch
                    if e is not None:
                        sub["follow"] = fol
                        then = self.seq(k + 1, tp, sub)
                        els = self.seq(tp, e, sub)
                        if cr is not None:
                            # the fall-through part (then) holds the cases after `ja`, the default after `jbe`
                            out += self._case_switch(cr, then, els) if cr[3] == "a" else \
                                self._case_switch(cr, els, then)
                        else:
                            # site "asgjoin" (agent 5, census t41e 326-byte template): both arms end with the same
                            # constant assignment to one variable: written once after the if / else
                            tail = None
                            if then and els and then[-1] == els[-1] and re.match(r"^\w+ = [-\w.]+;$", then[-1]) and \
                                    self._LIT.match(then[-1].split(" = ", 1)[1][:-1]) and \
                                    then[-1].split(" = ")[0] in set(self.webname.values()):
                                key = ("asgjoin", b.end - 1)
                                self.sites[key] = "if / else at ins %d whose arms end with `%s`: once after the join" % (
                                    b.end - 1, then[-1])
                                self.site_pos[key] = [b.end - 1]
                                if key in self.flip:
                                    tail = then[-1]
                                    then, els = then[:-1], els[:-1]
                            out.append("if (%s)" % self.jcond(b, True)[0])
                            out.append("{")
                            out += ["    " + s for s in then]
                            out.append("}")
                            out.append("else")
                            out.append("{")
                            out += ["    " + s for s in els]
                            out.append("}")
                            if tail is not None:
                                out.append(tail)
                        k = e
                    else:
                        sub["follow"] = tp if tfol is None else tfol
                        if self.is_pure_ret(T):
                            self._need_ret.add(T.idx)      # the code after the `if` is this return
                        then = self.seq(k + 1, tp, sub)
                        sel = self._sel_form(b, out, bstart, then, T, [x.idx for x in order[k + 1:tp]]) \
                            if cr is None and not goto_mode else None
                        if sel is not None:
                            out[:] = sel
                        elif cr is not None:
                            out += self._case_switch(cr, then, None) if cr[3] == "a" else \
                                self._case_switch(cr, [], then)
                        else:
                            out.append("if (%s)" % self.jcond(b, True)[0])
                            out.append("{")
                            out += ["    " + s for s in then]
                            out.append("}")
                        k = tp
                    done = True
                if done:
                    continue
                if tp != k + 1:
                    cr = None if goto_mode else self._case_range(b)
                    if cr is not None:
                        sub = dict(ctx)
                        if lp is not None:
                            sub["loop"] = (lp[0], lp[1], "inner", lp[3])
                        j = [self.jump(b, T, sub)]
                        # ja: the jump leaves for the default; jbe: the jump is what the cases do
                        out += self._case_switch(cr, [], j) if cr[3] == "a" else self._case_switch(cr, j, None)
                    else:
                        out.append("if (%s)" % self.jcond(b)[0])
                        out.append("    " + self.jump(b, T, ctx))
                # the fall-through successor is the next block in layout
            elif t == "jmp":
                T = self._thru(self.B[b.succ[0]])
                tp = self.pos[T.idx]
                if self.is_pure_ret(T):
                    out.append(self.jump(b, T, ctx))
                elif tp == k + 1 or (tp == ctx["follow"] and k == hi - 1):
                    pass                                   # the natural flow
                else:
                    out.append(self.jump(b, T, ctx))
            elif t in ("ret", "tail"):                     # "tail": the block ends in a jump out of the function
                e = self._retn(b)
                if e.x.get("tail") is not None and self.ret_ty is None:
                    if k != n - 1:
                        out.append("return;")
                elif not (k == n - 1 and self.ret_ty is None):
                    out.append(self.ret_text(b))
            k += 1
        return out

    def switch_text(self, b, ctx):
        """the jump table dispatch at the end of block b as a switch statement: every case leaves with a jump (the
        case bodies follow in layout order under their labels), holes of the table go to the default"""
        e = None
        for q in self.sem.eff[b.idx]:
            if q.op == "switch":
                e = q
        if e is None:
            raise Unsupported("block without its switch")
        sw = e.x
        sub = dict(ctx)
        lp = ctx.get("loop")
        if lp is not None:
            sub["loop"] = (lp[0], lp[1], "inner", lp[3])    # `break` would leave the switch, not the loop
        idx = e.a[0]
        while idx.op in ("zext", "sext") and idx.a[0].w == 32:
            idx = idx.a[0]                                 # the table is indexed with the widened switch value
        t = self.ex(idx, None, True)
        if t[1][0] != "i":
            raise Unsupported("switch on a float")
        guard = self.sw_fold.get(b.idx)
        dflt = sw["default"] if guard is not None else None
        groups = {}
        for v, tgt in enumerate(sw["targets"]):
            if dflt is not None and tgt == dflt:
                continue
            groups.setdefault(tgt, []).append(v)
        out = ["switch (%s)" % t[0], "{"]
        for tgt, vals in groups.items():
            out.append(" ".join("case %d:" % v for v in vals))
            out.append("    " + self.jump(b, self.B[self.fn.first[tgt]], sub))
        out.append("default:")
        if dflt is not None:
            out.append("    " + self.jump(self.B[guard], self.B[self.fn.first[dflt]], sub))
        else:
            out.append("    __assume(0);")                 # no bound check in the game: the default is unreachable
        out.append("}")
        return out

    def _ret_differs(self, T, b, lo, hi):
        """True when T is a return block that returns another value from b's jump than from the region's fall into
        it: then `if (c) return x;` is the only form"""
        if not self.is_pure_ret(T) or T.idx not in self.retphi:
            return False
        return True

    @staticmethod
    def _latch_in(ctx, lo, hi):
        """does order[lo:hi] hold the latch of the enclosing loop (its branch is printed by the loop statement)"""
        lt = ctx.get("latch")
        lp = ctx.get("loop")
        return (lt is not None and lo <= lt < hi) or (lp is not None and lo <= lp[1] < hi)

    def _enters(self, lo, hi, a, e):
        """does a block of order[a:e] other than its last one jump into order[lo:hi]"""
        for k in range(a, e - 1):
            for s in self.order[k].succ:
                if lo <= self.pos[s] < hi:
                    return True
        return False

    def loop(self, k, m, ctx):
        order = self.order
        head, latch = order[k], order[m]
        sub = dict(ctx)
        sub["skip"] = ctx["skip"] | {(k, m)}
        sub["follow"] = m + 1
        sub["latch"] = m
        sub["depth"] = ctx.get("depth", 0) + 1
        sub["nolabel"] = k
        out = []
        if head.idx in self.labels:
            out.append("L_%x:;" % head.addr)
        if latch.term == "jcc" and latch.succ[0] == head.idx:
            only_cond = not self.items[latch.idx]
            sub["loop"] = (k, m, "exit", latch.idx if only_cond and m != k else None)
            body = self.seq(k, m + 1, sub)
            out.append("do")
            out.append("{")
            out += ["    " + s for s in body]
            out.append("} while (%s);" % self.jcond(latch)[0])
            return out
        if latch.term == "jmp" and latch.succ[0] == head.idx:
            sub["loop"] = (k, m, "exit", head.idx)
            body = self.seq(k, m + 1, sub)
            out.append("for (;;)")
            out.append("{")
            out += ["    " + s for s in body]
            out.append("}")
            return out
        raise Unsupported("loop latch %s" % latch.term)

    # ================================================================== text
    def text(self):
        fn = self.fn
        self._xret = getattr(self, "xret", None)
        self._xthru = self._exit_thru() if self._xret is not None else frozenset()
        ri = getattr(self, "ret_init_blocks", None)
        if ri and not all(q in self._xthru for q in ri):
            # the initial value helps only where all the paths that leave it drop out of the structure
            for q, its in ri.items():
                self.items[q] = its
            self.ret_init = self.ret_init_blocks = None
            self._xthru = self._exit_thru()
        self.order = [b for b in fn.blocks if b.idx not in self._xthru]
        self.pos = {b.idx: k for k, b in enumerate(self.order)}
        for i in self._xthru:                               # a jump to an empty exit block is a jump to the exit
            self.pos[i] = self.pos[self._xret]
        self.lname = {}
        self.param_mem = set()
        self._skip_first = set()
        self._need_ret = set()
        self._setup_names()
        pcopy = self._param_copies()
        self._ret_ctype()
        self._sc = {}
        self.n_sc = self._sc_collapse(self.opt.get("conds") == "compound")
        ctx = {"follow": len(self.order), "loop": None, "skip": frozenset(), "latch": None, "depth": 0}
        notes0 = list(self.notes)
        # returns=merged: the result variable starts with the constant most return paths leave (rcdec._merge_init)
        init = self.stmt(self.ret_init) if getattr(self, "ret_init", None) is not None else None
        self.seq(0, len(self.order), ctx)                   # first pass: labels, declarations
        self.notes = notes0
        body = self.seq(0, len(self.order), ctx)
        if self.opt["tails"] == "merge":
            body = self._merge_tails(body, True)
        if init:
            body = [init] + body
        body = ["%s = %s;" % (cn, self.pname[i]) for i, cn in pcopy] + body
        # return statements printed (rcdec._plans offers returns=merged only where there are two or more)
        self.n_returns = sum(len(re.findall(r"\breturn\b", s)) for s in body)
        L = ['#include "f4_common.h"']
        if self.need_intrin:
            L.append("#include <intrin.h>")
        if self.need_xmm:
            L.append("#include <emmintrin.h>" if getattr(self, "need_xmm2", False) else "#include <xmmintrin.h>")
        if self.need_math:
            L.append("#include <math.h>")
        L.append("")
        for va in sorted(self.globals):
            g = self.globals[va]
            L.append("extern %s%s %s;" % ("__declspec(thread) " if g["va"] in self.tls_vars else "",
                                          self.tname(g["ty"]) if g["ty"] else "char", g["name"]))
        for va in sorted(self.callees):
            c = self.callees[va]
            L.append('extern "C" %s%s %s(%s);' % ("__declspec(noreturn) " if c.get("noreturn") else "",
                                                 self.tname(c["ret"]) if c.get("ret") else "void", c["name"],
                                                 ", ".join(self.tname(p) for p in c["params"])))
        L.append("")
        ps = ", ".join("%s %s" % (self.tname(self.pty[i]), self.pname[i]) for i in range(len(self.params)))
        L.append("%s FUN_%x(%s)" % (self.tname(self.ret_cty) if self.ret_ty is not None else "void", self.va, ps))
        L.append("{")
        body, inner = self._scope_objects(body)
        for off in sorted(self.lname):
            if not self.lname[off].startswith("a") and off not in inner:
                L.append("    %s;" % self._local_decl(off))
        for _pos, name, ty, wrapped in sorted(self.decl_order, key=lambda d: (d[0], d[1])):
            L.append(("    struct { %s v; } %s;" if wrapped else "    %s %s;") % (
                "bool" if name in self.boolvars else self.tname(ty), name))
        if self.undef_used:
            L.append("    __int64 rc_undef;")
        L += ["    " + s for s in body]
        L.append("}")
        return "\n".join(L) + "\n"

    @staticmethod
    def _stmt_groups(body):
        """[start, end) line ranges of the statements at the outer level of body (a compound statement with its
        header, its block and its `else` parts is one range)"""
        n = len(body)
        groups = []
        i = 0

        def block(i):
            depth = 0
            while i < n:
                if body[i] == "{":
                    depth += 1
                elif body[i].startswith("}"):
                    depth -= 1
                i += 1
                if depth == 0:
                    break
            return i

        while i < n:
            start = i
            while True:
                if i + 1 < n and body[i] != "{" and body[i + 1] == "{":
                    i = block(i + 1)
                elif body[i] == "{":
                    i = block(i)
                elif i + 1 < n and body[i + 1].startswith("    ") and not body[i].endswith(";"):
                    i += 2                                 # a header with one indented statement
                else:
                    i += 1
                if i < n and body[i] == "else":
                    i += 1
                    continue
                break
            groups.append((start, min(i, n)))
        return groups

    def _scope_objects(self, body):
        """The compiler makes no tail jump (a call in return position turned into `jmp`) while a frame object whose
        address was handed out is still in scope; an object declared in a block that has closed does not count
        (compiled probes t_open / t_closed / t_branch / t_branch2). So when the game leaves through a tail jump,
        every frame object is declared in a block around the statements that use it.
        -> (body, {frame offset: True} of the objects declared in such a block)"""
        if self.opt["scope"] != "block" or not any(b.term == "tail" for b in self.fn.blocks):
            return body, {}
        objs = [(off, self.lname[off]) for off in sorted(self.lname) if not self.lname[off].startswith("a")]
        if not objs:
            return body, {}
        groups = self._stmt_groups(body)
        spans = []
        for off, name in objs:
            pat = re.compile(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name))
            hit = [g for g, (lo, hi) in enumerate(groups) if any(pat.search(s) for s in body[lo:hi])]
            if hit:
                spans.append([hit[0], hit[-1], [off]])
        if not spans:
            return body, {}
        spans.sort()
        merged = [spans[0]]
        for s in spans[1:]:
            if s[0] <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], s[1])
                merged[-1][2] += s[2]
            else:
                merged.append(s)
        merged = [m for m in merged if m[1] < len(groups) - 1]     # something must follow the block
        if not merged:
            return body, {}
        out, inner, g = [], {}, 0
        for first, last, offs in merged:
            out += body[groups[g][0]:groups[first][0]] if first > g else []
            out.append("{")
            for off in sorted(offs):
                out.append("    %s;" % self._local_decl(off))
                inner[off] = True
            out += ["    " + s for s in body[groups[first][0]:groups[last][1]]]
            out.append("}")
            g = last + 1
        if g < len(groups):
            out += body[groups[g][0]:]
        self.notes.append("frame objects declared in %d closed block(s): the function leaves through a tail jump" %
                          len(merged))
        return out, inner

    def _merge_tails(self, lines, top):
        """The compiler copies the tail of the function (one or two IR instructions ahead of the exit) into the
        blocks that jump to it. It does so behind the global optimizer and ahead of the register allocator
        (FgEarlyTailDup in the decompiled c2: at most 2 counted tuples, predecessors x tuples <= 8). Read back as
        two source statements the copies are optimized apart (a constant known from the branch condition goes
        into one of them), so equal tails of an `if` arm and of the code behind the `if` are written once."""
        out = list(lines)
        i = 0
        while i < len(out):
            if out[i] == "{":
                j = i + 1
                while j < len(out) and out[j] != "}":
                    j += 1
                if j < len(out) and all(s.startswith("    ") for s in out[i + 1:j]):
                    inner = self._merge_tails([s[4:] for s in out[i + 1:j]], False)
                    out[i + 1:j] = ["    " + s for s in inner]
                    j = i + 1 + len(inner)
                i = j + 1
                continue
            i += 1
        changed = True
        while changed:
            changed = False
            for i in range(len(out) - 2):
                if not (out[i].startswith("if (") and out[i + 1] == "{"):
                    continue
                j = i + 2
                while j < len(out) and out[j] != "}":
                    j += 1
                if j >= len(out) or (j + 1 < len(out) and out[j + 1] == "else"):
                    continue
                then = [s[4:] for s in out[i + 2:j]]
                n = self._common_tail(then, out[j + 1:], top)
                if n:
                    out[i + 2:j] = ["    " + s for s in then[:len(then) - n]]
                    self.notes.append("tail merged behind the if at line %d (%d lines)" % (i, n))
                    changed = True
                    break
        return out

    @staticmethod
    def _small_tail(lines):
        body = [s for s in lines if not s.startswith("return")]
        # a bare `return x;` counts too: written twice, the copy in the arm takes the constant its branch
        # condition gives x (`or eax, -1` for the game's `mov eax, edi`); 3 functions exact with it, none without
        return len(body) <= 2 and all(s.endswith(";") and not s.startswith((
            "{", "}", "if ", "L_", "goto ", "for ", "while ", "do", "switch ", "else", "case ", "break", "continue",
            " ")) for s in body)

    def _common_tail(self, then, rest, top):
        """number of lines at the end of the arm that repeat all the code behind the `if` (0: none)"""
        if not then or not then[-1].startswith("return"):
            return 0
        m = len(rest)
        if m and rest[-1].startswith("return"):
            return m if m < len(then) and then[-m:] == rest and self._small_tail(rest) else 0
        if top and m and then[-1] == "return;" and len(then) > m + 1 and then[-(m + 1):-1] == rest and \
                self._small_tail(rest):
            return m + 1                                   # a void function: the code behind the `if` ends it
        return 0

    def _ret_ctype(self):
        rt = self.ret_ty
        if rt is None:
            self.ret_cty = None
        elif rt[0] == "f":
            self.ret_cty = ("f", rt[1])
        elif rt[0] == "p":
            self.ret_cty = ("i", 64, True)
        else:
            w = rt[1]
            if not w:
                w = 0
                for e in self.rets:
                    v = e.x.get("val")
                    if v is not None and v.t == "i":
                        w = max(w, v.w)
                w = w or 64
            s = rt[2]
            if s is None:
                s = w != 8
            self.ret_cty = ("i", w, s)

    def _local_decl(self, off):
        o = self._obj(off)
        name = self.lname[off]
        size = o[1] - o[0]
        # element type from the accesses inside the object
        ew, fl, vec = 1, None, False
        for v in self.live.values():
            if v.op not in ("load", "store"):
                continue
            a = v.a[0]
            base = a if a.op == "stk" else (core(a.a[0]) if a.op == "ea" and a.x[0] else None)
            if base is None or base.op != "stk" or not o[0] <= base.x < o[1]:
                continue
            ew = max(ew, v.w // 8)
            fl = (v.t == "f") if fl is None else (fl and v.t == "f")
            vec = vec or v.t == "v"
        pt = rcsig.parse_type(" ".join((o[3] or "").split()[:-1])) if o[3] else ("?",)
        if pt and pt[0] in ("i", "f") and pt[1] // 8 == size:
            return "%s %s" % (self.tname(pt if pt[0] == "f" else ("i", pt[1], pt[2])), name)
        if pt and pt[0] == "p" and size == 8:
            return "__int64 %s" % name
        if vec or ew == 16:
            self.need_xmm = True
            et, ew = "__m128", 16
        elif fl and ew == 4:
            et = "float"
        elif fl and ew == 8:
            et = "double"
        else:
            if ew not in (1, 2, 4, 8):
                ew = 8
            et = ITYPE[(ew * 8, ew != 1)] if ew != 1 else "char"
        n = max(1, -(-size // ew))
        return "%s %s%s" % (et, name, "[%d]" % n if n > 1 else "")
