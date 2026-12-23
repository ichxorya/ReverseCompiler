"""aggread.py [secs=20] [text] ADDR..|@LIST: the whole reader on a few functions, no lock (at most 12): rows of the reader before (far2.jsonl) and now, what it did"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time
import rcread
O = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x); X = [x for x in sys.argv[1:] if "=" not in x]
A = [a for x in X if x != "text" for a in (json.load(open(x[1:])) if x[0] == "@" else [x])][:12]
F = {}
for l in open(in_project("runs/low/far2.jsonl"), encoding="utf-8"):
    r = json.loads(l); F[r["addr"]] = r
for a in A:
    t0 = time.time()
    r = rcread.one((a, {"secs": float(O.get("secs", 20)), "tops": 2})); b = F.get(a, {})
    print(a, r.get("size"), "before: first %s best %s" % (b.get("low"), b.get("rows")), "| now: first %s best %s" % (r.get("low"), r.get("rows")), "%.0f s" % (time.time() - t0), str(r.get("how") or r.get("err") or "")[:300], flush=True)
    if "text" in X: print("\n".join((r.get("text") or "").split("\n")[4:]))
