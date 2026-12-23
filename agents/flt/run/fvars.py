"""fvars.py: read-only float places the code reads that are objects of the source, not literals: no `__real@` / `__xmm@` public covers them
(run/datasym.py) -> data/flt_fvars.json {addr: [name, base, size]}; literals that are no finite number are listed"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import json, struct, sys, bisect
import rcpe
d = json.load(open(in_project("data/flt_datasym.json"))); f = json.load(open(in_project("runs/low/fltlit.json")))
lit = {int(a, 16): n for a, n in d["lit"].items()}
ext = {}
for a, n in lit.items():
    w = len(n.split("@")[1]) // 2
    ext.update({a + i: a for i in range(0, w, 4)})
sym = sorted((int(a, 16), v[0], v[1]) for a, v in d["sym"].items() if v[0]); K = [s[0] for s in sym]
pub = sorted((int(a, 16), n) for a, n in d["pub"].items()); Q = [p[0] for p in pub]
out = {}
for w in ("4", "8"):
    for a, c in f[w].items():
        x = int(a, 16)
        if x in ext: continue
        i, j = bisect.bisect_right(K, x) - 1, bisect.bisect_right(Q, x) - 1
        s = sym[i] if i >= 0 else None; p = pub[j] if j >= 0 else None
        if s and s[0] <= x < s[0] + max(s[2], int(w)): out[hex(x)] = [s[1], hex(s[0]), s[2]]
        elif p: out[hex(x)] = [p[1], hex(p[0]), 0]
        print(w, a, c, out.get(hex(x)))
json.dump(out, open(in_project("data/flt_fvars.json"), "w"), indent=0)
print(len(out), "objects; literals that are no finite number:", [(hex(a), n) for a, n in lit.items() if n.startswith(("__real@7f8", "__real@ff8", "__real@7fc", "__real@ffc", "__real@7ff0", "__real@fff")) and n.startswith("__real")][:12])
