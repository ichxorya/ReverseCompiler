"""missclass.py FILE: what the missed first texts miss: only registers, only order, or structure (instructions missing / extra), by size"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
src = open(_here + "/clus.py").read().split("G = coll")[0].replace("json.load(open(", "(lambda *_: None)((").replace("sys.argv[2]", "'8'").replace("sys.argv[3]", "'8'")
exec(src)
R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1]))
T = collections.defaultdict(collections.Counter); M = collections.Counter(); X = collections.Counter(); EM = collections.defaultdict(list); NX = collections.Counter()
for a, size, n, err, d in R:
    b = next((h for h in (32, 60, 120, 300, 901) if size < h), 901)
    if n is None: T[b]["no result"] += 1; continue
    if n == 0: T[b]["exact"] += 1; continue
    G = collections.Counter(norm(x) for t, g, o in d for x in g); O = collections.Counter(norm(x) for t, g, o in d for x in o)
    nop = {k for k in set(G) | set(O) if k.startswith("nop") or "nop" in k[:8]}
    g, o = G - O, O - G
    for k in nop: g.pop(k, None); o.pop(k, None)
    seqG = [norm(x) for t, gg, oo in d for x in gg]; seqO = [norm(x) for t, gg, oo in d for x in oo]
    if not g and not o: k = "registers" if seqG == seqO else "order"
    else:
        s = sum(g.values()) + sum(o.values()); k = "structure 1-2" if s <= 2 else "structure 3-6" if s <= 6 else "structure 7+"
        if s <= 6:
            for x in g: M[x] += 1; EM[x].append((n, a))
            for x in o: X[x] += 1
    T[b][k] += 1
K = ["exact", "registers", "order", "structure 1-2", "structure 3-6", "structure 7+", "no result"]
print("%-8s" % "size", " ".join("%14s" % k for k in K))
for b in sorted(T): print("%-8s" % ("<%d" % b), " ".join("%14s" % ("%d (%.1f)" % (T[b][k], 100 * T[b][k] / sum(T[b].values()))) for k in K))
print("missing in ours:", "; ".join("%s %d" % x for x in M.most_common(28))); print("extra in ours:", "; ".join("%s %d" % x for x in X.most_common(28)))
