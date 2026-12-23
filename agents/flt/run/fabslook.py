"""fabslook.py LIST.json ..: functions whose text has fabs in a precise file, or a statement that only reads a read-only place"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re
import rcread, rcbench, rctruth, rcpe
A = []
for f in sys.argv[1:]: A += [a if isinstance(a, str) else a[0] for a in json.load(open(f))]
n = 0; P = []; V = []; F = 0
for a in dict.fromkeys(A):
    try: t = rcread.start(a); t = t[0] if isinstance(t, tuple) else t
    except Exception: continue
    n += 1
    if "fabs(" in t:
        F += 1
        if rcbench.fpmode(a) != "fast": P.append((a, rctruth.size_of(a), rcbench.fpmode(a)))
    m = re.findall(r"^\s*(?:\(void\))?(DAT_1?[0-9a-f]+);", t, re.M)
    if m: V.append((a, rctruth.size_of(a), m[:3]))
print(n, "functions, fabs in", F, "| fabs, not fast:", P, "\nloads nobody reads:", V)
