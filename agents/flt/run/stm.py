"""stm.py ADDR [opt=value ..]: the lifted statements, block by block"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rclow
O = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
L = rclow.Lift(sys.argv[1], O)
for i in L.order:
    b = L.B[i]
    print("B%d  <- %s -> %s" % (i, b.pred, b.succ))
    for s in b.S: print("   ", repr(s)[:230])
