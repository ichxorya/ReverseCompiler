#!/usr/bin/env python3
"""rcfork: where two compiles part.

Two sources whose instruction lists are equal at one point of the compiler but whose machine code differs made the
compiler decide differently somewhere behind that point, because of state the lists do not show (numbers, flags, list
order, alias sets, scopes).  Both are compiled under rctrace with a breakpoint at the entry and the return of every
routine of a family; each compile gives a log of events of the one function:
    entry   (depth, routine, first argument in words)
    return  (depth, routine, result: 0, small number or p)
The first entry that differs is where the control flow parted; the last returns before it that differ name the
deciding routine.

    log(text, flags, name, start="GlobalOptimize", fam=None, skip=()) -> [event...]
    fork(a, b)                                          -> (index of first differing entry, [differing returns before it])

CLI:  rcfork.py ADDR [--start ROUTINE] [--fam REGEX] [--skip REGEX] [--n N]     truth against rcprint's printed text
      rcfork.py ADDR --lists opt|late                                             the first pass after which the two
                                                                                  instruction lists differ
      rcfork.py A.cpp B.cpp --name SUBSTR [--name2 SUBSTR] [...]                  two sources
"""
import rcpath  # noqa: E402
import re
import sys
from pathlib import Path

import rctrace  # noqa: E402
import rcfire  # noqa: E402

FAM = (r"^(Gopt|Gdf|Hsh|Lopt|Lur|Ssa|Wpa|Vect|Lg[A-Z]|Msc|Fg[A-Z]|Itf|Pp[A-Z]|Peeps|Lo[A-Z]|NCol|Color|Glob|Reg[A-Z]|"
       r"Stk|Sch|Rgn|dop2_|Lower|Cgi|Mul2Shift|AddrModes|Lgo|Disam)")
# tiny helpers entered very often; they decide nothing by themselves
SKIP = r"(HshHash|HshLeaf|HshTuple|HshInsert|GetSize|IsReg$|ItfInterf$|HshFindBucket)"


def log(text, flags, name, start="GlobalOptimize", fam=None, skip=None, cap=400000):
    """events of the function whose name is / contains `name`, from the first entry of `start` on"""
    t = rctrace.Tracer()
    ev = []
    st = {"on": False, "tid": None, "depth": 0, "f": None}
    symno = {}

    def what(p):
        """the first argument in words: opcode of a tuple, kind and number of a leaf"""
        if not p or p < 0x10000:
            return "%x" % p
        try:
            k = t.u8(p + 0xc)
            if 0xc <= k <= 0x1d:
                op = t.u32(p + 8)
                return "op%03x" % op if 0x80 <= op < 0x600 else "p"
            if k in (1, 2, 3):
                s = t.u32(p + 0x24)
                if s > 0x10000:
                    return "leaf%d#%d" % (k, symno.setdefault(s, len(symno)))
            if k == 6:
                return "mem"
            if k == 7:
                return "const"
        except MemoryError:
            pass
        except Exception:
            pass
        return "p"

    def mine(c):
        f = t.u32(t.tls() + 0xdccc)
        if not f:
            return False
        n = t.cstr(t.u32(t.u32(f) + 4), 400)
        return n == name or (name.startswith("~") and name[1:] in n)

    def begin(t_, c):
        if not st["on"] and mine(c):
            st.update(on=True, tid=t.tid, f=t.u32(t.tls() + 0xdccc))
        return None

    def mk(n):
        def enter(t_, c):
            if n == start:
                begin(t_, c)
            if not st["on"] or t.tid != st["tid"] or len(ev) >= cap:
                return None
            if t.u32(t.tls() + 0xdccc) != st["f"]:
                return None
            st["depth"] += 1
            ev.append(("in", st["depth"], n, what(c.ecx)))
            return (st["depth"],)

        def leave(t_, c, saved):
            if saved:
                st["depth"] = saved[0] - 1
                r = c.eax & 0xffffffff
                ev.append(("out", saved[0], n, "0" if not r else "%x" % r if r < 0x1000 else "al0" if not r & 0xff else "p"))
        return enter, leave

    ns = [n for n in rcfire.names(fam or FAM) if not re.search(skip or SKIP, n)]
    if start not in ns:
        ns.append(start)
    for n in ns:
        try:
            e, lv = mk(n)
            t.on(n, enter=e, leave=lv)
        except Exception:
            pass
    r = t.run(text, list(flags or rcfire.FLAGS), timeout=600)
    if not ev:
        print("no event; compiler said: %s" % (r.get("out") or "")[-300:])
    return ev


