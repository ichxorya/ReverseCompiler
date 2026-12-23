"""rcalt: alternatives of the reader (rcread) that change the flow of the printed text.

The text is read into a tree of blocks; every function here undoes one step of the compiler that joins or copies
paths, so the bytes cannot tell on which side of it the source stood:

  exit   ways that end with the same return: one statement behind an if / else, or one per way
         (FgEarlyTailDup, FgReturnValueMerge, FgTryTailMerge)
  split  `if (C) { v = ..; w = ..; }` came from one `if (C)` per variable: the second test of a known condition is
         folded and the paths are joined (GoptConstantFoldCompareBlk; begin() / end() of an array that may be empty)
  else   `v = Y; if (C) v = X;` against `if (C) v = X; else v = Y;` (SsaSearchCmovs, block placement)
  known  behind `X == K` a register that holds X serves for the constant K (GoptFindCopyValue)
  result returns on several ways came from one variable returned at the end, with or without a value in front
         (FgEarlyTailDup, FgReturnValueMerge)
  volatile  a place that is loaded again although its value is still known, or that an interlocked operation uses
         (MscConvertVolatileOps: such an access is never shared)
  swap   t = X; X = Y; Y = t  against  t = Y; Y = X; X = t
  head   a statement in front of an if stood at the head of both arms (FgTryHeadMerge)
  tail   a statement behind an if / else stood at the end of both arms (FgTryTailMerge, FgTryCommonTailMerge)
  own    a variable that takes over from another one is the same variable (live ranges that do not overlap)
  home   a variable that shadows a memory place: load and store sharing across blocks (GoptOptimizeBlock)

Every alternative is only a proposal: the compiler's bytes decide.
"""
import re

import rcmem
import rctype

DEF = re.compile(r"^(?:auto )?(v\d+|a\d+) = (.*);$")
STORE = re.compile(r"^(\*\((?:volatile )?\w+\*\).*?) = (.*);$")
CALL = rcmem.CALLS
JUMP = re.compile(r"^(return\b|goto\b|break;|continue;)")
ONE = re.compile(r"^if \((.*)\) (return\b.*;|goto \w+;|break;|continue;)$")
LEAVE = re.compile(r"^return\b")


# ---- tree: a line, or [head line, body, else body or None, last line]
class Tree(list):
    """the whole body; up = what stands behind its last statement: a function without a value returns there"""
    up = None


def tree(s):
    t = Tree(parse(s.body))
    t.up = "return;" if re.search(r"\bvoid rt_fn\(", s.head[-1]) else None
    return t


def parse(B):
    """lines -> nodes"""
    def seq(i):
        L = []
        while i < len(B):
            ln = B[i]
            if ln.startswith("}"):
                return L, i
            if ln.endswith("{"):
                T, j = seq(i + 1)
                E = None
                if j < len(B) and B[j] == "} else {":
                    E, j = seq(j + 1)
                L.append([ln, T, E, B[j] if j < len(B) else "}"])
                i = j + 1
            else:
                m = ONE.match(ln)                             # a jump behind a test on one line is a block as well
                L.append(["if (%s) {" % m.group(1), [m.group(2)], None, "}"] if m else ln)
                i += 1
        return L, i
    return seq(0)[0]


def lines(L):
    out = []
    for n in L:
        if isinstance(n, str):
            out.append(n)
        elif n[2] is None and isif(n) and len(n[1]) == 1 and isinstance(n[1][0], str) and JUMP.match(n[1][0]):
            out.append("if (%s) %s" % (cond(n), n[1][0]))
        else:
            out.append(n[0])
            out += lines(n[1])
            if n[2] is not None:
                out.append("} else {")
                out += lines(n[2])
            out.append(n[3])
    return out


def walk(L, up=None):
    """(list, index, continuation: the node behind the end of the list or None)"""
    up = getattr(L, "up", up)
    for i, n in enumerate(L):
        yield L, i, up
        if not isinstance(n, str):
            nx = L[i + 1] if i + 1 < len(L) else up
            loop = not n[0].startswith("if (") and not n[0].startswith("{")
            yield from walk(n[1], None if loop else nx)
            if n[2] is not None:
                yield from walk(n[2], nx)


def cond(n):
    return n[0][4:-3]


def isif(n):
    return not isinstance(n, str) and n[0].startswith("if (") and n[0].endswith(") {")


def deny(c):
    """the text of !(c)"""
    if c.startswith("!(") and match(c, 1) == len(c) - 1:
        return c[2:-1]
    return "!(%s)" % c


def match(e, i):
    d = 0
    for j in range(i, len(e)):
        if e[j] == "(":
            d += 1
        elif e[j] == ")":
            d -= 1
            if d == 0:
                return j
    return -1


def made(s, body, extra=()):
    o = s.copy()
    o.body = lines(body)
    used = set(re.findall(r"\bv\d+\b", "\n".join(o.body)))
    o.decl = [d for d in o.decl if not re.match(r"^.*\b(v\d+);$", d) or re.match(r"^.*\b(v\d+);$", d).group(1) in used]
    o.decl += [x for x in extra]
    return o


def at(tree, k, ok=None):
    """the place k = (first line of a block, how many equal ones stand before it), None when it is gone or does not
    fulfil ok(list, index, continuation) any more"""
    n = 0
    for L, i, up in walk(tree):
        if not isinstance(L[i], str) and L[i][0] == k[0]:
            if n == k[1]:
                return (L, i, up) if ok is None or ok(L, i, up) else None
            n += 1
    return None


def isset(y):
    """an assignment to a variable without a call"""
    return isinstance(y, str) and bool(DEF.match(y)) and not CALL.search(y)


# ---- paths through the printed text
class Flow:
    """nodes = evaluated texts (statements, conditions) with their successors"""

    def __init__(self, tree):
        self.text, self.succ, self.ref, self.lab, self.jump = [], [], [], {}, []
        self.end = self.node("", None)
        self.first = self.seq(tree, self.end, None, None)
        for k, lab in self.jump:
            if lab in self.lab:
                self.succ[k].append(self.lab[lab])

    def node(self, text, ref, succ=()):
        self.text.append(text)
        self.ref.append(ref)
        self.succ.append(list(succ))
        return len(self.text) - 1

    def seq(self, L, e, brk, cont):
        for i in range(len(L) - 1, -1, -1):
            n = L[i]
            if isinstance(n, str):
                m = re.match(r"^(L\d+): ;$", n)
                k = self.node(n, (L, i, None))
                if m:
                    self.lab[m.group(1)] = k
                j = re.search(r"\bgoto (L\d+);$", n)
                if j:
                    self.jump.append((k, j.group(1)))
                if n.startswith("return"):
                    pass
                elif n.startswith("goto"):
                    pass
                elif n == "break;":
                    self.succ[k] = [] if brk is None else [brk]
                elif n == "continue;":
                    self.succ[k] = [] if cont is None else [cont]
                else:
                    self.succ[k] += [e]
                    if n.startswith("if (") and n.endswith(" break;") and brk is not None:
                        self.succ[k].append(brk)
                    if n.startswith("if (") and n.endswith(" continue;") and cont is not None:
                        self.succ[k].append(cont)
                e = k
            elif isif(n):
                k = self.node(n[0], (L, i, 0))
                a = self.seq(n[1], e, brk, cont)
                b = self.seq(n[2], e, brk, cont) if n[2] is not None else e
                self.succ[k] += [a, b]
                e = k
            elif n[0].startswith("do"):
                k = self.node(n[3], (L, i, 3))
                a = self.seq(n[1], k, e, k)
                self.succ[k] += [a, e]
                e = a
            elif n[0].startswith(("while", "for")):
                k = self.node(n[0], (L, i, 0))
                a = self.seq(n[1], k, e, k)
                self.succ[k] += [a] if n[0].startswith("for (;;") else [a, e]
                e = k
            elif n[0].startswith("switch"):
                k = self.node(n[0], (L, i, 0))
                z = len(self.text)
                self.seq(n[1], e, e, cont)
                self.succ[k] += [q for q in range(z, len(self.text)) if re.match(r"^(case|default)\b", self.text[q])] + [e]
                e = k
            else:
                e = self.seq(n[1], e, brk, cont)
        return e


SIZE = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "f4": 4, "s8": 8, "u8": 8, "f8": 8}
SET = re.compile(r"(?<![\w.)])([av]\d+(?:\.\w+)*) = (?!=)")


def lasting(fl, d, v, e, ctx=rcmem.NONE):
    """is every use of v reached from its assignment (node d) with the value of e unchanged"""
    rx = re.compile(r"\b%s\b" % v)
    P = rcmem.refs(e, ctx)
    seen, todo = set(), [(q, False) for q in fl.succ[d]]
    while todo:
        k, dirty = todo.pop()
        if (k, dirty) in seen or k == d:
            continue
        seen.add((k, dirty))
        t = fl.text[k]
        if dirty and rx.search(t):
            return False
        dirty = dirty or rcmem.kills(t, e, P, ctx)
        todo += [(q, dirty) for q in fl.succ[k]]
    return True


FIELD = re.compile(r"^\*\([suf]\d\*\)(?:\(\(s8\)[av]\d+ \+ -?\d+i64\)|\(s8\)[av]\d+)$|^DAT_[0-9a-f]+$")
ADDR = re.compile(r"^\(?(?:\(s8\))?[av]\d+ \+ -?\d+i64\)?$|^&?DAT_[0-9a-f]+(?: \+ \d+i64)?$")


