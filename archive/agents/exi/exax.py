"""exax.py N SEED AXIS OUT [k=v ..]: random functions that have the axis: rows of the first text for every value (value None = start)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, collections, time, concurrent.futures
AX = sys.argv[3] if len(sys.argv) > 3 else "exit"
FIX = dict(x.split("=", 1) for x in sys.argv[5:])
def f(q):
    a, size = q
    import rcread, rclow, rcbatch
    try:
        L0 = rclow.Lift(a, dict(FIX)); A = rclow.axes(L0)
        if AX not in A: return None
        T = {}
        for v in A[AX]:
            try: T[v] = rcread.start(a, dict(FIX, **{AX: v}))
            except Exception: pass
        T = {k: (t[0] if isinstance(t, tuple) else t) for k, t in T.items()}
        J = sorted({t for t in T.values() if t})
        X = rcbatch.run([(x, x, int(a, 16), size) for x in J], list(rcread.L0_flags(a)[0]))
        return a, size, A[AX][0], {k: rcread.dist(X[t]) if t else 1 << 20 for k, t in T.items()}
    except Exception as e: return None
if __name__ == "__main__":
    import heavy; heavy.turn(); t0 = time.time()
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    P = [("0x%x" % int(x["address"], 16) if isinstance(x["address"], str) else "0x%x" % x["address"], x["size"]) for x in F if 24 <= x["size"] <= 900]
    random.seed(int(sys.argv[2])); X = random.sample(P, int(sys.argv[1]))
    with concurrent.futures.ProcessPoolExecutor(2) as ex: R = [r for r in ex.map(f, X, chunksize=20) if r]
    json.dump(R, open(in_project("runs/low/exi_%s.json") % sys.argv[4], "w"))
    print(len(X), "functions", len(R), "with", AX, "%.0f s" % (time.time() - t0))
    C = collections.Counter()
    for a, s, d, r in R:
        g = "start=%r" % d; C[g, "n"] += 1
        for k, v in r.items(): C[g, k] += v == 0
        if not r: continue
        C[g, "any"] += min(r.values(), default=1 << 20) == 0
        if min(r.values(), default=1 << 20) < r.get(d, 1 << 20): C[g, "start not best"] += 1
    for k, v in sorted(C.items(), key=str): print(k, v)
