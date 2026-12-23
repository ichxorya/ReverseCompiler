"""classlist.py OUT CLASS[,CLASS] NAME: addresses of first texts (runs/low/OUT.json) of a miss class (order, registers, structure 1-2, ..) -> runs/low/NAME.json"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
src = open(_here + "/clus.py").read().split("G = coll")[0].replace("json.load(open(", "(lambda *_: None)((")
V, sys.argv = sys.argv, ["clus", "first5", "1"]
exec(src)
sys.argv = V
L = []
for a, size, n, err, d in json.load(open(in_project("runs/low/%s.json") % sys.argv[1])):
    if n in (None, 0): continue
    seqG = [norm(x) for t, gg, oo in d for x in gg]; seqO = [norm(x) for t, gg, oo in d for x in oo]
    G, O = collections.Counter(seqG), collections.Counter(seqO)
    g, o = G - O, O - G
    for k in [k for k in set(G) | set(O) if "nop" in k[:8]]: g.pop(k, None); o.pop(k, None)
    s = sum(g.values()) + sum(o.values())
    k = ("registers" if seqG == seqO else "order") if not g and not o else "structure 1-2" if s <= 2 else "structure 3-6" if s <= 6 else "structure 7+"
    if k in sys.argv[2].split(","): L.append(a)
json.dump(L, open(in_project("runs/low/%s.json") % sys.argv[3], "w")); print(len(L))
