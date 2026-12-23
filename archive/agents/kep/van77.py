import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random
import rcread, rckeep, rcbatch, rcfn
R = json.load(open(in_project("runs/low/first2.json"))); n = g = 0; bad = []
for r in R:
    if r[2] != 0: continue
    F = rcfn.Fn(int(r[0], 16), r[1])
    if not rckeep.empty(F): continue
    n += 1
    T = {v: rcread.start(r[0], {"van": v}) for v in ("0", "25")}
    if T["0"] == T["25"]: continue
    X = rcbatch.run([(k, t, int(r[0], 16), r[1]) for k, t in T.items()], list(rcread.L0_flags(r[0])[0]))
    g += 1; print(r[0], r[1], {k: rcread.dist(x) for k, x in X.items()})
print(n, "changed", g)
