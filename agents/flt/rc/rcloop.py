"""rcloop: the optimizer's loop phase undone, and a probe table that asks the compiler what this phase does.

What the phase does to a counted loop `for (T i = A; i < N; i += D) .. base + i * S ..` (compiler routines in brackets):
  - the test is copied in front of the loop: if (A < N) do { .. } while (..)                      [LgZtripTest1]
  - an address that is linear in i becomes a variable of its own: p = base + A * S + K in front of the loop,
    p += S at its end, uses `p + d`                          [LoptFindCandidates, LoptStrengthReduce, LoptInsertIVUpdates]
  - i is replaced by a count that runs down to 0 when nothing but its own step and the test reads it:
    c = N - A, --c, `c > 0` unsigned                                       [LoptCalcLoopCount, LoptCountedLoop]
  - what does not change inside the loop is computed once in front of it           [GoptInvariantCodeMotion]
`counted` turns the result back into the loop with an index; the reader offers it as an alternative (rcalt).

  python rc/rcloop.py run [part of a name ..]      probe table: printed optimizer list compiled again, straight and undone
  python rc/rcloop.py show NAME                     source, code, printed list, undone text, their codes
"""
import difflib
import re
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcalt  # noqa: E402
import rcmem  # noqa: E402

V = r"[av]\d+"
NUM = r"-?\d+(?:u|i64|ui64)?"
SETS = r"(?<![\w.)])%s = (?!=)"                                        # an assignment, not a store through the variable
CASTS = re.compile(r"\((?:[suf]\d|PC?)\)")
WIDE = {"s4": "(s8)%s", "u4": "(s8)(u8)%s", "s8": "%s", "u8": "(s8)%s"}
ONE = {"s4": "1", "u4": "1u", "s8": "1i64", "u8": "1ui64"}
ZERO = ("0", "0i64", "0u", "0ui64")
NIL = {"s4": "0", "u4": "0u", "s8": "0i64", "u8": "0ui64"}


def num(x):
    return int(re.match(r"-?\d+", x).group())


def plain(e):
    """an expression without casts and without brackets around a single operand"""
    e = CASTS.sub("", e)
    while True:
        n = re.sub(r"(?<![\w*])\((%s|%s)\)" % (V, NUM), r"\1", e)
        if e.startswith("(") and rcalt.match(e, 0) == len(e) - 1:
            n = e[1:-1]
        if n == e:
            return e
        e = n


def step(ln):
    """(variable, step) of a statement `v = v + C`"""
    m = rcalt.DEF.match(ln)
    if not m or m.group(1)[0] != "v":
        return None
    x = re.match(r"^(v\d+) ([+-]) (%s)$" % NUM, plain(m.group(2)))
    if not x or x.group(1) != m.group(1):
        return None
    return m.group(1), num(x.group(3)) * (1 if x.group(2) == "+" else -1)


def typeof(s, e):
    m = re.match(r"^\(([suf]\d|P)\)", e)
    if m:
        return m.group(1)
    m = re.match(r"^\*\((?:volatile )?([suf]\d)\*\)", e)
    if m:
        return m.group(1)
    if re.match(r"^%s$" % V, e):
        return s.formals().get(e) if e[0] == "a" else s.type(e)[0]
    m = re.match(r"^\((.*)\)$", e)
    return typeof(s, m.group(1)) if m else None


class Lin:
    """sum of atoms with constant factors: {key: [factor, text]}, constant.  key = the atom without casts"""

    def __init__(self, at=None, c=0):
        self.at, self.c = at or {}, c

    def add(self, o, k=1):
        at = {x: list(y) for x, y in self.at.items()}
        for x, (n, t) in o.at.items():
            if x in at:
                at[x][0] += n * k
            else:
                at[x] = [n * k, t]
        return Lin({x: y for x, y in at.items() if y[0]}, self.c + o.c * k)

    def same(self, o):
        d = self.add(o, -1)
        return not d.at and not d.c

    def text(self):
        """the atoms as an address sum, without the constant; None when there is none"""
        return " + ".join(t if n == 1 else "%s * %di64" % (t, n) for n, t in self.at.values()) or None


SUM = re.compile(r"\s*(\(|\)|\+|-(?!\d)|\*(?!\()|%s\b)" % NUM)


