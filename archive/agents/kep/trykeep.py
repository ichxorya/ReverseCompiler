"""trykeep.py LIST OUT: ways to cut the references into objects, on the first texts of the functions in LIST"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, collections, re
from concurrent.futures import ProcessPoolExecutor
def callee(ln):
    m = re.search(r"\b(FUN_\w+)\(", ln); return m.group(1) if m else None
def f(q):
    import rcread, rcbatch, rckeep
    a, size = q
    try:
        s0 = rcread.Src(rcread.start(a)); T = {"": s0.text()}
        for E in (8, 17, 24, 25, 32, 33, 64, 1 << 30):
            for rep in (0, 1):
                for how in ("all", "first", "last"):
                    s = s0; done = 0
                    B = rckeep.bases(s, rcread.DEF)
                    for b in B:
                        while 1:
                            S = [(c, H) for c, H in rckeep.split(s, rckeep.refs(s, b), E, rep, callee) if c >= 8 and len(H) > 1 and any(r[4] == 0 for r in H) and rckeep.crosses(s, H, rcread.CALL)]
                            if how == "last": S = S[::-1]
                            o = None
                            for c, H in S:
                                o = rckeep.put(s, b, c, H, rcread.block, rcread.opens, rcread.simple)
                                if o: break
                            if not o: break
                            s = o; done += 1
                            if how != "all": break
                        if done and how != "all": break
                    if done: T[(E, rep, how)] = s.text()
        X = rcbatch.run([(k, t, int(a, 16), size) for k, t in T.items()], list(rcread.L0_flags(a)[0]))
        return a, size, {str(k): rcread.dist(r) for k, r in X.items()}
    except Exception as e: return a, size, {"error": repr(e)[:200]}
if __name__ == "__main__":
    import heavy; heavy.turn(); t0 = time.time()
    Q = json.load(open(in_project("runs/low/%s.json") % sys.argv[1]))
    with ProcessPoolExecutor(2) as ex: R = list(ex.map(f, [(q[2], q[1]) for q in Q], chunksize=4))
    json.dump(R, open(in_project("runs/low/%s.json") % sys.argv[2], "w"))
    print(len(R), "%.0f s" % (time.time() - t0), [r for r in R if "error" in r[2]][:3])
    ok = [r for r in R if "" in r[2]]; C = collections.Counter(); W = collections.Counter(); M = collections.Counter()
    for a, s, d in ok:
        for k in d:
            if k: C[k] += d[k] == 0; W[k] += d[k] < d[""]; M[k] += d[k] > d[""]
    for k in sorted(C, key=lambda k: -C[k]): print(k, "exact", C[k], "fewer", W[k], "more", M[k])
    print("any", sum(min(d.values()) == 0 for a, s, d in ok))
