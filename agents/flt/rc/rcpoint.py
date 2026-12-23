"""rcpoint: float code on points and vectors (NiPoint2 / NiPoint3 / colours).

`r = a + b - c` on such a class runs operator by operator: every operator returns an object, its members are set in the order
x, y, z, and the next operator reads them.  To the compiler the members are symbols with one base symbol: definitions and uses
are counted there (GoptSingleUseCopyProp 1010c770, GoptSingleUseCpropDef 101a7ba0), so no member is ever put into its reader
as a scalar of its own would be.  The lifted text has the scalars; this pass finds the values of one form whose places in
memory lie 4 bytes apart and writes the operators back:

    three stores (or three products of one sum) of one form   ->  one struct variable per inner operator, set x, y, z
    a load of a component that several readers share           ->  the member read again by every reader
    a component that is stored and read further on            ->  the member it was stored in is read again

An operator stands where the first load of its own stands; the stores of the result stand together where the first one stood."""
import itertools

from rclow import N, St

F4 = (5, 4)
ADD, MUL = 0x52c, 0x52e


def place(m):
    """(what the place is relative to, distance in bytes)"""
    s, d, va, so = m.x
    a = tuple(repr(c) if c is not None else "" for c in m.a)
    return (a, s, bool(va), so is not None), d + (va or 0) + (so or 0)


def again(s):
    t = St(s.kind, s.d.copy() if s.kind == "store" else s.d, s.e.copy() if s.e is not None else None, s.k, s.x)
    t.alt = s.alt
    return t


class Does:
    """what a list of statements does, whatever the order of the statements that do not depend on each other: the values are
    numbered, a store or a load knows the stores in front of it that may hit its place"""

    def __init__(self, L):
        self.L, self.ids = L, {}

    def id(self, *t):
        return self.ids.setdefault(t, len(self.ids))

    def of(self, S):
        """(stores, effects and branches in their order, {variable: value})"""
        env, mem, st, seq = {}, [], [], []

        def hits(m):
            return [t for t in mem if t[0] is None or (t[0].x[3] is None) == (m.x[3] is None) and self.L.alias(t[0], m)]

        def ev(n):
            if n is None:
                return None
            if n.op == "r":
                return env.get(n.x, self.id("w", n.x))
            a = [ev(c) for c in n.a]
            if n.op == "m":
                h = hits(n)
                if h and h[-1][1] == (tuple(a), n.x, n.T[1]):
                    return h[-1][2]
                return self.id("m", tuple(a), n.x, n.T, tuple(sorted(t[3] for t in h)))
            if n.op == "b" and n.x in (ADD, MUL):
                a.sort()
            return self.id(n.op, n.T, repr(n.x), tuple(a))
        for s in S:
            e = ev(s.e)
            eff = s.e is not None and self.L.effect(s.e)
            if s.kind == "store":
                k = (tuple(ev(c) for c in s.d.a), s.d.x, s.d.T[1])
                t = self.id("st", k, e, tuple(sorted(t[3] for t in hits(s.d))))
                mem.append((s.d, k, e, t))
                st.append(t)
            elif s.kind != "def" or eff:
                seq.append((s.kind, e))
            if eff:
                e = self.id("eff", len(seq), e)
                mem.append((None, None, None, e))
            if s.kind == "def":
                env[s.d] = e
        return sorted(st), seq, env


