"""rcside.py - game and ours side by side for one address window (aligned by the comparer in rccmp).
usage: rcside.py ADDR LO HI [--src FILE]     LO/HI = game addresses (hex); rows that differ are marked ! or ~
       rcside.py ADDR all [--src FILE] [--ctx N]    every differing region with N equal rows around it (default 4)"""
import difflib
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
import rccmp


def rows(res):
    G, O = res["G"], res["O"]
    bad_g, bad_o = set(), set()
    for tag, gs, os_ in res["diff"]:
        bad_g.update(id(g) for g in gs)
        bad_o.update(id(o) for o in os_)
    out = []
    sm = difflib.SequenceMatcher(None, [g.key for g in G], [o.key for o in O], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        for k in range(max(i2 - i1, j2 - j1)):
            g = G[i1 + k] if i1 + k < i2 else None
            o = O[j1 + k] if j1 + k < j2 else None
            m = "!" if tag != "equal" else "~" if (g is not None and id(g) in bad_g) or (
                o is not None and id(o) in bad_o) else " "
            out.append((m, g, o))
    return out


def window(res, lo, hi):
    out, last, on = [], None, False
    for m, g, o in rows(res):
        if g is not None:
            last = g.addr
        if last is not None and lo <= last <= hi:
            out.append("%s %-46s | %s" % (m, ("%x %s %s" % (g.addr, g.mn, g.ops))[:46] if g else "",
                                          ("L%-4s %s" % (o.line, o.text or (o.mn + " " + o.ops))) if o else ""))
    return "\n".join(out)


def main(argv):
    import rcwhy
    import pdbfull
    addr = "0x%x" % int(argv[0], 16)
    every = argv[1] == "all"
    lo, hi = (0, 0) if every else (int(argv[1], 16), int(argv[2], 16))
    src, fl = rcwhy.draft_of(addr)
    if "--src" in argv:
        src = Path(argv[argv.index("--src") + 1]).read_text(encoding="utf-8")
    if not fl:
        import rcbase
        fl = rcbase.flags_for(addr)
    va = int(addr, 16)
    size = (pdbfull.get(addr) or {}).get("size")
    if not size:
        import rcbase
        size = rcbase.fnsize(addr)
    import rccl
    import rccoff
    r = rccl.compile_text(src, [f for f in fl if f != "/w"] + ["/w"], want_obj=True)
    if r["rc"] or not r.get("obj"):
        print("compile failed:", (r["out"] or "")[-800:])
        return 1
    G = rccmp.game(va, size)
    nm = rccl.pick(r["funcs"], "FUN_%x" % va) or rcwhy.pick_target(r["funcs"], G, va)
    if not nm:
        print("function not in the listing")
        return 1
    obj = rccoff.Obj(r["obj"])
    O = rccmp.ours(r["funcs"][nm], obj, nm, va)
    res = rccmp.compare(G, O, obj)
    res.setdefault("G", G)
    res.setdefault("O", O)
    if every:
        ctx = int(argv[argv.index("--ctx") + 1]) if "--ctx" in argv else 4
        print("%s: %d rows differ (game %d instructions, ours %d)" % (nm[:80], res.get("rows", len(res["diff"])),
                                                                  len(G), len(O)))
        print(rccmp.side(res, ctx))
    else:
        print(window(res, lo, hi))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
