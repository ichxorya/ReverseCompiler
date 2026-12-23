"""fldlook.py LIST.json [from=][to=][max=]: which values the rule `fld` takes for members, with the way to the reader"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rclow, rcread, rctruth
P = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
A = json.load(open(sys.argv[1])) if sys.argv[1].endswith(".json") else sys.argv[1].split(",")
n = 0
for a in A[int(P.get("from", 0)):int(P.get("to", 9999))]:
    try: L = rclow.Lift(a, {})
    except Exception: continue
    if not L.fld: continue
    n += 1
    if n > int(P.get("max", 12)): break
    print("==", a, rctruth.size_of(a), "candidates", L.fldc, "groups", len({g[0] for g in L.fld.values()}))
    for v, g in L.fld.items():
        D, U = L.dfn[v], L.use[v]
        print("   ", g, "defs", len(D), "uses", len(U), "B%s:%s" % D[0][:2], repr(D[0][2].e)[:70], "->", *["B%s:%s %s" % (i, q, s.kind) for i, q, s, _n in U[:3]])
