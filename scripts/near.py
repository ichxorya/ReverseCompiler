"""near.py TAG MAXROWS: the differing rows of the best texts that are close, one block per function"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcbatch, rcread
tag, mx = sys.argv[1], int(sys.argv[2]); lo = int(sys.argv[3]) if len(sys.argv) > 3 else 1
only = set(sys.argv[4:])
R = {}
for l in open(in_project("runs/low/%s.jsonl") % tag, encoding="utf-8"):
    r = json.loads(l); R[r["addr"]] = r
Q = sorted((r["rows"], r["size"], a) for a, r in R.items() if isinstance(r.get("rows"), int) and lo <= r["rows"] <= mx and (not only or a in only))
for n, z, a in Q:
    r = R[a]
    x = rcbatch.run([("k", r["text"], int(a, 16), z)], [f for f in r["flags"] if f != "/TC"])["k"]
    print("==", a, z, "rows", n, "how", str(r.get("how"))[:150])
    for t, g, o in (x.get("diff") or [])[:6]:
        f = lambda L: " | ".join(str(i).split(" ", 2)[-1] if 0 else str(i)[-60:] for i in L)
        print("   G", f(g)[:230]); print("   O", f(o)[:230])
