"""regwhy.py OUT [n=N] [out=NAME] : the functions of a stored run that miss only in registers, by the reason of the first register
decision of the compiler that goes another way (rcreg.reason)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import re
import sys

import rclow
import rcread
import rcreg

W = in_project("runs/low/")
opt = dict(a.split("=", 1) for a in sys.argv[2:] if "=" in a)
REG = re.compile(r"\b(?:%s)\b" % "|".join(sorted(rcreg.CANON, key=len, reverse=True)))
mask = lambda t: REG.sub("R", t.split(" ", 1)[-1] if t[:1].isdigit() else t)
L = []
for a, size, n, err, D in json.load(open(W + sys.argv[1] + ".json", encoding="utf-8")):
    if n and D and all(sorted(map(mask, g)) == sorted(map(mask, o)) for _t, g, o in D) and len(D) < 14:
        L.append((a, size, n))
L = L[:int(opt.get("n", 100000))]
by, T = {}, {}
for a, size, n in L:
    try:
        t = rclow.text(a, {})
        by.setdefault(tuple(rcread.L0_flags(a)[0]), []).append((a, t, int(a, 16), size))
    except Exception:
        pass
C, X, out = collections.Counter(), {}, []
for fl, I in by.items():
    for k in range(0, len(I), 40):
        try:
            R = rcreg.study(I[k:k + 40], list(fl))
        except Exception as e:
            print("study failed", type(e).__name__, str(e)[:100])
            continue
        for a, _t, _va, size in I[k:k + 40]:
            r = R.get(a) or {"why": "nothing"}
            try:
                c, w = rcreg.reason(r) if r.get("reg") else ("- " + str(r.get("why"))[:40], "")
            except Exception as e:
                c, w = "- reason: " + type(e).__name__, ""
            C[c] += 1
            X.setdefault(c, []).append((a, size, w))
            out.append((a, size, c, w))
json.dump(out, open(W + opt.get("out", "regwhy") + ".json", "w", encoding="utf-8"))
print(len(L), "functions that miss only in registers")
for c, n in C.most_common():
    print("%4d %-40s %s" % (n, c, " ".join("%s:%d %s;" % x for x in sorted(X[c], key=lambda x: x[1])[:4])[:200]))
