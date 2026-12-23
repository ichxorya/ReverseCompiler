"""flcmp.py OPT=VALUE[,OPT=VALUE] LIST.json [from=I] [to=J] [show=N]: the first text as it is (default) against the text with the options (normally OPT=0),
compiled in batches; two processes lift; a run of more than 100 functions takes its turn"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time, collections


def lift(q):
    a, O = q
    import rcread
    r = []
    for o in ({}, O):
        try:
            t = rcread.start(a, o); r.append(t[0] if isinstance(t, tuple) else t)
        except Exception as e:
            r.append("!" + type(e).__name__ + " " + str(e)[:90])
    return a, r, list(rcread.L0_flags(a)[0])


if __name__ == "__main__":
    import heavy, multiprocessing, rcread, rcbatch, rctruth
    P = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
    O = dict(x.split("=", 1) for x in sys.argv[1].split(","))
    A = [y for x in sys.argv[2:] if "=" not in x for y in (json.load(open(x)) if x.endswith(".json") else [x])]
    A = A[int(P.get("from", 0)):int(P.get("to", 99999))]
    if len(A) > 100: heavy.turn()
    t0 = time.time(); J = collections.defaultdict(list); T = {}; bad = 0
    if len(A) > 60:
        with multiprocessing.Pool(2) as p: Q = p.map(lift, [(a, O) for a in A], chunksize=8)
    else: Q = [lift((a, O)) for a in A]
    for a, (x, y), f in Q:
        if x[0] == "!" or y[0] == "!":
            bad += 1
            if x[0] != y[0]: print(a, "error only one way", x[:120] if x[0] == "!" else y[:120])
            continue
        if x == y: continue
        T[a] = (x, y); z = rctruth.size_of(a)
        J[tuple(f)] += [((a, 0), x, int(a, 16), z), ((a, 1), y, int(a, 16), z)]
    R = {}
    for f, L in J.items():
        for i in range(0, len(L), 400): R.update(rcbatch.run(L[i:i + 400], list(f)))
    S = [(a, rctruth.size_of(a), rcread.dist(R[a, 0]), rcread.dist(R[a, 1])) for a in T]
    print("%d functions (%d not lifted), %d texts change, %.0f s; exact: default %d, with %s %d; default has fewer rows %d, more %d, the same %d" % (len(A), bad, len(S), time.time() - t0,
          sum(s[2] == 0 for s in S), sys.argv[1], sum(s[3] == 0 for s in S), sum(s[2] < s[3] for s in S), sum(s[2] > s[3] for s in S), sum(s[2] == s[3] for s in S)))
    n = int(P.get("show", 16)); g = lambda s: "%s:%d:%s/%s" % (s[0], s[1], *("ERR" if x > 1 << 19 else x for x in s[2:]))
    print("exact only by default:", *[g(s) for s in S if s[2] == 0 and s[3]][:n]); print("exact only with the options:", *[g(s) for s in S if s[3] == 0 and s[2]][:n])
    print("default worse:", *[g(s) for s in sorted(S, key=lambda s: s[3] - s[2]) if s[2] > s[3] > 0][:n]); print("default better:", *[g(s) for s in sorted(S, key=lambda s: s[2]) if 0 < s[2] < s[3]][:n])
    json.dump(S, open(in_project("runs/low/flt_cmp_%s.json") % sys.argv[1].replace("=", "").replace(",", "_"), "w"))
