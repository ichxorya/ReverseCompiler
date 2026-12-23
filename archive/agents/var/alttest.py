"""alttest.py N SEED OUT: random functions; the first text against its forms with loads written again (load / all) and with single
variables put together (own w v): rows of each -> runs/low/OUT.json [[addr, size, rows, {name: rows}]]"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time, collections
from concurrent.futures import ProcessPoolExecutor
def f(H):
    import rcread, rcbatch, rcalt
    T, out = {}, []
    for va, size in H:
        a = hex(va)
        try:
            t = rcread.start(a); s = rcread.Src(t); fl = tuple(rcread.L0_flags(a)[0])
        except Exception: continue
        X = {"": t}
        for k, n, g in rcalt.alternatives(s):
            if k in ("own", "unshare") and (k != "own" or sum(x[:3] == "own" for x in X) < 6):
                try: r = g(s)
                except Exception: continue
                if r is not None and r.text() not in X.values(): X[n] = r.text()
        if len(X) > 1:
            for n, t in X.items(): T.setdefault(fl, []).append(((a, n), t, va, size))
    R = {}
    for fl, B in T.items():
        try: Y = rcbatch.run(B, list(fl))
        except Exception: continue
        for k, t, va, size in B:
            if k in Y: R.setdefault((k[0], size), {})[k[1]] = rcread.dist(Y[k])
    return [(a, z, q.pop("", 1 << 20), q) for (a, z), q in R.items()]
if __name__ == "__main__":
    import heavy; heavy.turn()
    t0 = time.time()
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    F = [f for f in F if 24 <= f[1] <= 900]; random.Random(int(sys.argv[2])).shuffle(F); F = F[:int(sys.argv[1])]
    with ProcessPoolExecutor(2) as ex: R = [r for c in ex.map(f, [F[i:i + 25] for i in range(0, len(F), 25)]) for r in c]
    json.dump(R, open(in_project("runs/low/%s.json") % sys.argv[3], "w"))
    print(len(F), "functions %.0f s, with a form %d" % (time.time() - t0, len(R)))
    C = collections.defaultdict(collections.Counter); E = collections.defaultdict(list)
    for a, z, b, q in R:
        for n, r in q.items():
            k = n if n[:3] != "own" else "own " + n.split()[2][0]
            w = "exact both" if b == r == 0 else "gained" if r == 0 else "lost" if b == 0 else "fewer" if r < b else "more" if r > b else "same"
            C[k][w] += 1; E[k, w].append((a, z, n, b, r))
    for k in C: print(k, dict(C[k])); print("   gained", E[k, "gained"][:25]); print("   lost", E[k, "lost"][:12])
