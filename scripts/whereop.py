"""whereop.py OP ADDR.. : statements of the lifted form that still hold a node of this kind, with the instruction they come from"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys

import rclow

for a in sys.argv[2:]:
    try:
        L = rclow.Lift(a, {})
    except Exception as e:
        print(a, type(e).__name__, str(e)[:100])
        continue
    n = 0
    for i in L.order:
        for s in L.B[i].S:
            if any(q.op == sys.argv[1] for q in s.nodes()):
                n += 1
                if n < 6:
                    print(a, "B%d" % i, repr(s)[:170], "|", L.ins[s.k].text.split(";")[0].strip()[:60] if s.k is not None and s.k < len(L.ins) else "")
    print(a, n, "statements")
