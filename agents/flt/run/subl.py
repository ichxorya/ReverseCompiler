"""subl.py ADDR [diff] [k=v ..] < variants: replacements in the lifter's first text; 'old ==> new' lines, a blank line ends a variant"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rclow, rcread, rcbatch, rctruth
a = sys.argv[1]; o = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
t = rcread.start(a, o); t = t[0] if isinstance(t, tuple) else t
V, cur = [], []
for ln in sys.stdin.read().split("\n") + [""]:
    if ln.strip(): cur.append(ln)
    elif cur: V.append(cur); cur = []
T = [("base", t)]
for i, v in enumerate(V):
    q = t; ok = True
    for ln in v:
        old, new = ln.split("==>"); old, new = old.strip().replace("\\n", "\n"), new.strip().replace("\\n", "\n")
        if old not in q: ok = False; print("variant", i + 1, "not found:", old)
        q = q.replace(old, new)
    if ok: T.append((i + 1, q))
va, size = int(a, 16), rctruth.size_of(a)
R = rcbatch.run([(k, q, va, size) for k, q in T], list(rcread.L0_flags(a)[0]))
for k, q in T:
    print("==", k, rcread.dist(R[k]), str(R[k].get("err") or "")[:200])
    if "diff" in sys.argv:
        for d in R[k].get("diff") or []: print("     ", d[0], "|", "; ".join(str(x) for x in d[1])[:90], "|", "; ".join(str(x) for x in d[2])[:90])
