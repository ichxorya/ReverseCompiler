"""tdiff.py ADDR k=v: the lifter's first text with and without an option (unified diff) and the rows of both"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, difflib
import rclow, rcread, rcbatch, rctruth
a = sys.argv[1]; o = dict(x.split("=", 1) for x in sys.argv[2:])
def t(o):
    x = rclow.text(a, o); return x[0] if isinstance(x, tuple) else x
A, B = t({}), t(o); va, size = int(a, 16), rctruth.size_of(a)
R = rcbatch.run([(0, A, va, size), (1, B, va, size)], list(rcread.L0_flags(a)[0]))
print(a, "default", rcread.dist(R[0]), o, rcread.dist(R[1]))
for ln in list(difflib.unified_diff(A.split("\n"), B.split("\n"), "default", "option", n=1, lineterm=""))[2:]: print("  ", ln[:170])
for k in (0, 1):
    print("rows", "default" if k == 0 else "option")
    for d in (R[k].get("diff") or [])[:14]: print("     ", d[0], "|", "; ".join(str(x) for x in d[1])[:100], "|", "; ".join(str(x) for x in d[2])[:100])
