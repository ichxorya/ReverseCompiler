"""aggopt.py K=V [K=V ..] @LIST.json | ADDR.. [show]: rows of the first text with and without options, one line each (small lists)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, traceback
import rcread, rcbatch, rctruth
o = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x)
A = [x for x in sys.argv[1:] if x.startswith("0x")]
for x in sys.argv[1:]:
    if x.startswith("@"): A += json.load(open(x[1:]))
n = [0, 0, 0, 0]
for a in A:
    try: t, u = rcread.start(a, {}), rcread.start(a, dict(o))
    except Exception as e: print(a, "error", traceback.format_exc()[-400:]); continue
    if t == u: print(a, "same text"); continue
    va, size = int(a, 16), rctruth.size_of(a)
    R = rcbatch.run([(0, t, va, size), (1, u, va, size)], list(rcread.L0_flags(a)[0]))
    x, y = rcread.dist(R[0]), rcread.dist(R[1])
    n[0] += x == 0; n[1] += y == 0; n[2] += x < y; n[3] += x > y
    print(a, size, "now", x, "| with options", y, str(R[0].get("err") or "")[:200])
    if "show" in sys.argv: print(t[t.rindex("\n", 0, t.index("rt_fn(")) + 1:])
print("exact now", n[0], "with options", n[1], "| now better", n[2], "worse", n[3])
