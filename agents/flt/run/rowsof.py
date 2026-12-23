"""rowsof.py FILE.jsonl ADDR [ctx]: the stored best text of a function against the game: every row, ours beside where it differs"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcbatch, rccmp
for l in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(l)
    if r["addr"] == sys.argv[2] and r.get("text"): break
va, size = int(r["addr"], 16), r["size"]
fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
q = rcbatch.run([(1, r["text"], va, size)], fl)[1]
s = lambda i: "%x %-7s %s" % (i.addr & 0xffff, i.mn, i.ops)
for tag, G, O in q.get("diff", []):
    if tag in ("=", "equal", " "): 
        for g in G: print("   ", s(g))
    else:
        for g in G: print("  G ", s(g))
        for o in O: print("  O ", s(o))
print("rows", q.get("rows"), "ok", q.get("ok"), q.get("err"))
if len(sys.argv) > 3:
    t = r["text"]; print(t[t.index("rt_fn(") - 20:])
