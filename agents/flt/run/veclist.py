"""veclist.py LIST.json OUT.json [from=][to=]: the functions whose axes offer `vec` (rcpoint finds vectors), with the counts"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time
import rclow, rctruth, heavy
P = dict(x.split("=", 1) for x in sys.argv[3:]); A = json.load(open(sys.argv[1]))
A = [x if isinstance(x, str) else x[0] for x in A][int(P.get("from", 0)):int(P.get("to", 9999))]
if len(A) > 250: heavy.turn()
t0 = time.time(); out = []; bad = 0
for a in A:
    try: L = rclow.Lift(a, {})
    except Exception as e: bad += 1; continue
    if L.vecs or L.vecs1: out.append((a, rctruth.size_of(a), L.vecs, L.vecs1))
json.dump([x[0] for x in out], open(sys.argv[2], "w"))
print(len(A), "functions", bad, "not lifted", len(out), "with vectors,", sum(x[2] > 0 for x in out), "with inner operators, %.0f s" % (time.time() - t0)); print(out[:60])
