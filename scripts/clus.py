"""clus.py FILE MAXROWS [TOP]: groups of the differences of near first texts, by single difference (each function counts once per form)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); M = int(sys.argv[2]); top = int(sys.argv[3]) if len(sys.argv) > 3 else 40
from rownorm import norm
G = collections.defaultdict(list); W = collections.defaultdict(list)
for a, size, n, err, d in R:
    if not n or n > M: continue
    ks = set()
    for tag, g, o in d:
        k = (tag, "; ".join(norm(x) for x in g), "; ".join(norm(x) for x in o)); ks.add(k)
    for k in ks: G[k].append((n, a, size))
    W[tuple(sorted(ks))].append((n, a, size))
print("functions", sum(len(v) for v in W.values()), "forms", len(G), "whole signatures", len(W))
for k, v in sorted(G.items(), key=lambda x: -len(x[1]))[:top]: print(len(v), "|", k[0][:3], "|", k[1][:90], "|", k[2][:90], "|", " ".join(a for n, a, s in sorted(v)[:3]))
print("---- whole")
for k, v in sorted(W.items(), key=lambda x: -len(x[1]))[:top]: print(len(v), "|", " ## ".join("%s: %s -> %s" % (x[0][:3], x[1][:60], x[2][:60]) for x in k)[:230], "|", " ".join(a for n, a, s in sorted(v)[:3]))
