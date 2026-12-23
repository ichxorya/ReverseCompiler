"""aggoff.py [secs=20] ADDR..: the whole reader with the alternatives of rcagg.py switched off (defaults, axes and the changes in rcalt stay):
shows whether a worse result comes from the longer list of alternatives. No lock, at most 6."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time
import rcread, rcagg
O = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x); A = [x for x in sys.argv[1:] if "=" not in x][:6]
B, N = {}, {}
for l in open(in_project("runs/low/far2.jsonl"), encoding="utf-8"):
    r = json.loads(l); B[r["addr"]] = r
for l in open(in_project("runs/low/agg_one.jsonl"), encoding="utf-8"):
    r = json.loads(l); N[r["addr"]] = r
rcagg.alternatives = lambda s: []
for a in A:
    t0 = time.time(); r = rcread.one((a, {"secs": float(O.get("secs", 20)), "tops": 2}))
    print(a, r.get("size"), "before %s (n %s) | with %s (n %s) | without the alternatives %s (n %s)" % (
        B[a]["rows"], B[a]["n"], N[a]["rows"], N[a]["n"], r.get("rows"), r.get("n")), "%.0f s" % (time.time() - t0), flush=True)
