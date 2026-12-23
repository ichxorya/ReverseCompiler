"""aggshow.py ADDR NAME-PART: text and rows of one rcagg alternative of the first text"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth, rcagg, rcwhole
a, nm = sys.argv[1], sys.argv[2]
t = rcread.start(a, {}); s = rcread.Src(t)
for k, n, f in rcread.alternatives(s):
    if nm in n:
        r = f(s)
        if r is None: print(n, "-> None"); continue
        q = r.text(); R = rcbatch.run([(0, q, int(a, 16), rctruth.size_of(a))], list(rcread.L0_flags(a)[0]))[0]
        print("==", n, rcread.dist(R), (R.get("err") or "")[:300]); i = q.find("struct RV"); print(q[i if i >= 0 else q.index("rt_fn("):])
        for d in R.get("diff") or []: print("   %s | %s | %s" % (d[0], "; ".join(str(i)[:60] for i in d[1])[:200], "; ".join(str(i)[:60] for i in d[2])[:200]))
        break
else: print("no such alternative")
