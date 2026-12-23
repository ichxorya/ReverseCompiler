"""loops.py N SEED: random functions with counted loops: first text as it is / every counted loop with its index back / the same,
start addresses first; and whether a pointer starts from a scaled value without a base in the bytes"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, time, re
from concurrent.futures import ProcessPoolExecutor
def f(h):
    import rcread, rcbatch, rcloop, rcfn
    va, size = h; a = hex(va)
    try:
        t0 = rcread.start(a, {"cnt": "0"})
        if "do {" not in t0: return None
        s = rcread.Src(t0); P = rcloop.places(s)
        if not P: return ("noplace", a, size, 0, 0, 0, False)
    except Exception as e: return None
    def undo(first):
        s = rcread.Src(t0)
        for x in P:
            try: o = rcloop.counted(x, first)(s)
            except Exception: o = None
            if o is not None: s = o
        return s.text()
    T = [t0, undo(False), undo(True)]
    try: X = rcbatch.run([(x, x, va, size) for x in set(T)], list(rcread.L0_flags(a)[0]))
    except Exception: return None
    F = rcfn.Fn(va, size)
    mark = any(re.match(r"^lea \w+, \[\w+\*[248]\]$", x.text) for x in F.ins)
    return ("loop", a, size) + tuple(rcread.dist(X[x]) for x in T) + (mark,)
if __name__ == "__main__":
    import heavy; heavy.turn()                                # one heavy run at a time over all copies
    t0 = time.time()
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    F = [f for f in F if 40 <= f[1] <= 900]; random.Random(int(sys.argv[2])).shuffle(F); F = F[:int(sys.argv[1])]
    with ProcessPoolExecutor(2) as ex: R = [r for r in ex.map(f, F, chunksize=20) if r]
    json.dump(R, open(in_project("runs/low/%s_loops.json") % __file__.replace("\\", "/").split("/")[-3], "w"))
    print(len(F), "functions, %d s, do loops without a place %d" % (time.time() - t0, sum(r[0] == "noplace" for r in R)))
    for nm, Q in (("marked", [r for r in R if r[0] == "loop" and r[6]]), ("other", [r for r in R if r[0] == "loop" and not r[6]])):
        print("%-7s %d  exact: as it is %d, index %d, index with addresses first %d, any %d" % (nm, len(Q), sum(r[3] == 0 for r in Q), sum(r[4] == 0 for r in Q), sum(r[5] == 0 for r in Q), sum(0 in r[3:6] for r in Q)))
        print("     fewer rows with index %d, more %d, same %d" % (sum(min(r[4:6]) < r[3] for r in Q), sum(min(r[4:6]) > r[3] for r in Q), sum(min(r[4:6]) == r[3] for r in Q)))
        print("     lost", [r[1:6] for r in Q if r[3] == 0 and r[4]][:12])
