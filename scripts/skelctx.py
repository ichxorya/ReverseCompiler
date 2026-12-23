"""skelctx.py ADDR PATTERN [ctx]: the first text of a function, the differing regions in which a pattern (regular expression over "mn ops") occurs on either
side, with ctx rows of context, both sides next to each other, and our source lines of the region."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import re
import sys

import rcbatch
import rcread
import rctruth

a, pat = sys.argv[1], re.compile(sys.argv[2])
lim = int(sys.argv[3]) if len(sys.argv) > 3 else 3
va, size = int(a, 16), rctruth.size_of(a)
t = rcread.start(a)
t = t[0] if isinstance(t, tuple) else t
r = rcbatch.run([(a, t, va, size)], list(rcread.L0_flags(a)[0]))[a]
print("=====", a, size, "rows", rcread.dist(r))
n = 0
S = lambda i: "%s %s" % (i.mn, i.ops)
for tag, g, o in r.get("diff") or []:
    if not any(pat.search(S(i)) for i in list(g) + list(o)):
        continue
    n += 1
    if n > lim:
        break
    print("--", tag, "at", hex(g[0].addr) if g else "-")
    for k in range(max(len(g), len(o))):
        if k > 25:
            print("   ..."); break
        x = S(g[k])[:52] if k < len(g) else ""
        y = S(o[k])[:52] if k < len(o) else ""
        print("   %-54s | %s" % (x, y))
