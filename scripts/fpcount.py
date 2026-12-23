"""fpcount.py OUT[,OUT] : functions whose frame register differs between the game and the first text (rows of the prologue)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json
import re
import sys

W = in_project("runs/low/")
A, B, rows = [], [], {}
for o in sys.argv[1].split(","):
    for a, size, n, err, D in json.load(open(W + o + ".json", encoding="utf-8")):
        G = [t.split(" ", 1)[-1] for _t, g, _o in D[:6] for t in g]
        O = [t.split(" ", 1)[-1] for _t, _g, o_ in D[:6] for t in o_]

        def has(L):
            return any(re.match(r"(mov rbp, rsp|lea rbp, \[rsp)", t) for t in L)
        if has(G) and not has(O):
            A.append((n, size, a))
        elif has(O) and not has(G):
            B.append((n, size, a))
for nm, L in (("frame register only in the game", A), ("only in ours", B)):
    L = [x for x in L if x[0] is not None]
    print(nm, len(L), "| nearest:", " ".join("%s:%d/%d" % (a, n, s) for n, s, a in sorted(L)[:14]))
