import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, re
import rccl
def go(f, fl):
    r = rccl.compile_text(open(f).read(), ["/O2", "/GS-", "/MD", "/EHsc", "/GR"] + fl)
    out = {}
    for k, v in r["funcs"].items():
        n = re.match(r"\?(\w+?)@@", k).group(1)
        t = [x.text.replace(" PTR", "").replace("DWORD ", "") for x in v["ins"]]
        i = next((i for i, x in enumerate(t) if "comiss" in x), None)
        if i is None: out[n] = " | ".join(t[:6]); continue
        pre = [x for x in t[:i] if x.startswith("movss")]
        out[n] = " ; ".join([re.sub(r"\s+", " ", x) for x in pre + t[i:i + 3]])[:110]
    return out
A = go(sys.argv[1], []); B = go(sys.argv[1], ["/fp:fast"])
for n in A: 
    print("%-12s precise %-62s fast %s" % (n, re.sub(r"\$LN\d+@\S+|SHORT|\$L\$\d+", "", A[n]), re.sub(r"\$LN\d+@\S+|SHORT|\$L\$\d+", "", B[n]) if B[n] != A[n] else "="))
