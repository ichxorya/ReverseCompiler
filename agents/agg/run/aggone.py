"""aggone.py ADDR.. | @LIST.json [kind=K] [n=40] [show]: the first text and every rcagg alternative of it, compiled: rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rclow, rcread, rcbatch, rctruth, rcagg
o = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x)
A = [x for x in sys.argv[1:] if x.startswith("0x")]
for x in sys.argv[1:]:
    if x.startswith("@"): A += json.load(open(x[1:]))
A = A[:int(o.get("n", 40))]
for a in A:
    try: t = rcread.start(a, {})
    except Exception as e: print(a, "error", e); continue
    s = rcread.Src(t); T = [("base", t)]
    for k, nm, f in rcagg.alternatives(s):
        if o.get("kind", k) == k:
            r = f(s)
            if r is not None and r.text() != t: T.append((nm, r.text()))
    if len(T) < 2: print(a, "none"); continue
    va, size = int(a, 16), rctruth.size_of(a)
    R = rcbatch.run([(k, q, va, size) for k, q in T], list(rcread.L0_flags(a)[0]))
    print(a, size, " | ".join("%s %s%s" % (k[:50], rcread.dist(R[k]), " " + str(R[k].get("err"))[:160] if R[k].get("err") else "") for k, q in T))
    if "show" in sys.argv:
        for k, q in T: print(k); print(q[q.index("rt_fn("):] if k == "base" else q)
