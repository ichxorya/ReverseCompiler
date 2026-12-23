"""ttest.py ADDR FILE: variants of the first text of ADDR: FILE has blocks `== name`, each with lines `OLD => NEW` (literal text, \\n for a line end); rows and the first differences of each"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
a, f = sys.argv[1:3]
t = rcread.start(a, {}); t = t[0] if isinstance(t, tuple) else t
V, nm = {"first text": t}, None
for l in open(f, encoding="utf-8").read().split("\n"):
    if l.startswith("== "): nm = l[3:]; V[nm] = t; continue
    if nm is None or " => " not in l: continue
    x, y = l.split(" => ", 1); x, y = x.replace("\\n", "\n"), y.replace("\\n", "\n")
    if x not in V[nm]: print("not found:", nm, x)
    V[nm] = V[nm].replace(x, y, 1)
R = rcbatch.run([(n, T, int(a, 16), rctruth.size_of(a)) for n, T in V.items()], list(rcread.L0_flags(a)[0]), per=40)
s = lambda i: ("%s %s" % (i.mn, i.ops)).replace("dword ptr ", "").replace("qword ptr ", "q").replace("xmmword ptr ", "x").replace(" + ", "+")[:44]
for n in V:
    r = R.get(n)
    if r is None: print("--", n, "no result"); continue
    d = rcread.dist(r); print("--", n, d if d < 1 << 19 else "ERR " + (r.get("err") or "")[:200])
    for tag, g, o in (r.get("diff") or [])[:6]:
        print("     G " + " | ".join(s(x) for x in g[:8])); print("     O " + " | ".join(s(x) for x in o[:8]))
