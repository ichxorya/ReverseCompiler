"""startax.py N SEED [@lost]: for every axis whose first value is not the lifter's own default: the first text with it and without it
(random functions 24-900 B, no search), exact counts by axis and value; examples where the lifter's default is the better one"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, collections, time, concurrent.futures
def f(q):
    a, size = q
    import rcread, rclow
    try:
        L0 = rclow.Lift(a, {}); A = rclow.axes(L0); base = {k: v[0] for k, v in A.items()}
        T = {"": rcread.made(a, base, A, L0)}
        for k, v in base.items():
            if v in ("", None): continue
            q2 = {x: y for x, y in base.items() if x != k}
            if k == "exit": q2[k] = ""
            try: t = rcread.made(a, q2, A, L0)
            except Exception: continue
            if t != T[""]: T["%s=%s" % (k, v if not k.startswith("a") or not k[1:].isdigit() else "n")] = t
        return a, size, T, list(rcread.L0_flags(a)[0])
    except Exception as e: return a, size, {}, []
def cmp_(b):
    import rcbatch, rcread
    out = {}
    for fl in {tuple(x[3]) for x in b}:
        J = [((a, k), t, int(a, 16), size) for a, size, T, g in b if tuple(g) == fl for k, t in T.items()]
        if J:
            R = rcbatch.run(J, list(fl)); out.update({k: rcread.dist(R[k]) if k in R else 1 << 20 for k, *_ in J})
    return out
if __name__ == "__main__":
    import heavy; heavy.turn()                                # one heavy run at a time over all copies
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    P = [("0x%x" % int(x["address"], 16) if isinstance(x["address"], str) else "0x%x" % x["address"], x["size"]) for x in F if 24 <= x["size"] <= 900]
    random.seed(int(sys.argv[2])); X = random.sample(P, int(sys.argv[1])); t0 = time.time(); B = []; D = {}
    with concurrent.futures.ProcessPoolExecutor(2) as ex:
        for r in ex.map(f, X, chunksize=20):
            if len(r[2]) > 1: B.append(r)
        for o in ex.map(cmp_, [B[i:i + 25] for i in range(0, len(B), 25)]): D.update(o)
    C = collections.defaultdict(collections.Counter); E = collections.defaultdict(list)
    for a, size, T, _g in B:
        for k in T:
            if not k: continue
            w, o = D.get((a, "")), D.get((a, k))
            C[k]["n"] += 1; C[k]["start exact"] += w == 0; C[k]["default exact"] += o == 0; C[k]["start fewer"] += w < o; C[k]["default fewer"] += o < w
            if o == 0 and w: E[k].append((size, a, w))
    print("%d functions, %d with such an axis, %.0f s" % (len(X), len(B), time.time() - t0))
    for k, c in sorted(C.items(), key=lambda x: -x[1]["n"]): print("%-12s" % k, dict(c), " ".join("%s:%s" % (a, w) for s, a, w in sorted(E[k])[:5]))
    json.dump([[a, s, {k: D.get((a, k)) for k in T}] for a, s, T, _g in B], open(in_project("runs/low/%s_startax.json") % __file__.replace("\\", "/").split("/")[-3], "w"))
