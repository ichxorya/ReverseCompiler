"""axt.py ADDR axis=value ..: first text with these choices: rows, text, differing rows"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
a = sys.argv[1]; o = dict(x.split("=", 1) for x in sys.argv[2:])
fl = rcread.L0_flags(a)[0]; z = rctruth.size_of(a)
for q in ({}, o):
    t = rcread.start(a, q); r = rcbatch.run([(0, t, int(a, 16), z)], list(fl))[0]
    print(q, "rows", r.get("rows"), r.get("err"))
print("\n".join(t.split("\n")[8:]))
for tag, g, w in r.get("diff", []):
    for x in g: print("  G", x.mn, x.ops)
    for x in w: print("  O", x.mn, x.ops)
