"""prl.py FILE.cpp [NAME ..]: the whole code of the functions of a probe file, one line per function"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rccl
fl = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]; W = []
for x in sys.argv[2:]:
    if x.startswith("f="): fl += ["/" + y for y in x[2:].split(",")]
    else: W.append(x)
r = rccl.compile_text(open(sys.argv[1], encoding="utf-8").read(), fl)
if r["rc"]: print(r["out"][-1200:])
for k, v in r["funcs"].items():
    if W and not any(w in k for w in W): continue
    print("--", k, "\n  ", "; ".join(str(getattr(i, "text", None) or i).strip().replace("DWORD PTR ", "").replace("QWORD PTR ", "q").replace("XMMWORD PTR ", "x") for i in v["ins"]))
