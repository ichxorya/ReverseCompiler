import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
sys.path[:0] = [in_project("rc")]
import rcread, rcsched, rctruth, rcbatch, rccmp
for a in sys.argv[1:]:
    va = int(a, 16); t = rcread.start(a, {}); s = rcread.Src(t[0] if isinstance(t, tuple) else t) if not hasattr(t, "body") else t
    fl = list(rcread.L0_flags(a)[0]); size = rctruth.size_of(a)
    r = rccmp.compile_and_compare(s.text(), fl, va, size, "rt_fn"); d0 = rcread.dist(r)
    print(a, d0, "wants", rcsched.wants(s, r))
    for i, x in enumerate(s.body): print("  %2d %s" % (i, x))
    C = [(nm, f(s)) for k, nm, f in rcread.alternatives(s) if k == "order"]; C = [c for c in C if c[1]]
    R = rcbatch.run([(i, o.text(), va, size) for i, (n, o) in enumerate(C)], fl)
    for d, n in sorted((rcread.dist(R[i]), C[i][0]) for i in R)[:3]: print("   ->", d, n)
    import rcord
    M = rcord.pair(r["G"], r["O"])
    print("   game:", " | ".join("%s>%s" % (rcord.txt(x), M.get(i)) for i, x in enumerate(r["G"][:26])))
