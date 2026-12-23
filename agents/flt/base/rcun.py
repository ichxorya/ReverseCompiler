#!/usr/bin/env python3
"""rcun: stage B of the reverse compiler: the optimizer's instruction list back to a list the front end could have made.

    undo(F) -> F'      F = snapshot of rcil0.capture at GlobalOptimize:leave; F' can be printed by rcil2c

Every inverse names the routine it undoes; the fixed-point test (rcfix.py) decides whether it is right: F', printed and
compiled, has to come back to F.

  cse      GoptOptimizeBlock / HshEnterAssign / GoptOptimizeLoop: a value needed more than once is kept in a compiler
           temporary (symbol kind 3 without a front-end record) that the operation writes directly; a local of the text
           gets its value through a copy (0x510).  Undone by repeating the expression at every use.  Behind a store that
           changes the expression's own operands the value was read back from where it had been stored
           (store-to-load forwarding).
  param    GoptSimpleConstantFoldFunc merges (x + c1) + c2 before anything else runs: where such a pair is left, x + c1 was
           a variable then, and one without a name now (GoptCanCopyValue puts the shared value only into nameless ones):
           the parameter of an inlined function.
"""
import copy

SIDE = {0x545, 0x511, 0x525, 0x527, 0x577, 0x579, 0x581, 0x529, 0x552}      # not repeatable: calls, volatile, copies, phi
MAXTREE, MAXROWS = 60, 6000