def norm(e):
    """without casts, brackets and signs: are two texts the same place or value"""
    e = re.sub(r"\*\((?:volatile )?[suf](\d)\*\)", r"*\1:", e)
    return re.sub(r"\((?:[suf]\d|P)\)|[() ]", "", e)


def bare(e):
    """without outer casts, brackets and an added constant"""
    while True:
        q = re.sub(r"^\((?:[suf]\d|P)\)", "", e)
        if q == e and e.startswith("(") and match(e, 0) == len(e) - 1:
            q = e[1:-1]
        if q == e:
            q = re.sub(r" [-+&] -?\d+\w*$", "", e) if FIELD.match(bare2(re.sub(r" [-+&] -?\d+\w*$", "", e))) else e
        if q == e:
            return e
        e = q


def bare2(e):
    while True:
        q = re.sub(r"^\((?:[suf]\d|P)\)", "", e)
        if q == e and e.startswith("(") and match(e, 0) == len(e) - 1:
            q = e[1:-1]
        if q == e:
            return e
        e = q


def comma(tx):
    """an assignment inside a condition: (v = X, rest) -> (start, end of 'v = X, ', v, X)"""
    m = re.search(r"\((v\d+) = ", tx)
    if not m:
        return None
    d = 0
    for j in range(m.end(), len(tx)):
        if tx[j] in "([":
            d += 1
        elif tx[j] in ")]":
            d -= 1
            if d < 0:
                return None
        elif tx[j] == "," and d == 0:
            return m.start() + 1, j + 2, m.group(1), tx[m.end():j]
    return None


def unshare(mode):
    """values the compiler may have shared itself (GoptOptimizeBlock, HshEnterAssign) written out at every use.
    A value that has to live across a change of its memory is a variable of the source.  mode: load = fields, globals
    and addresses, with a constant added; all = every expression"""
    def f(s):
        t = tree(s)
        n = 0
        skip = set()
        ctx = rcmem.of(s)
        for _ in range(60):
            fl = Flow(t)
            count = {}
            for tx in fl.text:
                for m in SET.finditer(tx):
                    count[m.group(1)] = count.get(m.group(1), 0) + 1
            hit = False
            for d in range(len(fl.text) - 1, -1, -1):         # nodes are made from the end to the front
                tx = fl.text[d]
                m = DEF.match(tx)
                c = None if m else comma(tx)
                if m:
                    v, e = m.group(1), m.group(2)
                elif c:
                    v, e = c[2], c[3]
                else:
                    continue
                if v[0] != "v" or v in skip or count.get(v) != 1 or CALL.search(e) or "volatile" in e:
                    continue
                T, arr = s.type(v)
                rx = re.compile(r"\b%s\b" % v)
                b = bare(e)
                if T is None or arr or "&" + v in "\n".join(fl.text) or rx.search(e) or \
                        mode == "load" and not (FIELD.match(b) or ADDR.match(b)):
                    skip.add(v)
                    continue
                if not lasting(fl, d, v, e, ctx) or c and rx.search(tx[:c[0]]):
                    skip.add(v)
                    continue
                val = "((%s)(%s))" % (T, e)
                for k, u in enumerate(fl.text):
                    if fl.ref[k] is None or not rx.search(u) or k == d and m:
                        continue
                    L, i, part = fl.ref[k]
                    if k == d:
                        u = u[:c[0]] + u[c[1]:]
                    u = rx.sub(lambda _q: val, u)
                    if part is None:
                        L[i] = u
                    else:
                        L[i][part] = u
                if m:
                    L, i, _part = fl.ref[d]
                    del L[i]
                elif not any(rx.search(u) for k, u in enumerate(fl.text) if k != d) and rx.search(tx):
                    pass
                n += 1
                hit = True
                break
            if not hit:
                break
        return made(s, t) if n else None
    return f


def both(*F):
    def f(s):
        o = s
        for g in F:
            q = g(o)
            o = q if q is not None else o
        return o if o is not s else None
    return f


# ---- returns
def share(k):
    """`if (C) { A; return X; } B; return X;` -> `if (C) { A } else { B } return X;`"""
    def f(s):
        t = tree(s)
        w = at(t, k, canshare)
        if w is None:
            return None
        L, i, up = w
        n, R = L[i], L[i + 1:]
        x = n[1][-1]
        if R and alike(R[-1], x):
            R, tail = R[:-1], [R[-1]]
        elif alike(up, x):
            tail = []
        else:
            return None
        A = n[1][:-1]
        if A and R:
            L[i:] = [[n[0], A, R, "}"]] + tail
        elif R:
            L[i:] = [["if (%s) {" % deny(cond(n)), R, None, "}"]] + tail
        elif A:
            L[i:] = [[n[0], A, None, "}"]] + tail
        else:
            return None
        return made(s, t)
    return f


def shares(s):
    """all of them, the last one first"""
    o = s
    for _ in range(12):
        P = [k for k, w in places_of(tree(o)) if canshare(*w)]
        if not P:
            break
        q = share(P[-1])(o)
        if q is None:
            break
        o = q
    o = ended(o)
    return o if o is not s else None


def ended(s):
    """a return at the end of a block behind which the same return follows anyway is dropped"""
    t = tree(s)
    seen, hit = set(), False
    for L, _i, _up in list(walk(t)):
        if id(L) in seen or not L or not isinstance(L[-1], str) or not LEAVE.match(L[-1]):
            continue
        seen.add(id(L))
        x, L[-1] = L[-1], "nop;"
        fl = Flow(t)
        k = fl.text.index("nop;")
        while fl.succ[k] and (fl.text[k] == "nop;" or re.match(r"^L\d+: ;$|^goto ", fl.text[k])):
            k = fl.succ[k][0]
        if alike(fl.text[k], x):
            del L[-1]
            hit = True
        else:
            L[-1] = x
    return made(s, t) if hit else s


def alike(x, y):
    """the same statement, casts and brackets left out"""
    return isinstance(x, str) and isinstance(y, str) and (x == y or norm(x) == norm(y))


def canshare(L, i, up):
    n = L[i]
    return isif(n) and n[2] is None and n[1] and isinstance(n[1][-1], str) and LEAVE.match(n[1][-1]) and \
        (i + 1 < len(L) and alike(L[-1], n[1][-1]) or alike(up, n[1][-1]) and (i + 1 < len(L) or len(n[1]) > 1))


def canpart(L, i, up):
    x = L[i]
    y = L[i + 1] if i + 1 < len(L) else up if isif(x) and x[2] else None
    return isif(x) and isinstance(y, str) and bool(LEAVE.match(y)) and bool(x[1]) and \
        not (isinstance(x[1][-1], str) and JUMP.match(x[1][-1]))


def places_of(tree):
    """[(key, (list, index, continuation))] of the blocks"""
    had = {}
    for L, i, up in walk(tree):
        if not isinstance(L[i], str):
            n = had[L[i][0]] = had.get(L[i][0], -1) + 1
            yield (L[i][0], n), (L, i, up)


def part(k):
    """`if (C) { A } else { B } return X;` -> a return on every way"""
    def f(s):
        t = tree(s)
        w = at(t, k, canpart)
        if w is None:
            return None
        L, i, up = w
        n, x = L[i], L[i + 1] if i + 1 < len(L) else up
        L[i] = [n[0], n[1] + [x], None, "}"]
        L[i + 1:i + 1] = n[2] or []
        return made(s, t)
    return f


# ---- one condition for several variables
def arms(L):
    """assignments of an arm: [(variable, value in terms of what was before the arm)] or None"""
    env = {}
    for x in L:
        m = DEF.match(x) if isinstance(x, str) else None
        if m is None or CALL.search(m.group(2)) or "volatile" in m.group(2) or m.group(1) in env:
            return None
        e = re.sub(r"\bv\d+\b|\ba\d+\b", lambda q: "(%s)" % env[q.group(0)] if q.group(0) in env else q.group(0), m.group(2))
        env[m.group(1)] = e
    return env


def split(k, inv, free):
    """one `if` per variable; inv: with the condition turned round; free: names used only here written out"""
    def f(s):
        t = tree(s)
        w = at(t, k, lambda L, i, up: cansplit(L, i))
        if w is None:
            return None
        L, i, _up = w
        n = L[i]
        A, B = arms(n[1]), arms(n[2] or [])
        if A is None or B is None:
            return None
        c = cond(n)
        pre = {}
        j = i - 1
        while j >= 0 and isinstance(L[j], str) and DEF.match(L[j]) and not CALL.search(L[j]) and "volatile" not in L[j]:
            m = DEF.match(L[j])
            if m.group(1) in pre:
                break
            pre[m.group(1)] = (j, m.group(2))
            j -= 1
        V = list(dict.fromkeys(list(A) + list(B)))
        gone, ty = set(), {}
        for v in V:
            for X in (A, B):
                if v not in X:
                    if v not in pre:
                        X[v] = None
                        continue
                    q, e = pre[v]
                    if any(re.search(r"\b%s\b" % v, y) for y in lines(L[q + 1:i]) + [c]):
                        return None
                    X[v] = e
                    gone.add(q)
        text = "\n".join(s.body)
        if free:
            for w, (q, e) in sorted(pre.items(), key=lambda p: -p[1][0]):
                if q in gone:
                    continue
                rx = re.compile(r"\b%s\b" % w)
                here = lines([n]) + lines(L[q:i])
                if w[0] == "a" or len(rx.findall(text)) != sum(len(rx.findall(y)) for y in here) or \
                        sum(bool(DEF.match(y)) and DEF.match(y).group(1) == w for y in s.body) != 1:
                    continue
                T, arr = s.type(w)
                if T is None or arr:
                    continue
                ty[w] = "((%s)(%s))" % (T, e)
                gone.add(q)

        def put(e):
            for _ in range(4):
                e2 = re.sub(r"\bv\d+\b", lambda q: ty.get(q.group(0), q.group(0)), e)
                if e2 == e:
                    break
                e = e2
            return e
        c = put(c)
        out = []
        for v in V:
            X = None if A[v] is None else ["%s = %s;" % (v, put(A[v]))]
            Y = None if B[v] is None else ["%s = %s;" % (v, put(B[v]))]
            if X is None:
                out.append(["if (%s) {" % deny(c), Y, None, "}"])
            elif Y is None:
                out.append(["if (%s) {" % c, X, None, "}"])
            elif inv:
                out.append(["if (%s) {" % deny(c), Y, X, "}"])
            else:
                out.append(["if (%s) {" % c, X, Y, "}"])
        L[i:i + 1] = out
        for q in sorted(gone, reverse=True):
            del L[q]
        return made(s, t)
    return f


