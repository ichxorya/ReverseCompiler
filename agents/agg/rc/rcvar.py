"""rcvar.py: one variable or two, a value held or read again (rules on the lifted statement list, methods of rclow.Lift)

pcopy   a parameter whose register is written again: the copy made at the entry is the parameter, the register a new variable
stay    a value made in front of a store is not carried behind it when the store changes a place the value was read from
reread  loads of a place that is updated from its own old value are written again (GoptOptimizeBlock shares them itself)
field   a variable that always equals a place in memory is that place
swaps   an argument register that only helps to exchange two others carries no argument
tags    an argument that comes out of a byte register is an object of one byte
hcopy   the value of a parameter with its address taken, used behind a call out of a register, is a variable
indvar  an address that moves with an index is the optimizer's (strength reduction): the source has the index only
truth4  width of a returned comparison: 4 bytes (`return a == b;` of a bool function) or 1 byte
"""
from rcfn import ARG_G

SHL = 0x530

LOW = {"rcx", "rdx", "r8", "r9", "r10", "r11"}


class Rules:
    def on(self, k):
        return self.opts.get(k) != "0"

    # ---- parameters
    def pcopy(self):
        """NCol: a parameter starts as `sym <- register`.  `mov s, p` at the entry with p written again later and s never:
        s is the parameter, p a variable that starts with its value"""
        self.pcopies = 0
        if not self.on("pcopy"):
            return
        self.scan()
        f = self.order[0]
        if self.B[f].pred:
            return
        for s in list(self.B[f].S):
            if s.kind != "def" or s.e.op != "r" or s.e.x not in self.pweb or s.d in self.pweb:
                continue
            P, C_ = s.e.x, s.d
            D = self.dfn.get(P, [])
            if not D or len(self.dfn[C_]) != 1 or self.size.get(P) != self.size.get(C_) or \
                    any(i == f and p < self.dfn[C_][0][1] or q.e.op == "r" and q.e.x in (P, C_) for i, p, q in D):
                continue
            kill = {id(q) for _i, _p, q in D}
            ok = self.holds({id(s)}, kill)
            U = [u for u in self.use.get(C_, []) if (u[0], u[1]) in ok]
            if not U and self.opts.get("pcopy") != "all":     # the old value is only needed behind the update: `old = a;`
                self.pcopies += 1
                continue
            n = self.pweb.index(P)
            for i, p, q, m in self.use.get(P, []):
                if (i, p) in ok and q is not s:
                    m.x = C_
            self.pweb[n] = C_
            s.d, s.e.x = P, C_
            self.pcopies += 1
            self.scan()
            if not self.reaches(s, P):
                self.drop(s)
                self.scan()

    def reaches(self, s, w):
        """does any reader of w see the value the statement s gives it"""
        D = {id(q) for _i, _p, q in self.dfn.get(w, []) if q is not s}
        U = {id(u[2]) for u in self.use.get(w, [])}
        i0 = next(i for i in self.order if any(q is s for q in self.B[i].S))
        S = self.B[i0].S
        todo, seen = [(i0, next(j for j, q in enumerate(S) if q is s) + 1)], set()
        while todo:
            i, p = todo.pop()
            for q in self.B[i].S[p:]:
                if id(q) in U:
                    return True
                if id(q) in D:
                    break
            else:
                for t in self.B[i].succ:
                    if t not in seen:
                        seen.add(t)
                        todo.append((t, 0))
        return False

    def hcopy(self):
        """a parameter whose address is taken lives in its home cell; its value still used out of a register behind a call is a
        variable set from it at the entry (nothing known about the cell outlives the call: GoptFindCopyValue)"""
        from rclow import N
        self.hcopies = 0
        if not self.on("hcopy"):
            return
        b = self.B[self.order[0]]
        for s in list(b.S):
            if s.kind != "store" or s.d.op != "m" or s.d.a != [None, None] or s.d.x[2] is not None or s.d.x[3] not in self.homed:
                continue
            n = s.d.x[3] // 8 - 1
            if n >= len(self.pweb) or s.e.op != "r" or s.e.x != self.pweb[n] or self.dfn.get(self.pweb[n]):
                continue
            P, at = s.e.x, next(j for j, q in enumerate(b.S) if q is s)
            U = [u for u in self.use.get(P, []) if u[2] is not s]
            C_ = next((j for j, q in enumerate(b.S) if j > at and any(self.effect(e) for e in q.trees())), len(b.S))
            if not any(u[0] != self.order[0] or u[1] >= C_ for u in U):
                continue
            K = self.new((self.cls.get(P, 0), self.size[P]))
            for u in U:
                u[3].x = K
            q = type(s)("def", K, N("r", [], s.e.T, P), s.k)
            b.S[at] = q
            self.hcopies += 1
            self.scan()

    # ---- places
    def origin(self, w):
        """the place in memory a variable with one definition was loaded from, or None"""
        D = self.dfn.get(w, [])
        if len(D) != 1 or w in self.pweb:
            return None
        e = D[0][2].e
        while e.op == "cv":
            e = e.a[0]
        return e if e.op == "m" else None

    def kept_in(self, e, s):
        """is s a store to a place that a variable in the compound value e was loaded from (`mov d,s; op d; ..; inc s`: the
        two-address update takes the last life of s, so e was made before it)"""
        if s.kind != "store" or s.d.op != "m" or e.op in ("r", "cv", "c", "m") or not self.on("stay"):
            return False
        w = {n.x for n in e.walk() if n.op == "r"}
        for r in w:
            m = self.origin(r)
            if m is not None and repr(m.a) == repr(s.d.a) and m.x == s.d.x:
                return True
        return False

    def stands(self, m, extra=()):
        """ids of the statements that end what is known about the place m"""
        rg = {n.x for n in m.walk() if n.op == "r"}
        out = set()
        for i in self.order:
            for s in self.B[i].S:
                if s.kind == "store" and (s.d.op != "m" or self.alias(s.d, m)) or s.kind == "def" and s.d in rg or \
                        any(self.effect(t) for t in s.trees()):
                    out.add(id(s))
        return out - set(extra)

    def reread(self):
        """`x->n = x->n + 1` with other readers of the old value in front of it: every reader has its own load"""
        self.rereads = 0
        if not self.on("reread"):
            return
        for w in list(self.dfn):
            m = self.origin(w)
            if m is None or m.a == [None, None] and m.x[2] is None:
                continue
            i0, p0, s0 = self.dfn[w][0]
            U = self.use.get(w, [])
            if self.opts.get("reread") == "near" and any(i != i0 for i, _p, _q, _n in U):
                continue
            if len(U) < 2 or not any(q.kind == "store" and q.d.op == "m" and repr(q.d.a) == repr(m.a) and q.d.x == m.x and
                                     any(n is t for t in q.e.walk()) for _i, _p, q, n in U):
                continue
            ok = self.holds({id(s0)}, self.stands(m, {id(s0)}))
            if not all((i, p) in ok for i, p, _q, _n in U):
                continue
            for _i, _p, q, n in U:
                c = n.T[0]
                n.set(s0.e.copy())
                if c in (1, 2) and n.T[0] in (0, 1, 2):
                    n.T = (c, n.T[1])
            for _i, _p, q, _n in U:
                for t in q.trees():
                    self.tidy(t)
            self.drop(s0)
            self.rereads += 1
            self.scan()

    def bycopy(self, s):
        """does the instruction of a definition only copy a register that got the computed value (`lea ecx, [r8-1]; mov r8d, ecx`)"""
        x = self.ins[s.k]
        return s.e.op not in ("r", "c") and x.mn == "mov" and x.ops[0].k == "r" and x.ops[1].k == "r"

    def field(self):
        """a variable set by loads of one place and by values that are stored there at once: the place itself; the register that
        carries it round a loop is the compiler's (partial availability)"""
        self.fields = 0
        if not self.on("field"):
            return
        for w, D in list(self.dfn.items()):
            if len(D) < 2 or w in self.pweb:
                continue
            L = [(i, p, s) for i, p, s in D if s.e.op == "m"]
            O = [(i, p, s) for i, p, s in D if s.e.op != "m"]
            if not L or not O or len({repr(s.e.a) + repr(s.e.x) for _i, _p, s in L}) != 1:
                continue
            if self.opts.get("field") != "all" and not any(self.bycopy(s) for _i, _p, s in O):
                continue                                      # updated in place: a variable of the source is that as well
            m = L[0][2].e
            if m.T[1] != self.size.get(w) or m.a[0] is None and m.x[2] is None:
                continue
            P, bad = [], False
            for i, p, s in O:
                S = self.B[i].S
                q = S[p + 1] if p + 1 < len(S) else None
                if q is None or q.kind != "store" or q.d.op != "m" or repr(q.d.a) != repr(m.a) or q.d.x != m.x or q.d.T[1] != m.T[1] or \
                        q.e.op != "r" or q.e.x != w or self.effect(s.e):
                    bad = True
                    break
                P.append((i, s, q))
            if bad:
                continue
            st = {id(q) for _i, _s, q in P}
            gen = {id(s) for _i, _p, s in L} | st
            kill = self.stands(m, gen) | {id(s) for _i, _p, s in O}
            ok = self.holds(gen, kill)
            U = [u for u in self.use.get(w, []) if id(u[2]) not in st]
            if not all((i, p) in ok for i, p, _q, _n in U):
                continue
            for _i, _p, q, n in U:
                c = n.T[0]
                n.set(m.copy())
                if c in (1, 2) and n.T[0] in (0, 1, 2):
                    n.T = (c, n.T[1])
            for _i, s, q in P:
                q.e = s.e
                self.drop(s)
            for _i, _p, s in L:
                self.drop(s)
            for u in U:
                for t in u[2].trees():
                    self.tidy(t)
            self.fields += 1
            self.scan()

    # ---- loops
    def scaled(self, e, x):
        """bytes the value e moves by when the variable x grows by one; None when e is not linear in x"""
        if e.op == "r":
            return int(e.x == x)
        if e.op == "c":
            return 0
        if e.op == "cv":
            return self.scaled(e.a[0], x)
        if e.op == "b" and e.x in (0x52C, 0x52D, 0x52E, SHL):
            l, r = self.scaled(e.a[0], x), self.scaled(e.a[1], x)
            if l is None or r is None:
                return None
            if e.x in (0x52C, 0x52D):
                return l + r if e.x == 0x52C else l - r
            k = e.a[1].x if e.a[1].op == "c" else None
            return 0 if not l and not r else l * (k if e.x == 0x52E else 1 << k) if k is not None and not r else None
        if e.op == "ea" and e.a[1] is not None:
            l, r = self.scaled(e.a[0], x) if e.a[0] is not None else 0, self.scaled(e.a[1], x)
            return None if l is None or r is None else l + (r << e.x[0])
        return 0 if not any(n.op == "r" and n.x == x for n in e.walk()) and not self.effect(e) and all(n.op != "m" for n in e.walk()) else None

    def indvar(self):
        """an address that starts at i * S + K and moves by S wherever i moves by one is the optimizer's own (LoptStrengthReduce):
        the source has the index only"""
        self.indvars = 0
        if not self.on("indvar"):
            return
        def step(w):
            """(block, position, statement, constant) of the only `w = w + constant`, and the other definitions"""
            D = self.dfn.get(w, [])
            U = [(i, p, s, s.e.a[1].x) for i, p, s in D if s.e.op == "b" and s.e.x == 0x52C and s.e.a[0].op == "r" and
                 s.e.a[0].x == w and s.e.a[1].op == "c" and s.e.a[1].x]
            return (U[0], [d for d in D if d[2] is not U[0][2]]) if len(U) == 1 else (None, D)
        LP = self.loops({i: self.goes(i) for i in self.order})[0] if self.fn.eh else {}
        own = {i for L in LP.values() if self.barred(L) for i in L}      # loops the optimizer leaves alone
        for w in list(self.dfn):
            u, O = step(w)
            if u is None or len(O) != 1 or w in self.pweb or u[0] in own:
                continue
            e0 = O[0][2].e
            if e0.op in ("c", "r", "m"):
                continue
            for q in [s for s in self.B[u[0]].S if s.kind == "def" and s is not u[2]]:
                i = q.d
                v, V = step(i)
                if v is None or v[2] is not q or len(V) > 1 or i in self.pweb and V or not V and i not in self.pweb:
                    continue
                x = i if not V else V[0][2].e.x if V[0][2].e.op == "r" else None
                k = self.scaled(e0, x) if x is not None else None
                if not k or k * v[3] != u[3] or x != i and self.dfn.get(x):
                    continue
                if any(n.op == "r" and n.x != x and len(self.dfn.get(n.x, [])) > (n.x not in self.pweb) for n in e0.walk()):
                    continue
                last = u if u[1] > v[1] else v                 # in step again behind the second of the two updates
                first = v if last is u else u
                gen, kill = {id(last[2]), id(O[0][2])}, {id(first[2])}
                if V:
                    st = self.holds({id(V[0][2])}, {id(q)})
                    if (O[0][0], O[0][1]) not in st:           # the index is set behind the address
                        if V[0][0] != O[0][0]:
                            continue
                        gen = {id(last[2]), id(V[0][2])}
                        kill.add(id(O[0][2]))
                ok = self.holds(gen, kill)
                R = [r for r in self.use.get(w, []) if r[2] is not u[2]]
                if not R or not all((r[0], r[1]) in ok for r in R):
                    continue
                for _b, _p, z, n in R:
                    c = e0.copy()
                    for y in c.walk():
                        if y.op == "r" and y.x == x:
                            y.x = i
                    n.set(c)
                    for y in z.trees():
                        self.tidy(y)
                self.drop(u[2])
                self.drop(O[0][2])
                self.indvars += 1
                self.scan()
                break

    # ---- calls
    def lastwrite(self, r, k, lo):
        """index of the last instruction in lo..k-1 that writes the register r, or None"""
        for j in range(k - 1, lo - 1, -1):
            if r in self.written(self.ins[j]):
                return j
        return None

    def swapped(self, k, j):
        """is the argument register j at the call k only the stopover of a parameter on its way to a lower argument
        (`mov r8,rdx; mov rdx,rcx; mov rcx,r8`)?  Were it an argument as well, the parameter could not stay in it: its
        register is still needed behind the copy into the argument (NColDeterminePhysregAvail)"""
        r, lo = ARG_G[j], self.B0[self.blk[k]].start
        d = self.lastwrite(r, k, lo)
        x = self.ins[d] if d is not None else None
        if x is None or x.mn != "mov" or x.ops[1].k != "r" or x.ops[1].reg not in ARG_G or x.ops[0].w != 64:
            return False
        p = x.ops[1].reg
        if self.lastwrite(p, d, lo) is not None or p in self.had[self.blk[k]]:
            return False                                      # no parameter any more
        c = next((q for q in range(d + 1, k) if self.ins[q].mn == "mov" and self.ins[q].ops[0].k == "r" and self.ins[q].ops[0].reg in ARG_G[:j] and
                  self.ins[q].ops[1].k == "r" and self.ins[q].ops[1].reg == r), None)
        return c is not None and any(p in self.written(self.ins[q]) for q in range(d + 1, c + 1))

    def tagged(self, k, L):
        """{argument: constant} of the arguments copied out of a byte register that holds a constant: `Tag()` or a class
        with one byte (a plain byte constant is set in the argument register itself)"""
        out = {}
        if not self.on("tags"):
            return out
        lo = self.B0[self.blk[k]].start
        for i, r in enumerate(ARG_G[:len(L)]):
            if L[i][0] != r:
                continue
            d = self.lastwrite(r, k, lo)
            x = self.ins[d] if d is not None else None
            if x is None or x.mn != "movzx" or x.ops[1].k != "r" or x.ops[1].w != 8 or x.ops[1].reg == r:
                continue
            q = self.lastwrite(x.ops[1].reg, d, lo)
            y = self.ins[q] if q is not None else None
            if y is None:
                continue
            if y.mn == "xor" and y.ops[1].k == "r" and y.ops[1].reg == y.ops[0].reg:
                out[i] = 0
            elif y.mn == "mov" and y.ops[1].k == "i" and y.ops[0].w == 8:
                out[i] = y.ops[1].val & 255
        return out

    # ---- truth values
    def truth4(self):
        """`return a == b;` of a bool function makes a 4-byte 0 / 1 (xor r,r in front of the comparison, so the operands
        of the comparison keep out of rax; a comparison with 0 uses that register), a comparison turned into a byte at once
        (`? true : false`, an assignment to a bool) does not"""
        from rclow import C, N
        self.truths = 0
        if not self.on("truth"):
            return
        for i in self.order:
            for s in self.B[i].S:
                if s.kind == "ret" and s.e is not None and s.e.op == "bool" and s.e.T[1] == 1 and s.e.a[0].op == "cmp" and self.wide4(s.k):
                    s.e = N("cv", [N("sel", [s.e.a[0], C(1, 4), C(0, 4)], (1, 4), s.e.x)], s.e.T)
                    self.truths += 1

    def wide4(self, k):
        b = self.B0[self.blk[k]]
        j = self.lastwrite("rax", min(k, b.end), b.start)
        if j is None or not self.ins[j].mn.startswith("set"):
            return False
        c = next((q for q in range(j - 1, b.start - 1, -1) if self.ins[q].mn in ("cmp", "test") or self.ins[q].mn.startswith(("comis", "ucomis"))), None)
        if c is None:
            return False
        x = self.ins[c]
        R = self.reads(x)
        if "rax" in R:
            d = self.lastwrite("rax", c, b.start)
            y = self.ins[d] if d is not None else None
            return y is not None and y.mn == "xor" and x.mn == "cmp" and x.ops[0].k == "m" and x.ops[1].k == "r" and \
                x.ops[1].reg == "rax" and y.ops[1].k == "r" and y.ops[1].reg == "rax" and x.ops[0].base != "rax"
        for r in R & LOW:
            d = self.lastwrite(r, c, b.start)
            if d is not None:
                y = self.ins[d]
                if y.mn in ("mov", "movzx", "movsx", "movsxd", "lea") and (y.ops[1].k == "m" or y.ops[1].k == "r" and y.ops[1].reg == "rax") and \
                        not any("rax" in self.written(self.ins[q]) or "rax" in self.reads(self.ins[q]) and q > d for q in range(d, c)):
                    return True
            elif b.pred:
                Q = [(self.B0[p], self.lastwrite(r, self.B0[p].end, self.B0[p].start)) for p in b.pred]
                if all(q is not None and self.ins[q].mn == "mov" and self.ins[q].ops[1].k == "r" and self.ins[q].ops[1].reg == "rax" for _b, q in Q):
                    return True
        return False
