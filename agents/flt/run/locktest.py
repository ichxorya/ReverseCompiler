"""locktest.py @LIST.json|ADDR.. [old]: first text -> named pointers (rcsched.locks) as long as they help: rows before and after.
old = with the former volatile chains only"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time
import rcread, rcsched, rcbatch, rctruth, rccmp
A = [x for a in sys.argv[1:] if a != "old" for x in (json.load(open(a[1:])) if a[0] == "@" else [a])]
OLD = "old" in sys.argv
if OLD: rcsched.locks = lambda *a, **k: []
n = ex = better = 0; t0 = time.time(); K = {}
for a in A:
    try:
        va, z = int(a, 16), rctruth.size_of(a); fl = list(rcread.L0_flags(a)[0])
        s = rcread.Src(rcread.start(a)); r0 = rcbatch.run([(0, s.text(), va, z)], fl)[0].get("rows")
        d, o, k = rcsched.settle(s, va, z, fl)
    except Exception as e:
        print(a, type(e).__name__, str(e)[:100]); continue
    n += 1; ex += d == 0; better += d is not None and r0 is not None and d < r0
    for q in o.log: K[q.split(" ")[0] + " " + " ".join(q.split(" ")[1:4])[:12]] = K.get(q.split(" ")[0] + " " + " ".join(q.split(" ")[1:4])[:12], 0) + 1
    print(a, z, r0, "->", d, k, "|", "; ".join(o.log)[:150], flush=True)
print(n, "functions, exact", ex, "fewer rows", better, "%.0f s" % (time.time() - t0), K)
