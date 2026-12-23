"""rcsched.py: statement exchanges called for by the scheduler's order (inverts the tie rule and the static priority of
SchComputeStaticPriority 100e65c0 / SchAddToReadyList 100e5ea0: among nodes of one priority the earlier position wins).

The game's instruction list is paired with ours (rcord.pair). Where the game has a in front of b and we have b in front
of a, and both can be in either order, the statement of a has to stand in front of the statement of b. Only these
exchanges are proposed, over any distance the data flow permits (rcmem.clash)."""
import re
import rcmem
import rccmp
import rcord
from rcread import runs, simple


def moved(i, j):
    """line i to the place of line j, over everything between them"""
    def f(s):
        B = s.body
        if not (0 <= i < len(B) and 0 <= j < len(B)) or i == j:
            return None
        lo, hi = min(i, j), max(i, j)
        if not all(simple(x) for x in B[lo:hi + 1]):
            return None
        ctx = rcmem.of(s)
        o = s.copy()
        d = 1 if j > i else -1
        k = i
        while k != j:
            if rcmem.clash(o.body[k], o.body[k + d], ctx):
                return None
            o.body[k], o.body[k + d] = o.body[k + d], o.body[k]
            k += d
        return o
    return f


MEM = re.compile(r"(byte|word|dword|qword|xmmword) ptr \[(\w+)(?: \+ [a-z]\w*(?:\*\d)?)?(?: \+ (0x[0-9a-f]+|\d+))?\]")
SIZE = {"byte": "1", "word": "2", "dword": "4", "qword": "8", "xmmword": "8"}
ACC = re.compile(r"\*\((?:volatile )?(\w+)\*\)(?:\(s8\)[av]\d+|\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*?(?: \+ (\d+)i64)?\))")
NB = {"P": "8", "__m128": "8"}


def places(s):
    """(store?, size, offset) -> body lines, in text order"""
    P = {}
    for i, ln in enumerate(s.body):
        eq = ln.find(" = ")
        for m in ACC.finditer(ln):
            T = m.group(1)
            z = NB.get(T) or re.sub(r"\D", "", T)
            st = m.start() == 0 and eq > 0
            P.setdefault((st, z, int(m.group(2) or 0)), []).append(i)
    return P


def lined(s, O):
    """instruction index -> body line. The listing's line numbers do not do: the line records of a block stand between the
    instructions by position, and the scheduler moves the instructions over them (14227c720: the store of line 5 is
    printed below line 7). The memory operand's offset, size and direction name the statement instead."""
    P, n, out = places(s), {}, {}
    for k, x in enumerate(O):
        t = rcord.txt(x)
        m = MEM.search(t)
        if not m or m.group(2) in ("rsp", "rip"):
            continue
        st = t.split("[")[0].count(",") == 0 and not t.startswith(("cmp", "test"))
        q = (st, SIZE[m.group(1)], int(m.group(3) or "0", 0))
        L = P.get(q)
        if L:
            i = n.get(q, 0)
            n[q] = i + 1
            if i < len(L):
                out[k] = L[i]
    return out


def wants(s, r):
    """[(line of a, line of b)]: the game has a before b, we have b before a"""
    G = [x for x in r["G"] if not rcord.txt(x).startswith("nop")]
    O = [x for x in r["O"] if not rcord.txt(x).startswith("nop")]
    M = rcord.pair(G, O)
    base = len("\n".join(s.head).split("\n")) + 1 + len(s.decl) + 1
    out = []
    # first by the memory operand (sure), then by the listing's line (a hint only)
    for at in (lined(s, O), {i: x.line - base for i, x in enumerate(O) if x.line and x.line >= base}):
        out += turned(M, at)
    return list(dict.fromkeys(out))


