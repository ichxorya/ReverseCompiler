"""restv ADDR..: whole reader, the best text's differing rows and the text lines (statements only)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, re
import rcread, rcbatch, rctruth
full = "-t" in sys.argv
for a in [x for x in sys.argv[1:] if x.startswith("0x")]:
    o = rcread.one((a, {"secs": 6, "tops": 2}))
    print("=====", a, "size", o.get("size") or rctruth.size_of(a), "rows", o.get("rows"), "keys", sorted(k for k in o)[:14] if full else "", str(o.get("how"))[:160])
    t = o.get("text")
    if not t: continue
    fl = o.get("flags")
    L0 = [f for f in rcread.L0_flags(a)]
    best = None
    for f in L0[:4]:
        r = rcbatch.run([(a, t, int(a, 16), rctruth.size_of(a))], list(f))[a]
        if r.get("ok") and (best is None or r["rows"] < best["rows"]): best = r
    if best:
        for tag, G, O in best["diff"][:14]:
            w = lambda g: ("%x %s %s" % (g.addr & 0xfffff, g.mn, g.ops))[:70]
            print("   G", " | ".join(w(g) for g in G)); print("   O", " | ".join(w(g) for g in O))
    if "-q" in sys.argv: continue
    i = t.find("rt_fn(")
    b = t[i:].split("\n")
    print("\n".join(x[:170] for x in b if not re.match(r"^    (s|u|f|P|V)\w* v\d+(\[|;)", x)))
