import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rclow, rcread, rcbatch
P = in_project("runs/low/")
R = [r for f in ("reg_opttest_501.json", "reg_opttest.json") for r in json.load(open(P + f)) if r[0] in ("keep", "early")]
S = {}
for k, a, size, w, o in R:
    va = int(a, 16); T = {}
    for n, kw in (("none", ""),):
        pass
        try: T[n] = rcread.start(a)
        except Exception as e: T[n] = None
    T["off"] = rcread.start(a, {k: "0"})
    J = {t for t in T.values() if t}; X = rcbatch.run([(t, t, va, size) for t in J], list(rcread.L0_flags(a)[0]))
    D = {n: rcread.dist(X[t]) if t else None for n, t in T.items()}
    for n in D: S.setdefault((k, n), []).append(D[n])
    if k == "early" or len(set(D.values()) - {None}) > 2 or D["none"] > D["off"]: print(k, a, size, D)
for q, v in S.items(): print(q, len(v), "exact", sum(x == 0 for x in v), "rows", sum(x or 0 for x in v))
