"""bytetest.py N SEED: random functions whose first text the byte rule changes: rows with and without"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random
from concurrent.futures import ProcessPoolExecutor
def f(h):
    import rclow, rcread, rcbatch
    va, size = h; a = hex(va)
    try:
        T = []
        for o in ({}, {OPT: "0"}):
            t = rcread.start(a, o); T.append(t[0] if isinstance(t, tuple) else t)
        if T[0] == T[1]: return None
        X = rcbatch.run([(i, t, va, size) for i, t in enumerate(T)], list(rcread.L0_flags(a)[0]))
        return a, size, rcread.dist(X[0]), rcread.dist(X[1])
    except Exception as e: return None
OPT = sys.argv[3] if len(sys.argv) > 3 else "byte"
if __name__ == "__main__":
    import heavy; heavy.turn()                                # one heavy run at a time over all copies
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    F = [f for f in F if 24 <= f[1] <= 900]; random.Random(int(sys.argv[2])).shuffle(F); F = F[:int(sys.argv[1])]
    with ProcessPoolExecutor(2) as ex: R = [r for r in ex.map(f, F, chunksize=20) if r]
    print(len(F), "changed", len(R), "exact with", sum(r[2] == 0 for r in R), "without", sum(r[3] == 0 for r in R), "fewer", sum(r[2] < r[3] for r in R), "more", sum(r[2] > r[3] for r in R))
    print("lost", [r for r in R if r[3] == 0 and r[2]]); print("more", [r for r in R if r[2] > r[3]][:12])
