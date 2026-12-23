"""vtext.py ADDR FILE.jsonl: the text the vocabulary test ends with, its rows, and the flat text printed from the true list with its rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
from pathlib import Path
import vocab, rcfix, rcbatch
def rows(t, va, size, fl):
    q = rcbatch.run([(1, t, va, size)], fl)[1]
    s = lambda i: "%x %-7s %s" % (i.addr & 0xffff, i.mn, i.ops)
    for tag, G, O in q.get("diff", []):
        for g in G: print("  G ", s(g)[:90])
        for o in O: print("  O ", s(o)[:90])
    print("rows", q.get("rows"), q.get("err"))
a, f = sys.argv[1:3]
B = [json.loads(l) for l in open(f, encoding="utf-8")]; B = [r for r in B if r["addr"] == a and r.get("text")][-1]
r = vocab.safe((a, B["text"], B["size"], 10))
t = r.get("text"); print(r.get("err"), r.get("how"))
if t:
    print(t[t.index("rt_fn(") - 20:]); rows(t, int(a, 16), B["size"], r["flags"])
T = rcfix.trip(a, "opt")
if T and T.get("text"):
    t = T["text"]; print("---- from the true list: code equal", T.get("code")); print(t[t.index("rt_fn(") - 20:])
