"""rcframe: the frame of a game function read backwards through StackPack (rc_passes.md section 9).

The compiler gives out the local area from its lowest offset upwards in the order of its colours: while the colours' sizes,
each rounded up to 16, add up to at most 0x80, they stand in the order of the element list (size ascending, inside a size
reference count descending, ties in the order in which the counts were reached); above that they are sorted by
count * 1000 / size, descending, with the compiler's own quicksort.  An object therefore ends where the next one begins (less
the alignment of that one), and the order of the offsets says which cells cannot be objects of their own.

  rcframe.py show ADDR ..       cells of the local area with counts, and the partitions that fit
"""
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcstack  # noqa: E402

LIMIT = 0x80


class Cell:
    """one offset of the local area: used bytes, references, position of the last one, address taken, read, written, and the
    number of the object whose parts are written one by one and read as a whole"""
    __slots__ = ("off", "w", "n", "at", "esc", "rd", "wr", "mix")

    def __init__(self, off):
        self.off, self.w, self.n, self.at, self.esc, self.rd, self.wr, self.mix = off, 0, 0, 0, False, 0, 0, 0

    def __repr__(self):
        return "%d:%d x%d%s%s%s" % (self.off, self.w, self.n, "&" * self.esc, "r" * bool(self.rd), "w" * bool(self.wr))


