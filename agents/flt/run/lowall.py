"""best straight rows (all lifter axes, no search) of every pool function: lowall.py OUT OLDTAG[,OLDTAG] -> comparison"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, multiprocessing as mp
def one(a):
    import rcread
    try:
        L, size, d = rcread.lifted(a)
        return a, (L[0][0] if L else None), {k: v for k, v in L[0][1].items() if v != d.get(k)} if L else None
    except Exception as e:
        return a, None, "%s: %s" % (type(e).__name__, str(e)[:90])
if __name__ == "__main__":
    P = in_project("runs/low/")
    old = {}
    for t in sys.argv[2].split(","):
        for l in open(P + t + ".jsonl", encoding="utf-8"):
            r = json.loads(l); old[r["addr"]] = r
    with mp.Pool(2) as p, open(P + sys.argv[1] + ".json", "w") as f:
        N = {}
        for a, n, h in p.imap_unordered(one, sorted(old, key=lambda a: -(old[a].get("size") or 0)), chunksize=4):
            N[a] = (n, h)
        json.dump(N, f)
    up = sorted((old[a].get("low"), N[a][0], a) for a in N if N[a][0] is not None and old[a].get("low") is not None and N[a][0] < old[a]["low"])
    dn = sorted((old[a].get("low"), N[a][0], a) for a in N if N[a][0] is not None and old[a].get("low") is not None and N[a][0] > old[a]["low"])
    lost = [(a, N[a][1]) for a in N if N[a][0] is None and old[a].get("low") is not None]
    print("exact straight: old", sum(r.get("low") == 0 for r in old.values()), "new", sum(n == 0 for n, h in N.values()))
    print("better", len(up), up[:40]); print("worse", len(dn), dn[:40]); print("no text now", lost[:20])
