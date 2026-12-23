"""homeof FILE.cpp : where each function's locals lie, as home cell numbers (0 = first parameter's), from the compiler's listing"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import re, sys
import rccl
R = rccl.compile_text(open(sys.argv[1]).read(), sys.argv[2:] or ["/O2", "/Gy", "/GS-", "/c"])
T = R["listing"]
cur, V = None, {}
out = []
for l in T.splitlines():
    m = re.match(r"^(\S+)\$ = (-?\d+)", l)
    if m:
        V[m.group(1)] = int(m.group(2))
    m = re.match(r"^(\S+)\s+PROC", l)
    if m:
        cur, sub, push = m.group(1), 0, 0
        vals, V = V, {}
        body = T[T.index(l):]
        body = body[:body.index("ENDP")]
        for x in body.splitlines():
            q = re.search(r"\bsub\s+rsp, (\d+)", x)
            if q:
                sub = int(q.group(1)); break
            if re.search(r"\bpush\s+r", x):
                push += 8
        f = sub + push + 8
        print("%-6s frame %3d  %s" % (cur, f, "  ".join("%s:%s" % (k, "home %d" % ((v - f) // 8) if v >= f else v - f) for k, v in sorted(vals.items()))))
