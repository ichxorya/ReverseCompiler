"""few.py OUT SECS ADDR ..: the whole reader on a handful of functions, one process, no lock"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time
import rcread
t0 = time.time()
with open(in_project("runs/low/%s.jsonl") % sys.argv[1], "a", encoding="utf-8", newline="\n") as f:
    for a in sys.argv[3:]:
        r = rcread.one((a, {"secs": float(sys.argv[2]), "tops": 2})); f.write(json.dumps(r) + "\n"); f.flush()
        print(a, r.get("size"), "first", r.get("low"), "rows", r.get("rows"), "%.0f s" % (time.time() - t0), str(r.get("how"))[:150], flush=True)
