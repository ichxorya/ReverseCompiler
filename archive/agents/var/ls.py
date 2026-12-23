"""ls.py [k=v ..] ADDR ..: the lifter's statement list with webs and instruction numbers"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rclow
o = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x)
for a in [x for x in sys.argv[1:] if "=" not in x]:
    L = rclow.Lift(a, o); print("==", a, "pweb", L.pweb, "axes", {k: v for k, v in rclow.axes(L).items()})
    for i in L.order:
        b = L.B[i]; print(" B%d pred %s succ %s %s" % (i, b.pred, b.succ, b.term))
        for s in b.S: print("    [%s] %s" % (s.k, str(s)[:200]))
