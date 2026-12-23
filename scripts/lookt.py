"""lookt ADDR..: game instructions, the first text, and our instructions, short"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, re
import rcread, rcbatch, rctruth, rccmp, rcpe
im = rcpe.image()
for a in sys.argv[1:]:
    va = int(a, 16); z = rctruth.size_of(a)
    print("=====", a, z, " ; ".join("%s %s" % (i.mnemonic, i.op_str) for i in rccmp.MD.disasm(im.read(va, z), va))[:420])
    try: t = rcread.start(a); t = t[0] if isinstance(t, tuple) else t
    except Exception as e: print("   no text:", type(e).__name__, str(e)[:150]); continue
    i = t.find("rt_fn("); i = t.rfind("\n", 0, i) + 1
    print("\n".join("   " + x[:180] for x in t[i:].split("\n") if x.strip())[:900])
    r = rcbatch.run([(a, t, va, z)], list(rcread.L0_flags(a)[0]))[a]
    print("   ->", {k: r.get(k) for k in ("ok", "rows", "err")}, " ; ".join("%s %s" % (g.mn, g.ops) for g in (r.get("O") or []))[:300])
