"""vecn.py LIST.json from= to=: components of the largest vector per function (Lift.vecn), only the count"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, sys
import rclow
o = dict(x.split("=", 1) for x in sys.argv[2:])
A = [a if isinstance(a, str) else a[0] for a in json.load(open(sys.argv[1]))][int(o.get("from", 0)):int(o.get("to", 100))]
R = {}
for a in A:
    try:
        L = rclow.Lift(a, {}); R[a] = (L.vecs, L.vecs1, L.vecn, L.vauto, L.vecbad)
    except Exception as e:
        R[a] = None
json.dump(R, open(in_project("runs/low/flt_vecn%s.json") % o.get("from", 0), "w"))
print(len(R), "taken back", [a for a, r in R.items() if r and r[4]])
