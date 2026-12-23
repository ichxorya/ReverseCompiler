#!/usr/bin/env python3
"""rcfire: the firing record.  Which routines of the real compiler act on a piece of source.

Purpose: pin a compiler decision BEFORE reading its code.  The source is compiled by the real compiler under
rctrace with a breakpoint at the entry and the return of every optimizer / lowering / peephole routine (names from
local/c2decomp/functions.tsv).  Per routine the record holds
    calls      how often it was entered
    nz         how often it returned non-zero (routines that report "changed"; predicates return non-zero too)
    op         opcode of the tuple handed over in ecx at entry -> at return, when it changed (a rewrite in place)
Routines that are entered very often without one opcode change are disarmed on the way (--max-hits).

    rec = fire(text, flags, fam=None, max_hits=4000)   -> {"rc", "funcs", "order": [name...], "stat": {name: {...}}}
    diff(rec_a, rec_b)                                 -> rows of routines whose record differs

CLI:  rcfire.py FILE.cpp [--flags "/O2 /GS- /MD /EHsc /GR"] [--fam REGEX] [--max-hits N] [--all]
      rcfire.py A.cpp --vs B.cpp [...]      the routines whose record differs between two sources
(Git Bash: prefix MSYS_NO_PATHCONV=1 when --flags is given.)
"""
import re
import sys
from pathlib import Path

import rctrace  # noqa: E402

from rcpath import ROOT  # noqa: E402
FLAGS = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]
FAM = (r"^(PpSsa|Pp[A-Z]|Peeps|Gopt|Opt[A-Z]|Opeq|Fg[A-Z]|Lopt|Lur|Lg[A-Z]|Lgo|LoFinal|Lo[A-Z]|Msc[A-Z]|Ssa[A-Z]|"
       r"Hsh[A-Z]|Gdf|Mul2Shift|AddrModes|Inl[A-Z]|Cgi|CC[A-Z])")
PRED = re.compile(r"(Is|Can|Has|Query|Get|Find|Cmp|Check|Legal|Ok|Worth|Valid|Need|Should|Count|Lookup)")


def names(fam=None):
    """plain routine names of the decompile index that match the family expression"""
    rx = re.compile(fam or FAM)
    seen, out = set(), []
    for ln in (ROOT / "local" / "c2decomp" / "functions.tsv").read_text(encoding="utf-8").splitlines()[1:]:
        p = ln.split("\t")
        if len(p) < 3:
            continue
        n = p[2]
        if re.fullmatch(r"[A-Za-z0-9_]+", n) and rx.search(n):
            if n in seen:
                seen.add("!" + n)
            seen.add(n)
            out.append(n)
    return [n for n in out if "!" + n not in seen]


def fire(text, flags=None, fam=None, max_hits=4000):
    t = rctrace.Tracer()
    stat, order = {}, []

    def op_of(a):
        try:
            return t.u32(a + 8) if a and a > 0x10000 else None
        except Exception:
            return None

    def mk(n):
        s = stat[n] = {"calls": 0, "nz": 0, "op": {}}

        def enter(t_, c):
            s["calls"] += 1
            if s["calls"] > max_hits and not s["op"]:
                try:
                    t.disarm(n)
                    s["disarmed"] = True
                except Exception:
                    pass
            return (c.ecx, op_of(c.ecx))

        def leave(t_, c, saved):
            if c.eax:
                s["nz"] += 1
            if saved and saved[1] is not None:
                b = op_of(saved[0])
                if b is not None and b != saved[1] and b < 0x1000 and saved[1] < 0x1000:
                    k = "%#x->%#x" % (saved[1], b)
                    s["op"][k] = s["op"].get(k, 0) + 1
                    if n not in order:
                        order.append(n)
        return enter, leave

    armed = 0
    for n in names(fam):
        try:
            e, lv = mk(n)
            t.on(n, enter=e, leave=lv)
            armed += 1
        except Exception:
            stat.pop(n, None)
    res = t.run(text, flags or FLAGS)
    return {"rc": res.get("rc"), "out": res.get("out"), "funcs": res.get("funcs") or {}, "armed": armed,
            "order": order, "stat": {n: s for n, s in stat.items() if s["calls"]}}


def rows(rec, all_=False):
    out = []
    for n, s in rec["stat"].items():
        if s["op"] or all_ or (s["nz"] and not PRED.search(n)):
            out.append((0 if s["op"] else 1, rec["order"].index(n) if n in rec["order"] else 10 ** 6, n, s))
    return [(n, s) for _, _, n, s in sorted(out, key=lambda r: (r[0], r[1], r[2]))]


