"""rcsub: pointers to a part of an object that the code shows only by a register which is saved in vain.

The allocator gives a callee-saved register to every value that lives across a call.  A value it can compute again at each use
(`NColCanRecalc` 1009ae10: one register plus a constant, a global's address, a constant) is then written out at its uses, its
definition goes away - and the register stays in the list of registers the prologue saves.  Recorded with rcncol.py: in
`v = this + 8; f(v); g(v + 16);` the value v gets rbx, the code holds `lea rcx, [rdi + 8]` and `lea rcx, [rdi + 0x18]`, and rbx is
saved and restored without ever being named.

So a register that is saved and never named = a value `pointer + C` that lives across a call.  In the source this is the `this` of an
inlined member function of a sub-object (constructor, destructor, Clear, a lock guard) or an address that is written twice.  The bytes
do not say which address; the candidates are the runs of accesses to one pointer at offsets >= C with a call inside the run.

    unused(addr)          the game's registers that are saved and never named
    spans(s)              [(pointer, first offset, last offset, first line, last line)], short runs first
    routed(s, z)          the text with the accesses of one run going through a variable of their own
"""
import collections
import os
import re
import sys
from pathlib import Path


SAVED = ("rbx", "rbp", "rsi", "rdi", "r12", "r13", "r14", "r15")
_F = {}
for _q, _n in (("ax", "a"), ("bx", "b"), ("cx", "c"), ("dx", "d")):
    for _r in ("r" + _q, "e" + _q, _q, _n + "l", _n + "h"):
        _F[_r] = "r" + _q
for _q in ("si", "di", "bp", "sp"):
    for _r in ("r" + _q, "e" + _q, _q, _q + "l"):
        _F[_r] = "r" + _q
for _i in range(8, 16):
    for _s in ("", "d", "w", "b"):
        _F["r%d%s" % (_i, _s)] = "r%d" % _i
REG = re.compile(r"\b(?:%s)\b" % "|".join(sorted(_F, key=len, reverse=True)))
SAVE = re.compile(r"^qword ptr \[r(?:sp|ax|11)(?: \+ \w+)?\], (\w+)$")
BACK = re.compile(r"^(\w+), qword ptr \[r(?:sp|11)(?: \+ \w+)?\]$")
ACC = re.compile(r"\(\(s8\)([av]\d+) \+ (\d+)i64\)|\(s8\)([av]\d+) \+ (\d+)i64")
CALL = re.compile(r"\bFUN_[0-9a-f]+\)?\(|->v\(|\(\*\)\(|\brt_fn\(|\b(?:mem|str|wcs)[a-z]+\(")


def named(I):
    """(registers saved at the front, registers restored, registers named otherwise) of [(mnemonic, operands)]"""
    sv, rs, us = [], set(), set()
    for m, o in I:
        if m == "push" and o in SAVED and o not in sv and o not in us:
            sv.append(o)
            continue
        q = SAVE.match(o) if m == "mov" else None
        if q and q.group(1) in SAVED and q.group(1) not in sv and q.group(1) not in us:
            sv.append(q.group(1))
            continue
        if m == "pop" and o in SAVED:
            rs.add(o)
            continue
        q = BACK.match(o) if m == "mov" else None
        if q and q.group(1) in sv and q.group(1) not in us:
            rs.add(q.group(1))
            continue
        us.update(_F[k] for k in REG.findall(o))
    return sv, rs, us


def idle(I):
    sv, rs, us = named(I)
    return [r for r in sv if r in rs and r not in us]


def unused(addr):
    """callee-saved registers the game's function saves, restores and never names"""
    import rcfn
    import rctruth
    try:
        F = rcfn.Fn(int(addr, 16), rctruth.size_of(addr))
    except Exception:
        return []
    return idle([(x.text.partition(" ")[0], x.text.partition(" ")[2]) for x in F.ins])


def loops(s):
    """[(first line, last line)] of the loops"""
    out, st = [], []
    for i, ln in enumerate(s.body):
        if ln.startswith("}") and st:
            j = st.pop()
            if s.body[j] == "do {" or re.match(r"(?:while|for) \(", s.body[j]):
                out.append((j, i))
        if ln.endswith("{"):
            st.append(i)
    return out


def spans(s):
    A = [(i, m.group(1) or m.group(3), int(m.group(2) or m.group(4))) for i, ln in enumerate(s.body) for m in ACC.finditer(ln)]
    calls = [i for i, ln in enumerate(s.body) if CALL.search(ln)]
    sets = collections.Counter(m.group(1) for ln in s.body for m in [re.match(r"([av]\d+) = ", ln)] if m)
    R = loops(s)

    def across(i, j):
        if any(i <= k < j for k in calls):
            return True
        return any(a <= j <= b and not a <= i <= b and any(a <= k <= b for k in calls) for a, b in R)
    out = {}
    for p, (i, v, c) in enumerate(A):
        if sets[v] > (v[0] == "v"):
            continue                                          # the pointer changes: no one address
        up = c
        for (j, w, d) in A[p + 1:]:
            if w != v:
                continue
            if d < c:
                break
            up = max(up, d)
            if j > i and across(i, j):
                out.setdefault((v, c, up, i, j), len(out))
    return sorted(out, key=lambda z: (z[4] - z[3], out[z]))


