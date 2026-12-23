"""ptcap.py FILE.cpp FUNC OPS POINT ..: the tuples with an opcode of OPS (hex, comma) of one function at several points of the compiler (NAME:enter|leave)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcil0
t = open(sys.argv[1]).read(); W = {int(x, 16) for x in sys.argv[3].split(",")} if sys.argv[3] != "-" else None
for p in sys.argv[4:]:
    try:
        r = rcil0.capture(t, ["/O2", "/GS-", "/MD", "/EHsc", "/GR", "/fp:fast"], point=p)
        F = next((f for f in (r.get("funcs") or r.get("fns") or {}).values() if sys.argv[2] in f["name"]), None)
        print("==", p, "no function" if F is None else "")
        if F:
            for q in F["rows"]:
                if W is None or q["op"] in W: print("   %x kind %x %s <- %s" % (q["op"], q["kind"], [(d["k"], d.get("sym")) for d in q.get("dst") or []], [(d["k"], d.get("sym"), d.get("val") or d.get("fval")) for d in q.get("src") or []]))
    except Exception as e: print("==", p, type(e).__name__, str(e)[:100])