def cansplit(L, i):
    n = L[i]
    if not isif(n):
        return False
    A, B = arms(n[1]), arms(n[2] or [])
    return A is not None and B is not None and len(set(A) | set(B)) > 1


# ---- default value or else
def orelse(k, how):
    """how: in = the default in front goes into an else, first = into the first arm; out = the else goes in front; turn = both arms change places"""
    def f(s):
        t = tree(s)
        w = at(t, k, lambda L, i, up: isif(L[i]))
        if w is None:
            return None
        L, i, _up = w
        n = L[i]
        if how in ("in", "first"):
            if n[2] or not i or not isset(L[i - 1]) or re.search(r"\b%s\b" % DEF.match(L[i - 1]).group(1), cond(n)):
                return None
            L[i - 1:i + 1] = [[n[0], n[1], [L[i - 1]], "}"] if how == "in" else ["if (%s) {" % deny(cond(n)), [L[i - 1]], n[1], "}"]]
        elif not n[2] or how == "out" and not all(map(isset, n[2])) or how == "over" and not all(map(isset, n[1])):
            return None
        elif how == "out":
            L[i:i + 1] = n[2] + [[n[0], n[1], None, "}"]]
        elif how == "over":
            L[i:i + 1] = n[1] + [["if (%s) {" % deny(cond(n)), n[2], None, "}"]]
        else:
            L[i] = ["if (%s) {" % deny(cond(n)), n[2], n[1], "}"]
        return made(s, t)
    return f


# ---- a value known from a test
EQ = re.compile(r"^(!\()?(?:\((?:[su]\d|P)\))?([av]\d+) (==|!=) (\((?:[su]\d)\)(?:\([su]\d\))?-?\d+|-?\d+\w*)(\))?$")


def known(k):
    """on the way where X == K holds, K is written for X"""
    def f(s):
        t = tree(s)
        w = at(t, k, lambda L, i, up: isif(L[i]))
        if w is None:
            return None
        L, i, _up = w
        n = L[i]
        m = EQ.match(cond(n))
        if m is None or bool(m.group(1)) != bool(m.group(5)):
            return None
        eq = (m.group(3) == "==") != bool(m.group(1))
        x, c = m.group(2), m.group(4)
        T, _arr = s.type(x)
        T = T or s.formals().get(x)
        ln = n[1] if eq else n[2] if n[2] is not None else L[i + 1:] if n[1] and isinstance(n[1][-1], str) and JUMP.match(n[1][-1]) else None
        if not ln or T is None:
            return None
        rx = re.compile(r"\b%s\b" % x)
        F = lines(ln)
        hit, G = 0, []
        for j, y in enumerate(F):
            d = DEF.match(y)
            if d and d.group(1) == x or "&" + x in y or y.startswith("L"):
                G += F[j:]
                break
            z = rx.sub("((%s)%s)" % (T, c), y)
            hit += z != y
            G.append(z)
        if not hit:
            return None
        new = parse(G)
        if eq:
            n[1] = new
        elif n[2] is not None:
            n[2] = new
        else:
            L[i + 1:] = new
        return made(s, t)
    return f


def knowns(s):
    """`known` at every test: a constant that a register is known to hold is taken from the register (GoptFindCopyValue)"""
    n = 0
    while True:
        P = [k for k, (L, i, up) in places_of(tree(s))]
        if n >= len(P):
            return s
        r = known(P[n])(s)
        s = r if r is not None else s
        n += 1


# ---- a variable that shadows memory
def home(v, M):
    """v is read from and written to the place M"""
    def f(s):
        T, arr = s.type(v)
        if T is None or arr:
            return None
        rx = re.compile(r"\b%s\b" % v)
        rd = "((%s)%s)" % (T, M)
        tm = re.match(r"^\*\((?:volatile )?(\w+)\*\)", M).group(1)
        o = s.copy()
        out = []
        pend = None                                           # a value on its way to the store
        for ln in s.body:
            m = DEF.match(ln)
            st = STORE.match(ln)
            if st and st.group(1) == M and rx.search(st.group(2)) and not CALL.search(st.group(2)):
                e = st.group(2)
                if pend is None and re.sub(r"\((?:[suf]\d|P)\)", "", e) == v:
                    continue
                out.append("%s = (%s)(%s);" % (M, tm, rx.sub(rd, e)))
                pend = None
                continue
            if m and m.group(1) == v:
                e = m.group(2)
                if norm(e) == norm(M):
                    continue
                out.append("%s = (%s)(%s);" % (M, tm, rx.sub(rd, e)))
                pend = 1
                continue
            out.append(rx.sub(rd, ln))
        if any(rx.search(x) for x in out):
            return None
        res = [x for x in out if not (STORE.match(x) and norm(STORE.match(x).group(2)) == norm(M) == norm(STORE.match(x).group(1)))]
        o.body = res
        o.decl = [d for d in o.decl if not rx.search(d)]
        return o
    return f


# ---- one result variable
RET = re.compile(r"^return (.*);$")


def returns(n):
    """is there a return in this node (not counting those inside loops, which stay)"""
    if isinstance(n, str):
        return bool(RET.match(n))
    return isif(n) and any(returns(x) for x in n[1] + (n[2] or []))


def always(L):
    """does every way through the list end with a return"""
    return bool(L) and (isinstance(L[-1], str) and bool(RET.match(L[-1])) or
                        isif(L[-1]) and L[-1][2] is not None and always(L[-1][1]) and always(L[-1][2]))


def ends(L, R):
    """the statements from here to the end of the function with `R = X;` for every `return X;`, or None"""
    out = []
    for i, n in enumerate(L):
        if isinstance(n, str):
            m = RET.match(n)
            if m:
                p = DEF.match(out[-1]) if out and isinstance(out[-1], str) else None
                x = m.group(1)
                if p and p.group(1)[0] == "v" and bare2(x) == p.group(1):
                    out.pop()                                 # v = E; return v;
                    x = p.group(2)
                return out + ["%s = %s;" % (R, x)]
            out.append(n)
            continue
        if not returns(n):
            out.append(n)
            continue
        if not isif(n):
            return None
        rest, A, B = L[i + 1:], n[1], n[2] or []
        ja, jb = always(A), always(B)
        if not (ja or jb) and rest and not (len(rest) == 1 and isinstance(rest[0], str)):
            return None
        a, b = ends(A + ([] if ja else rest), R), ends(B + ([] if jb else rest), R)
        if a is None or b is None:
            return None
        out.append([n[0], a, b or None, "}"] if a else ["if (%s) {" % deny(cond(n)), b, None, "}"])
        return out
    return out


def without(L, ln):
    """the tree without a line; arms that become empty go away"""
    out = []
    for n in L:
        if isinstance(n, str):
            if n != ln:
                out.append(n)
        elif isif(n):
            a, b = without(n[1], ln), without(n[2] or [], ln)
            if a:
                out.append([n[0], a, b or None, "}"])
            elif b:
                out.append(["if (%s) {" % deny(cond(n)), b, None, "}"])
            elif CALL.search(n[0]) or "volatile" in n[0] or " = " in n[0]:
                out.append([n[0], [], None, "}"])
        else:
            out.append(n)
    return out


def values(s):
    """texts of the returned constants, most frequent first, and the number of return statements"""
    V = [RET.match(x).group(1) for x in s.body if RET.match(x)]
    C = [x for x in V if re.fullmatch(r"(?:\((?:[suf]\d|P)\))*-?[\d.]+\w*", x)]
    return sorted(set(C), key=lambda x: (-C.count(x), C.index(x))), len(V)


def leaving(s, R, d, late):
    """the body with one variable for the result, whatever its flow (loops, jumps, switches): `R = X; goto end;` on every
    way.  The jumps are gone in the compiler's first list; what stays is the lifetime of R, from its first value on: it
    keeps rax busy in the allocator's walk (NColDeterminePhysregAvail 10069570)"""
    E = "L%d" % (1 + max([int(x) for x in re.findall(r"\bL(\d+)\b", "\n".join(s.body))] + [0]))
    out = []
    same = rcread_bare(d) if d is not None else None
    for i, ln in enumerate(s.body):
        m, c = RET.match(ln), None
        if m is None:
            c = re.match(r"^if \((.*)\) return (.*);$", ln)
        if m is None and c is None:
            out.append(ln)
            continue
        x = m.group(1) if m else c.group(2)
        if c:
            out.append("if (%s) {" % c.group(1))
        elif out:
            p = DEF.match(out[-1])
            if p and p.group(1)[0] == "v" and bare2(x) == p.group(1):
                out.pop()                                     # v = E; return v;
                x = p.group(2)
        if same is None or rcread_bare(x) != same:
            out.append("%s = %s;" % (R, x))
        if c or i < len(s.body) - 1:
            out.append("goto %s;" % E)
        if c:
            out.append("}")
    out += ["%s: ;" % E, "return %s;" % R]
    if d is not None:
        j = 0
        if late:
            n = at = 0
            for i, x in enumerate(out):
                if x.startswith("}"):
                    n -= 1
                if n == 0:
                    at = i
                if re.search(r"\b(%s|%s)\b" % (R, E), x):
                    j = at
                    break
                if x.endswith("{"):
                    n += 1
            if not j:
                return None
        out.insert(j, "%s = %s;" % (R, d))
    return out


