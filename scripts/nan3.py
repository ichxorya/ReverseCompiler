"""nan3.py FILE.cpp: the float compares of a probe file under /fp:precise and /fp:fast side by side"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rccl
t = open(sys.argv[1]).read()
O = {}
for fl in (["/O2", "/Gy", "/GS-", "/fp:precise"], ["/O2", "/Gy", "/GS-", "/fp:fast"]):
    r = rccl.compile_text(t, fl)
    if r["rc"]:
        print(r["out"][:800])
    for n, f in r["funcs"].items():
        O.setdefault(n.split("@@")[0].strip("?"), []).append(" | ".join(str(getattr(i, "text", None) or i).strip().replace("DWORD PTR ", "").replace("QWORD PTR ", "q").replace("XMMWORD PTR ", "x") for i in f["ins"]))
for n in sorted(O):
    p, q = O[n]
    print("%-4s %s%s" % (n, "both    " if p == q else "precise ", p[:300]))
    if p != q:
        print("     fast    " + q[:300])
