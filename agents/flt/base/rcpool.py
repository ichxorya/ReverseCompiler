"""rcpool.py - the compiler's symbol-number pools, replayed: what number every symbol gets, and what numbers
they would get if extra symbols were allocated at some point (a dead local, another inline expansion ...).

Read from the compiler (SymAllocPool / SymAlloc / SymFree / SymInit, see rc_passes.md section 8): a symbol number is
a slot of a pool of 32; a pool takes the next 32 numbers of a per-function counter when it is created; classes that
share a pool list take slots in request order; a freed record keeps its number and is handed out again.
So an operand-order tie (rcchain.py) is a statement about how many symbols were asked for before, per pool list.

  rcpool.py ADDR|- [--src FILE] [--flags "..."] [--fn S] check          replay against the recorded numbers
  rcpool.py ADDR ... groups                                             classes per pool list, pools in order
  rcpool.py ADDR ... whatif CLASS COUNT EVENT                           numbers after COUNT extra symbols at EVENT
"""
import collections
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
import rcalloc                                                   # noqa: E402

POOL = 32
INIT = 4                                                         # pools made by SymInit before any symbol is asked for


class Layout:
    """Pool structure of one recorded compile (events = rcalloc.records()[1])."""

    def __init__(self, ev):
        self.ev = ev
        first = {}                                               # number -> (event, class) of its first allocation
        for i, e in enumerate(ev):
            if e[0] == "A" and e[2] not in first:
                first[e[2]] = (i, e[1])
        self.first = first
        # pool list of a class: classes seen in the same pool share one list
        par = {}

        def find(x):
            while par.setdefault(x, x) != x:
                par[x] = par[par[x]]
                x = par[x]
            return x
        bypool = collections.defaultdict(set)
        for n, (i, c) in first.items():
            bypool[n // POOL].add(c)
        for cs in bypool.values():
            cs = sorted(cs)
            for c in cs[1:]:
                par[find(c)] = find(cs[0])
        self.group = {c: find(c) for c in set(c for _, c in first.values())}
        # fresh slots of each list in event order, and the pools (list, ordinal) in the order they were created
        self.fresh = collections.defaultdict(list)               # list -> [(event, number)]
        for n, (i, c) in sorted(first.items(), key=lambda kv: kv[1][0]):
            self.fresh[self.group[c]].append((i, n))
        self.pools = sorted(set(first) and {n // POOL for n in first})
        self.owner = {p: self.group[next(iter(bypool[p]))] for p in bypool}

    def check(self):
        """-> (slots, slots whose number is not the next one of their list's current pool)"""
        bad, tot = 0, 0
        for g, fr in self.fresh.items():
            cur = {}                                             # pool -> next slot expected
            for i, n in fr:
                tot += 1
                p, s = divmod(n, POOL)
                exp = cur.get(p, None)
                if exp is None:
                    # a pool is entered at its first unused slot: 0, unless slots were taken before the recording
                    cur[p] = s + 1
                    continue
                if s != exp:
                    bad += 1
                cur[p] = s + 1
        return tot, bad

    def renumber(self, inserts):
        """inserts = [(class, count, event)]: COUNT extra symbols of CLASS asked for just before EVENT, never freed.
        -> {old number: new number} for every slot. Pools that exist before the recording starts (those entered
        at a slot > 0, or created by SymInit) keep their place; every later pool is created when its list needs
        it, in event order, and takes the next 32 numbers."""
        ins = collections.defaultdict(list)
        for c, n, at in inserts:
            ins[self.group.get(c, c)].append((at, n))
        # per list: sequence of slot requests (event, old number or None for an inserted symbol)
        seqs = {}
        for g in set(self.fresh) | set(ins):
            fr = [(i, 1, n) for i, n in self.fresh.get(g, [])]
            for at, n in ins.get(g, []):
                fr += [(at, 0, None)] * n                        # 0: before the recorded event at the same index
            fr.sort(key=lambda t: (t[0], t[1]))
            seqs[g] = fr
        # SymInit makes the first INIT pools (one per start list); every later pool is made when its list needs
        # one, in event order, and takes the next 32 numbers
        init = collections.defaultdict(list)
        for p in sorted(self.owner):
            if p < INIT:
                init[self.owner[p]].append(p)
        events = []
        for g, fr in seqs.items():
            for k, (i, pri, old) in enumerate(fr):
                events.append((i, pri, k, g, old))
        events.sort(key=lambda t: (t[0], t[1], t[3] if t[1] == 0 else 0, t[2]))   # inserted at one event: lower list first
        counter = INIT
        cur = {}                                                 # list -> [pool, next slot]
        new = {}
        for i, pri, k, g, old in events:
            st = cur.get(g)
            if st is None or st[1] >= POOL:
                if init[g]:
                    st = [init[g].pop(0), 0]
                else:
                    st = [counter, 0]
                    counter += 1
                cur[g] = st
            num = st[0] * POOL + st[1]
            st[1] += 1
            if old is not None:
                new[old] = num
        return new


class Fast:
    """The same replay as Layout.renumber, but for chosen numbers only and without walking the events: per pool
    list the sorted events of its fresh slots; a pool's number is the count of pool requests before it."""

    def __init__(self, L):
        import bisect
        self.bisect = bisect
        self.L = L
        self.F = {g: [i for i, n in fr] for g, fr in L.fresh.items()}
        self.where = {}                                          # number -> (list, index among its fresh slots)
        for g, fr in L.fresh.items():
            for j, (i, n) in enumerate(fr):
                self.where[n] = (g, j)
        self.initp = collections.defaultdict(list)
        for pl in sorted(L.owner):
            if pl < INIT:
                self.initp[L.owner[pl]].append(pl)

    def _segs(self, g, ins):
        """ins = sorted [(event, count)] of list g -> segments (first new index, kind, first base index or event,
        length); kind 1 = recorded slots, 0 = inserted"""
        F, out, new, base = self.F.get(g, []), [], 0, 0
        for at, n in ins:
            b = self.bisect.bisect_left(F, at)
            if n < 0:                                            # a smaller block: the |n| slots just before the
                b2 = max(base, b + n)                            # event are gone, later slots move down
                if b2 > base:
                    out.append((new, 1, base, b2 - base))
                    new += b2 - base
                base = b
                continue
            if b > base:
                out.append((new, 1, base, b - base))
                new += b - base
                base = b
            if n:
                out.append((new, 0, at, n))
                new += n
        if len(F) > base:
            out.append((new, 1, base, len(F) - base))
        return out

    def numbers(self, inserts, want=None):
        """-> {old number: new number} for the numbers in want (default: all)"""
        bisect = self.bisect
        byg = collections.defaultdict(list)
        for c, n, at in inserts:
            byg[self.L.group.get(c, c)].append((at, n))
        segs = {g: self._segs(g, sorted(byg.get(g, []))) for g in set(self.F) | set(byg)}
        ninit = {g: len(self.initp.get(g, [])) for g in segs}

        def time_of(g, m):                                       # (event, 0 inserted / 1 recorded) of new index m
            for new, kind, x, ln in segs[g]:
                if new <= m < new + ln:
                    return (self.F[g][x + m - new], 1) if kind else (x, 0)
            return None

        def count_before(g, t):                                  # slots of list g allocated before time t
            ev_, pri = t
            tot = 0
            for new, kind, x, ln in segs[g]:
                if kind:
                    F = self.F[g]
                    hi = bisect.bisect_left(F, ev_, x, x + ln) if pri == 0 else bisect.bisect_left(F, ev_, x, x + ln)
                    tot += hi - x
                else:
                    if x < ev_:
                        tot += ln
            return tot

        cache = {}

        def pool_of(g, k):
            if k < ninit[g]:
                return self.initp[g][k]
            key = (g, k)
            if key in cache:
                return cache[key]
            t = time_of(g, POOL * k)
            n = INIT + (k - ninit[g])
            for g2 in segs:
                if g2 == g:
                    continue
                c = count_before(g2, t)
                if t[1] == 0 and g2 < g:                         # inserted at the same event: lower list first
                    for new, kind, x, ln in segs[g2]:
                        if not kind and x == t[0]:
                            c += ln
                if c > 0:
                    n += max(0, (c - 1) // POOL - ninit[g2] + 1)
            cache[key] = n
            return n

        out = {}
        for old in (want if want is not None else self.where):
            w = self.where.get(old)
            if w is None:
                continue
            g, j = w
            m = None
            for new, kind, x, ln in segs[g]:
                if kind and x <= j < x + ln:
                    m = new + j - x
                    break
            out[old] = pool_of(g, m // POOL) * POOL + m % POOL
        return out


def main(argv):
    import rcwhy
    if len(argv) < 3:
        print(__doc__)
        return 2
    addr = argv[1]
    src = flags = fn = None
    a = argv[2:]
    if "--src" in a:
        src = open(a[a.index("--src") + 1], encoding="utf-8").read()
    if "--flags" in a:
        flags = a[a.index("--flags") + 1].split()
    if "--fn" in a:
        fn = a[a.index("--fn") + 1]
    if addr != "-":
        s0, f0 = rcwhy.draft_of("0x%x" % int(addr, 16))
        src = src or s0
        flags = flags or f0
    name, ev, d = rcalloc.records(src, flags, fn)
    L = Layout(ev)
    cmd = next((x for x in a if x in ("check", "groups", "whatif")), "check")
    if cmd == "check":
        tot, bad = L.check()
        same = L.renumber([])
        diff = [(o, n) for o, n in same.items() if o != n]
        print("%s: %d events, %d slots, %d not sequential in their list; replay without inserts changes %d numbers"
              % (name, len(ev), tot, bad, len(diff)))
        if diff:
            print("  first changed:", sorted(diff)[:12])
    elif cmd == "groups":
        gs = collections.defaultdict(list)
        for c, g in L.group.items():
            gs[g].append(c)
        for g, cs in sorted(gs.items()):
            ps = [p for p in sorted(L.owner) if L.owner[p] == g]
            print("list of classes %s: %d slots, %d pools: %s" % (sorted(cs), len(L.fresh[g]), len(ps),
                                                                " ".join(str(p) for p in ps[:40])))
    else:
        i = a.index("whatif")
        c, n, at = int(a[i + 1]), int(a[i + 2]), int(a[i + 3])
        new = L.renumber([(c, n, at)])
        ch = sorted((o, v) for o, v in new.items() if o != v)
        print("%d of %d numbers change; first: %s" % (len(ch), len(new), ch[:10]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
