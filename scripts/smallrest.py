"""smallrest.py FILE.jsonl[,FILE] MAXROWS [MIN MAX] [skip=ADDR,..] : the differing rows of every nearly exact function, compactly (no lock, one process)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json
import re
import sys

import rcbatch
import rcread

W = in_project("runs/low/")
A = [a for a in sys.argv[1:] if "=" not in a]
K = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
R = {}
for f in A[0].split(","):
    for l in open(f if "/" in f else W + f + ".jsonl", encoding="utf-8"):
        r = json.loads(l)
        R[r["addr"]] = r
lo, hi = (int(x) for x in (A[2:4] or (0, 1 << 20)))
skip, only = set(K.get("skip", "").split(",")), set(x for x in K.get("only", "").split(",") if x)


def tx(x):
    s = getattr(x, "text", None) or "%s %s" % (x.mn, x.ops if isinstance(x.ops, str) else ", ".join(str(o) for o in x.ops))
    return re.sub(r"(dword|qword|byte|word|xmmword) ptr ", lambda m: {"dword": "d", "qword": "q", "byte": "b", "word": "w", "xmmword": "x"}[m.group(1)], s)[:46]


for r in sorted(R.values(), key=lambda r: (r.get("rows") or 0, r["size"])):
    if not r.get("rows") or r["rows"] > int(A[1]) or not r.get("text") or not lo <= r["size"] < hi or r["addr"] in skip or only and r["addr"] not in only:
        continue
    va = int(r["addr"], 16)
    fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
    q = rcbatch.run([("", rcread.Src(r["text"]).text(), va, r["size"])], fl)[""]
    print("%s %d B rows %s now %s" % (r["addr"], r["size"], r["rows"], rcread.dist(q)))
    for tag, g, o in (q.get("diff") or [])[:6]:
        print("   G %s" % "; ".join(tx(x) for x in g[:5]), " | O %s" % "; ".join(tx(x) for x in o[:5]))
