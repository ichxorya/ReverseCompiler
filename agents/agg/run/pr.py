"""pr.py FILE.cpp [f=FLAG,FLAG] [NAME ..]: compact code of the functions of a probe file"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, re
import rccl
fl = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]; W = []
for x in sys.argv[2:]:
    if x.startswith("f="): fl += ["/" + y for y in x[2:].split(",")]
    else: W.append(x)
r = rccl.compile_text(open(sys.argv[1], encoding="utf-8").read(), fl)
if r["rc"]: print(r["out"][-800:])
for k, v in r["funcs"].items():
    if W and not any(w in k for w in W): continue
    print("--", k); lab = {o: n for n, o in v["labels"].items()}
    out = []
    for x in v["ins"]:
        t = x.text.replace(" PTR", "").replace("DWORD", "d").replace("QWORD", "q").replace("BYTE", "b").replace("SHORT ", "")
        t = re.sub(r"\?(\w+)@@\S+", r"\1", t); t = re.sub(r"\$LN(\d+)@\w+", r"L\1", t)
        out.append(("L%s: " % re.search(r"\d+", lab[x.off]).group(0) if x.off in lab and re.search(r"\d+", lab[x.off]) else "") + t)
    print("   " + " | ".join(out))