def lin(s, e, deep=False, depth=4):
    """linear form of an address or index text; deep: casts of a sum are looked through.  Variables with one definition are
    replaced by it when that is a sum itself"""
    pos = 0

    def atom():
        """a cast chain with its operand, a name, or a load"""
        nonlocal pos
        i = pos
        while True:
            m = CASTS.match(e, pos)
            if not m:
                break
            pos = m.end()
        if e.startswith("*(", pos):                                  # *(T*) operand
            pos = rcalt.match(e, pos + 1) + 1
            atom()
        elif e.startswith("(", pos):
            pos = rcalt.match(e, pos) + 1
        else:
            m = re.compile(r"&?[A-Za-z_]\w*(?:\.\w+)*").match(e, pos)
            if not m:
                raise ValueError(e[pos:])
            pos = m.end()
            if e.startswith("(", pos):
                pos = rcalt.match(e, pos) + 1
        return e[i:pos]

    def factor():
        nonlocal pos
        while e.startswith(" ", pos):
            pos += 1
        i = pos
        while CASTS.match(e, pos):
            pos = CASTS.match(e, pos).end()
        m = re.compile(NUM + r"\b").match(e, pos)
        if m:
            pos = m.end()
            return Lin(c=num(m.group()))
        cast = e[i:pos]
        if e.startswith("(", pos) and (deep or not re.search(r"\([suf][1248]\)", cast.replace("(s8)", "").replace("(u8)", "")
                                                             ) and not narrow(s, e[pos:rcalt.match(e, pos) + 1])):
            z = rcalt.match(e, pos)
            x = lin(s, e[pos + 1:z], deep, depth)
            pos = z + 1
            return x
        pos = i
        t = atom()
        k = plain(t)
        if re.match(r"^v\d+$", k) and depth:
            D = [rcalt.DEF.match(y).group(2) for y in s.body if y.startswith(k + " = ") and rcalt.DEF.match(y)]
            if len(D) == 1 and re.match(r"^[()\w\s+*-]*$", D[0]) and re.search(r" [+*] |^\(s8\)(?:\(u8\))?%s$" % V, D[0]) and \
                    (deep or s.type(k)[0] in ("P", "s8", "u8")) and \
                    all(sum(bool(re.search(SETS % x, y)) for y in s.body) == (x[0] == "v") for x in {k, *re.findall(V, D[0])}):
                return linear(s, D[0], deep, depth - 1) or Lin({k: [1, t]})
        return Lin({k: [1, t]})

    def term():
        nonlocal pos
        x = factor()
        while re.compile(r" \* ").match(e, pos):
            pos += 3
            y = factor()
            if not y.at:
                x = Lin({a: [n * y.c, t] for a, (n, t) in x.at.items()}, x.c * y.c)
            elif not x.at:
                x = Lin({a: [n * x.c, t] for a, (n, t) in y.at.items()}, x.c * y.c)
            else:
                raise ValueError("product")
        return x

    x = term()
    while pos < len(e):
        m = re.compile(r" ([+-]) ").match(e, pos)
        if not m:
            raise ValueError(e[pos:])
        pos = m.end()
        x = x.add(term(), 1 if m.group(1) == "+" else -1)
    return x


def narrow(s, e):
    """is the bracket a sum of 4-byte values (its cast to 8 bytes extends the finished sum)"""
    m = re.match(r"^\(+(?:\([su]\d\))*(%s)\b" % V, e)
    m2 = re.match(r"^\(+(?:\([su][124]\)|\*\([suf][124]\*\))", e)
    return bool(m2) or bool(m) and typeof(s, m.group(1)) in ("s4", "u4", "s2", "u2", "s1", "u1") and not e.startswith("((s8)")


def linear(s, e, deep=False, depth=4):
    try:
        e = re.sub(r"^\((?:PC?|s8|u8)\)(?=\()", "", e)
        while e.startswith("(") and rcalt.match(e, 0) == len(e) - 1:
            e = e[1:-1]
        return lin(s, e, deep, depth)
    except ValueError:
        return None


def outer(e):
    """the text outside of all brackets"""
    out, d = [], 0
    for c in e:
        d += c == "("
        if not d:
            out.append(c)
        d -= c == ")"
    return "".join(out)