def show(rec, all_=False):
    print("rc %s, %d routines armed, %d entered" % (rec["rc"], rec["armed"], len(rec["stat"])))
    for n, s in rows(rec, all_):
        ops = " ".join("%s x%d" % kv for kv in sorted(s["op"].items()))
        print("  %-38s calls %5d  nz %5d  %s%s" % (n, s["calls"], s["nz"], ops, "  (disarmed)" if s.get("disarmed") else ""))


def diff(a, b):
    out = []
    for n in sorted(set(a["stat"]) | set(b["stat"])):
        x = a["stat"].get(n, {"calls": 0, "nz": 0, "op": {}})
        y = b["stat"].get(n, {"calls": 0, "nz": 0, "op": {}})
        if x.get("disarmed") or y.get("disarmed"):
            continue
        if (x["calls"], x["nz"], x["op"]) != (y["calls"], y["nz"], y["op"]):
            out.append((n, x, y))
    return out


def _index():
    """sorted (va, size, name) of every decompiled routine: return address -> routine"""
    out = []
    for ln in (ROOT / "local" / "c2decomp" / "functions.tsv").read_text(encoding="utf-8").splitlines()[1:]:
        p = ln.split("\t")
        if len(p) >= 3:
            try:
                out.append((int(p[0], 16), int(p[1]), p[2]))
            except ValueError:
                pass
    out.sort()
    return out


def callers(text, prims, flags=None, depth=3):
    """who calls a primitive (e.g. Tuple::MakeEa): {prim: {"A < B < C": count}} from the return addresses on the
    stack at its entry (the first `depth` stack words that point into a known routine)"""
    import bisect
    idx = _index()
    vas = [r[0] for r in idx]
    t = rctrace.Tracer()
    out = {p: {} for p in prims}

    def who(a):
        pref = a - (t.va(rctrace.PREF_BASE) - rctrace.PREF_BASE)
        i = bisect.bisect_right(vas, pref) - 1
        if i >= 0 and idx[i][0] <= pref < idx[i][0] + idx[i][1]:
            return idx[i][2]
        return None

    def mk(p):
        def enter(t_, c):
            chain = []
            try:
                for k in range(0, 96):
                    n = who(t.u32(c.esp + 4 * k))
                    if n and (not chain or chain[-1] != n):
                        chain.append(n)
                        if len(chain) >= depth:
                            break
            except Exception:
                pass
            key = " < ".join(chain) or "?"
            out[p][key] = out[p].get(key, 0) + 1
        return enter

    for p in prims:
        t.on(p, enter=mk(p))
    res = t.run(text, flags or FLAGS)
    return {"rc": res.get("rc"), "prims": out}


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    f, flags, fam, mh, all_, vs = argv[0], None, None, 4000, False, None
    if "--prim" in argv:
        k = argv.index("--prim")
        fl = argv[argv.index("--flags") + 1].split() if "--flags" in argv else None
        r = callers(Path(f).read_text(encoding="utf-8"), argv[k + 1].split(","), fl)
        print("rc", r["rc"])
        for p, d in r["prims"].items():
            print(" ", p, sum(d.values()), "calls")
            for key, n in sorted(d.items(), key=lambda kv: -kv[1]):
                print("     %4d  %s" % (n, key))
        return 0
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--flags":
            flags = argv[i + 1].split()
            i += 2
        elif a == "--fam":
            fam = argv[i + 1]
            i += 2
        elif a == "--max-hits":
            mh = int(argv[i + 1])
            i += 2
        elif a == "--vs":
            vs = argv[i + 1]
            i += 2
        elif a == "--all":
            all_ = True
            i += 1
        else:
            raise SystemExit("unknown argument " + a)
    ra = fire(Path(f).read_text(encoding="utf-8"), flags, fam, mh)
    if not vs:
        show(ra, all_)
        return 0
    rb = fire(Path(vs).read_text(encoding="utf-8"), flags, fam, mh)
    print("A = %s (rc %s), B = %s (rc %s)" % (f, ra["rc"], vs, rb["rc"]))
    for n, x, y in diff(ra, rb):
        fx = " ".join("%s x%d" % kv for kv in sorted(x["op"].items()))
        fy = " ".join("%s x%d" % kv for kv in sorted(y["op"].items()))
        print("  %-38s A calls %4d nz %4d %-22s | B calls %4d nz %4d %s" % (n, x["calls"], x["nz"], fx, y["calls"], y["nz"], fy))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
