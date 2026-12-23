"""show1.py ADDR [k=v ..]: first text of the lifter, compiled, with the differing rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rclow, rcread, rcbatch, rctruth
a = sys.argv[1]; o = dict(x.split("=") for x in sys.argv[2:]); size = rctruth.size_of(a)
t = rcread.start(a, o); t = t[0] if isinstance(t, tuple) else t; fl = list(rcread.L0_flags(a)[0])
i = t.index("rt_fn("); print(fl); print(t[t.rindex("\n", 0, i) + 1:])
x = rcbatch.run([(0, t, int(a, 16), size)], fl)[0]; print("rows", rcread.dist(x), (x.get("err") or "")[:200])
for d in x.get("diff") or []:
    g = lambda I: "; ".join(str(i)[:70] for i in I)
    print("   %s | %s | %s" % (d[0], g(d[1]), g(d[2])))
