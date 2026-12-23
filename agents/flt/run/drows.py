"""drows.py TAGS ADDR..: only the differing rows of the best stored texts"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcbatch, rctruth
P = in_project("runs/low/"); W = [x for x in sys.argv[2:] if x.startswith("0x")]; B = {}
for t in sys.argv[1].split(","):
    for l in open(P + t + ".jsonl" if not t.startswith("rcbench") else in_project("runs/") + t + ".jsonl"):
        r = json.loads(l); r["rows"] = r.get("rows", r.get("best_rows")); r["flags"] = r.get("flags") or r.get("best_flags")
        if r["addr"] in W and r.get("text") and r["rows"] is not None and (r["addr"] not in B or r["rows"] < B[r["addr"]]["rows"]): B[r["addr"]] = r
for a in W:
    f = B[a]["flags"]; f = f.split() if isinstance(f, str) else f
    r = rcbatch.run([(0, B[a]["text"], int(a, 16), rctruth.size_of(a))], f)[0]
    print("=====", a, rctruth.size_of(a), "rows", r.get("rows"), "fast" if "/fp:fast" in f else "", (r.get("err") or "")[-150:])
    for d in r.get("diff") or []: print("  G %s\n  O %s" % (["%x %s %s" % (x.addr, x.mn, x.ops) for x in d[1]][:8], ["%s %s" % (x.mn, x.ops) for x in d[2]][:8]))
