"""nearlist.py N TAG[,TAG]: the functions of stored runs whose best text differs in at most N rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcforce, os
P = in_project("runs/")
best = {}
for t in sys.argv[2].split(","):
    p = P + "low/" + t + ".jsonl"
    if not os.path.exists(p): p = P + t + ".jsonl"
    for l in open(p, encoding="utf-8"):
        r = json.loads(l); n = r.get("rows", r.get("best_rows"))
        if n is None or not r.get("text"): continue
        best[r["addr"]] = min(best.get(r["addr"], 9999), n)
A = sorted((n, a) for a, n in best.items() if 0 < n <= int(sys.argv[1]))
print(" ".join(a for n, a in A)); print(len(A), file=sys.stderr)
