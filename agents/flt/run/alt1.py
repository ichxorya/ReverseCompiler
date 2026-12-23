"""alt1.py LIST.json OUT [from=I] [to=J] [procs=2]: one round of every alternative and every axis value on the first text: what a single step reaches
-> runs/low/OUT.json {addr: [size, rows of the first text, best rows, its name, [[rows, name] ..12], first text, best text]}"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time, collections


def one(a):
    import rcread, rclow, rcbatch, rctruth, rceh
    z, va, f = rctruth.size_of(a), int(a, 16), list(rcread.L0_flags(a)[0])
    try:
        t = rcread.start(a); t = t[0] if isinstance(t, tuple) else t
        own = rceh.owner(a); L0 = rclow.Lift(own, {}); A = rclow.axes(L0)
        T = {"": t}
        for k, v in A.items():
            for w in v[1:]:
                try: x = rcread.made(own, dict({q: u[0] for q, u in A.items()}, **{k: w}), A, L0)
                except Exception: continue
                x = x[0] if isinstance(x, tuple) else x
                if x not in T.values(): T["ax %s=%s" % (k, w)] = x
        s = rcread.Src(t); seen = set(T.values())
        for kind, name, fn in rcread.alternatives(s):
            try: y = fn(s)
            except Exception: continue
            if y is None: continue
            y = y.text() if hasattr(y, "text") and callable(y.text) else getattr(y, "text", None) or str(y)
            if y in seen: continue
            seen.add(y); T["%s %s" % (kind, name)] = y
            if len(T) > 500: break
        R = rcbatch.run([(k, x, va, z) for k, x in T.items()], f, per=60)
        D = sorted((rcread.dist(R[k]), k) for k in T)
        return a, [z, rcread.dist(R[""]), D[0][0], D[0][1], [list(d) for d in D[:12]], t, T[D[0][1]], len(T)]
    except Exception as e:
        return a, [z, None, None, "%s: %s" % (type(e).__name__, str(e)[:120]), [], "", "", 0]


if __name__ == "__main__":
    import heavy, multiprocessing
    P = dict(x.split("=", 1) for x in sys.argv[3:] if "=" in x); A = json.load(open(sys.argv[1]))[int(P.get("from", 0)):int(P.get("to", 9999))]
    if len(A) > 20: heavy.turn()
    t0 = time.time()
    with multiprocessing.Pool(int(P.get("procs", 2))) as p: Q = dict(p.map(one, A, chunksize=1))
    json.dump(Q, open(in_project("runs/low/%s.json") % sys.argv[2], "w"))
    print("%d functions, %.0f s, %d texts; first text exact %d, one step exact %d" % (len(Q), time.time() - t0, sum(q[7] for q in Q.values()), sum(q[1] == 0 for q in Q.values()), sum(q[2] == 0 for q in Q.values())))
    c = collections.Counter(q[3].split()[0] if q[3] else "-" for q in Q.values() if q[2] == 0 and q[1])
    print(c.most_common(20)); print([(a, q[3]) for a, q in Q.items() if q[1] is None][:9])
