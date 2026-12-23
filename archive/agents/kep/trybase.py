"""trybase.py LIST OUT KIND,KIND: every alternative of the given kinds on the first texts of the functions in LIST (json of [rows,size,addr,..])"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, collections
from concurrent.futures import ProcessPoolExecutor
def f(q):
    import rcread, rcbatch
    a, size, K = q
    try:
        s = rcread.Src(rcread.start(a)); T = {"": s.text()}
        for k, name, g in rcread.alternatives(s):
            if k in K:
                o = g(s)
                if o is not None: T.setdefault(name, o.text())
        X = rcbatch.run([(k, t, int(a, 16), size) for k, t in T.items()], list(rcread.L0_flags(a)[0]))
        return a, size, {k: rcread.dist(r) for k, r in X.items()}
    except Exception as e: return a, size, {"error": repr(e)[:100]}
if __name__ == "__main__":
    import heavy; heavy.turn(); t0 = time.time()
    Q = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); K = sys.argv[3].split(",")
    with ProcessPoolExecutor(2) as ex: R = list(ex.map(f, [(q[2], q[1], K) for q in Q], chunksize=4))
    json.dump(R, open(in_project("runs/low/%s.json") % sys.argv[2], "w"))
    ok = [(a, s, d) for a, s, d in R if "" in d]
    print(len(R), "%.0f s" % (time.time() - t0), "exact now", sum(d[""] == 0 for a, s, d in ok), "exact with one", sum(d[""] and min(d.values()) == 0 for a, s, d in ok), "fewer", sum(min(d.values()) < d[""] for a, s, d in ok))
    for a, s, d in ok:
        z = [k for k in d if d[k] == 0]
        if d[""] and z: print(a, s, d[""], z[:8])
