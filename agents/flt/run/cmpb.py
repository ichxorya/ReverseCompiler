"""cmpb.py OLDTAG NEWTAG SAMPLE..: two benchmark runs of the whole reader, function by function"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, sys
R = in_project("runs/rcbench_%s_%s.jsonl")
o, n = sys.argv[1:3]; T = [0, 0, 0]
for s in sys.argv[3:]:
    A = {r["addr"]: r for r in map(json.loads, open(R % (s, o)))}; B = [json.loads(l) for l in open(R % (s, n))]
    ex = lambda r: r is not None and r["status"] in ("ok", "thunk") and r["best_rows"] == 0
    B = [r for r in B if r["addr"] in A]; T[0] += len(B); T[1] += sum(ex(A[r["addr"]]) for r in B); T[2] += sum(map(ex, B))
    print("==", s, len(B), "exact", sum(ex(A[r["addr"]]) for r in B), "->", sum(map(ex, B)), " at the first text", sum(r.get("first_rows") == 0 for r in B), " sec %.0f" % sum(r.get("sec") or 0 for r in B))
    print("   lost  ", " ".join("%s:%s" % (r["addr"], r["best_rows"]) for r in B if ex(A[r["addr"]]) and not ex(r)))
    print("   gained", " ".join("%s(%s)" % (r["addr"], A[r["addr"]]["best_rows"]) for r in B if ex(r) and not ex(A[r["addr"]])))
    print("   left  ", " ".join("%s:%s/%s%s" % (r["addr"], r["best_rows"], A[r["addr"]]["best_rows"], "" if r["status"] == "ok" else "[" + r["status"] + " " + str(r.get("why"))[:40] + "]") for r in sorted(B, key=lambda r: r["best_rows"] if r["best_rows"] is not None else 9999) if not ex(r)))
print("all", T)
