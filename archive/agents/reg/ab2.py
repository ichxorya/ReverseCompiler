"""ab2.py OUT SECS N|@list : whole reader, search with (1) and without (0) the root decision, interleaved in one run"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time, os
from concurrent.futures import ProcessPoolExecutor
P = in_project("runs/low/")
def f(q):
    import rcread
    a, m, s = q; rcread.ROOTS = rcread.AXIS = m
    import rclow; rclow.OFF = ("rank", "stay", "keep", "early", "zero") if m == "0" else ()      # arm 0: the reader before
    r = rcread.one((a, {"secs": s, "tops": 1})); r["m"] = m
    return r
if __name__ == "__main__":
    import heavy; heavy.turn()
    R0 = json.load(open(P + "reg_c0.json"))
    skip = ("-", "order of", "no reg")
    L = [r[0] for r in R0 if not r[2].startswith(skip)]
    random.Random(11).shuffle(L); L = L[:int(sys.argv[3])]
    t0 = time.time()
    with ProcessPoolExecutor(2) as ex, open(P + sys.argv[1] + ".jsonl", "w") as g:
        R = {}
        for r in ex.map(f, [(a, m, float(sys.argv[2])) for i, a in enumerate(L) for m in ("01" if i % 2 else "10")]):
            g.write(json.dumps(r) + "\n"); g.flush(); R[r["addr"], r["m"]] = r
    print(len(L), "functions, %d s" % (time.time() - t0))
    for m in "01":
        V = [R[a, m] for a in L]; ok = [r for r in V if r.get("rows") == 0]
        print("roots", m, "first text exact", sum(r.get("low") == 0 for r in V), "exact", len(ok), "seconds", round(sum(r["sec"] for r in V)), "texts", sum(r.get("n") or 0 for r in V), "bugs", sum("bug" in r for r in V))
    g = lambda r: r.get("rows") if r.get("rows") is not None else 1 << 20
    print("fewer with", sum(g(R[a, "1"]) < g(R[a, "0"]) for a in L), "more", sum(g(R[a, "1"]) > g(R[a, "0"]) for a in L))
    for a in L: print(a, R[a, "1"].get("size"), "low", R[a, "1"].get("low"), "0:", R[a, "0"].get("rows"), R[a, "0"]["sec"], "1:", R[a, "1"].get("rows"), R[a, "1"]["sec"], R[a, "1"].get("how"), R[a, "1"].get("log"), R[a, "1"].get("bug") or "")
