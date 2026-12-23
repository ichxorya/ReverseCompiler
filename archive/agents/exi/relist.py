"""relist.py JSON OPT ..: the functions an opttest run found changed, measured again with the code as it is now"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rcread, rcbatch
R = json.load(open(sys.argv[1]))
for k in sys.argv[2:]:
    out = []
    for q, a, n, x, y in R:
        if q != k: continue
        try:
            t = [rcread.start(a, {}), rcread.start(a, {k: "0"})]
            X = rcbatch.run([(u, u, int(a, 16), n) for u in set(t)], list(rcread.L0_flags(a)[0]))
            z = [rcread.dist(X[u]) for u in t]
        except Exception as e: z = [repr(e)[:40], None]
        out.append((a, "was %s/%s now %s/%s" % (x, y, z[0], z[1])))
    print(k); [print("   ", *o) for o in out]
