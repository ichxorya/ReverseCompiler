"""rows of readings: python rrows.py ADDR 'json opts' ['json opts' ...]  (flip lists of [kind, key]); --side prints the diff of the last"""
import sys, json
import rcdec, rcbench, rccmp
addr = sys.argv[1]
d0 = rcdec.Dec(addr)
G = rccmp.game(d0.va, d0.fn.size)
fl = rcbench.flag_sets_of(addr, G)[0]
for a in sys.argv[2:]:
    if a.startswith("--"):
        continue
    o = json.loads(a)
    if "flip" in o:
        o["flip"] = [tuple(x) for x in o["flip"]]
    try:
        t, d = rcdec.decompile(addr, o)
    except Exception as e:
        print(a, "EXC", type(e).__name__, e)
        continue
    r = rccmp.compile_and_compare(t, fl, d.va, d.fn.size)
    if not r["ok"]:
        print(a, "does not compile", r["err"][-300:])
        continue
    print(a, "rows", r["rows"])
    if "--side" in sys.argv:
        print(rccmp.side(r))
