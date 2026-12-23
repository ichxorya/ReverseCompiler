"""flfirst.py LIST.json OUT [OPT=VALUE ..]: first texts of a list with rows, differing instructions and notes on float patterns -> runs/low/OUT.json
{addr: {"z", "rows", "text", "diff": [[tag, game, ours]], "pat": [..]}}; prints exact shares by size"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time, collections


def lift(q):
    a, o = q
    import rcread, rclow, rceh
    try:
        t = rcread.start(a, o); t = t[0] if isinstance(t, tuple) else t
        L = rclow.Lift(rceh.owner(a), dict(o)); P = set()
        far = lambda n: n.op == "m" and (n.a[0] is not None or n.a[1] is not None)
        k = lambda n: "far" if far(n) else "glob" if n.op == "m" else {"f": "lit", "r": "reg"}.get(n.op, "expr")
        for i in L.order:
            for s in L.B[i].S:
                for n in s.nodes():
                    if n.op == "cmp" and n.T[0] == 5: P.add("%s %s %s %s" % (s.kind if n is s.e else "val", "fast" if L.fast else "prec", k(n.a[0]), k(n.a[1])))
        return a, t, sorted(P), list(rcread.L0_flags(a)[0])
    except Exception as e:
        return a, None, ["%s: %s" % (type(e).__name__, str(e)[:100])], None


if __name__ == "__main__":
    import heavy, multiprocessing, rcread, rcbatch, rctruth
    O = dict(x.split("=", 1) for x in sys.argv[3:]); A = json.load(open(sys.argv[1]))
    if len(A) > 100: heavy.turn()
    t0 = time.time()
    with multiprocessing.Pool(2) as p: Q = p.map(lift, [(a, O) for a in A], chunksize=8)
    J = collections.defaultdict(list); D = {}
    for a, t, P, f in Q:
        z = rctruth.size_of(a); D[a] = {"z": z, "rows": None, "text": t, "diff": [], "pat": P}
        if t: J[tuple(f)].append((a, t, int(a, 16), z))
    for f, L in J.items():
        for i in range(0, len(L), 400):
            for a, r in rcbatch.run(L[i:i + 400], list(f)).items():
                D[a]["rows"] = rcread.dist(r); D[a]["err"] = (r.get("err") or "")[:200]
                D[a]["diff"] = [[t, ["%s %s" % (x.mn, x.ops) for x in g], ["%s %s" % (x.mn, x.ops) for x in o]] for t, g, o in (r.get("diff") or [])[:60]]
    json.dump(D, open(in_project("runs/low/%s.json") % sys.argv[2], "w"))
    c = collections.OrderedDict((k, [0, 0]) for k in (32, 60, 120, 300, 900))
    for d in D.values():
        k = next(x for x in c if d["z"] <= x); c[k][0] += 1; c[k][1] += d["rows"] == 0
    print("%.0f s; exact %d of %d; %s" % (time.time() - t0, sum(d["rows"] == 0 for d in D.values()), len(D), ", ".join("<=%d: %d/%d" % (k, v[1], v[0]) for k, v in c.items())))
