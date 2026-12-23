"""ms.py [k=v ..] ADDR ..: first texts of several functions in one go, with the differing rows (compact)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import re, rclow, rcread, rcbatch, rctruth, rcfn
o = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x); code = o.pop("code", "0")
for a in [x for x in sys.argv[1:] if "=" not in x]:
    size = rctruth.size_of(a); t = rcread.start(a, o); t = t[0] if isinstance(t, tuple) else t
    fl = list(rcread.L0_flags(a)[0]); x = rcbatch.run([(0, t, int(a, 16), size)], fl)[0]
    i = t.index("rt_fn("); print("=====", a, size, "rows", rcread.dist(x), (x.get("err") or "")[:200])
    if code == "1":
        for q in rcfn.Fn(int(a, 16), size).ins: print("    %x %s" % (q.addr & 0xffff, q.text))
    print("\n".join(l for l in t[t.rindex("\n", 0, i) + 1:].split("\n") if not re.match(r"^    \w+ v\d+;$", l)))
    for d in x.get("diff") or []:
        g = lambda I: "; ".join(str(i)[5:70] for i in I)
        print("   # %s | %s | %s" % (d[0], g(d[1]), g(d[2])))
