"""best.py TAGS ADDR [full]: the best stored text of a function with its differing rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcbatch, rctruth
P = in_project("runs/low/"); a = sys.argv[2]; B = None
for t in sys.argv[1].split(","):
    for l in open(P + t + ".jsonl" if not t.startswith("rcbench") else in_project("runs/") + t + ".jsonl"):
        if a in l[:60]:
            r = json.loads(l); r["rows"] = r.get("rows", r.get("best_rows")); r["flags"] = r.get("flags") or r.get("best_flags")
            if r["addr"] == a and r.get("text") and (B is None or r["rows"] < B["rows"]): B = r
t = B["text"]; va, n = int(a, 16), rctruth.size_of(a)
r = rcbatch.run([(0, t, va, n)], B["flags"])[0]
print("rows", r.get("rows"), B["flags"])
for d in r.get("diff") or []: print("  G %s\n  O %s" % (["%x %s %s" % (x.addr, x.mn, x.ops) for x in d[1]][:8], ["%s %s" % (x.mn, x.ops) for x in d[2]][:8]))
i = t.index("rt_fn("); i = t.rindex("\n", 0, i); print(t[i:] if "full" in sys.argv else t[i:][:3500])
