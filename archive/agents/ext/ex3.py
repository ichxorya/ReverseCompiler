import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, collections
import rcext, rcpe, rceh, rcdec
for p in rcext.PROJECTS:
    P = rcext.use(p); F = [f for f in rcext.functions(p) if 24 <= f[1] <= 900]
    E = [f for f in F if rcpe.has_cxx_eh(f[0])]; ok = 0; K = collections.Counter()
    for a, n, nm in E[:3000]:
        x = rceh.info(a); ok += x is not None
        if x:
            for to, act in x["states"]: K[rceh.funclet(act)[0] if act else "none"] += 1
    V = rcdec.variadic(); D = sum(1 for a, n, nm in rcext.functions(p) if (P.get(a) or {}).get("params", [])[-1:] == ["void"])
    print("%-12s functions %5d with C++ tables %5d (read %d) actions %s | variadic %d, by record %d | undefined with prototype %d of %d" % (p, len(F), len(E), ok, dict(K), len(V), D, len(P.protos), len(P.stubs)))
