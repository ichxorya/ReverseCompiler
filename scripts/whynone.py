"""whynone.py OUT[,OUT] : functions of stored first-text runs without a text: message, file and routine the refusal comes from (present code)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import os
import sys
import traceback

import rcread

W = in_project("runs/low/")
S = {}
for q in sys.argv[1].split(","):
    for r in json.load(open(W + q + ".json")):
        if r[2] is None:
            S[r[0]] = r[1]
C = collections.defaultdict(list)
for a, size in sorted(S.items(), key=lambda x: x[1]):
    try:
        rcread.start(a)
        C["has a text now", "", ""].append((size, a))
    except Exception as e:
        tb = [x for x in traceback.extract_tb(e.__traceback__)]
        t = tb[-1]
        own = "Dec" if any(x.name == "__init__" and x.filename.endswith("rcdec.py") for x in tb) else "Lift" if any(x.filename.endswith("rclow.py") for x in tb) else "print"
        C["%s: %s" % (type(e).__name__, str(e)[:60]), own, "%s:%s" % (os.path.basename(t.filename), t.name)].append((size, a))
for (m, own, w), L in sorted(C.items(), key=lambda x: -len(x[1])):
    print("%3d %-5s %-26s %-58s %s" % (len(L), own, w, m, " ".join("%s:%d" % (a, s) for s, a in L[:4])))