def rcread_bare(x):
    """a constant without its casts"""
    return re.sub(r"\((?:[suf]\d|P)\)", "", x).strip("() ")


def result(d=None, late=False):
    """returns on several ways came from one variable that is returned at the end (FgEarlyTailDup copies the return,
    FgReturnValueMerge); d: its value before anything else, late: set in front of the first test instead of at the top"""
    def f(s):
        m = re.match(r'^(?:extern "C" )?(\w+) rt_fn\(', s.head[-1])
        if m is None or m.group(1) == "void":
            return None
        R = s.new()
        t = None if any(re.search(r"\bgoto\b", x) for x in s.body) else ends(tree(s), R)
        if t is None:
            t = leaving(s, R, d, late)
            return t and made(s, t, ["    %s %s;" % (m.group(1), R)])
        if d is not None:
            ln = "%s = %s;" % (R, d)
            t = without(t, ln)
            j = 0
            if late:
                j = next((i for i, x in enumerate(t) if re.search(r"\b%s\b" % R, "\n".join(lines([x])))), len(t))
                if not j:
                    return None
            t.insert(j, ln)
        t.append("return %s;" % R)
        return made(s, t, ["    %s %s;" % (m.group(1), R)])
    return f


# ---- volatile places
PLACE = re.compile(r"\*\((\w+)\*\)")
LOCKED = re.compile(r"\b_Interlocked\w+\(")


def operand(t, i):
    """end of the operand that starts at t[i]: casts and stars, then a bracket or a name"""
    while i < len(t):
        m = re.match(r"\((?:[suf]\d|P|PC|B\d+\*|\w+\*)\)|\*(?=\()", t[i:])
        if m and not (m.group(0)[0] == "(" and t[i + m.end():i + m.end() + 1] in ("", " ", ")", ",", ";")):
            i += m.end()
            continue
        if t[i] == "(":
            i = match(t, i) + 1
        else:
            m = re.match(r"&?[\w.]+", t[i:])
            if not m:
                return None
            i += m.end()
        return i
    return None


def memory(t):
    """[(start, end, type, address text without casts)] of the plain accesses in a text"""
    out = []
    for m in PLACE.finditer(t):
        e = operand(t, m.end())
        if e and m.group(1) in SIZE:
            out.append((m.start(), e, m.group(1), norm(t[m.end():e])))
    return out


def unshared(s):
    """places that are read although their value is still known from an earlier read: only a volatile place is loaded
    again (MscConvertVolatileOps); and the places of interlocked operations"""
    out = []
    for ln in s.body:
        for m in LOCKED.finditer(ln):
            j = m.end()
            q = re.match(r"\((?:unsigned )?\w+ (?:volatile )?\*\)", ln[j:])
            e = operand(ln, j + q.end()) if q else None
            if e:
                a = norm(ln[j + q.end():e])
                if a not in out:
                    out.append(a)
    ctx = rcmem.of(s)
    fl = Flow(tree(s))
    N = len(fl.text)
    pred = [[] for _ in range(N)]
    for k in range(N):
        for q in fl.succ[k]:
            pred[q].append(k)
    reads = {}
    for k, t in enumerate(fl.text):
        w = STORE.match(t)
        for a, b, T, x in memory(t):
            if not (w and a == 0 and b == w.end(1)):
                reads.setdefault((x, T), []).append((k, t[a:b]))
    for (x, T), R in reads.items():
        if x in out:
            continue
        if len(R) != len({k for k, _t in R}):
            out.append(x)
            continue
        if len(R) < 2:
            continue
        P = rcmem.refs(R[0][1], ctx)
        gen = {k for k, _t in R}
        kill = {k for k in range(N) if rcmem.kills(fl.text[k], R[0][1], P, ctx) or CALL.search(fl.text[k])}
        inn = [True] * N
        inn[fl.first] = False
        ch = True
        while ch:
            ch = False
            for k in range(N - 1, -1, -1):
                v = k != fl.first and bool(pred[k]) and all((inn[p] or p in gen) and p not in kill for p in pred[k])
                if v != inn[k]:
                    inn[k] = v
                    ch = True
        if any(inn[k] for k in gen):
            out.append(x)
    return out


def volatile(x):
    def f(s):
        o, n = s.copy(), 0
        for j, ln in enumerate(o.body):
            for a, b, T, y in sorted(memory(ln), reverse=True):
                if y == x:
                    ln = ln[:a] + "*(volatile %s*)" % T + ln[a + len("*(%s*)" % T):]
                    n += 1
            o.body[j] = ln
        return o if n else None
    return f


# ---- order of an exchange, statements in front of a test
KEEP = re.compile(r"^(v\d+) = \1 \? \1 : \1;$")
WHERE = re.compile(r"^(?:\([suf]\d\)|\()*(?:\*\((?:volatile )?\w+\*\)|v\d+\.|DAT_|[av]\d+\)*$)")
ASSIGN = re.compile(r"^(?:auto )?(.+?) = (?!=)(.+);$")
CLASS = {(1, 1): "s1", (1, 2): "s2", (1, 4): "s4", (1, 8): "s8", (2, 1): "u1", (2, 2): "u2", (2, 4): "u4", (2, 8): "u8",
         (5, 4): "f4", (5, 8): "f8"}


def fits(s, M):
    """the cast that makes a value fit the place M"""
    m = re.match(r"^\*\((?:volatile )?(\w+)\*\)", M)
    if m:
        return "(%s)" % m.group(1)
    m = re.search(r"\.m\d+_(\d+)_(\d+)\.f$", M)
    if m:
        T = CLASS.get((int(m.group(1)), int(m.group(2))))
        return "(%s)" % T if T else ""
    T = s.type(M)[0] if re.match(r"^v\d+$", M) else s.formals().get(M) if re.match(r"^a\d+$", M) else None
    return "(%s)" % T if T else ""


def exchanges(s):
    """[(lines, t, T, X, Y)] of `t = X; X = Y; Y = t;`, also with both values loaded first (`t = X; u = Y; X = u; Y = t;`) and
    when the scheduler has mixed the lines with others that do not touch the places"""
    B, out, used = s.body, [], set()
    ctx = None
    one = lambda v: sum(bool(re.search(r"\b%s\b" % v, x)) and not KEEP.match(x) for x in B) == 2
    for i, ln in enumerate(B):
        a = DEF.match(ln)
        if i in used or not a or a.group(1)[0] != "v" or CALL.search(ln) or not WHERE.match(a.group(2)):
            continue
        t, X = a.group(1), a.group(2)
        T, arr = s.type(t)
        if not T or arr:
            continue
        E = i
        while E < len(B) and E < i + 30 and ASSIGN.match(B[E]) and not B[E].startswith(("if ", "for ", "while ", "do ", "}", "{")):
            E += 1
        R = [n for n in range(i + 1, E) if n not in used]
        keeps = lambda v: [n for n in R if KEEP.match(B[n]) and KEEP.match(B[n]).group(1) == v]
        M = {n: ASSIGN.match(B[n]) for n in R}
        k = next((n for n in R if norm(M[n].group(2)) == t and not CALL.search(B[n])), None)       # Y = t
        if k is None or any(re.search(r"\b%s\b" % t, B[n]) for n in R if n < k and n not in keeps(t)):
            continue
        Y = M[k].group(1)
        if norm(X) == norm(Y) or not WHERE.match(Y):
            continue
        L = None
        for n in R:                                           # X = Y  or  X = u
            if n == k or norm(M[n].group(1)) != norm(X) or CALL.search(B[n]):
                continue
            v = norm(M[n].group(2))
            if v == norm(Y) and n < k:
                L = [i, n, k] + keeps(t)
            elif re.match(r"^v\d+$", v) and v != t and one(v):
                h = next((q for q in R if DEF.match(B[q]) and DEF.match(B[q]).group(1) == v and norm(DEF.match(B[q]).group(2)) == norm(Y)), None)
                if h is not None and h < n and h < k:
                    L = [i, h, n, k] + keeps(t) + keeps(v)
            break
        if L is None:
            continue
        ctx = ctx or rcmem.Ctx(s.head, B, s.decl)
        if any(m < n and rcmem.clash(B[m], B[n], ctx) for m in range(i, max(L)) if m not in L for n in L):
            continue
        used |= set(L)
        out.append((L, t, T, X, Y))
    G = {}
    for L, t, _T, _X, _Y in out:
        G.setdefault(t, set()).update(L)
    return [p for p in out if all(n in G[p[1]] for n, x in enumerate(B) if re.search(r"\b%s\b" % p[1], x))]