def shifted(ln, v, k):
    """every read of the address variable v gets v + k instead"""
    if not k:
        return ln

    def f(m):
        c = int(m.group(3) or 0) + k
        x = (m.group(1) or "") + m.group(2)
        return "%s + %di64" % (x, c) if m.group(3) and c else "(%s + 0i64)" % x if m.group(3) else "(%s + %di64)" % (x, c)
    return re.sub(r"(\(s8\))?\b(%s)\b(?: \+ (-?\d+)i64)?" % v, f, ln)


class Loop:
    """what is known about a do loop of the text tree: node, its list and place, the enclosing guard"""

    def __init__(self, s, t, key):
        self.ok = False
        self.s, self.t = s, t
        P = [(L, i, up) for L, i, up in rcalt.walk(t) if not isinstance(L[i], str) and L[i][0] == "do {" and L[i][3] == key]
        if len(P) != 1:
            return
        self.L, self.i, _up = P[0]
        self.n = self.L[self.i]
        self.G = None                                              # (list, index) of the guard in front of the loop
        for L, i, _u in rcalt.walk(t):
            if rcalt.isif(L[i]) and L[i][1] is self.L and L[i][2] is None:
                self.G = (L, i)
        self.all = rcalt.lines(t)
        m = re.match(r"^\} while \((.*)\);$", key)
        self.test = m.group(1) if m else ""
        self.inside = rcalt.lines(self.n[1])
        self.iv = {}                                               # variable -> (step, index in the body, init line)
        for j, x in enumerate(self.n[1]):
            q = step(x) if isinstance(x, str) else None
            if not q:
                continue
            v, d = q
            sets = [y for y in self.all if re.search(SETS % v, y)]
            ini = [y for y in sets if y is not x and y != x]
            front = [y for y in self.L[:self.i] if isinstance(y, str)] + \
                    ([y for y in self.G[0][:self.G[1]] if isinstance(y, str)] if self.G else [])
            if len(sets) == 2 and len(ini) == 1 and ini[0] in front and rcalt.DEF.match(ini[0]) and \
                    not any(re.search(r"\b%s\b" % v, y) for y in rcalt.lines(self.n[1][j + 1:])):
                self.iv[v] = (d, j, ini[0])
        self.ok = not any(y == "continue;" or y.endswith(" continue;") for y in self.inside)

    def init(self, v):
        return rcalt.DEF.match(self.iv[v][2]).group(2)

    def after(self, v):
        """is v read outside of the loop"""
        return sum(bool(re.search(r"\b%s\b" % v, y)) for y in self.all) > \
            sum(bool(re.search(r"\b%s\b" % v, y)) for y in self.inside) + 1 + bool(re.search(r"\b%s\b" % v, self.n[3]))


def bounds(q):
    """a counted loop: {i: variable or None, T: type, a: first value (text), rel, n: limit (text), gone: [variables]}"""
    s = q.s
    test = re.sub(r"\b0(?:u|i64|ui64)\b", "0", plain(q.test))
    m = re.match(r"^(%s) (!=|>) 0$" % V, test)
    if m and m.group(1) in q.iv and q.iv[m.group(1)][0] == -1:       # a count that runs down to 0
        c = m.group(1)
        if q.after(c) or sum(bool(re.search(r"\b%s\b" % c, y)) for y in q.inside) != 1:
            return None
        C = linear(s, q.init(c), True)
        if C is None:
            return None
        if not C.at:
            return dict(i=None, T="s4", a="0", rel="<", n=str(C.c), gone=[c])
        g = guard(s, rcalt.cond(q.G[0][q.G[1]])) if q.G else None
        if not g:
            return None
        a, rel, n, T = g
        A, N = linear(s, a, True), linear(s, n, True)
        if A is None or N is None or not N.add(A, -1).add(Lin(c=int(rel == "<=")), 1).same(C):
            return None
        return dict(i=None, T=T, a=a, rel=rel, n=n, gone=[c])
    m = re.match(r"^(%s) >= 0$" % V, test)
    if m and m.group(1) in q.iv and q.iv[m.group(1)][0] == -1:       # an index that runs down to 0
        v, a = m.group(1), q.init(m.group(1))
        w = re.match(r"^\(s8\)(.*)$", a)
        if w and typeof(s, w.group(1)) == "s4" and s.type(v)[0] == "s8":
            return dict(i=None, T="s4", a=w.group(1), rel=">=", n="0", gone=[])
        return dict(i=v, T=s.type(v)[0], a=a, rel=">=", n="0", gone=[]) if s.type(v)[0] in ("s4", "s8") else None
    m = re.match(r"^(.*?) (<|!=) (.*)$", q.test)
    if m:                                                          # an index that runs up to a limit
        v = plain(m.group(1))
        if v in q.iv and q.iv[v][0] == 1 and s.type(v)[0] in WIDE:
            w = re.match(r"^\(s8\)(.*)$", m.group(3))
            a = q.init(v)
            if w and typeof(s, w.group(1)) == "s4" and s.type(v)[0] == "s8" and not linear(s, a, True).at:
                return dict(i=None, T="s4", a=str(linear(s, a, True).c), rel=m.group(2), n=w.group(1), gone=[])
            return dict(i=v, T=s.type(v)[0], a=a, rel=m.group(2), n=m.group(3), gone=[])
    return None


