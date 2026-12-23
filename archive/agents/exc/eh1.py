"""eh1.py ADDR..  [-b] [-f]: a function with exception tables (or a piece: its parent): raised text or the reason why not, rows of the
function and of every piece; -b bytes with the states, -f flat text with the marks"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rceh, rccmp, rctruth, rcread, rcobj, rcbatch
im = rceh.rcpe.image()
O = [x for x in sys.argv[1:] if x.startswith("-")]
def rows(va, size, t, fl, what):
    r = rcbatch.run([(0, t, va, size)], fl)[0]
    print("  %s rows %s %s" % (what, r.get("rows"), (r.get("err") or "")[:200]))
    for _t, g, o in (r.get("diff") or [])[:16]:
        print("     G", " | ".join(str(z).split(" ", 1)[1] for z in g)[:300]); print("     O", " | ".join(str(z).split(" ", 1)[1] for z in o)[:300])
    return r
for a in [x for x in sys.argv[1:] if not x.startswith("-")]:
    a = rceh.owner(a); va = int(a, 16); size = rctruth.size_of(a); x = rceh.info(va)
    print("=====", a, size, "B")
    if "-b" in O:
        ip = {q: s for q, s in (x["ip"] if x else [])}
        for r in rccmp.MD.disasm(im.read(va, size), va):
            if r.address in ip: print("        -- state", ip[r.address])
            print("  %x  %s %s" % (r.address, r.mnemonic, r.op_str.replace(" ptr", "")))
    if x:
        print("  states", [to for to, _y in x["states"]], "tries", [(q[0], q[1], q[2], [(h[0], hex(h[1]), h[2], h[4]) for h in q[3]]) for q in x["tries"]], "depth", rceh.depth(va))
        for k, (to, act) in enumerate(x["states"]):
            if act:
                f = rceh.funclet(act); print("  piece", k, hex(act), f[0], hex(f[1]) if f[1] else f[1], f[2])
                if "-b" in O: print("     ", "; ".join(str(z).split(None, 1)[-1] for z in f[3])[:700])
        if "-b" in O:
            for q in x["tries"]:
                for h in q[3]: print("  catch", hex(h[3]), "; ".join(str(z).split(None, 1)[-1] for z in rceh.funclet(h[3])[3])[:900])
    t = rcread.start(a); fl = list(rcread.L0_flags(a)[0])
    if "-f" in O: print("\n".join(z for z in t.split("\n") if not z.startswith("typedef")))
    u = rcobj.raised(t, va); why = rcobj.WHY.get(va)
    print("  flags", " ".join(fl), "NOT RAISED: " + why if why else "raised")
    if not why: print("\n".join(z for z in u.split("\n") if not z.startswith("typedef")))
    rows(va, size, t, fl, "function")
    for p, q in sorted(rceh.pieces().items()):
        if q[0] == va:
            z = rceh.funclet(p)[3]; rows(p, z[-1].addr + len(z[-1].raw) - z[0].addr, t, fl, "piece %x %s %d" % (p, q[1], q[2]))
