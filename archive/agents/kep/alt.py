"""alt.py ADDR 'alternative name' ..: first text with alternatives applied: text and rows"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
a = sys.argv[1]; s = rcread.Src(rcread.start(a))
for n in sys.argv[2:]:
    f = next(g for k, m, g in rcread.alternatives(s) if m == n or m.startswith(n)); s = f(s)
t = s.text(); r = rcbatch.run([(0, t, int(a, 16), rctruth.size_of(a))], list(rcread.L0_flags(a)[0]))[0]
print(t[t.index("rt_fn(") - 20:]); print("rows", rcread.dist(r), (r.get("err") or "")[:300])
for d in r.get("diff") or []:
    g = lambda I: "; ".join(str(i)[5:60] for i in I)
    print("   %s | %s | %s" % (d[0][:3], g(d[1]), g(d[2])))