def guard(s, c):
    """the copied test: (first value, relation, limit, type of the index)"""
    zero = r"(?:\([su]\d\))*0(?:u|i64|ui64)?"
    m = re.match(r"^(.*) (>|!=|>=) %s$" % zero, c)
    if m:
        a, rel, n = "0", {">": "<", ">=": "<=", "!=": "!="}[m.group(2)], m.group(1)
    else:
        m = re.match(r"^(.*?) (<=?) (.*)$", c)
        if not m or m.group(1).count("(") != m.group(1).count(")"):
            return None
        a, rel, n = m.groups()
        if re.match(r"^%s$" % zero, a):
            a = "0"
    T = typeof(s, n) or typeof(s, a)
    w = re.match(r"^\(s8\)(.*)$", n)                                 # (s8)n of an int n: the index was widened
    if w and typeof(s, w.group(1)) == "s4":
        n, T = w.group(1), "s4"
        a = re.sub(r"^\(s8\)", "", a)
    if T not in WIDE:
        return None
    if T[0] == "u" and rel == "!=":
        rel = "<"
    return a, rel, n, T


def counted(k, first=False, ty=None):
    """the do loop with the closing line k gets its index back; first = the addresses it starts from are computed in front of
    the loop, not in it"""
    def f(s):
        t = rcalt.parse(s.body)
        q = Loop(s, t, k)
        b = bounds(q) if q.ok else None
        if not b:
            return None
        i, T, d0, extra = b["i"], b["T"], -1 if b["rel"] == ">=" else 1, []
        A = linear(s, b["a"])
        if A is None:
            return None
        if i is None:                                              # an existing index, or a new one
            for v, (d, _j, _x) in q.iv.items():
                x = linear(s, q.init(v))
                if d == d0 and v not in b["gone"] and s.type(v)[0] == T and x is not None and x.same(A):
                    i = v
                    break
        if i is None:
            T = ty or T
            i = s.new()
            extra.append("%s %s;" % (T, i))
        elif q.after(i) and any(re.search(r"\b(?:break|goto|return)\b", y) for y in rcalt.lines(q.n[1][q.iv[i][1] + 1:])):
            return None
        ctx = rcmem.of(s)
        sub, pre, defs = [v for v in b["gone"] + [i] if v in q.iv], [], []
        body = [y for y in q.n[1]]
        for v, (d, _j, _x) in q.iv.items():
            tv, L = s.type(v)[0], linear(s, q.init(v))
            if v in sub or tv not in ("P", "s8", "u8", "s4", "u4") or q.after(v) or L is None or d % d0:
                continue
            L = L.add(Lin({x: [n, "?"] for x, (n, _t) in A.at.items()}, A.c), -d * d0)     # value at i = 0
            if any(t == "?" for _n, t in L.at.values()):
                continue
            wide = tv in ("P", "s8", "u8")
            ix = WIDE[T] % i if wide else i if T in ("s4", "u4") else "(s4)" + i
            x = ix if d * d0 == 1 else "%s * %d%s" % (ix, d * d0, "i64" if wide else "")
            e = L.text()
            if e is not None:
                if (first or any(rcmem.kills(y, e, rcmem.refs(e, ctx), ctx) for y in q.inside)) and len(L.at) + (e[0] == "*") > 1:
                    w = "v%d" % (int(s.new()[1:]) + len(extra))
                    extra.append("s8 %s;" % w)
                    pre.append("%s = %s;" % (w, e))
                    e = w
                x = "%s + %s" % (e, x)
            c = L.c
            if not wide and c:
                x, c = "%s + %d" % (x, c), 0
            sub.append(v)
            body = [shifted(y, v, c) if isinstance(y, str) else deep(y, v, c) for y in body]
            defs.append("%s = (P)(%s);" % (v, x) if tv == "P" else "%s = %s;" % (v, "(u8)(%s)" % x if tv == "u8" else x))
        gone = {q.iv[v][1] for v in sub if v in q.iv}
        body = defs + [y for j, y in enumerate(body) if j not in gone]
        inits = {q.iv[v][2] for v in sub if v in q.iv}
        body.append("%s = %s %s %s;" % (i, i, "+-"[d0 < 0], ONE[T]))
        node = ["while (%s %s %s) {" % (i, b["rel"], b["n"]), body, None, "}"]
        start = "%s = %s;" % (i, b["a"])

        def rid(L):
            return [y for y in L if not (isinstance(y, str) and y in inits)]
        if q.G is None:
            q.L[q.i:q.i + 1] = pre + [start, node]
            q.L[:] = rid(q.L)
        else:
            GL, _gi = q.G
            rest, tail = rid(q.L[:q.i]), q.L[q.i + 1:]
            GL[:] = rid(GL)
            gi = next(n for n, y in enumerate(GL) if not isinstance(y, str) and y[1] is q.L)
            moved = [y for y in rest if isinstance(y, str) and rcalt.isset(y) and
                     not any(rcmem.kills(z, rcalt.DEF.match(y).group(2), rcmem.refs(rcalt.DEF.match(y).group(2), ctx), ctx)
                             for z in q.inside) and
                     sum(bool(re.search(SETS % rcalt.DEF.match(y).group(1), z)) for z in q.all) == 1]
            j = re.match(r"^goto (L\d+);$", tail[0]) if tail and isinstance(tail[0], str) else None
            out = gi + 1 < len(GL) and j and GL[gi + 1] == j.group(1) + ": ;"      # both ways out of the loop lead there
            if tail and not out or len(moved) != len(rest):
                q.L[:] = rest + pre + [start, node] + tail
            else:
                node[1][:0] = moved
                GL[gi:gi + 1] = pre + [start, node] + tail
        return rcalt.made(s, t, extra)
    return f