def turned(M, at):
    """pairs of lines whose instructions stand the other way round in the game"""
    out = []
    I = [x for x in sorted(M) if M[x] in at]
    for x, y in zip(I, I[1:]):
        if M[x] > M[y]:
            if at[M[x]] != at[M[y]]:
                out.append((at[M[x]], at[M[y]]))
            for z in I:                                  # the first one the late one was passed by
                if z < x and M[z] > M[y] and at[M[z]] != at[M[y]]:
                    out.append((at[M[z]], at[M[y]]))
                    break
    return out


PLACE = re.compile(r"^\*\((\w+)\*\)(\(s8\)[av]\d+|\(\(s8\)[av]\d+ \+ \d+i64\)|\w+) = (.*)$")


def chained(L):
    """the stores of these lines keep their order: volatile operands are never proved apart (DagChkMemrefDefs 100e1450)"""
    def f(s):
        o = s.copy()
        n = 0
        for i in L:
            m = PLACE.match(o.body[i]) if 0 <= i < len(o.body) else None
            if m:
                o.body[i] = "*(volatile %s*)%s = %s" % m.groups()
                n += 1
        return o if n else None
    return f


CAST = re.compile(r"\((?:[suf]\d|P)\)")
WORD = re.compile(r"[\w.]+(?:\[[^\]]*\])?")
FLAT = re.compile(r"^\(\(s8\)([av]\d+) \+ (\d+)i64\)$")


def accesses(s):
    """[(line, start, end, store?, size, offset, variable or None)] of the addresses behind `*(T*)`"""
    out = []
    for i, ln in enumerate(s.body):
        for m in re.finditer(r"\*\((?:volatile )?(\w+)\*\)", ln):
            a = p = m.end()
            while CAST.match(ln, p):
                p = CAST.match(ln, p).end()
            if p < len(ln) and ln[p] == "(":
                n = 0
                for q in range(p, len(ln)):
                    n += (ln[q] == "(") - (ln[q] == ")")
                    if n == 0:
                        break
                p = q + 1
            else:
                w = WORD.match(ln, p)
                p = w.end() if w else p
            x = ln[a:p]
            c = re.search(r" \+ (\d+)i64\)$", x)
            f = FLAT.match(x)
            T = m.group(1)
            out.append((i, a, p, m.start() == 0 and ln[p:p + 3] == " = ", NB.get(T) or re.sub(r"\D", "", T), int(c.group(1)) if c else 0,
                        f.group(1) if f else None))
    return out


def met(s, L):
    """instruction index of the list L -> access (index into accesses(s)): the n-th memory operand with this direction, size and
    offset is the n-th access with them"""
    A, P, n, out = accesses(s), {}, {}, {}
    for j, (_i, _a, _b, st, z, c, _v) in enumerate(A):
        P.setdefault((st, z, c), []).append(j)
    for k, x in enumerate(L):
        t = rcord.txt(x)
        m = MEM.search(t)
        if not m or m.group(2) in ("rsp", "rip"):
            continue
        q = (t.split("[")[0].count(",") == 0 and not t.startswith(("cmp", "test")), SIZE[m.group(1)], int(m.group(3) or "0", 0))
        J = P.get(q)
        if J:
            i = n.get(q, 0)
            n[q] = i + 1
            if i < len(J):
                out[k] = J[i]
    return A, out


def passed(s, r):
    """[(access x, access y)]: the text and the game have x in front of y, the compiler let y pass"""
    G = [x for x in r["G"] if not rcord.txt(x).startswith("nop")]
    O = [x for x in r["O"] if not rcord.txt(x).startswith("nop")]
    M = rcord.pair(G, O)
    A, at = met(s, O)
    I = [g for g in sorted(M) if M[g] in at]
    out = []
    for p, x in enumerate(I):
        for y in I[p + 1:p + 13]:
            if M[x] > M[y] and at[M[x]] < at[M[y]]:
                out.append((at[M[x]], at[M[y]]))
    return A, list(dict.fromkeys(out))


