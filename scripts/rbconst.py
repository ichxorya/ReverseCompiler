"""rbconst.py : for the output lines of rbtest.py (stdin): does a constant reach the shared `movzx eax, r8` on one of the ways into it?"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import re
import sys

import rclow

UNK = "?"


def onway(L, p, q, r, seen):
    """value of the byte in register r on the way from block p to block q: a constant or '?'"""
    b = L.B0[p]
    if (p, q) in seen:
        return None
    seen.add((p, q))
    E = L.ins[b.start:b.end]
    if b.term == "jcc" and len(E) > 1:
        t, j = E[-2], E[-1]
        eq = {"je": b.succ[0], "jne": b.succ[-1]}.get(j.mn)
        if eq == q and b.succ[0] != b.succ[-1] and t.ops and t.ops[0].k == "r" and t.ops[0].reg == r and t.ops[0].w == 8:
            if t.mn == "test" and t.ops[1].k == "r" and t.ops[1].reg == r:
                return 0
            if t.mn == "cmp" and t.ops[1].k == "i":
                return t.ops[1].val & 255
    for k in range(b.end - 1, b.start - 1, -1):
        x = L.ins[k]
        if r in L.written(x):
            if x.mn == "xor" and x.ops[1].k == "r" and x.ops[1].reg == x.ops[0].reg:
                return 0
            if x.mn == "mov" and x.ops[1].k == "i":
                return x.ops[1].val & 255
            return UNK
    if not b.pred:
        return UNK
    V = {onway(L, i, p, r, seen) for i in b.pred} - {None}
    return V.pop() if len(V) == 1 else UNK if V else None


def ways(L):
    out = []
    for b in L.fn.blocks:
        if L.ins[b.end - 1].mn != "ret":
            continue
        k = next((k for k in range(b.end - 1, b.start - 1, -1) if L.ins[k].mn == "movzx" and L.ins[k].ops[0].reg == "rax"), None)
        if k is None:
            out.append("other")
            continue
        r = L.ins[k].ops[1].reg
        n = sum(x.mn not in ("pop", "ret") and not (x.mn == "add" and x.ops[0].reg == "rsp") and
                not (x.mn.startswith("mov") and x.ops[1].k == "m" and x.ops[1].base in ("rsp", "r11")) for x in L.ins[b.start:b.end])
        own = any(r in L.written(L.ins[q]) for q in range(b.start, k))
        out.append((n, "own" if own else [onway(L, p, b.idx, r, set()) for p in b.pred]))
    return out


if __name__ == "__main__":
    for l in sys.stdin:
        m = re.search(r"^ *(-?\d) .* (0x14\w+) ", l)
        if m:
            L = rclow.Lift(m[2], {"rb": "0"})
            W = ways(L)
            c = any(w != "other" and w[1] != "own" and len(w[1]) > 1 and any(v != UNK and v is not None for v in w[1]) for w in W)
            print("%2s %s const %d %s  %s" % (m[1], m[2], c, W, l.split("rows")[1].strip()))