PSTEP = re.compile(r"^(a\d+) = \1 ([+-]) (\d+)(?:u|i64|ui64)?;$")


def stepped(s):
    """addresses that are stepped next to a counter which stays in the loop, whose start value holds this counter and stands between
    the loop's test and the loop: LoptInsertIVUpdates puts the start value of `base + i * S` there, step by step (extension, factor,
    base), so the address was computed in the loop.  -> [(closing line, address, its start statement, the one for the loop's top)]"""
    t = rcalt.parse(s.body)
    out, seen = [], set()
    for L, k, _up in rcalt.walk(t):
        n = L[k]
        if isinstance(n, str) or n[0] != "do {" or n[3] in seen:
            continue
        seen.add(n[3])
        q = Loop(s, t, n[3])
        if not q.ok or not q.G:
            continue
        up = set()                                                 # counters that go up by one, once, at the top level
        for x in q.n[1]:
            z = step(x) if isinstance(x, str) else None
            m = PSTEP.match(x) if isinstance(x, str) else None
            v = z[0] if z and z[1] == 1 else m.group(1) if m and m.group(2) == "+" and m.group(3) == "1" else None
            if v and sum(bool(re.search(SETS % v, y)) for y in q.inside) == 1 and \
                    (s.formals().get(v) if v[0] == "a" else s.type(v)[0]) in WIDE:
                up.add(v)
        front = [y for y in q.L[:q.i] if isinstance(y, str)]
        for p, (d, _j, ini) in q.iv.items():
            if ini not in front or q.after(p) or s.type(p)[0] not in ("P", "s8", "u8"):
                continue
            x = linear(s, q.init(p), True)
            f = {} if x is None else {plain(a): f for a, (f, _t) in x.at.items()}
            if any(i != p and f.get(i) == d for i in up):
                out.append((n[3], p, ini, "%s = %s;" % (p, q.init(p))))
    return out


