"""onecmp.py BEFORE.jsonl AFTER.jsonl [LIST.json]: rows of the whole reader per function in two runs"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, sys
def rd(p):
    return {r["addr"]: r for r in map(json.loads, open(in_project("runs/low/%s.jsonl") % p.replace(".jsonl", ""), encoding="utf-8"))}
B, A = rd(sys.argv[1]), rd(sys.argv[2])
L = json.load(open(sys.argv[3])) if len(sys.argv) > 3 else list(A)
L = [a if isinstance(a, str) else a[0] for a in L]
L = [a for a in L if a in A and a in B]
v = lambda r: r.get("rows", r.get("best_rows"))
for a in L:
    print(a, "%4d B  %s -> %s  first %s  %s" % (A[a]["size"], v(B[a]), v(A[a]), A[a].get("low"), str(A[a].get("how"))[:110]))
P = [(a, v(B[a]), v(A[a])) for a in L if v(A[a]) is not None and v(B[a]) is not None]
print(len(L), "functions, exact", sum(x == 0 for _a, x, _y in P), "->", sum(y == 0 for _a, _x, y in P), "sum of rows", sum(x for _a, x, _y in P), "->", sum(y for _a, _x, y in P),
      "fewer", sum(y < x for _a, x, y in P), "more", [(a, x, y) for a, x, y in P if y > x])
