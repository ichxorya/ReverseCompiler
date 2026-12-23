"""truth.py ADDR..: the function itself (last part) of a true source that compiles to the game's bytes"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, re
import rcprint
for a in sys.argv[1:]:
    try: t = rcprint.truth_cap(a)["text"]
    except Exception as e: print("=====", a, "none", str(e)[:80]); continue
    k = t.find("// src"); k = k if k >= 0 else 0
    L = t.split("\n"); n = next((i for i, l in enumerate(L) if "FUN_" + a[2:] in l and "extern" not in l and ";" not in l), None)
    j = t[:k].count("\n") if k else n or 0
    print("=====", a, len(L)); print("\n".join(x[:170] for x in L[max(0, j - 14):j + 75]))