def flatten(L):
    """all lines of a parsed block"""
    for y in L:
        if isinstance(y, str):
            yield y
        else:
            yield y[0]
            yield from flatten(y[1])
            if y[2] is not None:
                yield from flatten(y[2])
            yield y[3] or ""


def indexed(s):
    """the text with these addresses computed at the top of their loop"""
    t, by = rcalt.parse(s.body), {}
    for x in stepped(s):
        by.setdefault(x[0], []).append(x)
    for key, D in list(by.items()):
        q = Loop(s, t, key)
        if any(re.search(r"FUN_e0[0-9a-f]{2}\(", y) for y in flatten(q.n[1])):
            del by[key]                                       # a state change inside: no loop optimization (rclow.Lift.barred)
            continue
        gone, inits = {q.iv[x[1]][1] for x in D}, {x[2] for x in D}
        q.n[1][:] = [x[3] for x in D] + [y for j, y in enumerate(q.n[1]) if j not in gone]
        q.L[:] = [y for y in q.L if not (isinstance(y, str) and y in inits)]
    return rcalt.made(s, t, []) if by else s


def deep(n, v, c):
    return [shifted(n[0], v, c), [shifted(y, v, c) if isinstance(y, str) else deep(y, v, c) for y in n[1]],
            None if n[2] is None else [shifted(y, v, c) if isinstance(y, str) else deep(y, v, c) for y in n[2]],
            shifted(n[3], v, c)]


def places(s):
    """closing lines of the do loops that can get an index back"""
    t = rcalt.parse(s.body)
    out = []
    for L, i, _up in rcalt.walk(t):
        n = L[i]
        if not isinstance(n, str) and n[0] == "do {" and n[3] not in out:
            q = Loop(s, t, n[3])
            if q.ok and bounds(q):
                out.append(n[3])
    return out



# ---- probes
HEAD = """typedef signed char s1; typedef short s2; typedef int s4; typedef __int64 s8;
typedef unsigned char u1; typedef unsigned short u2; typedef unsigned int u4; typedef unsigned __int64 u8;
typedef float f4; typedef double f8; struct P_; typedef P_* P; typedef char* PC;
extern "C" void g1(s8); extern "C" void g2(s8, s8); extern "C" s4 k1(s8);
"""
FLAGS = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]
BODY = {
    "two": "*(s8*)(q) = x; *(s4*)(q + 8) = (s4)x;",
    "call": "g1(q);",
    "field": "g1(*(s8*)(q + 8));",
    "sum": "r += *(s4*)(q + 4);",
    "find": "if (*(s4*)(q + 4) == (s4)x) return (s4)i;",
    "index": "g2(q, (s8)i);",
    "copy": "*(s8*)(b + %(S)d * (s8)i + 8) = *(s8*)(x + %(S)d * (s8)i + 8);",
    "null": "if (q) { *(s8*)q = 0; *(s1*)(q + 9) = 0; }",
}


def probes():
    """{name: source of one function named rt_fn}"""
    out = {}
    for T in ("s4", "u4", "s8", "u8"):
        for S in (8, 24):
            for nm, b in BODY.items():
                src = 'extern "C" s4 rt_fn(s8 b, %s n, s8 x)\n{\n    s4 r = 0;\n    for (%s i = 0; i < n; i++) {\n' % (T, T)
                src += "    s8 q = b + (s8)i * %d;\n    %s\n    }\n    return r;\n}\n" % (S, b % {"S": S} if "%(" in b else b)
                out["%s_%d_%s" % (T, S, nm)] = src
    for S in (8, 24):
        for nm in ("two", "call", "field", "sum"):
            b = BODY[nm]
            out["ptr_%d_%s" % (S, nm)] = 'extern "C" s4 rt_fn(s8 b, s8 e, s8 x)\n{\n    s4 r = 0;\n' \
                "    for (char* q_ = (char*)b; q_ != (char*)e; q_ += %d) {\n    s8 q = (s8)q_;\n    %s\n    }\n    return r;\n}\n" % (S, b)
            out["down_%d_%s" % (S, nm)] = 'extern "C" s4 rt_fn(s8 b, s4 n, s8 x)\n{\n    s4 r = 0;\n' \
                "    while (n--) {\n    s8 q = b;\n    %s\n    b += %d;\n    }\n    return r;\n}\n" % (b, S)
            out["back_%d_%s" % (S, nm)] = 'extern "C" s4 rt_fn(s8 b, s4 n, s8 x)\n{\n    s4 r = 0;\n' \
                "    for (s4 i = n - 1; i >= 0; i--) {\n    s8 q = b + (s8)i * %d;\n    %s\n    }\n    return r;\n}\n" % (S, b)
    return out


