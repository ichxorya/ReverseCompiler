import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random
import rclow, rcread, rcalt, rcbatch, rctruth
for a in sys.argv[1:]:
    try: L = rclow.Lift(a, {}); t = rcread.start(a)
    except Exception as e: print(a, "lift", str(e)[:60]); continue
    c = L.early()
    if c is None: print(a, "-"); continue
    s = rcread.Src(t); ty = s.head[-1].split(" rt_fn")[0].split()[-1]
    va, size = int(a, 16), rctruth.size_of(a); T = [("base", t)]
    for late in (False, True):
        o = rcalt.result("(%s)%d" % (ty, c), late)(s)
        if o is not None: T.append(("late" if late else "top", o.text()))
    R = rcbatch.run([(k, x, va, size) for k, x in T], list(rcread.L0_flags(a)[0]))
    print(a, size, c, {k: rcread.dist(R[k]) for k, _x in T})