class Vec:
    def __init__(self, L, i, make):                           # make: "" = only look
        self.L, self.i, self.make, self.S = L, i, make, L.B[i].S
        self.one, self.src, self.held = {}, {}, []
        for p, s in enumerate(self.S):
            if s.kind == "def" and s.e.T == F4 and len(L.dfn.get(s.d, ())) == 1 and s.d not in L.pweb and not L.effect(s.e):
                self.one[s.d] = (p, s)
        self.new, self.gone, self.temp, self.rep, self.n = [], set(), {}, {}, 0
        if make:                                              # the statements as they were
            self.does = Does(L)
            self.was = self.does.of(self.S)
            self.keep = {j: [again(s) for s in L.B[j].S] for j in L.order}

    def object(self, m):
        """(the object a place belongs to, distance): the frame holds many objects"""
        k, d = place(m)
        return (k, self.L.inobj(d) if k[3] else None), d

    # ---- what the values are made from
    def stable(self, e, p, q):
        """does nothing between the statements p and q change what e reads?  (a local object is no place a pointer of the
        function leads to)"""
        rd = {n.x for n in e.walk() if n.op == "r"}
        ms = [n for n in e.walk() if n.op == "m"]
        for s in self.S[p + 1:q]:
            if s.kind == "def" and s.d in rd:
                return False
            if ms and s.kind == "store" and any((s.d.x[3] is None) == (m.x[3] is None) and self.L.alias(s.d, m) for m in ms):
                return False
            if ms and s.e is not None and self.L.effect(s.e):
                return False
        return True

    def full(self, n, q, deep=0):
        """the expression n at statement q with the values of this block put in"""
        if n is None:
            return None
        if n.op == "r" and n.x in self.one and deep < 12:
            p, s = self.one[n.x]
            if p < q and self.stable(s.e, p, q):
                m = self.full(s.e, q, deep + 1)
                self.src.setdefault(id(m), []).append(n.x)
                return m
        m = N(n.op, [self.full(c, q, deep) for c in n.a], n.T, n.x)
        m.d = n.d
        self.held.append(m)
        return m

    def turned(self, n):
        m = N(n.op, n.a[::-1], n.T, n.x)
        self.held.append(m)
        self.src[id(m)] = self.src.get(id(n), [])
        return m

    def vec(self, a):
        """components of one form -> (kind, nodes, operands), None = they are not"""
        x, R = a[0], [repr(n) for n in a]
        if all(r == R[0] for r in R):
            return ("same", a)
        if any(n is None or n.op != x.op or n.T != x.T or len(n.a) != len(x.a) for n in a):
            return None
        if x.op == "m":
            P = [place(n) for n in a]
            return ("mem", a) if all(k == P[0][0] and d == P[0][1] + 4 * j for j, (k, d) in enumerate(P)) else None
        if x.op == "r":
            t = tuple(n.x for n in a)
            return ("regs", a) if len(set(R)) == len(R) and x.T == F4 and all(self.L.vweb.get(w, (t, j)) == (t, j) for j, w in enumerate(t)) else None
        if x.op not in ("b", "u", "cv") or any(n.x != x.x for n in a):
            return None
        ways = [a]
        if x.op == "b" and x.x in (ADD, MUL):
            ways = [[x] + [self.turned(n) if b else n for n, b in zip(a[1:], B)] for B in itertools.product((0, 1), repeat=len(a) - 1)]
        for w in ways:
            ch = [self.vec([n.a[k] for n in w]) for k in range(len(x.a))]
            if all(ch):
                return ("op", w, ch)
        return None

    def fine(self, v):
        """every variable is one component of one vector"""
        seen = {}

        def go(v):
            if v[0] == "regs":
                return all(seen.setdefault(n.x, (tuple(m.x for m in v[1]), j)) == (tuple(m.x for m in v[1]), j) for j, n in enumerate(v[1]))
            return all(map(go, v[2])) if v[0] == "op" else True
        return go(v)

    @staticmethod
    def leaves(v):
        return [x for c in v[2] for x in Vec.leaves(c)] if v[0] == "op" else [v]

    @staticmethod
    def inner(v):
        """operators below the first one"""
        return sum((c[0] == "op") + Vec.inner(c) for c in v[2]) if v[0] == "op" else 0

    # ---- the operators written back
    def bound(self, e, q):
        """the last statement in front of q that sets a variable of e"""
        rd = {n.x for n in e.walk() if n.op == "r"}
        return max([p for p, s in enumerate(self.S[:q]) if s.kind == "def" and s.d in rd] +
                   [t[1] for t in self.temp.values() if rd & set(t[0])], default=-1)

    def build(self, v, q, root):
        """the nodes that give the components of v at statement q"""
        a = v[1]
        if v[0] != "op":
            if v[0] == "mem":
                for n in a:
                    for w in self.src.get(id(n), ()):
                        self.rep[w] = ("mem", n)
            if v[0] == "regs":                                # a vector that is set in another block, or in several
                t = tuple(n.x for n in a)
                self.L.vweb.update({w: (t, j) for j, w in enumerate(t)})
            if v[0] == "same":
                return [self.scalar(n) for n in a]
            return [n.copy() for n in a]
        ch = [self.build(c, q, False) for c in v[2]]
        new = [N(a[k].op, [c[k] for c in ch], a[k].T, a[k].x) for k in range(len(a))]
        if root or self.make == "3" and not any(len(self.L.use.get(w, ())) > 1 for n in a for w in self.src.get(id(n), ())):
            return new
        key = tuple(map(repr, new))
        if key not in self.temp:
            own = [self.one[w][0] for c in v[2] if c[0] == "mem" for n in c[1] for w in self.src.get(id(n), ())] or \
                [self.one[w][0] for n in a for w in self.src.get(id(n), ())]
            p = max([min(own, default=q)] + [self.bound(e, q) for e in new])
            W = [self.L.new(F4) for _ in a]
            for k, w in enumerate(W):
                self.L.fld[w] = (self.L.vecg, 4 * k, 4 * len(W))
                self.put(p, St("def", w, new[k], self.S[min(p, len(self.S) - 1)].k))
            self.L.vecg += 1
            self.temp[key] = (W, p)
        W = self.temp[key][0]
        for k, n in enumerate(a):
            for w in self.src.get(id(n), ()):
                self.rep[w] = ("var", W[k])
        return [N("r", (), F4, w) for w in W]

    def scalar(self, n):
        """a factor all components share: the variable it stood in stays one"""
        for w in self.src.get(id(n), ())[::-1]:
            if len(self.L.use.get(w, ())) > 1:
                return N("r", (), n.T, w)
        return N(n.op, [self.scalar(c) if c is not None else None for c in n.a], n.T, n.x)

    def put(self, p, s):
        self.n += 1
        self.new.append(((p, 1, self.n), s))

    # ---- where the vectors are
    def stores(self):
        """[(statement numbers, vec)] of neighbouring floats of one form that are stored next to each other"""
        G = {}
        for q, s in enumerate(self.S):
            if s.kind == "store" and s.d.T[1] == 4 and s.e.T == F4:
                k, d = place(s.d)
                G.setdefault(k, {}).setdefault(d, q)          # (the first store there)
        out = []
        for k, D in G.items():
            left = sorted(D)
            while left:
                d = left[0]
                run = [d]
                while run[-1] + 4 in D:
                    run.append(run[-1] + 4)
                hit = None
                for n in (3, 4, 2):
                    if len(run) >= n and (n != 2 or len(run) != 3):
                        Q = [D[x] for x in run[:n]]
                        v = self.vec([self.full(self.S[q].e, q) for q in Q])
                        if v and v[0] in ("op", "mem") and self.fine(v) and any(c[0] in ("mem", "regs") for c in self.leaves(v)):
                            hit = (Q, v)
                            break
                if hit:
                    out.append(hit)
                    left = [x for x in left if x not in run[:len(hit[0])]]
                else:
                    left = left[1:]
        return out

    def sums(self):
        """[(statement number, term nodes, vec)]: sums with two to four products of one form"""
        out = []
        for q, s in enumerate(self.S):
            if s.e is None:
                continue
            below = set()
            for n in s.e.walk():
                if n.op != "b" or n.x != ADD or n.T != F4 or id(n) in below:
                    continue
                T, todo = [], [n]
                while todo:
                    m = todo.pop()
                    if m.op == "b" and m.x == ADD and m.T == F4:
                        below.add(id(m))
                        todo += m.a[::-1]
                    else:
                        T.append(m)
                M = [(t, self.full(t, q)) for t in T]
                M = [(t, e) for t, e in M if e.op == "b" and e.x == MUL and e.T == F4]
                hit = None
                for k in (3, 2) if len(M) < 7 else ():
                    for P in itertools.permutations(M, k):
                        v = self.vec([e for _t, e in P])
                        if v and v[0] == "op" and self.fine(v) and (any(c[0] == "mem" for c in self.leaves(v)) or self.known(v)):
                            hit = (q, [t for t, _e in P], v)
                            break
                    if hit:
                        break
                if hit:
                    out.append(hit)
        return out

    def known(self, v):
        """x * x + y * y + z * z of variables: is their order that of places in memory where they are set?"""
        for c in self.leaves(v):
            t = tuple(n.x for n in c[1]) if c[0] == "regs" else ()
            if t and t[0] in self.L.vweb:
                return True
            for i in {i for w in t[:1] for i, _p, _s in self.L.dfn.get(w, ())}:
                V = Vec(self.L, i, "")
                Q = V.where(t)
                e = Q and V.vec([V.full(V.S[q].e, q) for q in Q])
                if e and e[0] != "same" and any(x[0] == "mem" for x in V.leaves(e)):
                    return True
        return False

    def where(self, t):
        """the statements of this block that set the variables t, None when one is set twice here or not at all"""
        Q = [[p for p, s in enumerate(self.S) if s.kind == "def" and s.d == w] for w in t]
        return [q[0] for q in Q] if all(len(q) == 1 for q in Q) else None

    def sets(self, t):
        """the members of the vector variable t are set in the order x, y, z"""
        Q = self.where(t)
        if Q is None:
            return False
        full = [self.full(self.S[q].e, q) for q in Q]
        v = self.vec(full)
        if not v or v[0] in ("same", "regs") or not self.fine(v):
            v = ("one", [self.S[q].e for q in Q])
        lo, hi = min(Q), max(Q)
        for p in (lo, hi):                                    # as early as the first, else as late as the last of them
            if not any(n.op == "r" and n.x in t and r not in Q for r in range(min(p, lo), hi + (p == hi)) for n in self.S[r].nodes()):
                break
        else:
            return False
        new = v[1] if v[0] == "one" else self.build(v, p, True)
        p = max([p] + [self.bound(e, p) for e in new])
        for w, q, e in zip(t, Q, new):
            self.gone.add(q)
            self.put(p, St("def", w, e, self.S[q].k))
        self.finish()
        return True

    # ---- all together
    def finish(self):
        """the statements in their new order, the readers of the values that are gone"""
        L, i = self.L, self.i
        for w, (kind, x) in self.rep.items():
            p = self.one[w][0]
            for j, q, s, n in L.use.get(w, []):
                if n.op != "r":                               # it reads the place of the stored component now
                    continue
                if kind == "var":
                    n.x = x
                elif j == i and self.stable(x, p, q):
                    n.set(x.copy())
        L.B[i].S[:] = [s for _k, s in sorted([((p, 0, 0), s) for p, s in enumerate(self.S) if p not in self.gone] + self.new, key=lambda t: t[0])]
        L.scan()
        st, seq, env = self.does.of(L.B[i].S)
        if (st, seq) != self.was[:2] or any(env.get(w) != v for w, v in self.was[2].items() if L.use.get(w) and any(j != i for j, _p, _s, _n in L.use[w])) or \
                any(env.get(x) != self.was[2].get(w) for w, (kind, x) in self.rep.items() if kind == "var"):
            for j, K in self.keep.items():                    # something was taken across a statement it depends on
                L.B[j].S[:] = K
            L.vecbad += 1
            L.scan()
            return
        L.dead()

    def run(self):
        A = self.stores()
        B = [h for h in A if self.inner(h[1]) or h[1][0] == "op" and     # an operator whose result another one reads
             (self.make in ("2", "3") or any(c[0] == "regs" for c in self.leaves(h[1])))]
        self.L.vecs1 += sum(h[1][0] == "op" for h in A)
        self.L.vecn = max([self.L.vecn] + [len(h[0]) for h in A if h[1][0] == "op"])
        W = {w for h in B for c in self.leaves(h[1]) if c[0] == "mem" for n in c[1] for w in self.src.get(id(n), ())}
        if not B:
            return self.dots()
        if self.make:
            A = [h for h in A if h[1][0] == "op" or any(w in W for n in h[1][1] for w in self.src.get(id(n), ()))]
            last = {}
            for p, Q, v in self.ordered(A + self.others(A)):
                if v[0] == "one":
                    if v[2] is not None:                      # the load that was only made for this store
                        self.back(v[2], self.S[Q[0]].d, Q[0])
                        self.gone.add(self.one[v[2]][0])
                    new = v[1]
                else:
                    new = self.build(v, p, self.make != "2" or v[0] != "op")
                k = self.object(self.S[Q[0]].d)[0]
                p = last[k] = max([p, last.get(k, -1)] + [self.bound(e, max(Q)) for e in new])
                for q, e in zip(Q, new):
                    s = self.S[q]
                    self.gone.add(q)
                    if s.e.op == "r" and s.e.x in self.one and v[0] == "op":
                        self.back(s.e.x, s.d, q)
                    self.put(p, St("store", s.d, e, s.k, s.x))
            self.finish()
            L = self.L
            L.scan()
            Vec(L, self.i, self.make).dots()
        return len(B)

    def ordered(self, A):
        """[(position, statement numbers, vec)]: the members of one object are set in the order of their places; when a place is
        set twice the vectors alone are put together, where their first store stood"""
        G, out = {}, []
        for Q, v in A:
            k, d = self.object(self.S[Q[0]].d)
            G.setdefault(k, []).append((d, Q, v))
        for M in G.values():
            M.sort(key=lambda t: t[0])
            if any(a[0] + sum(self.S[q].d.T[1] for q in a[1]) > b[0] for a, b in zip(M, M[1:])):
                out += [(min(Q), Q, v) for _d, Q, v in M if v[0] != "one"]
                continue
            for j, (_d, Q, v) in enumerate(M):
                out.append((min(q for _e, R, _v in M[j:] for q in R), Q, v))
        return sorted(out, key=lambda t: t[0])

    def others(self, A):
        """the other stores into the objects the vectors go to: values that were only loaded for them are loaded there, and who
        reads such a value further on reads the member"""
        K, done, out = {self.object(self.S[Q[0]].d)[0] for Q, _v in A}, {q for Q, _v in A for q in Q}, []
        for q, s in enumerate(self.S):
            if s.kind == "store" and q not in done and self.object(s.d)[0] in K:
                e, w = s.e, None
                if e.op == "r" and e.x in self.one and self.one[e.x][0] < q and self.one[e.x][1].e.op == "m" and \
                        self.stable(self.one[e.x][1].e, self.one[e.x][0], q) and \
                        all(n is e or j == self.i and r > q and self.stable(s.d, q, r) for j, r, _s, n in self.L.use.get(e.x, ())):
                    w = e.x
                    e = self.one[w][1].e.copy()
                out.append(([q], ("one", [e], w)))
        return out

    def back(self, w, m, q):
        """readers of a stored component read it from the place it was stored in"""
        for j, r, _s, n in self.L.use.get(w, []):
            if j == self.i and r > q and self.stable(m, q, r):
                n.set(N("m", [c.copy() if c is not None else None for c in m.a], F4, m.x))

    def dots(self):
        D = [h for h in self.sums() if self.inner(h[2]) or any(c[0] == "regs" for c in self.leaves(h[2]))]
        if self.make and D:
            for q, T, v in D:
                for t, e in zip(T, self.build(v, q, True)):
                    t.set(e)
            self.finish()
        return len(D)


