"""cens.py: address / constant cases in the small structural misses"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re, collections
src = open(_here + "/clus.py").read().split("G = coll")[0].replace("json.load(open(", "(lambda *_: None)((").replace("sys.argv[2]", "'8'").replace("sys.argv[3]", "'8'")
exec(src)
R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1]))
norm0 = norm
def norm(t): return re.sub(r"\[rip [+-] N\]", "[rip]", norm0(t))
S = collections.defaultdict(list)
for a, size, n, err, d in R:
    if not n or n > 12: continue
    G = collections.Counter(norm(x) for t, g, o in d for x in g); O = collections.Counter(norm(x) for t, g, o in d for x in o)
    for C in (G, O):
        for k in list(C):
            if "nop" in k[:8]: del C[k]
    g, o = G - O, O - G
    if not g and not o or sum(g.values()) + sum(o.values()) > 8: continue
    for x in g: S["miss", x].append((n, a, size, dict(g), dict(o)))
    for x in o: S["extra", x].append((n, a, size, dict(g), dict(o)))
P = sys.argv[2:]
if not P:
    for k, v in sorted(S.items(), key=lambda x: -len(x[1]))[:60]: print(len(v), k, " ".join(x[1] for x in sorted(v, key=lambda q: q[0])[:4]))
else:
    C = collections.defaultdict(list)
    for n, a, s, g, o in S[P[0], P[1]]: C[" + ".join("%s*%d" % x for x in sorted(g.items())) + "  ==>  " + " + ".join("%s*%d" % x for x in sorted(o.items()))].append((n, a, s))
    for k, v in sorted(C.items(), key=lambda x: -len(x[1]))[:int(P[2]) if len(P) > 2 else 40]: print(len(v), k[:230], "|", " ".join("%s(%d)" % x[1::-1] for x in sorted(v)[:4]))
