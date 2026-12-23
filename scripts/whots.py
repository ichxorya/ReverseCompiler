"""whots ADDR K : which step of the lifter changes the argument types of the call at instruction K"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rclow
addr, K = sys.argv[1], int(sys.argv[2])
last = [None]


def look(L, name):
    try:
        for i in L.order:
            for s in L.B[i].S:
                for n in s.nodes():
                    if n.op == "call" and n.x.get("k") == K:
                        t = str(n.x["ts"])
                        if t != last[0]:
                            print(name, t, [(a.op, a.T) for a in n.a])
                            last[0] = t
                        return
    except Exception:
        pass


def wrap(cls, name, f):
    def g(self, *a, **k):
        r = f(self, *a, **k)
        look(self, name)
        return r
    return g


for name, f in list(vars(rclow.Lift).items()):
    if callable(f) and not name.startswith("__") and not isinstance(f, (staticmethod, classmethod)):
        setattr(rclow.Lift, name, wrap(rclow.Lift, name, f))
rclow.Lift(addr, {})
