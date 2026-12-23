"""opttext.py ADDR opt=value : the lines of the first text that change when one option of the lifter changes"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import difflib
import sys

import rclow

a = sys.argv[1]
opts = dict(x.split("=", 1) for x in sys.argv[2:])
A = rclow.text(a, {}, rclow.Lift(a, {})).splitlines()
B = rclow.text(a, opts, rclow.Lift(a, opts)).splitlines()
A, B = (T[next(i for i, l in enumerate(T) if "rt_fn(" in l and not l.rstrip().endswith(";")):] for T in (A, B))
for l in difflib.unified_diff(A, B, "as it is", " ".join(sys.argv[2:]), lineterm="", n=2):
    print(l[:170])