def fork(a, b):
    """(first differing entry, or None; differing returns before it)"""
    outs, num, ab, ba = [], re.compile(r"[0-9a-f]+$"), {}, {}
    for i, (x, y) in enumerate(zip(a, b)):
        if x[0] != y[0] or x[2] != y[2]:
            return i, outs
        if x[3] == y[3]:
            continue
        if x[0] == "in":
            if "p" in (x[3], y[3]):                           # something else read as a tuple
                continue
            if "#" in x[3] and "#" in y[3] and x[3][:5] == y[3][:5] and \
                    ab.setdefault(x[3], y[3]) == y[3] and ba.setdefault(y[3], x[3]) == x[3]:
                continue                                      # one symbol, seen under another number
            if not (num.match(x[3]) and num.match(y[3])):     # plain numbers: sizes and counts, shown, not decisive
                return i, outs
            outs.append(i)
        elif (x[3] in ("0", "al0")) != (y[3] in ("0", "al0")):
            outs.append(i)
    return (None if len(a) == len(b) else min(len(a), len(b))), outs


STEPS = """GoptInitFunc GoptSimpleConstantFoldFunc GoptCanonicalize GoptReverseCopyProp GoptDeadStores
GoptSingleUseCopyProp SsaOptimize SsaPrunePhis SsaPruneAliasedPhis SsaOptimizeEnd Vectorize WpaGlobOpt LurUnroll
MscAvoidStoreForwardStalls GoptQuickConstantFoldCompare GoptRebuildFlowGraph HshBuildTable GdfInsertArtificialAssigns
GdfInsertAssertions WpaRangeGlobopt GoptOptimizeBlock GdfRemoveArtificialAssigns GdfRemoveAssertions GoptRemoveAssumes
GoptRebuildSdsu GoptRebuildHashTable GoptOptimizeLoop GoptLocalCopyPropagation GoptCleanUp""".split()
LATER = """dop2_PreLowerGlobalOpts Lower Peeps Globregs NColor LoFinalLower LateGlobalOptimize Schedule""".split()


def callees(routine):
    """every named routine the decompiled text of `routine` calls, in text order, as capture points (overloaded ones by
    address), and {point: readable name}"""
    fn = rcpath.ROOT / "local" / "c2decomp"
    by, own = {}, set()
    for l in (fn / "functions.tsv").read_text(encoding="utf-8").splitlines()[1:]:
        c = l.split("\t")
        by.setdefault(c[2], []).append(c[0])                  # columns: va size name callers callees
        if c[2] == routine:                                   # a nameless piece right behind it is its own second half:
            own.add("FUN_%08x" % (int(c[0], 16) + int(c[1])))  # a hook there ends the record of all later steps
    src = next(fn.glob("fn/*_%s.c" % routine)).read_text(encoding="utf-8", errors="replace")
    out, names = [], {}
    for n in dict.fromkeys(re.findall(r"\b([A-Za-z_]\w*)\(", src)):
        if n == routine or n in own or n not in by:
            continue
        for v in by[n]:
            q = n if len(by[n]) == 1 else "@" + v
            out.append(q)
            names[q] = n if len(by[n]) == 1 else "%s@%s" % (n, v)
    return out, names


def steps(text, flags, name, routines=None, span=("GlobalOptimize", "GlobalOptimize")):
    """[(routine, list)]: the function's instruction list after every step of a stretch of the compiler"""
    import rcil0
    t, use = rctrace.Tracer(), []
    for r in routines or STEPS:
        try:
            t.addr(int(r[1:], 16) if r[0] == "@" else r)
            use.append(r)
        except KeyError:                                      # overloaded or absent: its callers' steps show the change
            pass
    c = rcil0.capture(text, list(flags or rcfire.FLAGS), seq=[r + ":leave" for r in use],
                      span=(span[0], span[1], name), timeout=600)
    return [(w.split(":")[0] if w.endswith("leave") else w, F) for w, _n, F in c["seq"]]


