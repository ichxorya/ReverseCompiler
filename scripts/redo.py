"""redo.py OUT PATTERN|@LIST.json [max=60]: first texts again (present code) for the functions of a stored first-text run (runs/low/OUT.json) whose
differing rows match a regular expression on the game's side or ours (or: that are on a list); prints rows before -> after.  PATTERN 'none' = functions that
had no text."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import re
import sys

import first
import rcread

W = in_project("runs/low/")
R = json.load(open(W + sys.argv[1] + ".json"))
pat = sys.argv[2]
mx = next((int(x[4:]) for x in sys.argv[3:] if x.startswith("max=")), 60)
if pat[0] == "@":
    L = json.load(open(pat[1:])); L = {x if isinstance(x, str) else x[0] for x in L}
    Q = [r for r in R if r[0] in L]
elif pat == "none":
    Q = [r for r in R if r[2] is None or r[2] >= 1 << 20]
else:
    p = re.compile(pat)
    Q = [r for r in R if r[2] and any(p.search(x) for t in r[4] for x in t[1] + t[2])]
Q.sort(key=lambda r: r[1]); print(len(Q), "functions"); Q = Q[:mx]
out, _k = first.f([(int(r[0], 16), r[1]) for r in Q])
N = {r[0]: r for r in out}
C = collections.Counter()
show = lambda x: "none" if x is None else "error" if x >= 1 << 20 else str(x)
for r in Q:
    n = N.get(r[0]); b = n[2] if n else None
    x = 1 << 21 if r[2] is None else r[2]; y = 1 << 21 if b is None else b
    C["exact" if y == 0 and x else "fewer" if y < x else "more" if y > x else "same"] += 1
    if x != y or pat == "none":
        print("  %-12s %5d B  %6s -> %-6s %s" % (r[0], r[1], show(r[2]), show(b), "" if b is not None and b < 1 << 20 else (n[3] if n else "")[:90]))
print(dict(C))