def variables(L, how):
    """the vectors that live from block to block: three variables become the members of one struct, and every place that sets
    them sets them in the order x, y, z"""
    done = set()
    while True:
        t = next((t for t, _j in L.vweb.values() if t not in done), None)
        if t is None:
            return
        done.add(t)
        D = [L.dfn.get(w, ()) for w in t]
        if not all(D) or any(w in L.pweb for w in t) or any(s.kind != "def" for d in D for _i, _p, s in d) or \
                len({tuple(sorted(i for i, _p, _s in d)) for d in D}) > 1:
            continue
        for k, w in enumerate(t):
            L.fld[w] = (L.vecg, 4 * k, 4 * len(t))
        L.vecg += 1
        for i in sorted({i for i, _p, _s in D[0]}):
            Vec(L, i, how).sets(t)
            L.scan()


def choose(L, how):
    """count the places, then write them as asked for.  "" = the form most functions have: a result that is one operator is an
    object copied to its place ("2"), a result of several operators is built in its place from one object per inner operator ("1"),
    of sums of products with an inner operator only what several read ("3"); two neighbouring floats alone prove nothing ("-")"""
    n, m = vectors(L, "-"), L.vecs1
    L.vauto = ("3" if n else "-") if not m else "-" if L.vecn < 3 else "1" if n else "2"
    how = how or L.vauto
    if how != "-" and (n or m):
        vectors(L, how)
    L.vecs1 = m
    return n


def vectors(L, how):
    """how "-": only count the places; "1": write the operators back; "2": the result is an object of its own too, copied to its
    place afterwards (`p = a + b;` against `NiPoint3 p(a + b)`); "3": only values with several readers are objects"""
    how = "" if how == "-" else how
    n = L.vecs1 = L.vecn = L.vecbad = 0
    L.vweb = {}                                               # variable -> (the variables of its vector, component)
    L.scan()
    L.vecg = 1 + max([g for g, _o, _n in L.fld.values()], default=-1)
    for i in L.order[::-1]:                                   # (what a later block reads names the vectors of an earlier one)
        S = L.B[i].S
        if sum(s.kind == "store" and s.e is not None and s.e.T == F4 for s in S) >= 2 or \
                any(s.e is not None and sum(m.op == "b" and m.x == MUL and m.T == F4 for m in s.e.walk()) > 1 for s in S):
            n += Vec(L, i, how).run() or 0
            L.scan()
    if how:
        variables(L, how)
        L.scan()
    return n
