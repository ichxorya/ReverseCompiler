"""fr2.py ADDR..: rows of the reader's first text, and the text with its differing rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcread, rcbatch, rctruth
for a in sys.argv[1:]:
    va, size = int(a, 16), rctruth.size_of(a); t = rcread.start(a)
    x = rcbatch.run([(1, t, va, size)], list(rcread.L0_flags(a)[0]))[1]
    print(a, size, "rows", rcread.dist(x), end=" ; ")
print()
