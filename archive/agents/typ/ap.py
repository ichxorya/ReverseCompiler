"""ap.py ADDR "NAME OF ALTERNATIVE" .. [t] [true]: apply alternatives by name, one after the other, to the present first text; text and differing rows"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
a = sys.argv[1]; N = [x for x in sys.argv[2:] if x not in ("t", "true") and "=" not in x or " " in x]
s = rcread.Src(rcread.start(a, {}))
def rows(s):
    r = rcbatch.run([(0, s.text(), int(a, 16), rctruth.size_of(a))], list(rcread.L0_flags(a)[0]))[0]
    return rcread.dist(r), r
print("rows", rows(s)[0])
for n in N:
    M = [(m, f) for k, m, f in rcread.alternatives(s) if n in m]
    if not M: print("no alternative", n); continue
    o = M[0][1](s)
    print(M[0][0], "->", None if o is None else rows(o)[0]); s = o or s
r = rows(s)[1]
if "t" in sys.argv: t = s.text(); print(t[t.index("rt_fn(") - 20:])
for tag, G, O in r.get("diff", []):
    print("  ", tag, "|", "; ".join("%s %s" % (x.mn, x.ops) for x in G), "|", "; ".join("%s %s" % (x.mn, x.ops) for x in O))
print(r.get("err") or "")
