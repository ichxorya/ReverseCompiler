"""ttext.py ADDR ..: the flat text printed from the list of the true source (rcfix.trip)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcfix
for a in sys.argv[1:]:
    T = rcfix.trip(a, "opt")
    t = (T or {}).get("text")
    print("=====", a, "code equal", (T or {}).get("code"))
    if t: print(t[t.index("rt_fn(") - 20:])
