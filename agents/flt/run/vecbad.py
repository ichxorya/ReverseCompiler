"""vecbad.py LIST.json [from= to=]: blocks whose rewriting (rcpoint) was taken back, and the components of the vectors"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, sys, collections
import rclow
o = dict(x.split("=", 1) for x in sys.argv[2:])
A = [a if isinstance(a, str) else a[0] for a in json.load(open(sys.argv[1]))][int(o.get("from", 0)):int(o.get("to", 100))]
R = {}
for a in A:
    try:
        r = []
        for h in ("", "1", "2", "3"):
            L = rclow.Lift(a, {"vec": h}); r.append(L.vecbad)
            if not h: c = (L.vecs, L.vecs1, L.vecn, L.vauto)
        R[a] = (c, r)
    except Exception as e:
        R[a] = (None, repr(e)[:90])
print(len(R), "taken back", [(a, r) for a, (c, r) in R.items() if c is None or any(r)])
print(collections.Counter((c[2], c[3]) for c, r in R.values() if c))
json.dump(R, open(in_project("runs/low/flt_vecbad%s.json") % o.get("from", 0), "w"))