def exchange(turn, one=False):
    """t = X; X = Y; Y = t;  against  t = Y; Y = X; X = t;  for the exchanges in turn; one: the same temporary for all"""
    def f(s):
        P = exchanges(s)
        if not P or max(turn or [0]) >= len(P) or one and len({p[2] for p in P}) > 1:
            return None
        new, drop = {}, set()
        for n, (L, t, T, X, Y) in enumerate(P):
            u = P[0][1] if one else t
            if n in turn:
                X, Y = Y, X
            new[L[0]] = ["%s = (%s)%s;" % (u, T, X), "%s = %s%s;" % (X, fits(s, X), Y), "%s = %s%s;" % (Y, fits(s, Y), u)]
            drop |= set(L[1:])
        o = s.copy()
        o.body = [y for n, ln in enumerate(s.body) if n not in drop for y in new.get(n, [ln])]
        if o.body == s.body:
            return None
        live = set(re.findall(r"\bv\d+\b", "\n".join(o.body)))
        o.decl = [d for d in o.decl if not re.match(r"^.*\b(v\d+);$", d) or re.match(r"^.*\b(v\d+);$", d).group(1) in live]
        return o
    return f


def swaps(s):
    """[(name, turned exchanges, one temporary)]"""
    n = len(exchanges(s))
    if not n:
        return []
    S = [[k for k in range(n) if m >> k & 1] for m in range(1 << n)] if n <= 3 else [[]] + [[k] for k in range(n)] + [list(range(n))]
    return [("swap %s%s" % (",".join(map(str, t)) or "none", " one" * one), t, one) for one in (False, True)[:1 + (n > 1)] for t in S]


def canhead(L, i, up):
    p = L[i - 1] if i else None
    return isif(L[i]) and isinstance(p, str) and p.endswith(";") and not JUMP.match(p) and not p.endswith(": ;") and \
        " = " in p


def head(k):
    """`S; if (C) { A } else { B }` came from S in both arms (FgTryHeadMerge)"""
    def f(s):
        t = tree(s)
        w = at(t, k, canhead)
        if w is None:
            return None
        L, i, _up = w
        S, n = L[i - 1], L[i]
        m = DEF.match(S) or STORE.match(S)
        c = n[0]
        if m is None or DEF.match(S) and re.search(r"\b%s\b" % m.group(1), c) or \
                STORE.match(S) and (CALL.search(c) or rcmem.kills(S, c, rcmem.refs(c, rcmem.of(s)), rcmem.of(s))) or \
                CALL.search(S) and PLACE.search(c) or " = " in c:
            return None
        if n[2] is None:
            rest = L[i + 1:]
            if n[1] and isinstance(n[1][-1], str) and JUMP.match(n[1][-1]) and rest:
                n[1] = [S] + n[1]
                L[i - 1:i + 1] = [n, S]
                return made(s, t)
            return None
        n[1], n[2] = [S] + n[1], [S] + n[2]
        del L[i - 1]
        return made(s, t)
    return f


def falls(A):
    """does the way through the statements A leave them at the end"""
    if not A:
        return True
    x = A[-1]
    if isinstance(x, str):
        return not JUMP.match(x)
    if isif(x) and x[2] is not None:
        return falls(x[1]) or falls(x[2])
    return not x[0].startswith("for (;;")


def cantail(L, i, up):
    return isif(L[i]) and i + 1 < len(L) and isinstance(L[i + 1], str) and not JUMP.match(L[i + 1]) and not re.match(r"^L\d+:", L[i + 1]) and \
        (falls(L[i][1]) or L[i][2] is not None and falls(L[i][2]))


def tail(k, put=False):
    """`if (C) { A } else { B } S;` came from S at the end of both arms (FgTryTailMerge, FgTryCommonTailMerge).  put: a
    variable that only hands a value to S is written into it"""
    def f(s):
        t = tree(s)
        w = at(t, k, cantail)
        if w is None:
            return None
        L, i, _up = w
        n, S = L[i], L[i + 1]
        fl = Flow(t)
        q = next((j for j, r in enumerate(fl.ref) if r is not None and r[0] is L and r[1] == i + 1), None)
        A = [n[1], n[2] if n[2] is not None else []]
        new, hit = [], 0
        for B in A:
            B, x = list(B), S
            if falls(B):
                while put and B and isset(B[-1]):
                    m = DEF.match(B[-1])
                    v = m.group(1)
                    T, arr = s.type(v)
                    if v[0] != "v" or T is None or arr or q is None or live(fl, v)[q] or not re.search(r"\b%s\b" % v, x) or \
                            DEF.match(x) and DEF.match(x).group(1) == v:
                        break
                    x = re.sub(r"\b%s\b" % v, lambda _m: "((%s)(%s))" % (T, m.group(2)), x)
                    B.pop()
                    hit += 1
                B.append(x)
            new.append(B)
        if put and not hit:
            return None
        L[i:i + 2] = [[n[0], new[0], new[1] or None, "}"]]
        return made(s, t)
    return f


def tails(k, n):
    """the n statements behind the if"""
    def f(s):
        for _ in range(n):
            s = s and tail(k)(s)
        return s
    return f


# ---- a loop left through a flag in its condition
CONST = re.compile(r"^(?:\((?:[su]\d|P)\))*(-?\d+)(?:ui64|i64|u)?$")


def isloop(n):
    return not isinstance(n, str) and n[0].startswith(("do {", "while (", "for ("))


def constant(t):
    """value of an assignment `v = K;`, None = not a constant"""
    m = DEF.match(t)
    m = m and CONST.match(m.group(2))
    return int(m.group(1)) if m else None


def exits(fl, L, i):
    """(node of the loop's condition, texts of the statements that lead to the place behind the loop L[i], that place)"""
    n = L[i]
    c = next((k for k, r in enumerate(fl.ref) if r is not None and r[0] is L and r[1] == i and r[2] is not None), None)
    if c is None:
        return None
    if n[0].startswith("for (;;"):
        e = next((fl.succ[k][0] for k, r in enumerate(fl.ref) if r is not None and fl.text[k] == "break;" and fl.succ[k] and
                  within(n[1], r[0])), None)
        if e is None:
            return None
    else:
        e = fl.succ[c][1]
    W, at_, seen = {"break;"}, e, set()
    while at_ not in seen:
        seen.add(at_)
        x = fl.text[at_]
        m = re.match(r"^(L\d+): ;$", x)
        if m:
            W.add("goto %s;" % m.group(1))
        elif JUMP.match(x):
            W.add(x)
        if not m and not x.startswith("goto") or not fl.succ[at_]:
            break
        at_ = fl.succ[at_][0]
    for lab, k in fl.lab.items():                             # a label in front of the same return
        while re.match(r"^L\d+: ;$", fl.text[k]) and fl.succ[k]:
            k = fl.succ[k][0]
        if fl.text[k] in W and LEAVE.match(fl.text[k]):
            W.add("goto %s;" % lab)
    return c, W, e


def within(P, Q):
    """is the list Q part of the list P, outside of loops and switches inside P"""
    if P is Q:
        return True
    return any(isif(x) and (within(x[1], Q) or x[2] is not None and within(x[2], Q)) for x in P)


def flagged(fl, L, i):
    """[(variable or None, its value while the loop runs, value on the way out, nodes of the ways out)] of the loop L[i]"""
    x = exits(fl, L, i)
    if x is None:
        return []
    c, W, _e = x
    ways = [k for k, r in enumerate(fl.ref) if r is not None and fl.text[k] in W and within(L[i][1], r[0])]
    if not ways:
        return []
    out = []
    for v in dict.fromkeys(DEF.match(t).group(1) for t in fl.text if constant(t) is not None):
        inn, _de = reaching(fl, v)
        K = {constant(fl.text[d]) if d >= 0 else None for d in inn[c]}
        if len(K) != 1 or None in K:
            continue
        k0 = K.pop()
        by = {}
        for w in ways:
            Q = {constant(fl.text[d]) if d >= 0 else None for d in inn[w]}
            if len(Q) == 1 and None not in Q and Q != {k0}:
                by.setdefault(Q.pop(), []).append(w)
        out += [(v, k0, k1, w) for k1, w in by.items()]
    return out + [(None, 0, 1, ways)]


def guard(P, out, test):
    """the statements P with the ways out (positions in out) led to the end of P: 0 no way out, 1 some, 2 every way"""
    for j, n in enumerate(P):
        if isinstance(n, str):
            if (id(P), j) in out:
                P[j:] = [out[id(P), j]] if out[id(P), j] else []
                return 2
            continue
        if not isif(n):
            continue
        a = guard(n[1], out, test)
        b = guard(n[2], out, test) if n[2] is not None else 0
        if not a and not b:
            continue
        rest = P[j + 1:]
        if not rest:
            return 2 if a == b == 2 else 1
        del P[j + 1:]
        if a == b == 2:
            return 2
        if a == 2 and b == 0:
            if n[2] is None or falls(n[2]):
                n[2] = (n[2] or []) + rest
        elif b == 2 and a == 0:
            if falls(n[1]):
                n[1] += rest
        else:
            P.append(["if (%s) {" % test, rest, None, "}"])
        return 1
    return 0


