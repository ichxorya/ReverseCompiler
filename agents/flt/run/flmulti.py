"""flmulti.py LIST.json OPT=VALUE [OPT=VALUE ..] [from=I] [to=J] [all=1] [out=NAME]: the first text as it is (default) against the text with each option alone;
only texts that differ are compiled (all=1: every default text too, for the share of exact ones); two processes lift, the lock is taken"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time, collections


def lift(q):
    a, O = q
    import rcread
    r = []
    for o in [""] + O:
        try:
            t = rcread.start(a, dict([o.split("=")] if o else [])); r.append(t[0] if isinstance(t, tuple) else t)
        except Exception as e:
            r.append("!" + type(e).__name__ + " " + str(e)[:90])
    return a, r, list(rcread.L0_flags(a)[0])


if __name__ == "__main__":
    import heavy, multiprocessing, rcread, rcbatch, rctruth
    K = ("from", "to", "all", "out", "show")
    P = dict(x.split("=", 1) for x in sys.argv[2:] if x.split("=")[0] in K); O = [x for x in sys.argv[2:] if x.split("=")[0] not in K]
    A = json.load(open(sys.argv[1])) if sys.argv[1].endswith(".json") else sys.argv[1].split(",")
    A = A[int(P.get("from", 0)):int(P.get("to", 99999))]
    if len(A) > 100: heavy.turn()
    t0 = time.time(); J = collections.defaultdict(list); T = {}; bad = []
    if len(A) > 100:
        with multiprocessing.Pool(2) as p: Q = p.map(lift, [(a, O) for a in A], chunksize=8)
    else: Q = [lift((a, O)) for a in A]
    for a, r, f in Q:
        if r[0][0] == "!": bad.append((a, r[0][:80])); continue
        T[a] = r; seen = {}
        for k, x in enumerate(r):
            if x[0] == "!" or x in seen: continue
            seen[x] = k
        if len(seen) > 1 or P.get("all"):
            J[tuple(f)] += [((a, k), x, int(a, 16), rctruth.size_of(a)) for x, k in seen.items()]
    t1 = time.time(); R = {}
    for f, L in J.items():
        for i in range(0, len(L), 400): R.update(rcbatch.run(L[i:i + 400], list(f)))
    D = {}
    for a, r in T.items():
        D[a] = [None if x[0] == "!" else rcread.dist(R[a, r.index(x)]) if (a, r.index(x)) in R else -1 for x in r]
    print("%d functions, %d not lifted, %.0f s lift, %.0f s compile%s" % (len(A), len(bad), t1 - t0, time.time() - t1, "; exact as it is %d" % sum(d[0] == 0 for d in D.values()) if P.get("all") else ""))
    g = lambda s: "%s:%s/%s" % (s[0], *("ERR" if x is None or x > 1 << 19 else x for x in s[1:])); n = int(P.get("show", 12))
    for k, o in enumerate(O, 1):
        S = [(a, D[a][0], D[a][k]) for a in T if T[a][k] != T[a][0]]
        v = lambda x: 1 << 20 if x is None else x
        S = [(a, v(x), v(y)) for a, x, y in S]
        print("== %s: %d texts change; exact %d as it is, %d with it; as it is fewer rows %d, more %d, same %d" % (o, len(S), sum(s[1] == 0 for s in S), sum(s[2] == 0 for s in S),
              sum(s[1] < s[2] for s in S), sum(s[1] > s[2] for s in S), sum(s[1] == s[2] for s in S)))
        print("   exact only as it is:", *[g(s) for s in S if s[1] == 0 and s[2]][:n]); print("   exact only with it:", *[g(s) for s in S if s[2] == 0 and s[1]][:n])
        print("   worse as it is:", *[g(s) for s in sorted(S, key=lambda s: s[2] - s[1]) if s[1] > s[2] > 0][:n]); print("   better as it is:", *[g(s) for s in sorted(S, key=lambda s: s[1]) if 0 < s[1] < s[2]][:n])
    if P.get("out"): json.dump({"opts": O, "D": D, "bad": bad}, open(in_project("runs/low/%s.json") % P["out"], "w"))
