"""truth1.py ADDR ..: the recorded source of a function (tail), its flags, and the flat text printed from its list"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcprint, rcfix
for a in sys.argv[1:]:
    n = 60
    if ":" in a: a, n = a.split(":"); n = int(n)
    d = rcprint.truth_cap(a)
    if not d: print(a, "no truth"); continue
    t = d["text"].rstrip().split("\n")
    print("=====", a, d["flags"]); print("\n".join(x[:170] for x in t[-n:]))