def flag(k, v, k1):
    """a way that leaves the loop k with v = k1 set came from a test of v in the loop's condition: the way was led past the
    test because its outcome was known (GoptConstantFoldCompareBlk).  v None = a flag that is gone in the bytes"""
    def f(s):
        t = tree(s)
        w = at(t, k, lambda L, i, up: isloop(L[i]))
        if w is None:
            return None
        L, i, _up = w
        fl = Flow(t)
        F = next((x for x in flagged(fl, L, i) if x[0] == v and x[2] == k1), None)
        if F is None:
            return None
        _v, k0, _k1, ways = F
        extra = []
        name = v
        if v is None:
            name = s.new()
            extra = ["s1 %s;" % name]
        out = {(id(fl.ref[x][0]), fl.ref[x][1]): "%s = 1;" % name if v is None else "" for x in ways}
        test = "%s == %d" % (name, k0)
        n = L[i]
        guard(n[1], out, test)
        if n[0].startswith("do {"):
            m = re.match(r"^\} while \((.*)\);$", n[3])
            if not m:
                return None
            n[3] = "} while (%s);" % (test if m.group(1) in ("1", "true") else "%s && (%s)" % (test, m.group(1)))
        elif n[0].startswith("while ("):
            m = re.match(r"^while \((.*)\) \{$", n[0])
            n[0] = "while (%s) {" % (test if m.group(1) in ("1", "true") else "%s && (%s)" % (test, m.group(1)))
        elif n[0].startswith("for (;;"):
            n[0] = "while (%s) {" % test
        else:
            return None
        if v is None:
            L.insert(i, "%s = 0;" % name)
        return made(s, t, extra)
    return f


def flags(s):
    """[(name, place of the loop, variable, value on the way out)]"""
    t = tree(s)
    fl, M = None, []
    for k, (L, i, _up) in list(places_of(t)):
        if not isloop(L[i]):
            continue
        fl = fl or Flow(t)
        for v, _k0, k1, _w in flagged(fl, L, i):
            M.append(("flag %s %s%s" % (v or "new", k[0][:30], " #%d" % k[1] if k[1] else ""), k, v, k1))
    return M


# ---- one variable or two
def live(fl, v):
    """nodes at whose end v is still needed"""
    rx, st = re.compile(r"\b%s\b" % v), re.compile(r"(?<![\w.)])%s = (?!=)" % v)
    N = len(fl.text)
    use = [bool(rx.search(st.sub("", t))) for t in fl.text]
    de = [bool(DEF.match(t)) and DEF.match(t).group(1) == v for t in fl.text]
    inn, ch = [False] * N, True
    out = [False] * N
    while ch:
        ch = False
        for k in range(N):
            o = any(inn[q] for q in fl.succ[k])
            i = use[k] or o and not de[k]
            if o != out[k] or i != inn[k]:
                out[k], inn[k], ch = o, i, True
    return out


def reaching(fl, v):
    """definitions of v that reach the entry of every node (-1 = the value at the entry)"""
    de = [bool(DEF.match(t)) and DEF.match(t).group(1) == v for t in fl.text]
    inn, todo = [set() for _ in fl.text], [fl.first]
    inn[fl.first].add(-1)
    while todo:
        k = todo.pop()
        o = {k} if de[k] else inn[k]
        for q in fl.succ[k]:
            if not o <= inn[q]:
                inn[q] |= o
                todo.append(q)
    return inn, de


def splits(s):
    """(variable, number of the assignment) whose value is used on its own before it meets another one"""
    fl, B, out = Flow(tree(s)), "\n".join(s.body), []
    for v in dict.fromkeys(m.group(1) for m in map(DEF.match, s.body) if m and m.group(1)[0] == "v" and "." not in m.group(1)):
        if "&" + v in B or s.type(v)[0] is None or s.type(v)[1]:
            continue
        rx = re.compile(r"\b%s\b" % v)
        if len(re.findall(r"(?<![\w.)])%s = (?!=)" % v, B)) != sum(bool(DEF.match(x)) and DEF.match(x).group(1) == v for x in s.body):
            continue                                          # assigned inside a condition
        inn, de = reaching(fl, v)
        D = [k for k in range(len(de)) if de[k]]
        if len(D) < 2:
            continue
        use = [bool(rx.search(DEF.match(t).group(2) if de[k] else t)) for k, t in enumerate(fl.text)]
        D.sort(reverse=True)                                  # the nodes are numbered from the end of the text
        for n, d in enumerate(D):
            own = [k for k in range(len(use)) if use[k] and inn[k] == {d}]
            if own and any(use[k] and d in inn[k] and len(inn[k]) > 1 for k in range(len(use))):
                out.append((v, n))
    return out


def apart(v, n):
    """the copy that PpEliminateMoves / the allocator merged at a join: a variable of its own for the n-th assignment of
    v, copied to v where the ways meet"""
    def f(s):
        if (v, n) not in splits(s):
            return None
        t = tree(s)
        fl = Flow(t)
        inn, de = reaching(fl, v)
        d = sorted((k for k in range(len(de)) if de[k]), reverse=True)[n]
        lv = live(fl, v)
        rx, u = re.compile(r"\b%s\b" % v), s.new()
        ends = []
        for k in range(len(de)):
            if not (k == d or inn[k] == {d} and not de[k]):
                continue
            for j, q in enumerate(fl.succ[k]):
                if inn[q] != {d} and lv[k] and (rx.search(DEF.match(fl.text[q]).group(2) if de[q] else fl.text[q]) or lv[q] and not de[q]):
                    ends.append((k, j, q))
        ins, arms = {}, []
        for k, j, q in ends:
            L, i, part = fl.ref[k]
            x = L[i]
            if isinstance(x, str):
                ins[(id(L), i)] = (L, i, bool(JUMP.match(x)) or x.startswith("goto"))
            elif isif(x) and part == 0 and x[2] is None and j == 1:
                arms.append(x)
            else:
                return None
        for k in range(len(de)):                              # the uses that see only this value
            if fl.ref[k] is None or not (k == d or inn[k] == {d}):
                continue
            L, i, part = fl.ref[k]
            if isinstance(L[i], str):
                m = DEF.match(L[i])
                if de[k]:
                    e = m.group(2) if k == d else rx.sub(u, m.group(2))
                    L[i] = "%s = %s;" % (u if k == d else v, e)
                else:
                    L[i] = rx.sub(u, L[i])
            else:
                L[i][part] = rx.sub(u, L[i][part])
        for x in arms:
            x[2] = ["%s = %s;" % (v, u)]
        for (_a, i), (L, _i, before) in sorted(ins.items(), key=lambda q: -q[0][1]):
            L.insert(i if before else i + 1, "%s = %s;" % (v, u))
        return made(s, t, ["    %s %s;" % (s.type(v)[0], u)])
    return f


def own(w, v):
    """w = f(v) where v is not needed any more: the same variable assigned again.  v is a parameter as well: its new value is written into
    it.  The two registers have the same width, the class (pointer, signed, unsigned) is a guess of the lifter: it follows the one variable"""
    def f(s):
        T, U = s.type(w), s.type(v) if v[0] == "v" else (s.formals().get(v), False)
        if T != U and not T[1] and not U[1] and T[0] in rctype.SIZE and U[0] in rctype.SIZE and rctype.SIZE[T[0]] == rctype.SIZE[U[0]]:
            x, X = (w, U[0]) if T[0] == "P" or U[0] != "P" and w[0] == "v" and v[0] == "a" else (v, T[0])
            s = rctype.retype(x, X)(s)
            if s is None:
                return None
            T, U = s.type(w), s.type(v) if v[0] == "v" else (s.formals().get(v), False)
        B = "\n".join(s.body)
        if T[0] is None or T != U or "&" + w in B or "&" + v in B:
            return None
        fl = Flow(tree(s))
        lw, lv = live(fl, w), live(fl, v)
        for k, t in enumerate(fl.text):
            for a, l in ((w, lv), (v, lw)):
                if re.search(r"(?<![\w.)])%s = (?!=)" % a, t) and l[k]:
                    return None
        if v[0] == "a" and lw[fl.first] and not DEF.match(fl.text[fl.first]):
            return None
        o = s.copy()
        o.body = [re.sub(r"\b%s\b" % w, v, x) for x in s.body]
        o.decl = [d for d in o.decl if not re.match(r"^.*\b%s;$" % w, d)]
        o.body = [x for x in o.body if not (DEF.match(x) and DEF.match(x).group(1) == v and bare2(DEF.match(x).group(2)) == v)]
        return o
    return f


SIMPLE = re.compile(r"^(?!return\b|goto\b|break;|continue;|L\d+:|switch\b).*;$")


def value_of(A, v, T):
    """the arm A as one expression with the value it leaves in v; None = it does more than an expression can"""
    if not A:
        return None
    x = A[-1]
    if isinstance(x, str):
        m = DEF.match(x)
        if not m or m.group(1) != v or x.startswith("auto "):
            return None
        e = m.group(2)
    else:
        if not isif(x) or x[2] is None:
            return None
        a, b = value_of(x[1], v, T), value_of(x[2], v, T)
        if a is None or b is None:
            return None
        e = "%s ? (%s)(%s) : (%s)(%s)" % (cond(x), T, a, T, b)
    for y in A[:-1]:
        if not isinstance(y, str) or not SIMPLE.match(y) or y.startswith("auto ") or re.search(r"\b%s\b" % v, y):
            return None
    return ", ".join([y[:-1] for y in A[:-1]] + ["(%s)(%s)" % (T, e)]) if len(A) > 1 else e


