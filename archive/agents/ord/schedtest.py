"""schedtest.py OUT FILE LO HI MAX [orderonly]: statement exchanges by the scheduler's order against single moves by up to 3 lines"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, random, collections
from concurrent.futures import ProcessPoolExecutor
sys.path[:0] = [in_project("rc"), _here]
def one(a):
    import rcread, rcsched, rctruth, rcbatch
    try:
        va = int(a, 16); t = rcread.start(a, {}); s = t[1] if isinstance(t, tuple) and hasattr(t[1], "body") else rcread.Src(t[0] if isinstance(t, tuple) else t)
        fl = list(rcread.L0_flags(a)[0]); size = rctruth.size_of(a)
        t0 = time.time(); r0 = rcread.dist(rcbatch.run([(0, s.text(), va, size)], fl)[0]); t1 = time.time()
        d, q, n = rcsched.settle(s, va, size, fl); t2 = time.time()
        C = [o for o in (f(s) for k, nm, f in rcread.alternatives(s) if k == "order") if o is not None][:200]
        R = rcbatch.run([(i, o.text(), va, size) for i, o in enumerate(C)], fl) if C else {}
        e = min([rcread.dist(x) for x in R.values()] + [r0]); t3 = time.time()
        return a, r0, d, n, round(t2 - t1, 2), e, len(C), round(t3 - t2, 2), q.log
    except Exception as x:
        return a, None, repr(x)[:200]
if __name__ == "__main__":
    out, f, lo, hi, mx = sys.argv[1], sys.argv[2], *map(int, sys.argv[3:6])
    if f.startswith("0x"): print(one(f)); sys.exit()
    L = [a for a, size, n, *_ in json.load(open(in_project("runs/low/%s.json") % f)) if n and lo <= n <= hi and not a.lower().startswith(("0x97", "h97", "v42"))]
    random.Random(7).shuffle(L); L = L[:mx]
    if len(L) > 100:
        import heavy; heavy.turn()
    with ProcessPoolExecutor(2) as P: R = list(P.map(one, L))
    json.dump(R, open(in_project("runs/low/ord_%s.json") % out, "w"))
    K = [x for x in R if x[1] is not None and x[2] is not None]
    print(len(R), "ok", len(K), "| exact first", sum(x[1] == 0 for x in K), "| sched exact", sum(x[2] == 0 for x in K), "fewer", sum(x[2] < x[1] for x in K), "compiles %.1f time %.2f" % (sum(x[3] for x in K) / len(K), sum(x[4] for x in K) / len(K)),
      "| moves exact", sum(x[5] == 0 for x in K), "fewer", sum(x[5] < x[1] for x in K), "compiles %.1f time %.2f" % (sum(x[6] for x in K) / len(K), sum(x[7] for x in K) / len(K)))
    for x in K:
        if x[2] < x[1] or x[5] < x[1]: print(x[:8], x[8][:3])
    print([x for x in R if x[1] is None][:3])
