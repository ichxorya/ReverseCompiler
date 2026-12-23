"""altcount.py FILE.jsonl MIN MAX [N] : how many single changes the best text of a missed function offers, how many of them lie at the
rows that differ, and how long the compiler needs for one text"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import sys
import time

import rcbatch
import rcread

R = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
lo, hi, top = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]) if len(sys.argv) > 4 else 30
R = [r for r in R if r.get("rows") and lo <= r["size"] < hi and r.get("text")][:top]
A, N, T = [], [], []
kinds = collections.Counter()
for r in R:
    va = int(r["addr"], 16)
    fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
    s = rcread.Src(r["text"])
    H = rcread.hot(s, va, r["size"], fl)
    near = n = 0
    X = []
    for kind, name, f in rcread.alternatives(s):
        o = f(s)
        if o is None:
            continue
        n += 1
        kinds[kind] += 1
        d = rcread.reach(s, o, H)
        near += d <= 1
        if len(X) < 40:
            X.append((o.text(), o.text(), va, r["size"]))
    t = time.time()
    rcbatch.run(X, fl)
    t = (time.time() - t) / max(len(X), 1) * 1000
    A.append(n)
    N.append(near)
    T.append(t)
    print(r["addr"], r["size"], "rows", r["rows"], "changes", n, "near", near, "ms per text %.0f" % t, flush=True)
A.sort(), N.sort(), T.sort()
print("median changes", A[len(A) // 2], "near", N[len(N) // 2], "ms", "%.0f" % T[len(T) // 2], "| more than 200:", sum(a > 200 for a in A), "of", len(A),
      "| near more than 200:", sum(a > 200 for a in N))
print(kinds.most_common(24))
