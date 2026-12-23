"""tbody.py ADDR FILE [max=N]: whole bodies tried in place of the first text's body: FILE has blocks `== name` followed by the lines of the body"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
a, f = sys.argv[1:3]; mx = int(next((x[4:] for x in sys.argv if x.startswith("max=")), 8))
t = rcread.start(a, {}); t = t[0] if isinstance(t, tuple) else t
i = t.index("rt_fn("); h = t[:t.index("\n{", i) + 3]
V, nm = {"first text": t}, None
for l in open(f, encoding="utf-8").read().split("\n"):
    if l.startswith("== "): nm = l[3:]; V[nm] = h; continue
    if nm: V[nm] += l + "\n"
for n in V:
    if n != "first text": V[n] += "}\n"
R = rcbatch.run([(n, T, int(a, 16), rctruth.size_of(a)) for n, T in V.items()], list(rcread.L0_flags(a)[0]), per=40)
s = lambda i: ("%s %s" % (i.mn, i.ops)).replace("dword ptr ", "").replace("qword ptr ", "q").replace("xmmword ptr ", "x").replace(" + ", "+")[:44]
for n in V:
    r = R.get(n)
    if r is None: print("--", n, "no result"); continue
    d = rcread.dist(r); print("--", n, d if d < 1 << 19 else "ERR " + (r.get("err") or "")[:300])
    for tag, g, o in (r.get("diff") or [])[:mx]:
        print("     G " + " | ".join(s(x) for x in g[:10])); print("     O " + " | ".join(s(x) for x in o[:10]))
