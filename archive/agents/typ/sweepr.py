"""sweepr.py N SEED OUT [lo hi] [max=40]: N random functions; where the first text misses by at most max rows, every variable with every other type (rctype.retype),
one at a time -> runs/low/OUT.jsonl {addr, size, rows, low: [[v, T0, T1, rows], ..], text}"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, random, collections
import rcread, rcbatch, rctruth, rclow, sweep
W = in_project("runs/low/")
def job(q):
    a, mx = q
    try:
        t = rcread.start(a); fl = list(rcread.L0_flags(a)[0]); z = rctruth.size_of(a)
        d = rcread.dist(rcbatch.run([(0, t, int(a, 16), z)], fl)[0])
        if d == 0 or d > mx: return {"addr": a, "size": z, "rows": d if d < 1 << 20 else None}
        _a, d0, L = sweep.one((a, t, fl, z))
        if isinstance(L, str): return {"addr": a, "size": z, "rows": d, "err": L}
        return {"addr": a, "size": z, "rows": d, "n": len(L), "bad": sum(isinstance(x[3], str) for x in L), "low": [x for x in L if not isinstance(x[3], str) and x[3] < d],
                "same": sum(x[3] == d for x in L), "text": t, "flags": fl}
    except rclow.Unsupported as e:
        return {"addr": a, "rows": None, "err": "unsupported"}
    except Exception as e:
        return {"addr": a, "rows": None, "err": "%s %s" % (type(e).__name__, str(e)[:100])}
if __name__ == "__main__":
    P = [x for x in sys.argv[1:] if "=" not in x]; o = dict(x.split("=") for x in sys.argv[1:] if "=" in x)
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    lo, hi = (int(x) for x in (P[3:5] or (24, 900)))
    F = [f for f in F if lo <= f[1] <= hi]; random.Random(int(P[1])).shuffle(F); A = [hex(a) for a, z in F[:int(P[0])]]
    import heavy; heavy.turn()
    from concurrent.futures import ProcessPoolExecutor
    t0 = time.time(); n = m = w = z = 0; secs = float(o.get("secs", 225))
    with ProcessPoolExecutor(2) as ex, open(W + P[2] + ".jsonl", "w", encoding="utf-8", newline="\n") as f:
        for k in range(0, len(A), 40):
            if time.time() - t0 > secs: print("stopped at", k); break
            for r in ex.map(job, [(a, int(o.get("max", 40))) for a in A[k:k + 40]], chunksize=2):
                f.write(json.dumps(r) + "\n"); n += 1
                if r.get("n"): m += 1; w += bool(r["low"]); z += any(x[3] == 0 for x in r["low"])
    print("%d functions, %d swept, %d with fewer rows, %d exact by one change, %.0f s" % (n, m, w, z, time.time() - t0))
