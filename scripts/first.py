"""first.py N SEED OUT [MIN MAX]: the lifter's first text of N random functions of the game: rows, shape of the difference"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, re, time, collections
from concurrent.futures import ProcessPoolExecutor
SK = {}
REG = re.compile(r"\b(?:r(?:[abcd]x|[sd]i|bp|8|9|1[0-5])[dwb]?|e(?:[abcd]x|[sd]i|bp)|[abcd][xlh]|[sd]il?|bpl?|xmm\d+)\b")


def norm(x):
    """an instruction without registers, frame offsets and targets"""
    m, y = x.mn, str(x.ops)
    if m[0] == "j" or m == "call" or "nop" in m: return "nop" if "nop" in m else m
    y = re.sub(r"\[r[sb]p[^\]]*\]", "[S]", y); y = re.sub(r"\[rip[^\]]*\]", "[G]", y)
    return m + " " + re.sub(r"\bR \+ R\*\d", "R + R", REG.sub("R", y))


def whole(r):
    """over the whole function: instructions only the game has / only ours has, registers, frame and order left out"""
    g = collections.Counter(norm(i) for x in r.get("diff") or [] for i in x[1])
    o = collections.Counter(norm(i) for x in r.get("diff") or [] for i in x[2])
    return [dict((g - o).most_common(60)), dict((o - g).most_common(60)), sum((g - o).values()), sum((o - g).values())]


def f(H):
    import rclow, rcread, rcbatch
    T, out = {}, []
    for va, size in H:
        a = hex(va)
        try:
            t = rcread.start(a); t = t[0] if isinstance(t, tuple) else t
            T.setdefault(tuple(rcread.L0_flags(a)[0]), []).append((a, t, va, size))
        except Exception as e: out.append((a, size, None, "%s: %s" % (type(e).__name__, str(e)[:80]), []))
    for fl, B in T.items():
        try: X = rcbatch.run([(a, t, va, size) for a, t, va, size in B], list(fl))
        except Exception as e: X = {}
        for a, t, va, size in B:
            r = X.get(a)
            if r is None: out.append((a, size, None, "no result", [])); continue
            d = [(x[0], [str(i) for i in x[1]][:12], [str(i) for i in x[2]][:12]) for x in (r.get("diff") or [])[:14]]
            SK[a] = whole(r)
            out.append((a, size, rcread.dist(r), str(r.get("err") or "")[:160], d))
    return out, SK
if __name__ == "__main__":
    import heavy; heavy.turn()                                # one heavy run at a time over all copies
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    lo, hi = (int(sys.argv[4]), int(sys.argv[5])) if len(sys.argv) > 5 else (24, 900)
    F = [f for f in F if lo <= f[1] <= hi]; random.Random(int(sys.argv[2])).shuffle(F); F = F[:int(sys.argv[1])]
    t0 = time.time(); C = [F[i:i + 40] for i in range(0, len(F), 40)]
    with ProcessPoolExecutor(2) as ex: Z = list(ex.map(f, C))
    R = [r for c, k in Z for r in c]; K = {}
    for c, k in Z: K.update(k)
    json.dump(K, open(in_project("runs/low/%s_skel.json") % sys.argv[3], "w"))
    json.dump(R, open(in_project("runs/low/%s.json") % sys.argv[3], "w"))
    n = len(R); D = collections.Counter("none" if r[2] is None else "error" if r[2] >= 1 << 20 else "0" if r[2] == 0 else "1-3" if r[2] <= 3 else "4-8" if r[2] <= 8 else "9-20" if r[2] <= 20 else "21+" for r in R)
    print(n, "functions %.0f s" % (time.time() - t0), {k: "%d (%.1f %%)" % (v, 100 * v / n) for k, v in sorted(D.items())})
    for lo, hi in ((24, 32), (32, 60), (60, 120), (120, 300), (300, 901)):
        Q = [r for r in R if lo <= r[1] < hi]
        if Q: print(lo, hi, len(Q), "exact %.1f %%" % (100 * sum(r[2] == 0 for r in Q) / len(Q)))