class Un:
    def __init__(self, F):
        self.keep = F.get("keep") or ()                       # variables that stay (rcfix.lost)
        self.F = copy.deepcopy(F)
        self.syms = self.F["syms"]
        self.new = 1 << 40                                    # addresses of invented rows, leaves and symbols
        self.log = []

    # ---- helpers
    def fresh(self):
        self.new += 1
        return self.new

    def key(self, s):
        d = self.syms.get(s) or {}
        return d.get("base") or s

    def istemp(self, o):
        d = self.syms.get(o.get("sym"))
        return o["k"] == 1 and bool(d) and not d.get("phys") and not d.get("name")

    @staticmethod
    def inner(r):
        return {o.get(k) for o in r["src"] + r["dst"] if o["k"] in (5, 6) for k in ("base", "index")} - {0, None}

    def index(self):
        """definitions of temporaries and variables, by row position"""
        self.rows = [r for r in self.F["rows"]]
        self.tdef, self.vdef, self.one, self.open = {}, {}, {}, []
        self.tuse = {}
        for n, r in enumerate(self.rows):
            if not r["fl"] & 1:
                continue
            inn = self.inner(r)
            for o in r["src"] + [o for o in r["dst"] if o["p"] in inn]:
                if self.istemp(o):
                    self.tuse.setdefault(self.key(o["sym"]), []).append(n)
            for o in r["dst"]:
                if o["p"] in inn:
                    continue
                if self.istemp(o):
                    self.tdef[self.key(o["sym"])] = n
                elif o["k"] == 2:
                    self.vdef.setdefault(self.key(o["sym"]), []).append(n)
        self.flow()

    def flow(self):
        """basic blocks over row positions: self.blk = [(first, end)], self.succ, self.pred, self.of[position]"""
        R = self.rows
        at = {self.F["labels"][r["p"]]: n for n, r in enumerate(R) if r["kind"] == 0x1a}
        lead, tgt = {0}, {}
        for n, r in enumerate(R):
            if r["kind"] == 0x1a:
                lead.add(n)
            elif r["fl"] & 1 and r["kind"] in (0x11, 0x13):
                t = [at[o["label"]] for o in r["src"] if o["k"] == 4 and o.get("label") in at]
                t += [at[c[-1]] for c in r.get("cases", []) if c[-1] in at]
                if r.get("default") in at:
                    t.append(at[r["default"]])
                tgt[n] = t
                lead.add(n + 1)
        lead = sorted(x for x in lead if x < len(R))
        self.blk = [(a, b) for a, b in zip(lead, lead[1:] + [len(R)])]
        num = {a: i for i, (a, _b) in enumerate(self.blk)}
        self.succ, self.pred = [[] for _ in self.blk], [[] for _ in self.blk]
        self.of = [0] * len(R)
        for i, (a, b) in enumerate(self.blk):
            for n in range(a, b):
                self.of[n] = i
            r = R[b - 1]
            S = [num[x] for x in tgt.get(b - 1, [])]
            if not (r["fl"] & 1 and (r["kind"] == 0x13 or r["kind"] == 0x11 and r["op"] != 0x546)) and i + 1 < len(self.blk):
                S.append(i + 1)
            self.succ[i] = sorted(set(S))
            for j in self.succ[i]:
                self.pred[j].append(i)

    def holds(self, gen, kill):
        """positions at whose start the value set by the rows gen is still right on every path (rows kill end it)"""
        ev = [None] * len(self.blk)                           # last event of each block
        for i, (a, b) in enumerate(self.blk):
            for n in range(b - 1, a - 1, -1):
                if n in gen or n in kill:
                    ev[i] = n in gen
                    break
        out = [True if e is None else e for e in ev]
        inn = [True] * len(self.blk)
        inn[0] = False
        todo = list(range(len(self.blk)))
        while todo:
            i = todo.pop()
            v = bool(i) and all(out[j] for j in self.pred[i])      # nothing jumps to it: dead, no objection
            inn[i] = v
            o = v if ev[i] is None else ev[i]
            if o != out[i]:
                out[i] = o
                todo += self.succ[i]
        ok = set()
        for i, (a, b) in enumerate(self.blk):
            v = inn[i]
            for n in range(a, b):
                if v:
                    ok.add(n)
                if n in gen:
                    v = True
                elif n in kill:
                    v = False
        return ok

    def tree(self, n):
        """positions of the rows that compute row n's value: its own and those of its temporaries"""
        out, st = {n}, [n]
        while st and len(out) <= MAXTREE:
            for o in self.rows[st.pop()]["src"]:
                if self.istemp(o):
                    m = self.tdef.get(self.key(o["sym"]))
                    if m is not None and m not in out:
                        out.add(m)
                        st.append(m)
        return sorted(out)

    def root(self, m):
        """the statement whose tree row m belongs to (row m itself when it is no temporary with one reader)"""
        for _ in range(200):
            t = [o for o in self.rows[m]["dst"] if self.istemp(o) and o["p"] not in self.inner(self.rows[m])]
            u = self.tuse.get(self.key(t[0]["sym"]), []) if t else []
            if len(u) != 1:
                break
            m = u[0]
        return m

    def text(self, o, r, depth=0):
        """an operand in words, compiler temporaries with one definition written out: equal text = equal value as long as
        nothing it names changes"""
        k = o["k"]
        if k == 7:
            return "#%d" % o["val"]
        if k == 8:
            return "#f" + o["fbytes"]
        if k in (1, 2):
            s = self.key(o["sym"])
            n = self.tdef.get(s) if self.istemp(o) else (self.single(s) if k == 2 else None)
            if n is not None and depth < 30 and s not in self.open:
                self.open.append(s)
                x = self.value(n, depth + 1)
                self.open.pop()
                return x
            d = self.syms.get(o["sym"], {})
            return "v%x+%d" % (s, d.get("off", 0) if s != o["sym"] else 0)
        if k == 3:
            d = self.syms.get(o["sym"], {})
            return "&v%x+%d" % (self.key(o["sym"]), d.get("off", 0))
        if k in (5, 6):
            by = {q["p"]: q for q in r["src"] + r["dst"]}
            a = [self.text(by[o[w]], r, depth + 1) + ("" if w == "base" else "*%d" % (1 << o["scale"]))
                 for w in ("base", "index") if o.get(w) in by]
            if o.get("msym"):
                a.append("&v%x" % self.key(o["msym"]))
            x = "(%s+%d)" % ("+".join(a), o["disp"])
            return x if k == 5 else "[%s]:%d" % (x, o["size"])
        return "?%x" % o["p"]

    def value(self, n, depth=0):
        r = self.rows[n]
        inn = self.inner(r)
        a = [self.text(o, r, depth) for o in r["src"] if o["p"] not in inn and o["k"] not in (0xa, 0xb)]
        if r["op"] in (0x510, 0x50d, 0x512) and len(a) == 1:
            return a[0]
        if r["op"] == 0x52c and len(a) == 2 and a[1] == "#0":
            return a[0]
        if r["op"] == 0x52c and len(a) == 2:                  # address form: [t] with t = x + c is [x+c]
            return "(%s+%s)" % (a[0], a[1].replace("#", ""))
        return "%x.%x(%s)" % (r["op"], r["ty"] & 0x1ffff, ",".join(a))

    def single(self, s):
        """first definition of a compiler-made variable all of whose definitions compute one value, else None"""
        if s in self.one:
            return self.one[s]
        d = self.syms.get(s) or {}
        v = self.vdef.get(s, [])
        self.one[s] = None
        if d.get("kind") != 3 or not v or d.get("name") or (d.get("hex") or "0" * 16)[8:16] != "00000000":
            return None
        for n in v:
            r = self.rows[n]
            o = next(o for o in r["dst"] if o["k"] == 2 and self.key(o["sym"]) == s)
            if o["sym"] != s or r["op"] in SIDE:
                return None
        if len(v) > 1:
            self.open.append(s)
            t = {self.value(n) for n in v}
            self.open.pop()
            if len(t) > 1 or "v%x+" % s in next(iter(t)):
                return None
        self.one[s] = v[0]
        return v[0]

    # ---- the inverse of the common-subexpression step
    def names(self, n):
        """what the value of row n depends on: (variables, [address text of its loads])"""
        V, M = set(), []
        for m in self.tree(n):
            r = self.rows[m]
            for o in r["src"]:
                if o["k"] == 2:
                    V.add(self.key(o["sym"]))
                elif o["k"] == 6:
                    M.append(self.text(o, r))
        return V, M

    def kills(self, V, M):
        """rows after which a value that depends on the variables V and the loads M may be another one"""
        K = set()
        for m, r in enumerate(self.rows):
            if not r["fl"] & 1:
                continue
            for o in r["dst"]:
                if o["k"] == 2 and self.key(o["sym"]) in V or o["k"] == 6 and M and self.text(o, r) in M:
                    K.add(m)
        return K

    def made(self, s):
        """a variable the compiler invented, always written and read as a whole"""
        d = self.syms.get(s) or {}
        if d.get("kind") != 3 or d.get("name") or (d.get("hex") or "0" * 16)[8:16] != "00000000":
            return False
        return all(o["sym"] == s for n in self.vdef[s] for o in self.rows[n]["dst"]
                   if o["k"] == 2 and self.key(o["sym"]) == s)

    def uses(self, s):
        """[(row position, leaf)] of the reads of variable s, None if part of it or its address is used"""
        out = []
        for m, r in enumerate(self.rows):
            if not r["fl"] & 1:
                continue
            for q in ("src", "dst"):
                for o in r[q]:
                    if o["k"] == 3 and self.key(o["sym"]) == s or o.get("msym") and self.key(o["msym"]) == s:
                        return None
                    if o["k"] == 2 and q == "src" and self.key(o["sym"]) == s:
                        if o["sym"] != s:
                            return None
                        out.append((m, o))
        return out

    def cse(self):
        """one compiler-made variable at a time, in the order of their definitions"""
        done = set()
        while len(self.F["rows"]) < MAXROWS:
            self.index()
            todo = [(v[0], s) for s, v in self.vdef.items() if s not in done and self.made(s) and s not in self.keep]
            if not todo:
                break
            _n, s = min(todo)
            done.add(s)
            use = self.uses(s)
            if use:
                self.share(s, self.vdef[s], use)

    def share(self, s, D, use):
        """every read of s gets one of: the value of its definition computed again, the memory place that holds it, the
        definition itself (its only reader)"""
        one = self.single(s)
        if one is not None and self.nests(one, use):
            self.param(one, s)
            self.log.append(("param", self.value(one)[:80], len(use)))
            return
        own = {d: self.tree(d) for d in D}
        rep = [d for d in ([one] if one is not None else D)
               if len(own[d]) <= MAXTREE and not any(self.rows[m]["op"] in SIDE for m in own[d])]
        opts = []                                             # (positions where it equals s, what, row, leaf)
        for d in rep:
            V, M = self.names(d)
            if s not in V:
                G = set(D) if one is not None else {d}
                opts.append((self.holds(G, self.kills(V, M) | set(D) - G), "value", d, None))
        for T, (gen, w, o, V, M) in self.places(s, D).items():
            opts.append((self.holds(gen, self.kills(V, M) | set(D) - gen) , "place", w, o))
        plan, todo, seen, taken = [], [x for x in use if not any(x[0] in t for t in own.values())], set(), set()
        while todo:
            m, o = todo.pop(0)
            if o["p"] in seen:
                continue
            seen.add(o["p"])
            at = next((self.text(q, self.rows[m]) for q in self.rows[m]["dst"] if q["k"] == 6), None)
            z = self.root(m)                                  # its value is read there as well, unless s changes on the way
            z = m if any(m < d <= z for d in D) else z
            hit = next(((k, w, q) for x in (m, z) for ok, k, w, q in opts
                        if x in ok and not (k == "place" and self.text(q, self.rows[w]) == at)), None)
            if hit is None:
                d = max((d for d in D if d < m), default=None)
                if d is None or d in taken or not self.next_to(d, z) or m not in self.holds({d}, set(D) - {d}):
                    return
                taken.add(d)
                hit = ("own", d, None)
                todo += [x for x in use if x[0] in own[d]]
            plan.append((m, o) + hit)
        if plan:
            self.repeat(s, D, own, plan, taken)
            self.log.append(("cse", self.value(D[0])[:80], len(plan), "".join(x[2][0] for x in plan)))

    def next_to(self, d, m):
        """nothing but the operands of row m is computed between rows d and m"""
        T = set(self.tree(m)) | set(self.tree(d))
        for n in range(d + 1, m):
            r = self.rows[n]
            if n not in T and (r["kind"] == 0x1a or r["fl"] & 1 and
                               (r["op"] in SIDE or not any(self.istemp(o) for o in r["dst"]))):
                return False                                  # temporaries of later statements do not count
        return True

    def places(self, s, D):
        """memory places that hold s for a while: {text: (rows that make it so, one of them, its leaf, variables and
        loads the address depends on)}; the place itself is among the loads"""
        out = {}
        for w, r in enumerate(self.rows):
            if not r["fl"] & 1 or r["op"] != 0x510:
                continue
            inn = self.inner(r)
            src, dst = ([o for o in r[q] if o["p"] not in inn] for q in ("src", "dst"))
            if len(src) != 1 or len(dst) != 1:
                continue
            x, y = src[0], dst[0]
            if x["k"] == 2 and x["sym"] == s and y["k"] == 6 and x["size"] == y["size"]:
                o = y
            elif y["k"] == 2 and y["sym"] == s and x["k"] == 6 and x["size"] == y["size"]:
                o = x
            else:
                continue
            T = self.text(o, r)
            if T not in out:
                V, M = set(), [T]
                for q in r["src"] + r["dst"]:
                    if q["p"] in inn:
                        if q["k"] == 2:
                            V.add(self.key(q["sym"]))
                        elif self.istemp(q) and self.key(q["sym"]) in self.tdef:
                            v2, m2 = self.names(self.tdef[self.key(q["sym"])])
                            V |= v2
                            M += m2
                if s in V:
                    continue
                out[T] = (set(), w, o, V, M)
            out[T][0].add(w)
        return {T: x for T, x in out.items() if x[0] - set(D)}      # loads only: that is the value itself

    def const2(self, r):
        """the constant c of x + c / x - c, None for anything else"""
        if r["op"] not in (0x52c, 0x52d):
            return None
        inn = self.inner(r)
        a = [o for o in r["src"] if o["p"] not in inn]
        return a[1]["val"] if len(a) == 2 and a[1]["k"] == 7 else None

    def nests(self, n, use):
        """repeating row n's sum x + c1 in one of its uses would make the pair (x + c1) + c2 the folder merges"""
        if not self.const2(self.rows[n]):
            return False
        for m, o in use:
            r = self.rows[m]
            if self.const2(r) and next(q for q in r["src"])["p"] == o["p"]:
                return True
        return False

    def param(self, n, s):
        """variable s as the parameter of an inlined function: a local without a name, bound by a copy"""
        d = self.syms[s]
        h = bytearray(bytes.fromhex(d["hex"]))
        h[8], h[9] = 4, h[9] | 1
        d.update(kind=4, f9=h[9], hex=h.hex())
        r = self.rows[n]
        if r["op"] == 0x510:
            return
        t = self.temp()
        o = next(o for o in r["dst"] if o["k"] == 2)
        self.syms[t].update(cls=o["cls"], tsize=o["size"], type=o["cls"] << 12 | o["size"])
        c = copy.deepcopy(r)
        c["p"], c["op"], c["cc"] = self.fresh(), 0x510, 0
        x, y = copy.deepcopy(o), copy.deepcopy(o)
        x.update(k=1, sym=t, p=self.fresh())
        y["p"] = self.fresh()
        c["src"], c["dst"], c["kind"] = [x], [y], 0xc
        o.update(k=1, sym=t)
        k = next(i for i, q in enumerate(self.F["rows"]) if q is r)
        self.F["rows"].insert(k + 1, c)

    def clone(self, n):
        """a copy of the rows that compute row n, ending in a fresh temporary -> (rows, symbol)"""
        out, sm = [], {}
        for m in self.tree(n):
            r = copy.deepcopy(self.rows[m])
            ren = {}
            for o in r["src"] + r["dst"]:
                ren[o["p"]] = self.fresh()
            r["p"] = self.fresh()
            for o in r["src"] + r["dst"]:
                o["p"] = ren[o["p"]]
                for w in ("base", "index"):
                    if o.get(w) in ren:
                        o[w] = ren[o[w]]
                if self.istemp(o):
                    k = self.key(o["sym"])
                    if k not in sm:
                        sm[k] = self.temp(o["sym"])
                    o["sym"] = sm[k]
            out.append(r)
        return out, sm

    def temp(self, like=None):
        s = self.fresh()
        d = dict(self.syms.get(like) or {})
        d.update(name=None, kind=2, base=s, off=0, id=100000 + (s & 0xfffff), phys=0)
        self.syms[s] = d
        return s

    def repeat(self, s, D, own, plan, taken):
        """carry out share()'s plan and drop the definitions nobody reads any more"""
        put = {}
        for m, o, what, w, q in plan:
            t = self.temp()
            if what == "value":
                L, _sm = self.clone(w)
                d = next(x for x in L[-1]["dst"] if x["k"] in (1, 2) and x["p"] not in self.inner(L[-1]))
            elif what == "place":
                L = self.reload(self.rows[w], q)
                d = L[-1]["dst"][0]
            else:
                L = []
                d = next(x for x in self.rows[w]["dst"] if x["k"] == 2 and x["sym"] == s)
            d.update(k=1, sym=t)
            self.syms[t].update(cls=d["cls"], tsize=d["size"], type=d["cls"] << 12 | d["size"])
            o.update(k=1, sym=t)
            put.setdefault(m, []).append(L)
        rows, gone = [], {x for d in D if d not in taken for x in own[d]}      # its temporaries have no other use
        for m, r in enumerate(self.rows):
            for L in put.get(m, []):
                rows += L
            if m not in gone:
                rows.append(r)
        self.F["rows"] = rows

    def reload(self, r, leaf):
        """rows that read the memory place `leaf` of row r into a temporary"""
        by = {o["p"]: o for o in r["src"] + r["dst"]}
        L, src = [], []
        q = copy.deepcopy(leaf)
        q["p"] = self.fresh()
        for x in ("base", "index"):
            o = by.get(leaf.get(x))
            if o is None:
                continue
            o2 = copy.deepcopy(o)
            o2["p"] = self.fresh()
            if self.istemp(o) and self.key(o["sym"]) in self.tdef:
                R, sm = self.clone(self.tdef[self.key(o["sym"])])
                L += R
                o2["sym"] = sm[self.key(o["sym"])]
            q[x] = o2["p"]
            src.append(o2)
        out = copy.deepcopy(r)
        out["p"], out["op"] = self.fresh(), 0x510
        d = {"p": self.fresh(), "k": 1, "next": 0, "size": q["size"], "cls": q["cls"], "sym": 0, "def": 0, "lfl": 0x40}
        out["src"], out["dst"] = [q] + src, [d]
        return L + [out]

    def run(self):
        self.F["opt"] = True                                  # an optimizer's list: index 0 has been folded away
        self.cse()
        for i, r in enumerate(self.F["rows"]):
            r["i"] = i
        return self.F


def undo(F):
    return Un(F).run()