def routed(s, z, top=False):
    """the accesses of pointer v at offsets c..u in the lines i..j go through a variable that is set in front of them; top: where v
    has its value, the object pointer of an expanded member function whose other arguments were computed behind it"""
    import rcread
    v, c, u, i, j = z
    o = s.copy()
    w = o.new()

    def rep(m):
        d = int(m.group(2) or m.group(4))
        if (m.group(1) or m.group(3)) != v or not c <= d <= u:
            return m.group(0)
        x = "(s8)%s + %di64" % (w, d - c) if d > c else "(s8)%s" % w
        return "(%s)" % x if m.group(1) else x
    use = {n for n in range(i, j + 1) if ACC.sub(rep, s.body[n]) != s.body[n]}
    if len(use) < 2:
        return None
    k, at, st = rcread.block(s, use), i, 0
    for n in range(i - 1, k, -1):                             # the variable is set in the block that holds all of them
        if s.body[n].startswith("}"):
            st += 1
        if rcread.opens(s.body[n]):
            st -= 1
        if st < 0:
            at, st = n, 0
    while at > 0 and not (rcread.simple(s.body[at - 1]) or rcread.opens(s.body[at - 1])):
        at -= 1
    if top:
        D = [n for n in range(at) if s.body[n].startswith(v + " = ")]
        e = D[-1] + 1 if D else 0
        if v[0] == "v" and not D or e >= at or not any(CALL.search(x) for x in s.body[e:at]):
            return None
        at = e
    for n in use:
        o.body[n] = ACC.sub(rep, o.body[n])
    o.body.insert(at, "%s = (P)((s8)%s + %di64);" % (w, v, c))
    o.decl.append("P %s;" % w)
    return o


TOP = os.environ.get("RC_SUBTOP", "1") != "0"


def label(z):
    return "part %s+%d..%d in %d..%d" % z


def candidates(s, cap=90):
    """[(label, text)] : one run through its own variable, or all accesses of the function at these offsets"""
    import rcread
    out, seen = [], {s.text()}
    for z in spans(s):
        for how, o in (("", routed(s, z)), ("all ", rcread.based(z[0], z[1], z[2] - z[1] + 1)(s)), ("top ", routed(s, z, True) if TOP else None)):
            t = o.text() if o is not None else None
            if t and t not in seen:
                seen.add(t)
                out.append((how + label(z), t))
        if len(out) >= cap:
            break
    return out


def tried(text, addr, flags, size=None, rounds=2, width=6):
    """candidates of one text, then pairs built on the best of them -> [(rows, registers saved in vain, label, text)] best first"""
    import rcbatch
    import rcread
    import rctruth
    size = size or rctruth.size_of(addr)
    va, want = int(addr, 16), len(unused(addr))
    best, base = {}, [("", text)]
    for n in range(rounds):
        new = {}
        for k0, t0 in base:
            for k, t in candidates(rcread.Src(t0)):
                if t not in best and t != text:
                    new.setdefault(t, (k0 + " + " if k0 else "") + k)
        if not new:
            break
        res = rcbatch.run([(t, t, va, size) for t in new], list(flags))
        for t, k in new.items():
            r = res[t]
            if r.get("rows") is None:
                continue
            best[t] = (r["rows"], len(idle([(x.mn, str(x.ops)) for x in r["O"]])), k, t)
        top = sorted(best.values(), key=lambda x: (x[0], abs(x[1] - want), len(x[3])))
        if not top or top[0][0] == 0 or want < 2:
            break
        base = [(x[2], x[3]) for x in top[:width]]
    return sorted(best.values(), key=lambda x: (x[0], abs(x[1] - want), len(x[3])))


def main(argv):
    import rcbatch
    import rcread
    import rctruth
    for a in argv:
        t, f = rcread.start(a), list(rcread.L0_flags(a)[0])
        r = rcbatch.run([("t", t, int(a, 16), rctruth.size_of(a))], f)["t"]
        R = tried(t, a, f)
        print(a, "never named:", " ".join(unused(a)) or "-", "| %d texts | as it is %s |" % (len(R), r.get("rows")),
              "; ".join("%d (%d idle) %s" % x[:3] for x in R[:4]))


if __name__ == "__main__":
    main(sys.argv[1:])
