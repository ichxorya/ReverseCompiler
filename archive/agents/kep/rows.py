"""rows.py [k=v ..] ADDR ..: rows of the first text (with options), short"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
o = dict(x.split("=") for x in sys.argv[1:] if "=" in x); full = "full" in sys.argv
for a in [x for x in sys.argv[1:] if x.startswith("0x")]:
    t = rcread.start(a, o); r = rcbatch.run([(0, t, int(a, 16), rctruth.size_of(a))], list(rcread.L0_flags(a)[0]))[0]
    print(a, rcread.dist(r), (r.get("err") or "")[-150:].strip())
    if full:
        for d in (r.get("diff") or [])[:5]: print("    ", d[0][:3], "|", "; ".join(str(i)[5:50] for i in d[1])[:110], "|", "; ".join(str(i)[5:50] for i in d[2])[:110])
