"""rclw_scan.py - the sorted INTRINSIC nodes of a recorded function (rcchain --lw records): per source line the
operand keys, whether the compiler moved the operands, and whether the order is a tie on rank and count (then the
16-bit hash, i.e. symbol numbers and displacements, decides).   usage: rclw_scan.py ADDR|- --src FILE [--fn S]"""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
import rcchain


def main(argv):
    addr, src, fn, flags = argv[0], None, None, None
    i = 1
    while i < len(argv):
        if argv[i] == "--src":
            src = Path(argv[i + 1]).read_text(encoding="utf-8"); i += 1
        elif argv[i] == "--fn":
            fn = argv[i + 1]; i += 1
        elif argv[i] == "--flags":
            flags = argv[i + 1].split(); i += 1
        i += 1
    if addr != "-":
        import rcwhy
        dsrc, dfl = rcwhy.draft_of("0x%x" % int(addr, 16))
        src, flags = src or dsrc, flags or dfl
    name, recs, d = rcchain.records(src, flags or ["/O2"], fn, False, "lw")
    G, mk, st = rcchain.build(recs, "lw")
    seen = {}
    for i, r in enumerate(recs):
        if r["kind"] != 0x12 or not rcchain.is_sorted(r) or len(r["ops"]) != 2:
            continue
        seen[r["node"]] = i                       # the last visit of a node
    rows = []
    for node, i in seen.items():
        r = recs[i]
        ks = [o["key"] for o in r["ops"]]
        tie = (ks[0] >> 16) == (ks[1] >> 16)
        moved = r["before"] != [o["p"] for o in r["ops"]]
        rows.append((r["ln"], i, "i%d" % r["inum"], "%08x %08x" % tuple(ks), "TIE" if tie else "   ",
                     "moved" if moved else "kept ", rcchain.rtext(r)[:90]))
    last = {}
    for i, r in enumerate(recs):
        last[r["node"]] = i

    def expr(o, depth=0):
        """an operand down to its leaves: symbols as v<number> (variable), e<number> (register class), t = temp"""
        k = o["kind"]
        if depth > 6:
            return "..."
        if k in (1, 2) and o.get("defd") and o["defd"] in last:
            r = recs[last[o["defd"]]]
            nm = "i%d" % r["inum"] if "inum" in r else "op%x" % r["op"]
            return "%s(%s)" % (nm, ", ".join(expr(q, depth + 1) for q in r["ops"]))
        if k in (5, 6):
            b, ix = o.get("base"), o.get("index")
            return "[%s%s%+d]" % (expr(b, depth + 1) if b else "", "+" + expr(ix, depth + 1) if ix else "",
                                  o.get("disp", 0))
        if k >= 12 and o["p"] in last:
            r = recs[last[o["p"]]]
            return "op%x(%s)" % (r["op"], ", ".join(expr(q, depth + 1) for q in r["ops"]))
        return rcchain.otext(o)

    full = "--full" in argv
    for x in sorted(rows):
        if full and x[4] != "TIE":
            continue
        print("%5d #%-6d %s %s %s %s %s" % (x if not full else x[:6] + ("",)))
        if full:
            for o in recs[x[1]]["ops"]:
                print("          %04x  %s" % (o["key"] & 0xffff, expr(o)[:230]))
    print("%d sorted two-operand intrinsic nodes, %d ties on rank and count" % (len(rows), sum(1 for x in rows if x[4] == "TIE")))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
