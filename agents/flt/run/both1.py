"""both1.py TAGS ADDR [ctx]: stored best text and its differing rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcforce, rcread, rcbatch, rctruth
n, t, fl, size = rcforce.stored(sys.argv[1], sys.argv[2]); size = size or rctruth.size_of(sys.argv[2])
print("rows", n, "flags", fl); i = t.index("rt_fn("); i = t.rindex("\n", 0, i) + 1
k = [l for l in t[:i].split("\n") if l.startswith(("//", "struct U", "union U"))]; print("\n".join(x[:200] for x in k)); print(t[i:])
x = rcbatch.run([(0, t, int(sys.argv[2], 16), size)], fl)[0]
for d in x.get("diff") or []:
    g = lambda I: "; ".join(str(i)[:70] for i in I)
    print("   %s | %s | %s" % (d[0], g(d[1]), g(d[2])))
