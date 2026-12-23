"""rcnum.py - how many dead locals put the operands of commutative operations in the game's order.

Why: the optimizer sorts the operands of sums / products by a key; equal shapes are ordered by a hash of the
operands' SYMBOL NUMBERS (rcchain.py). A symbol number is a pool slot (rcpool.py), so it moves when more symbols
are asked for earlier - e.g. by unused locals. The old lever tried pad sizes blindly (multiples of 8 up to 1024,
one compile each). This tool computes, from the compiler's own rules, which operand lists every pad size flips,
so only one compile per DISTINCT outcome is needed, and sizes off the old grid are found (0x1420fc250: 1,025).

  rcnum.py ADDR [--src FILE] sets [--nmax 2048] [--max-sigs 6]      the distinct outcomes, smallest first
  rcnum.py ADDR [--src FILE] try  [--nmax 2048] [--max-sigs 6] [--cap 24] [--out FILE]
                                                                    compile one pad size per outcome, rows each
  rcnum.py ADDR [--src FILE] at                                     where the pad block sits in the allocations

The pad block is the run of lines `int __kqN = 0; (void)__kqN;` (sortcheck's lever); without one, the block is
put at the last code line. Counts are TOTAL sizes of the block. The model is first order: it replays the recorded
allocations with the block resized; a flip can itself change later allocations, so every outcome is compiled.
"""
import collections
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

PAD = re.compile(r"^(\s*)int __kq(\d+) = 0; \(void\)__kq\d+;\s*$")
MARKS = 4
MARK = "__kq_mark%d"


def pad_block(lines):
    """-> (first line index, count, indent) of the pad block, or None"""
    idx = [i for i, l in enumerate(lines) if PAD.match(l)]
    if not idx:
        return None
    if idx != list(range(idx[0], idx[-1] + 1)):
        raise ValueError("the pad block is not contiguous")
    return idx[0], len(idx), PAD.match(lines[idx[0]]).group(1)


def with_pad(src, n, marks=False):
    """the source with a pad block of n locals (marks: followed by references to MARKS unused extern ints, whose
    class-7 allocations show where the block sits in the compiler's allocation order)"""
    L = src.split("\n")
    pb = pad_block(L)
    if pb:
        i, k, ind = pb
        del L[i:i + k]
    else:
        import rcbase
        cl = rcbase.code_lines(L)
        if not cl:
            raise ValueError("no code line for the pad block")
        i = cl[-1]
        ind = L[i][:len(L[i]) - len(L[i].lstrip())]
    new = ["%sint __kq%d = 0; (void)__kq%d;" % (ind, q, q) for q in range(n)]
    if marks:
        new.append(ind + " ".join("(void)%s;" % (MARK % m) for m in range(MARKS)))
    L[i:i] = new
    out = "\n".join(L)
    if marks:
        out = "extern int %s;\n" % ", ".join(MARK % m for m in range(MARKS)) + out
    return out


def mark_event(ev):
    """event index of the first marker: the one run of MARKS consecutive class-7 allocations made by the reader"""
    import rcalloc
    runs, i = [], 0
    while i < len(ev):
        if ev[i][0] == "A" and ev[i][1] == 7 and rcalloc.pname(ev[i][3]) == "ReadFunction":
            j = i
            while j < len(ev) and ev[j][0] == "A" and ev[j][1] == 7:
                j += 1
            if j - i >= MARKS:
                runs.append((i, j - i))
            i = j
        else:
            i += 1
    if len(runs) != 1:
        raise ValueError("marker run not unique: %s" % runs[:5])
    return runs[0][0] + runs[0][1] - MARKS


