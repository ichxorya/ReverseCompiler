"""ehrun.py funs|pieces|both N SEED OUT [OLD]: first text of N random functions with exception tables (24-900 B, catch pieces left out)
or of N random pieces, compiled and compared -> runs/low/OUT.json (format of first.py); OLD: exact before / after, lost ones"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, time, collections
from concurrent.futures import ProcessPoolExecutor
def f(H):
    import first
    return first.f(H)[0]
def sample(kind, n, seed):
    P = json.load(open(in_project("data/eh_owners.json")))
    F = json.load(open(in_project("local/f4check/function_index.json"), encoding="utf-8"))["functions"]
    A = {int(f["address"], 16): f["size"] for f in F}
    if kind == "pieces": L = [(int(a, 16), A[int(a, 16)]) for a in P if int(a, 16) in A]
    else: L = [(v, A[v]) for v in sorted({int(x[0], 16) for q in P.values() for x in q}) if 24 <= A[v] <= 900]
    L.sort(); random.Random(seed).shuffle(L)
    return L[:n]
def report(R, O=None):
    n = len(R); D = collections.Counter("none" if r[2] is None else "error" if r[2] >= 1 << 20 else "0" if r[2] == 0 else "1-3" if r[2] <= 3 else "4-8" if r[2] <= 8 else "9-20" if r[2] <= 20 else "21+" for r in R)
    print(n, {k: "%d (%.1f %%)" % (v, 100 * v / max(1, n)) for k, v in sorted(D.items())})
    if O:
        W = {r[0]: r for r in O}; Q = [(W[r[0]], r) for r in R if r[0] in W]
        z = lambda r: 1 << 20 if r[2] is None else r[2]
        print("both runs", len(Q), "exact before", sum(z(a) == 0 for a, b in Q), "after", sum(z(b) == 0 for a, b in Q),
              "fewer", sum(z(b) < z(a) for a, b in Q), "more", sum(z(b) > z(a) for a, b in Q))
        print("  lost", [(b[0], b[1], z(b)) for a, b in Q if z(a) == 0 and z(b)][:20]); print("  more", [(b[0], b[1], z(a), z(b)) for a, b in Q if z(b) > z(a)][:20])
if __name__ == "__main__":
    import heavy; heavy.turn()
    kind, n, seed, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    t0 = time.time()
    for k in (("funs", "pieces") if kind == "both" else (kind,)):
        F = sample(k, n if k == "funs" or kind != "both" else n * 3 // 4, seed); C = [F[i:i + 20] for i in range(0, len(F), 20)]
        with ProcessPoolExecutor(2) as ex: R = [r for c in ex.map(f, C) for r in c]
        p = in_project("runs/low/%s_%s.json") % (out, k); json.dump(R, open(p, "w"))
        O = json.load(open(in_project("runs/low/%s_%s.json") % (sys.argv[5], k))) if len(sys.argv) > 5 else None
        print(k, "%.0f s" % (time.time() - t0)); report(R, O)
