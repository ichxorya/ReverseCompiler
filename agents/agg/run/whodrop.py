"""whodrop.py ADDR K [k=v ..]: which pass of the lifter removes (or changes) the statement of instruction K"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rclow, rcread
a, K = sys.argv[1], int(sys.argv[2]); o = dict(x.split("=", 1) for x in sys.argv[3:])
last = [None]; depth = [0]
def state(L):
    try: return [(i, s.kind, repr(s.d)[:50], repr(s.e)[:80]) for i in L.B for s in L.B[i].S if s.k == K]
    except Exception: return None
def wrap(nm, f):
    def g(self, *x, **y):
        r = f(self, *x, **y)
        s = state(self)
        if s != last[0] and s is not None:
            print("%-14s %s" % (nm, s)); last[0] = s
        return r
    return g
for nm in dir(rclow.Lift):
    f = getattr(rclow.Lift, nm)
    if callable(f) and not nm.startswith("__") and not nm.startswith("i_") and nm not in ("soff", "written", "rd", "mem", "val", "inobj", "scan", "addrof", "strip", "effect", "alias", "tests", "against", "vtab", "copies1", "tidy", "values", "bycl", "place", "var", "shifted", "show", "bare", "same_tail"):
        if not isinstance(rclow.Lift.__dict__.get(nm), staticmethod): setattr(rclow.Lift, nm, wrap(nm, f))
L = rclow.Lift(a, o)