class Model:
    def __init__(self, addr, src=None, flags=None, fn=None):
        import rcalloc
        import rcchain
        import rcpool
        import rcwhy
        self.addr = "0x%x" % int(addr, 16)
        dsrc = dfl = None
        try:
            dsrc, dfl = rcwhy.draft_of(self.addr)
        except Exception:                                   # noqa: BLE001
            pass
        self.src = src or dsrc
        self.flags = flags or dfl
        pb = pad_block(self.src.split("\n"))
        self.k0 = pb[1] if pb else 0
        msrc = with_pad(self.src, self.k0, marks=True)
        if fn is None:
            import rcbase
            try:
                fn = rcbase.target_name(self.addr, self.src)
            except Exception:                               # noqa: BLE001
                fn = None
        self.fn = fn
        self.name, self.ev, _d = rcalloc.records(msrc, self.flags, fn)
        if not self.ev:
            raise ValueError("no allocation record for %s" % fn)
        self.at = mark_event(self.ev)
        self.L = rcpool.Layout(self.ev)
        self.F = rcpool.Fast(self.L)
        cname, self.recs, _d2 = rcchain.records(msrc, self.flags, self.name, False, "fact")
        self.G, self.mk0, _st = rcchain.build(self.recs, "fact")
        self.roots = rcchain.movable(self.G, self.mk0)
        self.need = rcchain.closure(self.G, self.roots)
        self.sig = {i: rcchain.rtext(self.recs[i], self.G[i]).split(": ", 1)[-1] for i in self.roots}
        sids = set()
        for i in self.need:
            for o in self.recs[i]["ops"]:
                for x in (o, o.get("base") or {}, o.get("index") or {}):
                    if isinstance(x, dict) and x.get("sid") is not None:
                        sids.add(x["sid"])
        self.sids = sorted(sids)
        self.rcchain = rcchain

    def flips(self, total, extra=()):
        """signatures of the operand lists a block of TOTAL locals orders differently from the present block
        (extra: further inserts [(class, count)] at the block, e.g. (3, k) = k expression temps that stay)"""
        d = total - self.k0
        ins = ([(4, d, self.at)] if d else []) + [(c, k, self.at) for c, k in extra if k]
        if not ins:
            return frozenset()
        new = self.F.numbers(ins, want=self.sids)
        got = self.rcchain.whatif(self.G, self.mk0, self.need, self.roots, lambda s: new.get(s, s))
        return frozenset(self.sig[i] for i in got)

    def subset(self, sigs):
        """a cheap test for some operand lists only -> f(total, extra) = the signatures among SIGS that flip"""
        roots = [i for i in self.roots if self.sig[i] in sigs]
        need = self.rcchain.closure(self.G, roots)
        sids = set()
        for i in need:
            for o in self.recs[i]["ops"]:
                for x in (o, o.get("base") or {}, o.get("index") or {}):
                    if isinstance(x, dict) and x.get("sid") is not None:
                        sids.add(x["sid"])
        sids = sorted(sids)

        def f(total, extra=()):
            d = total - self.k0
            ins = ([(4, d, self.at)] if d else []) + [(c, k, self.at) for c, k in extra if k]
            if not ins:
                return frozenset()
            new = self.F.numbers(ins, want=sids)
            got = self.rcchain.whatif(self.G, self.mk0, need, roots, lambda s: new.get(s, s))
            return frozenset(self.sig[i] for i in got)
        return f

    def outcomes(self, nmax=2048):
        """-> [(signatures, [totals])] for every total 0..nmax, fewest signatures first"""
        by = collections.defaultdict(list)
        for total in range(0, nmax + 1):
            if total == self.k0:
                continue
            by[self.flips(total)].append(total)
        return sorted(by.items(), key=lambda kv: (len(kv[0]), min(abs(t - self.k0) for t in kv[1])))


def ranges(ns):
    out, a, b = [], None, None
    for n in sorted(ns):
        if a is None:
            a = b = n
        elif n == b + 1:
            b = n
        else:
            out.append((a, b))
            a = b = n
    if a is not None:
        out.append((a, b))
    return " ".join("%d" % x if x == y else "%d-%d" % (x, y) for x, y in out)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    a = argv[1:]
    addr = a[0]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d   # noqa: E731
    src = open(opt("--src"), encoding="utf-8").read() if "--src" in a else None
    nmax, maxs, cap = int(opt("--nmax", 2048)), int(opt("--max-sigs", 6)), int(opt("--cap", 24))
    cmd = next((x for x in a[1:] if x in ("sets", "try", "at")), "sets")
    M = Model(addr, src, fn=opt("--fn"))
    print("%s %s: pad block of %d at allocation event %d of %d; %d operand lists can move (%d symbols)"
          % (M.addr, (M.name or "?")[:50], M.k0, M.at, len(M.ev), len(set(M.sig.values())), len(M.sids)))
    if cmd == "at":
        return 0
    out = M.outcomes(nmax)
    print("%d distinct outcomes for block sizes 0..%d; with at most %d lists changed: %d"
          % (len(out), nmax, maxs, sum(1 for s, _ in out if 0 < len(s) <= maxs)))
    cands = [(s, ns) for s, ns in out if 0 < len(s) <= maxs]
    if cmd == "sets":
        for s, ns in cands[:cap]:
            print("  %d lists, sizes %s" % (len(s), ranges(ns)[:90]))
            for t in sorted(s)[:6]:
                print("      " + t[:150])
        return 0
    import rcblock
    r0, rows0 = rcblock.compile_rows(M.addr, M.src, M.flags)
    base = r0["rows"] if r0 else None
    print("present block: %s rows differ" % base)
    best = (base if base is not None else 1 << 30, M.k0)
    for s, ns in cands[:cap]:
        n = min(ns, key=lambda t: abs(t - M.k0))
        r, rows = rcblock.compile_rows(M.addr, with_pad(M.src, n), M.flags)
        got = r["rows"] if r else None
        print("  size %4d (%d lists; also %s): %s rows" % (n, len(s), ranges(ns)[:50], got))
        if got is not None and got < best[0]:
            best = (got, n)
        if got == 0:
            break
    print("best: %d rows with a block of %d" % best)
    if "--out" in a and best[1] != M.k0:
        Path(opt("--out")).write_text(with_pad(M.src, best[1]), encoding="utf-8", newline="\n")
        print("written", opt("--out"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