def cells(L):
    """(offset of the area's lowest byte, its size, cells with offsets relative to it); references are counted the way
    AddStackElement does: blocks in list order, source operands before destinations"""
    call = [L.fn.rsp[k] + 0x20 for k in L.args if L.ins[k].mn == "call" and L.fn.rsp.get(k) is not None]
    floor = max(call + [loc[1] + 8 for A in L.args.values() for loc, _t in A if isinstance(loc, tuple)] + [-L.fn.frame])
    floor += -(floor + 8) % 16 if (floor + 8) % 16 else 0      # rsp is a multiple of 16 behind the prologue
    C, n = {}, 0
    for b in sorted(L.fn.blocks, key=lambda b: b.start):
        for k in range(b.start, b.end):
            x = L.ins[k]
            for i in range(len(x.ops) - 1, -1, -1):
                o = x.ops[i]
                if o.k != "m":
                    continue
                off = L.soff(o, k)
                if off is None and o.index and L.fr.get(k) is not None:
                    st = L.fr[k]
                    off = L.fn.rsp.get(k) if o.base == "rsp" else st.get(o.base, st.get(o.index))
                    off = None if off is None else off + (o.disp or 0)
                if off is None or off in L.saves or not floor <= off < 0:
                    continue
                n += 1
                c = C.setdefault(off, Cell(off - floor))
                if x.mn == "lea" or o.index:
                    c.esc = True
                else:
                    c.w = max(c.w, o.w // 8)
                    r = i > 0 or not x.mn.startswith(("mov", "set"))
                    c.rd += r
                    c.wr += i == 0 and not x.mn.startswith(("cmp", "test", "ucomi", "comi", "call", "jmp", "push", "div", "idiv", "mul"))
                c.n += 1
                c.at = n
    for o, z in getattr(L, "odds", {}).items():                # set in parts and read whole: these cells are one object
        for off, c in C.items():
            if o <= off < o + z:
                c.mix = o - floor + 1
    s = [o for o in L.saves | L.fn.wall if floor < o < 0]
    top = (min(s) if s else 0) - floor
    A = [C[o] for o in sorted(C)]
    end = max([c.off + max(c.w, 1) for c in A] + [0])
    return floor, top // 16 * 16 if top // 16 * 16 >= end else top, A   # the local area is a multiple of 16 bytes


def lay(O):
    """offsets the compiler gives to objects [(size, align, count, position)] -> list of offsets in the order given"""
    E = sorted(range(len(O)), key=lambda i: (O[i][0], -O[i][2], O[i][3]))
    if sum(-(-O[i][0] // 16) * 16 for i in E) > LIMIT:
        cols = [{"size": O[i][0], "count": O[i][2], "gs": 0, "i": i} for i in E]
        rcstack.qsort(cols, 0, len(cols) - 1, 1)
        E = [c["i"] for c in cols]
    at, out = 0, [0] * len(O)
    for i in E:
        z, a = O[i][:2]
        at = -(-at // a) * a
        out[i] = at
        at += -(-z // a) * a
    return out


# -log2 of how often a cell begins an object of its own / belongs to the object in front of it, counted on the true sources of
# 70 functions, by (kind of cell, the object in front holds an address that is taken)
NEW = {("&", 1): 0.5, ("&", 0): 0.5, ("ro", 1): 7.0, ("ro", 0): 5.0, ("wo", 1): 6.2, ("wo", 0): 3.2, ("rw", 1): 3.8, ("rw", 0): 0.1}
SAME = {("&", 1): 1.9, ("&", 0): 1.9, ("ro", 1): 0.0, ("ro", 0): 0.1, ("wo", 1): 0.0, ("wo", 0): 0.2, ("rw", 1): 0.1, ("rw", 0): 3.7}


def kind(c):
    return "&" if c.esc else "rw" if c.rd and c.wr else "ro" if c.rd else "wo"


def fit(area, C, said=None, keep=300, best=12):
    """partitions of the cells into objects that StackPack would have laid out like the game: [(cost, [(first cell, number of
    cells, offset, size, alignment)])], cheapest first.  said = {offset: size known from a prototype}.  The reference counts
    seen in the final code are those of frame time only as long as no later pass changes them, so they weigh, sizes decide."""
    said = said or {}
    n = len(C)
    if not n:
        return []
    out = []
    for dense in (False, True):
        S = {0: [(0.0, None, 0, (), 0, False)]}                # next cell -> (cost, last (size, count, at), sum, objects, end, escaped)
        for i in range(n):
            P = S.pop(i, [])
            if not P:
                continue
            P.sort(key=lambda p: p[0])
            P = P[:keep]
            f = C[i].off
            ext, esc, cnt, at, w = 0, False, 0, 0, 0.0        # ext: first byte behind the bytes used
            for j in range(i, n):
                c = C[j]
                if j > i:
                    w += SAME[kind(c), int(esc)]
                ext = max(ext, c.off + max(c.w, 1))
                esc |= c.esc
                cnt += c.n
                at = max(at, c.at)
                top = area if j == n - 1 else C[j + 1].off
                if ext > top or c.mix and j < n - 1 and C[j + 1].mix == c.mix:
                    continue                                  # overlaps the next cell, or belongs together with it
                wide = min(max([1] + [C[k].w for k in range(i, j + 1)]), 16)
                for p in P:
                    ws = w + (NEW[kind(C[i]), int(p[5])] if i else 0.0)
                    q = p[1]
                    for a in (1, 2, 4, 8, 16):
                        s = -(-p[4] // a) * a                 # where the next free place with this alignment is
                        if a < wide or s > f or s < f and (i == j and not esc and s + ext - f > f):
                            continue
                        below = 0.0 if s == f or not i else 3.0   # its first bytes are never touched
                        if s == f and p[4] < f and a > 1 and -(-p[4] // (a // 2)) * (a // 2) == s and a // 2 >= wide:
                            below += 0.1                      # more alignment than needed
                        g = top - s
                        if i == j and not esc and s == f and not c.mix:     # a plain variable: exactly its width
                            Z = {ext - s: 0.0}
                        else:
                            Z = {}
                            for z in (g, -(-(ext - s) // 16) * 16, -(-(ext - s) // 8) * 8, -(-(ext - s) // 4) * 4, ext - s, g - 4, g - 8, g - 12):
                                if ext - s <= z <= g and g - z < 16 and z not in Z:
                                    Z[z] = 0.0 if z == g else 0.3
                        for z, wz in Z.items():
                            end = s + -(-z // a) * a
                            if end > top:
                                continue
                            c1 = ws + wz + below + (2.0 if s in said and said[s] != z else 0)
                            if q is not None:
                                if dense:
                                    d0, d = q[1] * 1000 // q[0], cnt * 1000 // z
                                    if d0 < d:
                                        if d0 * 2 < d and q[1] + 2 < cnt:
                                            continue
                                        c1 += 3.0
                                elif q[0] > z:
                                    continue
                                elif q[0] == z and (q[1] < cnt or q[1] == cnt and q[2] > at):
                                    c1 += min(2.0 + (cnt - q[1]), 6.0)
                            t = p[2] + -(-z // 16) * 16
                            if not dense and t > LIMIT:
                                continue
                            S.setdefault(j + 1, []).append((p[0] + c1, (z, cnt, at), t, p[3] + ((i, j - i + 1, s, z, a),), end, esc))
        out += [(p[0], list(p[3])) for p in S.get(n, []) if dense == (p[2] > LIMIT)]
    out.sort(key=lambda x: (x[0], len(x[1])))
    res, seen = [], set()
    for c, O in out:
        k = tuple(o[:2] for o in O)
        if k not in seen:
            seen.add(k)
            res.append((c, O))
            if len(res) >= best:
                break
    return res


def main(argv):
    import rclow
    for a in argv[1:]:
        L = rclow.Lift(a, {})
        f, z, C = cells(L)
        print("==", a, "area", z, " ".join(map(repr, C)))
        said = {e - f: s for e, s in L.said.items() if e < 0}
        for c, O in fit(z, C, said)[:4]:
            print("  %.1f" % c, " ".join("[%d:%d %s]" % (o[2], o[3], "+".join(str(C[k].off) for k in range(o[0], o[0] + o[1]))) for o in O))


if __name__ == "__main__":
    main(sys.argv[1:]) if sys.argv[1:2] == ["show"] else print(__doc__)
