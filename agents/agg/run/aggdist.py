"""aggdist.py ADDR [FILE.jsonl | made] [kind=K,K] [all] [show=NAMEPART]: distance to the true list and rows of the text of FILE (default far2.jsonl) and of every
alternative of rcagg (all: of rcread) applied to it"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
from pathlib import Path
import rcread, rcbatch, rcfix, rcprint, rctruth, rcagg, vocab
O = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x); X = [x for x in sys.argv[1:] if "=" not in x]
a = X[0]; F = next((x for x in X[1:] if x.endswith(".jsonl")), in_project("runs/low/far2.jsonl"))
if "made" in X: t = rcread.start(a)
else: t = next(json.loads(l)["text"] for l in open(F, encoding="utf-8") if json.loads(l)["addr"] == a and json.loads(l).get("text"))
d = rcfix.truth(a, "opt"); T = vocab.norm(rcprint.Canon(d["F"]).lines); z = rctruth.size_of(a)
s = rcread.Src(t); C = [("base", "base", t)]
for k, n, f in (rcread.alternatives(s) if "all" in X else rcagg.alternatives(s)):
    if "kind" in O and k not in O["kind"].split(","): continue
    try: o = f(s)
    except Exception as e: print("!!", k, n, type(e).__name__, e); continue
    if o is not None: C.append((k, n, o.text()))
G = vocab.lists([c[2] for c in C], d["flags"])
R = rcbatch.run([(i, c[2], int(a, 16), z) for i, c in enumerate(C)], d["flags"])
b = vocab.dist(T, G[0])
for i, (c, g) in enumerate(zip(C, G)):
    e = vocab.dist(T, g) if g is not None else None
    if i and "all" in X and (e is None or e >= b) and "show" not in O: continue
    print("%-8s %-60s %s rows %s %s" % (c[0], c[1][:60], e, rcread.dist(R[i]), str(R[i].get("err") or "")[:80]))
if "show" in O:
    c = next(c for c in C if O["show"] in c[1]); print("\n".join(c[2].split("\n")[6:]))
    import collections
    g = G[C.index(c)]; p, q = collections.Counter(T), collections.Counter(g)
    print("want\n  " + "\n  ".join(x[:170] for x in (p - q).elements())); print("have\n  " + "\n  ".join(x[:170] for x in (q - p).elements()))