def firstlist(A, B, n=14):
    """the first step after which the two lists are not the same program; prints it"""
    import difflib
    import rcprint
    prev = None
    for i, ((w, F), (w2, G)) in enumerate(zip(A, B)):
        if w != w2:
            print("step %d: %s | %s (after %s)" % (i, w, w2, prev))
            return i
        X, Y = rcprint.Canon(F).lines, rcprint.Canon(G).lines
        if X != Y:
            print("step %d of %d: lists differ after %s (equal after %s)" % (i, len(A), w, prev))
            for z in [z for z in difflib.unified_diff(X, Y, lineterm="", n=0) if z[:2] not in ("--", "++", "@@")][:n]:
                print("     ", z[:200])
            return i
        prev = w
    print("lists equal after all %d / %d steps" % (len(A), len(B)))
    return None


def path(ev, i):
    """call path of event i"""
    out, d = [], ev[i][1] + (1 if ev[i][0] == "in" else 1)
    for k in range(i, -1, -1):
        x = ev[k]
        if x[0] == "in" and x[1] < d:
            out.append("%s(%s)" % (x[2], x[3]))
            d = x[1]
            if d == 1:
                break
    return " > ".join(reversed(out))


def fmt(x):
    return "%s%s %s %s" % ("  " * min(x[1], 12), ">" if x[0] == "in" else "<", x[2], x[3])


def report(a, b, n=12, outs_n=6):
    i, outs = fork(a, b)
    print("events %d / %d; first differing entry %s; differing returns / numbers before it %d" % (len(a), len(b), i, len(outs)))
    for k in outs[:2] + (outs[-outs_n:] if len(outs) > 2 else []):
        print("  %d: %s: %s | %s     in %s" % (k, a[k][2], a[k][3], b[k][3], path(a, k)[-200:]))
    if i is None:
        return
    print("  path: %s" % path(a, i - 1)[-400:])
    for k in range(max(0, i - n), i):
        print("     = %s" % fmt(a[k]))
    for k in range(i, min(i + n, max(len(a), len(b)))):
        print("     %-60s | %s" % (fmt(a[k]) if k < len(a) else "", fmt(b[k]) if k < len(b) else ""))


def main(argv):
    opt, pos = {}, []
    i = 0
    while i < len(argv):
        if argv[i].startswith("--"):
            opt[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            pos.append(argv[i])
            i += 1
    kw = {"start": opt.get("start", "GlobalOptimize"), "fam": opt.get("fam"), "skip": opt.get("skip")}
    n = int(opt.get("n", 12))
    if pos and pos[0].startswith("0x"):
        import rcprint
        import rcil2c
        for a in pos:
            d = rcprint.truth_cap(a)
            if not d or not d.get("F"):
                print("no known source for this address (rctruth): name two source files instead")
                return 1
            text = rcil2c.Printer(d["F"]).text()
            print("== %s" % a)
            if "lists" in opt:
                sp = ("dop2_PreLowerGlobalOpts", "LoFinalRunAtEnd") if opt["lists"] == "late" else ("GlobalOptimize",) * 2
                rs = LATER if opt["lists"] == "late" else None
                firstlist(steps(d["text"], d["flags"], d["name"], rs, sp), steps(text, d["flags"], "rt_fn", rs, sp), n)
                continue
            report(log(d["text"], d["flags"], d["name"], **kw), log(text, d["flags"], "rt_fn", **kw), n)
    elif len(pos) == 2:
        x, y = (Path(p).read_text(encoding="utf-8") for p in pos)
        nm = "~" + opt["name"]
        fl = opt["flags"].split() if opt.get("flags") else None
        report(log(x, fl, nm, **kw), log(y, fl, "~" + opt["name2"] if opt.get("name2") else nm, **kw), n)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