def chosen(s, t, L, i, sizes=("s1", "u1", "s2", "u2", "s4", "u4", "s8", "u8", "f4", "f8", "P")):
    """(v, first index, expression, reads behind it) when the test L[i] only chooses the value of one variable"""
    x = L[i]
    last = x[1][-1] if x[1] else ""
    while not isinstance(last, str):
        last = last[1][-1] if last[1] else ""
    m = DEF.match(last)
    if not m or m.group(1)[0] != "v":
        return None
    v = m.group(1)
    T, arr = s.type(v)
    if T not in sizes or arr or any("&" + v in y for y in s.body) or re.search(r"\b%s\b" % v, cond(x)):
        return None
    a, k = value_of(x[1], v, T), i
    if a is None:
        return None
    if x[2] is not None:
        b = value_of(x[2], v, T)
    else:
        q = L[i - 1] if i else ""
        m = DEF.match(q) if isinstance(q, str) else None
        if not m or m.group(1) != v or q.startswith("auto ") or CALL.search(q) or re.search(r"\b%s\b" % v, a):
            e = [DEF.match(y).group(2) for y in s.body if DEF.match(y) and DEF.match(y).group(1) == v]     # a constant that stands in v from
            e = [y for y in e if y != a]                                                                    # further up: `v = c ? a : 1`, the
            if len(e) != 1 or rctype.number(e[0]) is None:                                                  # register has the 1 already
                return None
            b = e[0]
        else:
            b, k = m.group(2), i - 1
    if b is None:
        return None
    n = sum(len(re.findall(r"\b%s\b" % v, y)) - (1 if DEF.match(y) and DEF.match(y).group(1) == v else 0) for y in s.body)
    return v, k, "%s ? (%s)(%s) : (%s)(%s)" % (cond(x), T, a, T, b), n


def choice(k, put):
    """the value two ways leave in one variable came from `c ? a : b`: a nameless temporary of the front end (symbol kind 3).
    Read inside an expression it stays nameless (GoptCanCopyValue, the allocator's order), assigned to a variable its
    definitions write that variable (GoptReverseCopyProp) unless something in between forbids it"""
    def f(s):
        t = tree(s)
        w = at(t, k, lambda L, i, up: isif(L[i]))
        if w is None:
            return None
        L, i, _up = w
        c = chosen(s, t, L, i)
        if c is None:
            return None
        v, j, e, n = c
        if not put:
            L[j:i + 1] = ["%s = %s;" % (v, e)]
            return made(s, t)
        if n != 1 or i + 1 >= len(L):
            return None
        rx = re.compile(r"(?<![\w.&])%s\b" % v)
        for q in range(i + 1, len(L)):
            y = L[q]
            h = y if isinstance(y, str) else y[0]
            if rx.search(h):
                if not isinstance(y, str) and not isif(y):
                    return None                               # a loop's condition is evaluated again
                g = rx.sub(lambda m: "(" + e + ")", h)
                if isinstance(y, str):
                    L[q] = g
                else:
                    y[0] = g
                del L[j:i + 1]
                return made(s, t)
            if not isinstance(y, str) or not SIMPLE.match(y) or CALL.search(y):
                return None
        return None
    return f


PUT = re.compile(r"^\*\((volatile )?([su][1248]|f[48])\*\)(.*?) = (.*);$")
NIL = re.compile(r"^memset\(\(void\*\)(.*), \(int\)0, \(size_t\)([1248])i64\);$")


def common(x):
    """how many last statements are the same in both arms, casts of constants aside"""
    q, plain = 0, lambda y: re.sub(r"\([su][1248]\)(?=(?:\([su][1248]\))*-?\d+\b)", "", y)
    while q < min(len(x[1]), len(x[2])) and isinstance(x[1][-1 - q], str) and isinstance(x[2][-1 - q], str) and \
            plain(x[1][-1 - q]) == plain(x[2][-1 - q]):
        q += 1
    return q


def bothways(L, i, up):
    """an if whose two ways go on at the same place, as [head, arm, other arm]; `if (c) { A; return; } B; return;` counts as well.
    -> (node, how many statements behind the if belong to it, the jump that has to stand behind it or None)"""
    x = L[i]
    if not isif(x) or x[2] is not None or not x[1] or not isinstance(x[1][-1], str) or not JUMP.match(x[1][-1]):
        return x, 0, None
    j, R = x[1][-1], L[i + 1:]
    if R and R[-1] == j:
        return [x[0], x[1][:-1], R[:-1]] + x[3:], len(R), j
    return ([x[0], x[1][:-1], R] + x[3:], len(R), None) if R and up == j else (x, 0, None)


def puts(L, i, up=None):
    """the matches of the two stores when both arms end with a store to the same place, or None.  `xor eax,eax; mov [m],al` alone is
    read as memset; beside `mov eax,1; mov [m],al` it is the other half of `*m = c ? 1 : 0`"""
    x = bothways(L, i, up)[0]
    if not isif(x) or not x[1] or not x[2]:
        return None
    q = common(x) + 1                                         # (statements equal in both arms may stand behind the stores)
    if len(x[1]) < q or len(x[2]) < q or not isinstance(x[1][-q], str) or not isinstance(x[2][-q], str):
        return None
    R = [PUT.match(y[-q]) for y in x[1:3]]
    for j in (0, 1):
        z, o = NIL.match(x[1 + j][-q]), R[1 - j]
        if R[j] is None and z and o and int(o.group(2)[1]) == int(z.group(2)):
            R[j] = PUT.match("*(%s%s*)%s = (%s)0;" % (o.group(1) or "", o.group(2), z.group(1), o.group(2)))
    a, b = R
    return R if a and b and a.groups()[1:3] == b.groups()[1:3] and a.group(4) != b.group(4) else None


def canbehind(L, i, up=None):
    return puts(L, i, up) is not None


def behind(k, temp):
    """`if (c) { A *p = x; } else { B *p = y; }` came from ONE store behind the ways: the value was chosen first.  The block with the store
    is short, so it is copied to both ways when a jump leaves it (rc_passes: tail duplication), and each copy gets its own value.
    temp: the value is nameless, `*p = c ? (A, x) : (B, y)` (operator new with its test: `*p = q ? (construct, q) : 0`)"""
    def f(s):
        t = tree(s)
        w = at(t, k, canbehind)
        if w is None:
            return None
        L, i, up = w
        a, b = puts(L, i, up)
        n, took, jump = bothways(L, i, up)
        L[i] = n
        if took:
            L[i + 1:] = [jump] if jump else []
        q = common(n)
        if q:
            L[i + 1:i + 1] = n[1][-q:]
            n[1], n[2] = n[1][:-q], n[2][:-q]
        T, D = a.group(2), "*(%s%s*)%s" % (a.group(1) or "", a.group(2), a.group(3))
        K = [re.match(r"^(?:\([su]\d\))*(-?\d+)$", m.group(4)) for m in (a, b)]
        if temp and all(K) and T[0] != "f" and len(n[1]) == len(n[2]) == 1:      # two constants: an int, whatever the size of the place
            L[i] = "%s = %s ? %s : %s;" % (D, cond(n), K[0].group(1), K[1].group(1))
            return made(s, t)
        if temp:
            v = s.new()
            x, y = (value_of(A[:-1] + ["%s = %s;" % (v, m.group(4))], v, T) for A, m in ((n[1], a), (n[2], b)))
            if x is None or y is None:
                return None
            L[i] = "%s = %s ? (%s)(%s) : (%s)(%s);" % (D, cond(n), T, x, T, y)
            return made(s, t)
        u = s.new()
        n[1][-1], n[2][-1] = "%s = %s;" % (u, a.group(4)), "%s = %s;" % (u, b.group(4))
        L.insert(i + 1, "%s = %s;" % (D, u))
        return made(s, t, ["    %s %s;" % (T, u)])
    return f


def argument(x, v):
    """(callee's text, number of the argument) when the variable v stands alone as an argument in the statement x"""
    m = re.search(r"(?<=[(,])( ?)(?:\([su][1248]\))*%s(?=[,)])" % v, x)
    if m is None or len(re.findall(r"\b%s\b" % v, x)) != 1:
        return None
    d, n, i = 0, 0, m.start() - 1
    while i >= 0:
        c = x[i]
        d += (c == ")") - (c == "(")
        if d < 0:
            break
        n += d == 0 and c == ","
        i -= 1
    k = re.search(r"(FUN_[0-9a-f]+|\(\((VC\d+)\*\).*\)->v)$", x[:max(i, 0)])
    return (k.group(2) or k.group(1), n, m) if k else None


def canlogic(s, L, i):
    """`if (c) v = 1; else v = 0;` in front of the call that takes v and is its only reader"""
    x = L[i]
    if not isif(x) or i + 1 >= len(L) or not isinstance(L[i + 1], str) or x[2] is None or len(x[1]) != 1 or len(x[2]) != 1 or \
            not isset(x[1][0]) or not isset(x[2][0]):
        return None
    a, b = DEF.match(x[1][0]), DEF.match(x[2][0])
    K = [re.match(r"^(?:\([su]\d\))*([01])$", m.group(2)) for m in (a, b)]
    v = a.group(1)
    if v != b.group(1) or not all(K) or K[0].group(1) == K[1].group(1) or sum(len(re.findall(r"\b%s\b" % v, y)) for y in s.body) != 3:
        return None
    g = argument(L[i + 1], v)
    return g and (g, K[0].group(1) == "1")


