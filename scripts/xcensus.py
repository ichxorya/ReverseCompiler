"""xcensus.py OUT MAXROWS MAXN SEED EXTFILE ..: the misses of 1..MAXROWS rows (or, MAXROWS negative, all others) of EXTFILE: statements of the
first list, true source against first text, per function -> runs/low/OUT.json [[project:addr, size, rows, [[true ..], [ours ..]] ..]]"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, difflib, collections, time, re
import rcext
def anon(L):                                                # names of locals by order of appearance do not count
    return [re.sub(r"\b([LTX])\d+(?=:|\b)", r"\1", x) for x in L]
if __name__ == "__main__":
    import heavy, rcil0, rcread, rcobj, xmiss
    out, M, N, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    R = [r for f in sys.argv[5:] for r in json.load(open(in_project("runs/low/%s.json") % f)) if r[2] and (0 < r[2] <= M if M > 0 else -M < r[2] < 1 << 20)]
    random.Random(seed).shuffle(R); R = R[:N]
    if len(R) > 100: heavy.turn()
    G = collections.defaultdict(list); t0 = time.time(); X = []
    for r in R: G[r[0].split(":")[0]].append(r)
    for p, Q in G.items():
        P = rcext.use(p); Q = [r for r in Q if rcext.info(r[0].split(":")[1])["kind"] != "funclet"]
        try: T = rcext.truths(p, [r[0].split(":")[1] for r in Q], points=("GlobalOptimize:enter",), check=False)
        except Exception as e: print(p, type(e).__name__, str(e)[:200]); continue
        for r in Q:
            a = int(r[0].split(":")[1], 16); F = T[a]["first"]
            if not F: X.append((r[0], r[1], r[2], None, T[a]["err"][-100:])); continue
            t = rcread.start(hex(a)); t = t[0] if isinstance(t, tuple) else t; O = xmiss.ours(t, P.flags, a)
            A, B = rcil0.Stmts(F).text(), rcil0.Stmts(O).text() if O else []
            D = [(A[i:j], B[k:l]) for tag, i, j, k, l in difflib.SequenceMatcher(None, anon(A), anon(B), autojunk=False).get_opcodes() if tag != "equal"]
            X.append((r[0], r[1], r[2], D, rcext.info(a)["name"]))
        print(p, len(Q), "%.0f s" % (time.time() - t0), flush=True)
    json.dump(X, open(in_project("runs/low/%s.json") % out, "w"))
