"""cmovlist.py LIST.json OUT.json [LIFT=0]: the functions of a list whose bytes hold a cmovcc (0f 4x) and an xmm operation; with
LIFT=1 only those where a value was computed on both sides of a conditional move (Lift.splits > 0)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json
import re
import sys
import rcpe, rclow, rctruth, heavy
A = [a if isinstance(a, str) else a[0] for a in json.load(open(sys.argv[1]))]
out = []
for a in A:
    b = rcpe.image().read(int(a, 16), rctruth.size_of(a))
    if re.search(rb"\x0f[\x40-\x4f][\x00-\xff]", b):
        out.append(a)
print(len(A), "with a cmov", len(out))
if len(sys.argv) > 3:
    if len(out) > 100: heavy.turn()
    R = []
    for a in out:
        try:
            L = rclow.Lift(a, {})
        except Exception:
            continue
        if L.splits or L.splits2: R.append((a, rctruth.size_of(a), L.splits, L.splits2))
    print("with a split value", len(R), R[:80])
    out = [r[0] for r in R]
json.dump(out, open(sys.argv[2], "w"))
