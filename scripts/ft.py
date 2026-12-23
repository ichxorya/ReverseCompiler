"""ft ADDR[+]..   the reader's first text (all lines, compact) and, with +, the rows that differ side by side"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
for z in sys.argv[1:]:
    a = z.rstrip("+"); t = rcread.start(a)
    r = rcbatch.run([(a, t, int(a, 16), rctruth.size_of(a))], list(rcread.L0_flags(a)[0]))[a]
    print("=====", a, rctruth.size_of(a), "rows", r.get("rows"), str(r.get("err"))[:80])
    ind = 0
    for l in t[t.index("rt_fn("):].splitlines():
        l = l.strip()
        if not l: continue
        if l.startswith("}"): ind -= 1
        print("  " * max(ind, 0) + l[:150])
        if l.endswith("{"): ind += 1
    if z.endswith("+") and r.get("diff"):
        for tag, g, o in r["diff"]:
            print("   G", " | ".join("%x %s %s" % (x.addr & 0xfffff, x.mn, x.ops) for x in g)[:230]); print("   O", " | ".join("%x %s %s" % (x.addr & 0xfffff, x.mn, x.ops) for x in o)[:230])