def held(j):
    """the address of access j has a named pointer of its own: GetShapeAndOffset 10055b00 stops at a named variable, the access gets a
    base number of its own and keeps its place among the others (rc_passes 37)"""
    def f(s):
        A = accesses(s)
        if j >= len(A) or A[j][5] == 0 and "+" not in s.body[A[j][0]][A[j][1]:A[j][2]]:
            return None                                       # a plain copy is replaced before MapPointsAtSets
        i, a, b = A[j][:3]
        o = s.copy()
        x = s.body[i][a:b]
        w = o.new()
        o.decl.append("P %s;" % w)
        o.body[i] = s.body[i].replace(x, "(s8)" + w)
        o.body.insert(i, "%s = (P)%s;" % (w, x))
        return o
    return f


def heldrun(j, n=64):
    """the accesses of neighbouring statements to one object go through one named pointer to it (a member's constructor or copy)"""
    def f(s):
        A = accesses(s)
        if j >= len(A) or A[j][6] is None:
            return None
        i, v = A[j][0], A[j][6]
        L = {}
        for t in A:
            if t[6] == v and abs(t[5] - A[j][5]) < n and t[3] == A[j][3]:
                L.setdefault(t[0], []).append(t[5])
        lo = hi = i
        while lo - 1 in L and simple(s.body[lo - 1]):
            lo -= 1
        while hi + 1 in L and simple(s.body[hi + 1]):
            hi += 1
        c = min(x for q in range(lo, hi + 1) for x in L[q])
        if lo == hi or any(s.body[q].startswith(v + " = ") for q in range(lo, hi + 1)):
            return None
        o = s.copy()
        w = o.new()
        o.decl.append("P %s;" % w)

        def rep(m):
            x = int(m.group(1))
            return m.group(0) if not c <= x < c + n else "((s8)%s + %di64)" % (w, x - c) if x > c else "(s8)" + w
        for q in range(lo, hi + 1):
            o.body[q] = re.sub(r"\(\(s8\)%s \+ (\d+)i64\)" % v, rep, o.body[q])
        o.body.insert(lo, "%s = (P)((s8)%s + %di64);" % (w, v, c))
        return o
    return f


def every(F):
    def f(s):
        o, n = s, 0
        for g in F:
            q = g(o)
            if q is not None:
                o, n = q, n + 1
        return o if n > 1 else None
    return f


HELD = re.compile(r"^(v\d+) = \(P\)\(\(s8\)([av]\d+) \+ (-?\d+)i64\);$")


def freed(v, one=None):
    """v holds `p + C`: the accesses through v (or only the one-th of them) are written through p, v stays for its other uses.  The
    base number is p's again and the scheduler may exchange them with p's other accesses"""
    def f(s):
        D = [i for i, ln in enumerate(s.body) if ln.startswith(v + " = ")]
        m = HELD.match(s.body[D[0]]) if len(D) == 1 else None
        if not m:
            return None
        p, c = m.group(2), int(m.group(3))
        if any(ln.startswith(p + " = ") for ln in s.body[D[0] + 1:]):
            return None
        rx = re.compile(r"\(\(s8\)%s \+ (\d+)i64\)|(?:\(s8\))?\b%s\b" % (v, v))
        o, n = s.copy(), 0
        for i, x, y, *_ in sorted(accesses(s), key=lambda t: (-t[0], -t[1])):
            q = s.body[i][x:y]
            g = rx.fullmatch(q)
            if g is None:
                continue
            n += 1
            if one is None or n == one:
                w = c + int(g.group(1) or 0)
                b = o.body[i]
                o.body[i] = b[:x] + ("((s8)%s + %di64)" % (p, w) if w else "(s8)" + p) + b[y:]
        if o.text() == s.text():
            return None
        if not any(re.search(r"\b%s\b" % v, ln) for i, ln in enumerate(o.body) if i != D[0]):
            del o.body[D[0]]
            o.decl = [d for d in o.decl if not re.search(r"\b%s\b" % v, d)]
        return o
    return f


