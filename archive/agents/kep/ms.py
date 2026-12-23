"""ms.py ADDR ..: first text + rows of several functions"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rclow, rcread, rcbatch, rctruth
for a in sys.argv[1:]:
    if "=" in a: continue
    size = rctruth.size_of(a); o = dict(x.split("=") for x in sys.argv[1:] if "=" in x)
    try: t = rcread.start(a, o)
    except Exception as e: print(a, "FAIL", repr(e)[:200]); continue
    t = t[0] if isinstance(t, tuple) else t; fl = list(rcread.L0_flags(a)[0])
    x = rcbatch.run([(0, t, int(a, 16), size)], fl)[0]
    i = t.index("rt_fn("); print("=====", a, size, "rows", rcread.dist(x), " ".join(fl)[25:], (x.get("err") or "")[:200]); print(t[t.rindex("\n", 0, i) + 1:].strip())
    for d in x.get("diff") or []:
        g = lambda I: "; ".join(str(i)[5:60] for i in I)
        print("   %s | %s | %s" % (d[0][:3], g(d[1]), g(d[2])))