def logic(k):
    """`f(a && b)`: a truth value given to a parameter of 1 byte.  The front end writes 1 with 1 byte and 0 with 4 (`mov dl, 1` / `xor edx,
    edx`); a variable of 1 byte clears its own byte, an int one is set with `mov edx, 1` (probes p3, p4)"""
    def f(s):
        t = tree(s)
        w = at(t, k, lambda L, i, up: canlogic(s, L, i))
        if w is None:
            return None
        L, i, _up = w
        (name, n, m), true = canlogic(s, L, i)
        c = cond(L[i]) if true else deny(cond(L[i]))
        y = L[i + 1]
        L[i + 1] = y[:m.start()] + m.group(1) + "(u1)(%s)" % c + y[m.end():]
        del L[i]
        o = made(s, t)
        rx = re.compile(r"^(struct %s : .*\bv\()([^()]*)(\);.*)$" % name if name[0] == "V" else r"^(extern .*\b%s\()([^()]*)(\);.*)$" % name)
        for j, h in enumerate(o.head):
            z = rx.match(h)
            A = z.group(2).split(", ") if z else []
            if n < len(A):
                A[n] = "u1"
                o.head = o.head[:j] + [z.group(1) + ", ".join(A) + z.group(3)] + o.head[j + 1:]
                return o
        return None
    return f


ONES = re.compile(r"\((s2|s4)\)-1\b|(?<![\w.)])-1\b(?!\.)")


def unaliased(v):
    """pointer v as one through which nothing else is reached (`PR`: __restrict), or an ordinary one again.  The compiler takes three kinds
    of pointers that way (WpaBottomUpLocalProcessFunc 1010daf0, WpaBUProcessDefinitions 1010df20, WpaTupIsRestrictCall 10103640):
    the place for an object returned by value, `__restrict` ones, and a variable that only ever holds 0 or the result of a
    `__declspec(restrict)` function (malloc; not operator new).  ComputeSymPointsAtSets 100708f0 gives each an object of its own, so
    accesses through it may pass others"""
    def f(own):
        o = own.copy()
        A, B = (r"\bPR %s\b" % v, "P " + v), (r"\bP %s\b" % v, "PR " + v)
        if not any("__restrict PR;" in x for x in o.head):                # a text stored before the name existed
            o.head = [x.replace("typedef P_* P;", "typedef P_* P; typedef P_* __restrict PR;") for x in o.head]
        if v[0] == "a":
            h = o.head[-1]
            x = next((re.sub(a, b, h) for a, b in (A, B) if re.search(a, h)), h)
            o.head = o.head[:-1] + [x]
            return o if x != h else None
        for i, d in enumerate(own.decl):
            for a, b in (A, B):
                if re.match(a + ";$", d):
                    o.decl[i] = b + ";"
                    return o
        return None
    return f


def frees(s):
    """pointers with an access behind which another place is read or written"""
    B = " ; ".join(s.body)
    P = [v for v, t in s.formals().items() if t in ("P", "PR")] + [m.group(1) for d in s.decl for m in [re.match(r"^PR? (v\d+);$", d)] if m]
    if len(re.findall(r"\*\((?:volatile )?\w+\*\)", B)) < 2 or not any(re.match(r"^\*\(", x) for x in s.body):
        return []
    return [v for v in P if re.search(r"\*\((?:volatile )?\w+\*\)\(?\(s8\)%s\b" % v, B)]


def ones(s):
    """the statements in which the constant of 2 or 4 bytes with all bits set stands"""
    return [i for i, x in enumerate(s.body) if ONES.search(x)]


def unsigned(k=None):
    """-1 as int and 0xffffffff as unsigned are two constants for the compiler: `GrgRewriteImmedAsReg` 10188c00 (which register holds a
    constant) and `Tuple::CmpLeafs` (known values) compare both 4-byte halves, and only the signed one has its upper half set.  So a
    store that keeps the constant although a register holds it (`or r,-1` in front of `lock xadd`), or two registers with it, show that
    the source mixes both.  k: the k-th statement with the constant, None = all"""
    def f(own):
        B, L = list(own.body), ones(own)
        for i in L if k is None else L[k:k + 1]:
            m = re.match(r"^\*\((volatile )?s([24])\*\)(.*) = (?:\(s2\))?-1;$", B[i])
            B[i] = "*(%su%s*)%s = %s;" % (m.group(1) or "", m.group(2), m.group(3), "(u2)65535" if m.group(2) == "2" else "4294967295u") \
                if m else ONES.sub(lambda m: "(u2)65535" if m.group(1) == "s2" else "4294967295u", B[i])
        if B == own.body:
            return None
        o = made(own, B)
        for v in sorted({m.group(1) for x, y in zip(own.body, B) if x != y for m in [DEF.match(y)] if m and rctype.number(m.group(2)) is not None}):
            if rctype.of(o, v) in ("s2", "s4"):               # a variable of the signed type would turn it into -1 again
                o = rctype.retype(v, "u" + rctype.of(o, v)[1])(o) or o
        return o
    return f


def alternatives(s):
    """[(kind, name, function)]"""
    M = [("free", "free " + v, unaliased(v)) for v in frees(s)]
    t = tree(s)
    n = 0
    for k, (L, i, up) in list(places_of(t)):
        x = L[i]
        nm = "%s%s" % (k[0][:44], " #%d" % k[1] if k[1] else "")
        if canshare(L, i, up):
            n += 1
            M.append(("exit", "share return " + nm, share(k)))
        if canpart(L, i, up):
            M.append(("exit", "part return " + nm, part(k)))
        if not isif(x):
            continue
        if cantail(L, i, up):
            M.append(("tail", "tail " + nm, tail(k)))
            M.append(("tail", "tail %s, put" % nm, tail(k, True)))
            m = next((q for q in range(i + 1, len(L)) if not isinstance(L[q], str) or JUMP.match(L[q]) or re.match(r"^L\d+:", L[q])), len(L))
            if m - i > 2:
                M.append(("tail", "tails %d %s" % (min(m - i - 1, 6), nm), tails(k, min(m - i - 1, 6))))
        if cansplit(L, i):
            for inv in (True, False):
                for free in (True, False):
                    M.append(("split", "split%s%s %s" % (" turned" * inv, " free" * free, nm), split(k, inv, free)))
        if x[2] is None and i and isset(L[i - 1]) and \
                any(isinstance(y, str) and y.startswith(DEF.match(L[i - 1]).group(1) + " = ") for y in x[1]):
            M.append(("else", "else " + nm, orelse(k, "in")))
            M.append(("else", "else first " + nm, orelse(k, "first")))
        if x[2]:
            if all(map(isset, x[2])):
                M.append(("else", "default " + nm, orelse(k, "out")))
            if all(map(isset, x[1])):
                M.append(("else", "default other " + nm, orelse(k, "over")))
            M.append(("else", "arms " + nm, orelse(k, "turn")))
        if EQ.match(cond(x)):
            M.append(("known", "known " + nm, known(k)))
        c = chosen(s, t, L, i)
        if c is not None:
            M.append(("choice", "choice " + nm, choice(k, False)))
            if c[3] == 1:
                M.append(("choice", "choice at the use " + nm, choice(k, True)))
        if canlogic(s, L, i):
            M.append(("choice", "truth value given " + nm, logic(k)))
        if canbehind(L, i, up):
            M.append(("behind", "store behind " + nm, behind(k, False)))
            M.append(("behind", "store of the choice " + nm, behind(k, True)))
        if canhead(L, i, up):
            M.append(("head", "head " + nm, head(k)))
    if n > 1:
        M.append(("exit", "share returns", shares))
    import rcways
    M += rcways.alternatives(s, t)
    import rcloop
    for x in rcloop.places(s):
        M.append(("count", "count " + x[:50], rcloop.counted(x)))
        M.append(("count", "count %s, address first" % x[:50], rcloop.counted(x, True)))
    V, n = values(s)
    if n > 1:
        M.append(("result", "result", result()))
        for d in V[:3]:
            M.append(("result", "result = " + d, result(d)))
            M.append(("result", "result = %s late" % d, result(d, True)))
    for nm, k, v, k1 in flags(s):
        M.append(("flag", nm, flag(k, v, k1)))
        if n > 1 or "return" in "".join(x for x in s.body if x.startswith("return")):
            M.append(("flag", nm + ", share", both(flag(k, v, k1), shares)))
    for x in unshared(s):
        M.append(("volatile", "volatile " + x[:50], volatile(x)))
    for nm, k, one in swaps(s):
        M.append(("swap", nm, exchange(k, one)))
    for ln in s.body:
        m = DEF.match(ln)
        if m and m.group(1)[0] == "v":
            for v in dict.fromkeys(re.findall(r"\b[av]\d+\b", m.group(2))):
                if v != m.group(1):
                    M.append(("own", "own %s %s" % (m.group(1), v), own(m.group(1), v)))
    M.append(("known", "known all", lambda o: (lambda r: r if r is not o else None)(knowns(o))))
    for v, n in splits(s):
        M.append(("apart", "apart %s #%d" % (v, n), apart(v, n)))
    n = len(ones(s))
    if n > 1 or n and any("_Interlocked" in x for x in s.body):
        M.append(("sign", "sign", unsigned()))
        for k in range(n if 1 < n < 7 else 0):
            M.append(("sign", "sign %d" % k, unsigned(k)))
    M.append(("unshare", "unshare loads", unshare("load")))
    M.append(("unshare", "unshare all", unshare("all")))
    seen = set()
    for ln in s.body:
        m = STORE.match(ln)
        if m:
            for v in set(re.findall(r"\bv\d+\b", m.group(2))):
                if (v, m.group(1)) not in seen and re.sub(r"\((?:[suf]\d|P)\)", "", m.group(2)) == v:
                    seen.add((v, m.group(1)))
                    M.append(("home", "home %s %s" % (v, m.group(1)[:40]), home(v, m.group(1))))
                    M.append(("home", "home %s %s, unshare" % (v, m.group(1)[:40]), both(home(v, m.group(1)), unshare("load"))))
    return M
