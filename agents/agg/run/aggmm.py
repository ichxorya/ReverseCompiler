"""aggmm.py [N]: functions of the sample with 16-byte accesses *(__m128*): rows of the plain text, of loads / stores / both / copies by intrinsics"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, collections
from pathlib import Path
import rcread, rcbatch, rctruth, rcagg
def one(a):
    try: t = rcread.start(a, {"mm": "0"})
    except Exception: return None
    s = rcread.Src(t); V = [x for x in dict.fromkeys(s.body) if "*(__m128*)" in x and x.endswith(";") and not x.startswith("return")]
    if not V: return None
    C = [x for x in V if rcagg.VCOPY.match(x)]
    T = {"plain": t}
    for nm, f in (("both", rcagg.intrinsics(V)), ("loads", rcagg.intrinsics(V, store=False)), ("stores", rcagg.intrinsics(V, load=False)), ("copies", rcagg.intrinsics(C))):
        r = f(s)
        T[nm] = r.text() if r is not None else t
    z = rctruth.size_of(a); U = list(dict.fromkeys(T.values()))
    R = rcbatch.run([(i, q, int(a, 16), z) for i, q in enumerate(U)], list(rcread.L0_flags(a)[0]))
    return [a, z] + [rcread.dist(R[U.index(T[k])]) for k in ("plain", "both", "loads", "stores", "copies")]
def main():
    import heavy
    from concurrent.futures import ProcessPoolExecutor
    A = []
    for l in open(in_project("runs/low/agg_texts.jsonl"), encoding="utf-8"):
        a, z, rows, t = json.loads(l)
        if t and "*(__m128*)" in t: A.append(a)
    if len(sys.argv) > 1: A = A[:int(sys.argv[1])]
    heavy.turn(); K = ("plain", "both", "loads", "stores", "copies"); S = []
    with ProcessPoolExecutor(2) as ex:
        for r in ex.map(one, A, chunksize=4):
            if r: S.append(r)
    json.dump(S, open(in_project("runs/low/agg_mm.json"), "w"))
    print(len(A), "functions,", len(S), "tested")
    for i, k in enumerate(K):
        print("%-7s exact %d, sum of rows %d, against plain: fewer %d more %d" % (k, sum(r[2 + i] == 0 for r in S), sum(min(r[2 + i], 400) for r in S), sum(r[2 + i] < r[2] for r in S), sum(r[2 + i] > r[2] for r in S)))
    print("exact by one of them only:", [(r[0], r[1], dict(zip(K, r[2:]))) for r in S if min(r[2:]) == 0 and r[2] > 0][:20])
    print("exact plain, not both:", [(r[0], r[1], dict(zip(K, r[2:]))) for r in S if r[2] == 0 and r[3] > 0][:20])
if __name__ == "__main__": main()
