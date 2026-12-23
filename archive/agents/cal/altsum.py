"""altsum.py FILE.jsonl[,FILE2..] OUT kind=a,b [max=ROWS]: every alternative of these kinds once on the stored end texts of the missed functions: exact, fewer rows, per kind"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, collections
from concurrent.futures import ProcessPoolExecutor
def one(a):
    r, K = a
    import alttry
    try:
        d0, L, n, bad = alttry.run(r, K)
    except Exception as e:
        return r["addr"], None, [], 0, 0, "%s %s" % (type(e).__name__, str(e)[:100])
    return r["addr"], d0, [(c[0], c[1], c[2]) for c in L if c[0] < d0], len(L), len(bad), ""
if __name__ == "__main__":
    O = dict(x.split("=", 1) for x in sys.argv[3:] if "=" in x)
    K = set(O["kind"].split(",")) if "kind" in O else None
    Q = {}
    for f in sys.argv[1].split(","):
        for l in open(f, encoding="utf-8"):
            r = json.loads(l)
            if r.get("text") and (r.get("rows") or 0) != 0: Q.setdefault(r["addr"], r)
    t0 = time.time()
    if len(Q) > 100:
        import heavy; heavy.turn()
    with ProcessPoolExecutor(2) as ex:
        R = list(ex.map(one, [(r, K) for r in Q.values()], chunksize=2))
    json.dump(R, open(in_project("runs/low/%s.json") % sys.argv[2], "w"))
    E = [r for r in R if any(c[0] == 0 for c in r[2])]
    F = [r for r in R if r[2] and r not in E]
    print(len(R), "functions, %.0f s, texts %d, do not compile %d" % (time.time() - t0, sum(r[3] for r in R), sum(r[4] for r in R)))
    print("exact", len(E), "fewer rows", len(F))
    C = collections.Counter()
    for r in R:
        for k in {c[1] for c in r[2]}: C[k, "fewer"] += 1
        for k in {c[1] for c in r[2] if c[0] == 0}: C[k, "exact"] += 1
    print(dict(C))
    for r in E + sorted(F, key=lambda r: r[2][0][0]):
        print(r[0], r[1], "->", "; ".join("%d %s" % (c[0], c[2][:70]) for c in r[2][:3]))
    for r in R:
        if r[5]: print("!", r[0], r[5])
