"""whichopt.py ADDR..: which option of the lifter (value 0) changes the first text, and the rows with it"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, re, glob
import rclow, rcread, rcbatch, rctruth
O = set()
for p in ("rclow", "rckeep", "rcvar", "rcloop", "rcobj", "rcscope"):
    try: t = open(in_project("rc/%s.py") % p, encoding="utf-8").read()
    except OSError: continue
    O |= set(re.findall(r"""opts?(?:\.get\(|\[)["'](\w+)["']""", t)) | set(re.findall(r"""self\.on\(["'](\w+)["']""", t))
O -= {"types"}
for a in sys.argv[1:]:
    L = rclow.Lift(a, {}); va, z = int(a, 16), rctruth.size_of(a); fl = list(rcread.L0_flags(a)[0])
    base = rclow.text(a, {}, L); T = {}
    for k in sorted(O):
        try: t = rclow.text(a, {k: "0"}, rclow.Lift(a, {k: "0"}))
        except Exception as e: continue
        if t != base: T.setdefault(t, []).append(k)
    R = rcbatch.run([(t, t, va, z) for t in [base] + list(T)], fl)
    print("==", a, z, "rows", R[base].get("rows"), "| changed by", " ".join("%s:%s" % ("+".join(k), R[t].get("rows")) for t, k in T.items()))
