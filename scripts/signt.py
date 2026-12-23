"""signt.py ADDR..: rows of the first text with the sign of single variables changed (alternative `sign` of rcalt)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcread, rcalt, rcbatch, rctruth
for a in sys.argv[1:]:
    va = int(a, 16); size = rctruth.size_of(a) if hasattr(rctruth, "size_of") else 0
    s = rcread.Src(rcread.start(a))
    fl = list(rcread.L0_flags(a)[0])
    C = [("start", s)] + [(n, f(s)) for k, n, f in rcalt.alternatives(s) if k == "sign"]
    R = rcbatch.run([(n, c.text() if callable(getattr(c, "text", None)) else str(c), va, size) for n, c in C if c is not None], fl)
    print(a, [(n, R[n].get("rows"), R[n].get("err")) for n, c in C if c is not None])
