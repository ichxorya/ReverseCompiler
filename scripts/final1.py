"""final1.py ADDR OUT.cpp: the reader's first text of a function as the batch compiler sees it (raised, C++ linkage)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcread, rcobj, rcbatch
a = sys.argv[1]; x = rcread.start(a); x = rcobj.raised(x[0] if isinstance(x, tuple) else x, int(a, 16))
x = rcbatch._EXT.sub(lambda m: "extern " if ";" in x[m.end():].split("\n", 1)[0] else "", x)
open(sys.argv[2], "w").write(x); print(rcread.L0_flags(a)[0])
