"""altfirst.py LIST.json OUT.jsonl kind=a,b [n=400] [seed=77] [secs=200]: first text of each function; if it is not exact, every alternative of these kinds once.
Heavy: takes its turn, two processes.  Line per function: addr, rows of the first text, best rows per kind"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, random
O = dict(x.split("=", 1) for x in sys.argv[3:] if "=" in x)
K = set(O.get("kind", "join,differ,twice,comma,held").split(","))


def one(a):
    import rcread, rcbatch, rctruth
    z = rctruth.size_of(a)
    try:
        x = rcread.start(a); fl = list(rcread.L0_flags(a)[0])
        d = rcread.dist(rcbatch.run([(0, x, int(a, 16), z)], fl)[0])
    except Exception as e:
        return dict(addr=a, err=str(e)[:80])
    r = dict(addr=a, size=z, rows=d, best={}, text=x, flags=fl)
    if not d:
        return r
    s, C, seen = rcread.Src(x), [], {x}
    for kind, name, f in rcread.alternatives(s):
        if kind in K:
            try: o = f(s)
            except Exception as e:
                r.setdefault("bad", []).append("%s %s" % (name, e)); continue
            if o is not None and o.text() not in seen and not rcbatch.grown(o.text()):
                seen.add(o.text()); C.append((kind, name, o.text()))
    if C:
        for i, q in rcbatch.run([(i, c[2], int(a, 16), z) for i, c in enumerate(C)], fl).items():
            e = rcread.dist(q); k = C[i][0]
            if e >= 1 << 20: r["fail"] = r.get("fail", 0) + 1; r.setdefault("fails", []).append(C[i][1])
            if k not in r["best"] or e < r["best"][k][0]: r["best"][k] = (e, C[i][1])
    r["n"] = len(C)
    return r


if __name__ == "__main__":
    import heavy
    from concurrent.futures import ProcessPoolExecutor
    A = json.load(open(sys.argv[1])); random.Random(int(O.get("seed", 77))).shuffle(A); A = A[:int(O.get("n", 400))]
    heavy.turn(); t0 = time.time(); R = []
    with ProcessPoolExecutor(2) as ex, open(in_project("runs/low/") + sys.argv[2], "w", encoding="utf-8", newline="\n") as h:
        for r in ex.map(one, A, chunksize=4):
            R.append(r); h.write(json.dumps(r) + "\n")
    M = [r for r in R if r.get("rows")]
    print("%d functions, %d first texts exact now, %d missed, %d with such an alternative, %d texts, %d do not compile, %.0f s" % (
        len(R), sum(r.get("rows") == 0 for r in R), len(M), sum(bool(r["best"]) for r in M), sum(r.get("n", 0) for r in M), sum(r.get("fail", 0) for r in M), time.time() - t0))
    for k in sorted(K):
        Q = [r for r in M if k in r["best"]]
        print("%-7s offered in %4d, exact %3d, fewer rows %3d, smallest change %s" % (k, len(Q), sum(r["best"][k][0] == 0 for r in Q), sum(r["best"][k][0] < r["rows"] for r in Q),
              [(r["addr"], r["rows"], r["best"][k][0]) for r in Q if r["best"][k][0] < r["rows"]][:8]))
