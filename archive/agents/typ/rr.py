"""rr.py ADDR .. | @LIST [k=v]: rows of the first text only, one line each; `t` as an argument prints the text, `d` the rows"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rctruth, rcread, rcbatch
A = []
for x in sys.argv[1:]:
    if x[0] == "@": A += json.load(open(x[1:]))
    elif x[:2] == "0x": A.append(x)
o = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x); n0 = 0
for a in A:
    z = rctruth.size_of(a)
    try: t = rcread.start(a, o); fl = list(rcread.L0_flags(a)[0])
    except Exception as e: print(a, z, "NO TEXT", type(e).__name__, str(e)[:120]); continue
    r = rcbatch.run([(0, t, int(a, 16), z)], fl)[0]; d = rcread.dist(r); n0 += d == 0
    print(a, z, "rows", d, (r.get("err") or "")[:200].replace("\n", " "))
    if "t" in sys.argv: print(t[t.rindex("\n", 0, t.index("rt_fn(")) + 1:])
    if "d" in sys.argv:
        g = lambda I: "; ".join(str(i)[10:70] for i in I)
        for x in r.get("diff") or []: print("   %s | %s | %s" % (x[0], g(x[1]), g(x[2])))
print("exact", n0, "of", len(A))