def locks(s, r, most=10):
    """named pointers for the accesses the compiler let pass although the game kept them"""
    A, W = passed(s, r)
    M, n = [], {}
    for v in dict.fromkeys(m.group(1) for ln in s.body for m in [HELD.match(ln)] if m):
        M.append(("lock", "accesses through %s without it" % v, freed(v)))
    if not W:
        return M
    for x, y in W:
        n[x] = n.get(x, 0) + 1
        n[y] = n.get(y, 0) + 1
    J = sorted(n, key=lambda j: (-n[j], j))[:most]
    for j in J:
        nm = "%s of line %d" % (s.body[A[j][0]][A[j][1]:A[j][2]], A[j][0])
        M.append(("lock", "pointer to " + nm, held(j)))
        M.append(("lock", "pointer to the object around " + nm, heldrun(j)))
        M.append(("lock", "pointer to the 16 bytes around " + nm, heldrun(j, 16)))
    for T, nm in ((sorted({x for x, _ in W}, reverse=True), "earlier"), (sorted({y for _, y in W}, reverse=True), "later")):
        M.append(("lock", "pointers to all %s ones" % nm, every([held(j) for j in T])))
    return M


def alternatives(s, r, most=8):
    M = locks(s, r)
    W = wants(s, r)
    over = [(a, b) for a, b in W if a < b]               # the text has the game's order, the scheduler let b overtake a
    if over:
        A = sorted({x for p in over for x in p})
        M.append(("sched", "chain %s" % A, chained(A)))
        lo, hi = A[0], A[-1]
        M.append(("sched", "chain %d..%d" % (lo, hi), chained(range(lo, hi + 1))))
        for lo, hi in runs(s):
            if lo <= A[0] < hi:
                M.append(("sched", "chain run %d" % lo, chained(range(lo, hi))))
    for a, b in W[:most]:
        if a > b:                                        # a stands behind b: a up, or b down
            M.append(("sched", "line %d in front of %d" % (a, b), moved(a, b)))
            M.append(("sched", "line %d behind %d" % (b, a), moved(b, a)))
    return M


def settle(s, va, size, flags, rounds=6, r=None, A=None):
    """changes of the order as long as they help -> (rows, Src, compiles); A = the producer of the changes (alternatives, locks)"""
    import rcbatch, rcread
    A = A or alternatives
    n = 0
    if r is None:
        r = rcbatch.run([(0, s.text(), va, size)], list(flags))[0]
        n = 1
    if not r.get("ok"):
        return None, s, n
    d0 = rcread.dist(r)
    seen = {s.text()}
    for _ in range(rounds):
        if d0 == 0:
            break
        C, F = [], []
        for _k, nm, f in A(s, r):
            o = f(s)
            if o is not None and o.text() not in seen:
                seen.add(o.text())
                o.log = s.log + [nm]
                C.append(o)
                F.append((nm, f))
        if not C:
            break
        R = rcbatch.run([(i, o.text(), va, size) for i, o in enumerate(C)], flags)
        n += len(C)
        D = sorted((rcread.dist(R[i]), i) for i in R)
        up = [i for d, i in D if d < d0]
        if not up:
            break
        d, i = D[0]
        if d and len(up) > 1:                                 # what helps on its own together
            J, o, k = [], s, 0
            for x in up[:8]:
                q = F[x][1](o)
                if q is not None:
                    q.log = o.log + [F[x][0]]
                    o, k = q, k + 1
                    if k > 1 and o.text() not in seen:
                        seen.add(o.text())
                        J.append(o)
            if J:
                Q = rcbatch.run([(i, o.text(), va, size) for i, o in enumerate(J)], flags)
                n += len(J)
                e, x = min((rcread.dist(Q[x]), x) for x in Q)
                if e < d:
                    d0, s, r = e, J[x], Q[x]
                    continue
        d0, s, r = d, C[i], R[i]
    return d0, s, n
