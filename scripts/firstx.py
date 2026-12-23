"""firstx.py PROJECT|all N SEED OUT [rec=0|1|both] [kinds=own,lib,gen] [MIN MAX]: first.py for the other projects (rcext): the lifter's first
text of N random functions per project. rec=0 (default 1): without debug records\n(both: two runs, the second to OUT_norec). Result: one list as first.py writes it, the address
column "project:0x..", so that clus.py and missclass.py read it"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import os, sys, json, random, time, collections
from concurrent.futures import ProcessPoolExecutor
CL = ((24, 32), (32, 60), (60, 120), (120, 300), (300, 901))
def f(q):
    project, rec, H = q
    import rcext, rcpe
    if rcpe.EXT is None or (rcpe.EXT.name, rcpe.EXT.rec) != (project, rec): rcext.use(project, rec)
    import rcread, rcbatch
    out, B = [], []
    for va, size in H:
        a = hex(va)
        try:
            t = rcread.start(a); t = t[0] if isinstance(t, tuple) else t
            B.append((a, t, va, size))
        except Exception as e: out.append((project + ":" + a, size, None, "%s: %s" % (type(e).__name__, str(e)[:80]), []))
    try: X = rcbatch.run(B, list(rcpe.EXT.flags))
    except Exception as e: X, why = {}, "%s: %s" % (type(e).__name__, str(e)[:80])
    else: why = ""
    for a, t, va, size in B:
        r = X.get(a)
        if r is None: out.append((project + ":" + a, size, None, "no result " + why, [])); continue
        d = [(x[0], [str(i) for i in x[1]][:12], [str(i) for i in x[2]][:12]) for x in (r.get("diff") or [])[:14]]
        out.append((project + ":" + a, size, rcread.dist(r), str(r.get("err") or "")[:160], d))
    return out
def table(R):
    G = collections.defaultdict(list)
    for r in R: G[r[0].split(":")[0]].append(r)
    print("%-12s %6s %7s" % ("project", "n", "exact"), " ".join("%14s" % ("%d-%d" % (a, b)) for a, b in CL), "  no text")
    for p, Q in list(G.items()) + ([("all", R)] if len(G) > 1 else []):
        S = [[r for r in Q if a <= r[1] < b] for a, b in CL]
        print("%-12s %6d %6.1f%%" % (p, len(Q), 100 * sum(r[2] == 0 for r in Q) / len(Q)),
              " ".join("%14s" % ("%.0f%% of %d" % (100 * sum(r[2] == 0 for r in s) / len(s), len(s)) if s else "-") for s in S), "  %d" % sum(r[2] is None for r in Q))
if __name__ == "__main__":
    import heavy, rcext
    A = [x for x in sys.argv[1:] if "=" not in x]; O = dict(x.split("=") for x in sys.argv[1:] if "=" in x)
    rec, kinds = O.get("rec", "1") != "0", O.get("kinds", "own,lib,gen").split(",")
    PS = rcext.PROJECTS if A[0] == "all" else A[0].split(","); lo, hi = (int(A[4]), int(A[5])) if len(A) > 5 else (24, 900)
    recs = [("", True), ("_norec", False)] if O.get("rec") == "both" else [("", rec)]
    F = {}
    for p in PS:
        L = [(a, n) for a, n, _ in rcext.functions(p, kinds) if lo <= n <= hi]
        random.Random(int(A[2])).shuffle(L); F[p] = L[:int(A[1])]
    rcext.use(None)
    if sum(map(len, F.values())) > 100: heavy.turn()
    for tag, rec in recs:
        t0 = time.time(); C = [(p, rec, L[i:i + 40]) for p, L in F.items() for i in range(0, len(L), 40)]
        with ProcessPoolExecutor(2) as ex: R = [r for c in ex.map(f, C) for r in c]
        json.dump(R, open(in_project("runs/low/%s.json") % (A[3] + tag), "w"))
        print("%d functions %.0f s, debug records %s" % (len(R), time.time() - t0, "used" if rec else "withheld")); table(R)
        print("errors:", collections.Counter((r[3] or "")[:70] for r in R if r[2] is None or r[2] >= 1 << 20).most_common(12), flush=True)
