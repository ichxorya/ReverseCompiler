"""ordcensus.py LIST(ord_list.json) OUT [N]: the first differing pick per block, with the reason, for the present first texts"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections, time, random
from concurrent.futures import ProcessPoolExecutor
P = in_project("runs/low/")
def f(a):
    import rcord, rcread
    try:
        t = rcread.start(a, {}); t = t[0] if isinstance(t, tuple) else t
        R = rcord.record(a, t, list(rcread.L0_flags(a)[0]))
        if not R or "err" in R: return a, None, "no record"
        n = rcread.dist(R["r"])
        if not n: return a, 0, []
        F = rcord.firsts(R)
        if isinstance(F, str): return a, n, F
        L = [x for x in R["f"]["list"] if x[2] not in (0x17, 0x18, 0x16)]; at = {x[0]: i for i, x in enumerate(L)}
        M = {j: i for i, j in rcord.pair(R["G"], R["O"]).items()}; out = []
        T = lambda j: (rcord.txt(R["O"][j]), rcord.txt(R["G"][M[j]]) if j in M else None)
        for b, x, y, w, d, whole in F:
            i, j = at[x["t"]], at[y["t"]]
            out.append([b, w, rcord.cls(T(i)[0]), rcord.cls(T(j)[0]), T(i), T(j), d, whole])
        return a, n, out
    except Exception as e: return a, None, "%s %s" % (type(e).__name__, str(e)[:100])
if __name__ == "__main__":
    import heavy; heavy.turn()
    t0 = time.time(); A = [x[0] for x in json.load(open(P + sys.argv[1]))]
    if len(sys.argv) > 3: random.Random(5).shuffle(A); A = A[:int(sys.argv[3])]
    with ProcessPoolExecutor(2) as ex: R = list(ex.map(f, A, chunksize=4))
    json.dump(R, open(P + sys.argv[2], "w"))
    print(len(R), "%.0f s" % (time.time() - t0), "exact now", sum(r[1] == 0 for r in R), "errors", collections.Counter(r[2][:30] for r in R if isinstance(r[2], str)))
    C = collections.defaultdict(set); E = collections.defaultdict(list)
    for a, n, F in R:
        if not isinstance(F, list) or not F: continue
        b, w, x, y, tx, ty, d, whole = F[0]
        same = tx[0] == tx[1] and ty[0] == ty[1]
        k = (w if not w.startswith("waits") else "waits " + "/".join(sorted({"?" if e[0] == "?" else rcord.cls(e[0]) for e in d})) if 0 else w, x, y, "same regs" if same else "other regs")
        C[k].add(a); E[k].append((n, a, tx[0][:44], ty[0][:44]))
    for k, v in sorted(C.items(), key=lambda q: -len(q[1])): print(len(v), k, sorted(E[k])[:3])
