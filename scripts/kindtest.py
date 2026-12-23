"""kindtest.py FILE.jsonl[,FILE] KIND[,KIND] [MIN MAX] : on the best text of every function the reader missed, each alternative of these kinds alone:
how often it is offered, brings fewer rows, solves the function.  One process, no lock"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import sys

import rcbatch
import rcread

W = in_project("runs/low/")
R = {}
for f in sys.argv[1].split(","):
    for l in open(f if "/" in f else W + f + ".jsonl", encoding="utf-8"):
        r = json.loads(l)
        R[r["addr"]] = r
K = set(sys.argv[2].split(","))
lo, hi = (int(x) for x in (sys.argv[3:5] or (0, 1 << 20)))
R = [r for r in R.values() if r.get("rows") and r.get("text") and lo <= r["size"] < hi]
C, N, G = collections.Counter(), 0, []
for r in R:
    va = int(r["addr"], 16)
    s = rcread.Src(r["text"])
    A = [(n, o) for k, n, f in rcread.alternatives(s) if k in K for o in [f(s)] if o is not None]
    if not A:
        continue
    N += 1
    fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
    Q = rcbatch.run([("", s.text(), va, r["size"])] + [(i, o.text(), va, r["size"]) for i, (n, o) in enumerate(A)], fl)
    b = rcread.dist(Q[""])
    D = sorted((rcread.dist(Q[i]), n) for i, (n, o) in enumerate(A))
    bad = [Q[i].get("err") for i in range(len(A)) if Q[i].get("err")]
    C["errors"] += len(bad)
    if bad and C["errors"] - len(bad) < 3:
        print("  error", r["addr"], str(bad[0])[-160:].replace("\n", " "))
    C["exact" if D[0][0] == 0 else "fewer" if D[0][0] < b else "same" if D[0][0] == b else "more"] += 1
    if D[0][0] < b:
        G.append((r["addr"], r["size"], b, D[0][0], D[0][1]))
print("%d missed functions, offered in %d: %s" % (len(R), N, dict(C)))
for g in sorted(G, key=lambda g: (g[3], g[1]))[:40]:
    print("  %s %d B rows %d -> %d  %s" % g)
