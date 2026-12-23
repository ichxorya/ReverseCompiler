"""lphase.py OUT @first2:MIN:MAX:N | ADDR..: what the loop phase does to the reader's first text (the printed list should be left alone by it):
per function the Lopt routines that change the list, with the lines they take away and put in"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections, time, concurrent.futures
SKIP = re.compile(r"memset|freemem|InDPStub|BvAlloc|HshInit|GoptList|security|IsHuge|WorthIt|WorthGlob|SearchCmovs|GrInit|Sbv|DPLoop|Barriers")
def f(q):
    a, rows = q
    import rcread, rcfork, rcfix, rcprint
    try:
        text = rcread.start(a)
        if "do {" not in text and "while (" not in text: return a, rows, None
        p1, n1 = rcfork.callees("GlobalOptimize"); p2, n2 = rcfork.callees("LoptOptimizeLoop"); names = dict(n1); names.update(n2)
        pts = [x for x in dict.fromkeys(list(p1) + list(p2)) if not SKIP.search(x)]
        S = [(names.get(w, w), F) for w, F in rcfork.steps(text, list(rcread.L0_flags(a)[0]), "rt_fn", routines=pts)]
        cnt = [collections.Counter(rcfix.bare(x) for x in rcprint.Canon(F).lines) for _w, F in S]
        out = []
        for i in range(len(cnt) - 1):
            lost, new = cnt[i] - cnt[i + 1], cnt[i + 1] - cnt[i]
            if (lost or new) and (S[i + 1][0].startswith("Lopt") or "Loop" in S[i + 1][0]):
                out.append((S[i + 1][0], sorted(lost.elements()), sorted(new.elements())))
        return a, rows, out
    except Exception as e: return a, rows, [("bug", ["%s: %s" % (type(e).__name__, str(e)[:120])], [])]
if __name__ == "__main__":
    import heavy; heavy.turn()                                # one heavy run at a time over all copies
    out, X = sys.argv[1], sys.argv[2:]
    R = {r[0]: r[2] for r in json.load(open(in_project("runs/low/first2.json")))}
    if X[0].startswith("@"):
        q = X[0][1:].split(":"); X = [a for a, r in R.items() if r is not None and int(q[1]) <= r <= int(q[2])]
        if q[3:]: X = X[:int(q[3])]
    t0 = time.time(); n = collections.Counter(); fn = collections.Counter(); ex_ = collections.defaultdict(list); K = []
    with concurrent.futures.ProcessPoolExecutor(2) as ex:
        for a, rows, L in ex.map(f, [(a, R.get(a)) for a in X]):
            if L is None: continue
            K.append((a, rows, L)); ok = rows == 0
            n["changed" if L else "left alone", ok] += 1
            for w in {w for w, _x, _n in L}: fn[w, ok] += 1; ex_[w].append((rows if rows is not None else 999, a))
    json.dump(K, open(in_project("runs/low/%s.json") % out, "w"))
    print("%d of %d functions have a loop, %.0f s" % (len(K), len(X), time.time() - t0))
    for k in ("changed", "left alone"): print("%-11s exact %4d  not exact %4d" % (k, n[k, True], n[k, False]))
    for w in sorted({w for w, _ in fn}, key=lambda w: -fn[w, True] - fn[w, False]): print("%4d exact %4d not  %-32s %s" % (fn[w, True], fn[w, False], w, " ".join(a for r, a in sorted(ex_[w]) if r)[:58]))
