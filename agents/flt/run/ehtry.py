"""ehtry.py FILE..: every file = '// ADDR' line + variants separated by lines '====': rows and differences of each variant"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, re
import rcread, rctruth, rcobj, rcbatch
H = '''typedef signed char s1; typedef short s2; typedef int s4; typedef long long s8;
typedef unsigned char u1; typedef unsigned short u2; typedef unsigned int u4; typedef unsigned long long u8;
typedef float f4; typedef double f8; struct P_; typedef P_* P; typedef char* PC;
'''
rcobj.raised = lambda t, va: t                               # the texts are written with objects already
for f in sys.argv[1:]:
    t = open(f, encoding="utf-8").read(); a = re.match(r"// (0x[0-9a-f]+)", t).group(1); t = t.split("\n", 1)[1]
    size = rctruth.size_of(a); fl = list(rcread.L0_flags(a)[0])
    V = [x.strip("\n") for x in re.split(r"(?m)^====.*$", t)]
    com = V[0] + "\n" if V[0].startswith("// common") else ""
    if com: V = V[1:]
    r = rcbatch.run([(k, H + com + x + "\n", int(a, 16), size) for k, x in enumerate(V)], fl)
    for k, x in enumerate(V):
        q = r[k]; print("==", a, "variant", k, "rows", q.get("rows"), (q.get("err") or "")[:200], "|", x.strip().split("\n")[0][:90])
        for _t, g, o in (q.get("diff") or [])[:9]:
            print("    G", " | ".join(str(z)[4:] for z in g)[:200]); print("    O", " | ".join(str(z)[4:] for z in o)[:200])