def named(t):
    """a printed optimizer list in the form of the reader's text: names v<n>, all declarations at the top"""
    L, D, up = t.split("\n"), [], []
    out = []
    for x in L:
        y = x.strip()
        m = re.match(r"^\{ (.*;)$", y)
        if m or y == "{ ;":
            D += ["    " + d.strip() + ";" for d in (m.group(1) if m else "").split(";") if d.strip()]
            up.append(True)
        elif y.endswith("{") and x != "{":
            up.append(False)
            out.append(x)
        elif y.startswith("}") and up and x != "}":
            if not up[-1]:
                out.append(x)
            if not y.endswith("{"):
                up.pop()
        else:
            out.append(x)
    if D:
        i = out.index("{") + 1
        out[i:i] = D
    t = "\n".join(out)
    n = max([int(x) for x in re.findall(r"\bv(\d+)\b", t)] or [0])
    return re.sub(r"\bt(\d+)\b", lambda m: "v%d" % (n + int(m.group(1))), t)


def undone(t):
    """the text with every loop that allows it counted again"""
    import rcread
    s = rcread.Src(named(t))
    for k in places(s):
        o = counted(k)(s)
        s = o or s
    return s.text()


def code(text):
    import rcprint
    cb, _e = rcprint.objcode(text, FLAGS, "rt_fn")
    return cb


def one(src):
    """(code of the source, [(form, text, code, rows)])"""
    import rcil0
    import rcprint
    import rcun
    from rcil2c import Printer, Unsupported
    c = rcil0.capture(HEAD + src, FLAGS, point="GlobalOptimize:leave")
    F = c["funcs"].get("rt_fn")
    A = code(HEAD + src)
    if F is None or not A:
        return A, [("", (c["out"] or "")[-300:], None, None)]
    out = []
    for form in ("", "loops", "flat"):
        try:
            t = Printer(rcun.undo(F), form=form).text()
        except Unsupported as e:
            out.append((form, "Unsupported %s" % e, None, None))
            continue
        if any(t == x[1] for x in out):
            continue
        for nm, x in ((form or "blocks", t), ((form or "blocks") + " undone", undone(t))):
            if nm.endswith("undone") and x == named(t):
                continue
            B = code(x)
            d = None
            if B:
                d = 0 if rcprint.same_code(A, B) else sum(z[0] in "+-" and z[:3] not in ("---", "+++") for z in
                                                          difflib.unified_diff(rcprint.dis(A), rcprint.dis(B), lineterm="", n=0))
            out.append((nm, x, B, d))
        if d == 0:
            break
    return A, out


def best(R):
    G = [x for x in R if x[3] is not None]
    return min(G, key=lambda x: x[3]) if G else R[0]


def main():
    a = sys.argv[1:]
    P = probes()
    if a[:1] == ["run"]:
        n = z = 0
        for nm, src in P.items():
            if a[1:] and not any(x in nm for x in a[1:]):
                continue
            _A, R = one(src)
            b = best(R)
            n += 1
            z += b[3] == 0
            print("%-14s %s" % (nm, "  ".join("%s: %s" % (x[0], "same" if x[3] == 0 else x[3]) for x in R) if b[3] is not None else b[1][:120]))
        print("same", z, "of", n)
    elif a[:1] == ["show"]:
        import rcprint
        A, R = one(P[a[1]])
        print(P[a[1]])
        print("\n".join(rcprint.dis(A)))
        for form, t, B, d in R:
            print("==", form or "blocks", d)
            print(t[t.index("rt_fn(") - 14:] if "rt_fn(" in t else t)
            if B and d:
                print("\n".join(rcprint.dis(B)))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
