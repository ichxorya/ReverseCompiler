"""ts.py ADDR [src] [list] [ours] [rows]: true source (function text only), true list, list of our stored text, rows of it"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re
from pathlib import Path
import vocab, rcfix, rcbatch, rcprint, rcil0
a, W = sys.argv[1], sys.argv[2:] or ["src", "list", "ours", "rows"]
F = [x for x in W if x.endswith(".jsonl")]
f = F[0] if F else in_project("runs/low/voc1.jsonl")
d = rcfix.truth(a, "opt")
if "src" in W:
    d0 = rcprint.truth_cap(a)
    t = d0["text"]
    nm = d0.get("name") or ""
    print("==== true source", nm, d["flags"])
    print(t if len(t) < 9000 or "all" in W else t[-9000:])
if "list" in W:
    print("==== true list")
    for x in rcprint.Canon(d["F"]).lines: print("   ", x[:220])
B = [json.loads(l) for l in open(f, encoding="utf-8")]; B = [r for r in B if r["addr"] == a and r.get("text")]
if B:
    r = B[-1]; va, size = int(a, 16), r["size"]
    fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
    if "ours" in W:
        c = rcil0.capture(r["text"], fl, point="GlobalOptimize:leave", only=lambda nm: "rt_fn" in nm)
        print("==== our list")
        for nm, G in c["funcs"].items():
            if G:
                for x in rcprint.Canon(G).lines: print("   ", x[:220])
    if "text" in W:
        t = r["text"]; print(t[t.index("rt_fn(") - 20:])
    if "rows" in W:
        q = rcbatch.run([(1, r["text"], va, size)], fl)[1]
        s = lambda i: "%x %-7s %s" % (i.addr & 0xffff, i.mn, i.ops)
        print("==== rows")
        for tag, G, O in q.get("diff", []):
            for g in G: print("  G ", s(g)[:100])
            for o in O: print("  O ", s(o)[:100])
        print("rows", q.get("rows"), q.get("err"))
