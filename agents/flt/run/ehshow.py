"""ehshow.py ADDR..: bytes of the function, exception tables, pieces, first text"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys
import rceh, rccmp, rctruth, rcread
im = rceh.rcpe.image()
for a in sys.argv[1:]:
    va = int(a, 16); size = rctruth.size_of(a); i = rceh.info(va)
    print("=====", a, size, "B")
    ip = {x: s for x, s in (i["ip"] if i else [])}
    for r in rccmp.MD.disasm(im.read(va, size), va):
        if r.address in ip: print("        -- state", ip[r.address])
        print("  %x  %s %s" % (r.address, r.mnemonic, r.op_str.replace(" ptr", "")))
    if i:
        print("  states", [(to, hex(x)) for to, x in i["states"]], "tries", i["tries"], "help", i["help"], "prolog", i["prolog"])
        for k, (to, act) in enumerate(i["states"]):
            if act:
                f = rceh.funclet(act); print("  piece", k, hex(act), f[:3]); print("     ", "; ".join(str(x).split(None, 1)[-1] for x in f[3])[:330])
    try: print(rcread.start(a).split("rt_fn(", 1)[1][:1500])
    except Exception as e: print(type(e).__name__, e)
