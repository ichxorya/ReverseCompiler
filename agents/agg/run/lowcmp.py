"""best straight rows (all lifter axes, no search): lowcmp.py OUT OLD.json|- [SAMPLE..] -> compared with an earlier run"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time, multiprocessing as mp
from lowall import one
if __name__ == "__main__":
    import heavy; heavy.turn()                                # one heavy run at a time over all copies
    import rcbench, rcprint, rctruth
    P = in_project("runs/low/"); t0 = time.time()
    old = json.load(open(P + sys.argv[2] + ".json")) if sys.argv[2] != "-" else {}
    A = list(old)
    for nm in sys.argv[3:]: A += rcprint.sample(nm) if nm.startswith("t42") else rcbench.sample(nm)
    A = list(dict.fromkeys(A))
    with mp.Pool(2) as p:
        N = {a: (n, h) for a, n, h in p.imap_unordered(one, sorted(A, key=lambda a: -(rctruth.size_of(a) or 0)), chunksize=4)}
    json.dump(N, open(P + sys.argv[1] + ".json", "w"))
    c = [(old[a][0], N[a][0], a, N[a][1]) for a in N if a in old]
    f = lambda x: 1 << 20 if x is None else x
    print("%d functions, %.0f s; exact straight: %d, of the old ones: old %d new %d" % (len(N), time.time() - t0, sum(n == 0 for n, _h in N.values()), sum(x[0] == 0 for x in c), sum(x[1] == 0 for x in c)))
    print("better", sorted([x[:3] for x in c if f(x[1]) < f(x[0])], key=str)); print("worse", [x for x in c if f(x[1]) > f(x[0])])
