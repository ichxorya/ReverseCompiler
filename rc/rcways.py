"""rcways: arrangements of if / else / goto / return in the source that end as the same blocks (alternatives, see rcalt).

The compiler joins what the source wrote several times, any size, in three places:
  FgTryTailMerge 100b6d60        equal instructions at the end of two ways that meet, in any order the dependencies allow
  FgDoCommonTailMerge 100b4e10   two jumps to one label: a whole block, or more than 20 bytes, in strict order
  FgDoCommonHeadMerge 10177ff0   two jumps to a label nothing falls into: the common end in front of the jumps, one instruction is enough
and FgEarlyTailDup 1016b3f0 / FgCodeMotion 10048d90 copy a short end again.  A person writes no goto (6 of 158 true sources of 120-900
bytes hold one, 51 of 158 best texts of the reader), so a jump into another arm stands for a copy of the code there.

  dup    `goto L;` -> the statements behind L up to the place where both ways meet
  fork   `if (C) { v = X; } else { v = Y; } S(v);` -> S at the end of both arms, S = a block with its test as well
  hole   returns that differ in one operand: `V = X1;` .. `V = X2;` and one `return f(V);`
  into   returns on several ways: the variable that one of them returns takes all the others
"""
import copy
import re

import rcalt as A

LABEL = re.compile(r"^(L\d+): ;$")
GOTO = re.compile(r"\bgoto (L\d+);")
AUTO = re.compile(r"^auto (v\d+) = ")


# ---- where a list hangs, where the flow goes
def hung(t):
    """{id of a list: (the list its node stands in, index, 1 first body / 2 else)}"""
    out = {}

    def go(L):
        for k, n in enumerate(L):
            if isinstance(n, str):
                continue
            for j in (1, 2):
                if n[j] is not None:
                    out[id(n[j])] = (L, k, j)
                    go(n[j])
    go(t)
    return out


def loopy(n):
    """a loop or a switch"""
    return not isinstance(n, str) and not A.isif(n) and not n[0].startswith("{")


def around(par, L):
    """(list, index) of the innermost loop or switch around a list, or None"""
    while id(L) in par:
        P, k, _j = par[id(L)]
        if loopy(P[k]):
            return P, k
        L = P
    return None


def labels(t):
    return {LABEL.match(M[j]).group(1): (M, j) for M, j, _u in A.walk(t) if isinstance(M[j], str) and LABEL.match(M[j])}


def place(par, labs, L, i):
    """where the flow goes from position i of the list L on: (list, index) of a statement that does something, None = the end
    of the function, ("round", list, index) = the end of the body of a loop"""
    had = set()
    while True:
        while i >= len(L):
            if id(L) not in par:
                return None
            L, k, _j = par[id(L)]
            if loopy(L[k]):
                return "round", L, k
            i = k + 1
        x = L[i]
        if isinstance(x, str) and LABEL.match(x):
            i += 1
            continue
        m = re.match(r"^goto (L\d+);$", x) if isinstance(x, str) else None
        if m and m.group(1) in labs and m.group(1) not in had:
            had.add(m.group(1))
            L, i = labs[m.group(1)]
            continue
        return L, i


def key(q):
    return q if q is None else (q[0], id(q[1]), q[2]) if q[0] == "round" else (id(q[0]), q[1])


def size(n):
    return 1 if isinstance(n, str) else 1 + sum(map(size, n[1] + (n[2] or [])))


def loose(n):
    """does a block hold a `break` or `continue` that belongs to a loop around it?"""
    if isinstance(n, str):
        return n in ("break;", "continue;") or bool(re.search(r"\) (break|continue);$", n))
    return not loopy(n) and any(map(loose, n[1] + (n[2] or [])))


def onwards(L):
    """does the way through the statements leave them at the end?  (A.falls takes every `for (;;)` for endless)"""
    if not L:
        return True
    x = L[-1]
    if isinstance(x, str):
        return not A.JUMP.match(x)
    if A.isif(x):
        return x[2] is None or onwards(x[1]) or onwards(x[2])
    return not x[0].startswith("for (;;") or any(map(loose, x[1]))


def each(L, f):
    """the statements with f applied to every line (None = left out)"""
    out = []
    for n in L:
        if isinstance(n, str):
            y = f(n)
            if y is not None:
                out.append(y)
        else:
            out.append([f(n[0]), each(n[1], f), None if n[2] is None else each(n[2], f), f(n[3])])
    return out


def fresh(s, t, code):
    """a second copy of statements: labels and `auto` variables get names of their own, labels nobody inside jumps to go"""
    txt = "\n".join(A.lines(code))
    whole = "\n".join(A.lines(t))
    inside = set(re.findall(r"^(L\d+): ;$", txt, re.M))
    goes = set(GOTO.findall(txt))
    n = max([int(x) for x in re.findall(r"\bL(\d+)\b", whole)] + [0])
    ren = {}
    for b in sorted(inside & goes):
        n += 1
        ren[b] = "L%d" % n
    m = int(s.new()[1:])
    for v in dict.fromkeys(AUTO.match(x).group(1) for x in txt.split("\n") if AUTO.match(x)):
        ren[v] = "v%d" % m
        m += 1
    rx = re.compile(r"\b(%s)\b" % "|".join(ren)) if ren else None

    def f(x):
        q = LABEL.match(x)
        if q and q.group(1) not in ren:
            return None
        return rx.sub(lambda w: ren[w.group(1)], x) if rx else x
    return each(code, f)


def used(t):
    """without labels nobody jumps to"""
    goes = set(GOTO.findall("\n".join(A.lines(t))))

    def go(L):
        L[:] = [n for n in L if not (isinstance(n, str) and LABEL.match(n) and LABEL.match(n).group(1) not in goes)]
        for n in L:
            if not isinstance(n, str):
                go(n[1])
                if n[2] is not None:
                    go(n[2])
    go(t)


def dup(lab, n, cap=40):
    """`goto L;` = a copy of the code behind L up to the place where the ways meet again"""
    def f(s):
        t = A.tree(s)
        W = [(G, g) for G, g, _u in A.walk(t) if G[g] == "goto %s;" % lab]
        labs = labels(t)
        if n >= len(W) or lab not in labs:
            return None
        G, g = W[n]
        if g != len(G) - 1:
            return None
        par = hung(t)
        goal, arm = {}, None
        if id(G) in par:
            P, k, side = par[id(G)]
            if A.isif(P[k]) and side == 1 and P[k][2] is None:
                arm = P, k                                    # the rest of the list becomes the other arm
                goal[key(place(par, labs, P, len(P)))] = None
            else:
                goal[key(place(par, labs, G, len(G)))] = None
        r = around(par, G)
        if r is not None:
            goal.setdefault(key(place(par, labs, r[0], r[1] + 1)), "break;")
            if not r[0][r[1]][0].startswith("switch"):
                goal.setdefault(("round", id(r[0]), r[1]), "continue;")
        void = t.up is not None
        code, num = [], 0
        L, i = labs[lab]
        while True:
            q = place(par, labs, L, i)
            if key(q) in goal:
                if goal[key(q)]:
                    code.append(goal[key(q)])
                break
            if q is None:
                if not void:
                    return None
                code.append("return;")
                break
            if q[0] == "round":
                return None
            L, i = q
            x = L[i]
            if loose(x) and (r is None or around(par, L) is None or (id(r[0]), r[1]) != (id(around(par, L)[0]), around(par, L)[1])):
                return None
            code.append(copy.deepcopy(x))
            num += size(x)
            if num > cap:
                return None
            if not onwards([x]):
                break
            i += 1
        code = fresh(s, t, code)
        G[g:] = code
        if arm is not None and onwards(code):
            P, k = arm
            R = P[k + 1:]
            del P[k + 1:]
            if G:
                P[k][2] = R or None
            elif R:
                P[k] = ["if (%s) {" % A.deny(A.cond(P[k])), R, None, "}"]
        used(t)
        return A.made(s, t)
    return f


def spots(s):
    """[(label, which goto)] of the jumps written as gotos"""
    out, had = [], {}
    for x in A.lines(A.tree(s)):
        for b in GOTO.findall(x):
            k = had[b] = had.get(b, -1) + 1
            out.append((b, k))
    return out


def dups(s):
    """every goto that can be"""
    o, n0 = s, len(s.body)
    for _ in range(40):
        for b, k in spots(o):
            q = dup(b, k)(o)
            if q is not None and len(q.body) < 3 * n0 + 20:
                o = q
                break
        else:
            break
    return o if o is not s else None


# ---- a block behind an if that uses what the arms set
def sets(L):
    """variables a list of statements assigns on its own level or below"""
    return {m.group(1) for x in A.lines(L or []) for m in re.finditer(r"(?<![\w.)])(v\d+(?:\.\w+)?) = (?!=)", x)}


def canfork(L, i, cap=30):
    """(statements behind the if up to the first block, up to the end of the list, default in front) or None"""
    n = L[i]
    if not A.isif(n) or i + 1 >= len(L) or not (onwards(n[1]) and (n[2] is None or onwards(n[2]))):
        return None
    d = None
    if n[2] is None and i and A.isset(L[i - 1]):
        v = A.DEF.match(L[i - 1]).group(1)
        if v in sets(n[1]) and not re.search(r"\b%s\b" % v, A.cond(n)) and not AUTO.match(L[i - 1]):
            d = L[i - 1]
    V = sets(n[1]) | sets(n[2])
    j = next((q for q in range(i + 1, len(L)) if not isinstance(L[q], str) or A.JUMP.match(L[q])), len(L) - 1) + 1
    if any(isinstance(x, str) and LABEL.match(x) for x in L[i + 1:j]):
        return None
    out = []
    for e in (j, len(L)):
        R = L[i + 1:e]
        txt = "\n".join(A.lines(R))
        if R and sum(map(size, R)) <= cap and not re.search(r"^L\d+: ;$", txt, re.M) and any(re.search(r"\b%s\b" % re.escape(v), txt) for v in V) and \
                (j - i > 2 or not isinstance(R[0], str) or e > j or d is not None) and e not in [o for o, _d in out]:
            out.append((e, d))
    return out or None


def fork(k, m, turn):
    """`if (C) { A } else { B } R` -> R at the end of both arms (FgTryTailMerge).  m: 0 = up to the first block behind the if, 1 = the
    whole rest of the list; turn: the arms change places"""
    def f(s):
        t = A.tree(s)
        w = A.at(t, k)
        if w is None:
            return None
        L, i, _up = w
        c = canfork(L, i)
        if c is None or m >= len(c):
            return None
        e, d = c[m]
        n, R = L[i], L[i + 1:e]
        a = n[1] + R
        b = ([d] if d is not None else n[2] or []) + fresh(s, t, copy.deepcopy(R))
        node = ["if (%s) {" % A.deny(A.cond(n)), b, a, "}"] if turn else [n[0], a, b, "}"]
        L[i - (d is not None):e] = [node]
        return A.made(s, t)
    return f


# ---- returns that differ in one operand
def kept(L, i):
    """`auto v = E; v = v ? v : v; return g(v);` at the end of a list -> (index of the first line, the return with E written in)"""
    m = A.RET.match(L[i]) if isinstance(L[i], str) else None
    if m is None:
        return None
    if i > 1 and isinstance(L[i - 1], str) and isinstance(L[i - 2], str):
        q, d = A.KEEP.match(L[i - 1]), AUTO.match(L[i - 2])
        if q and d and q.group(1) == d.group(1) and re.search(r"\b%s\b" % d.group(1), m.group(1)):
            e = A.DEF.match(L[i - 2]).group(2)
            return i - 2, re.sub(r"\b%s\b" % d.group(1), lambda _m: "(" + e + ")", m.group(1))
    return i, m.group(1)


def even(x):
    d = 0
    for c in x:
        d += (c == "(") - (c == ")")
        if d < 0:
            return False
    return d == 0


def hole(E):
    """the texts E differ in one operand: (front, back, [operand ..]) or None"""
    a = 0
    while all(len(x) > a and x[a] == E[0][a] for x in E):
        a += 1
    b = 0
    while all(len(x) - b > a and x[-1 - b] == E[0][-1 - b] for x in E):
        b += 1

    def mids():
        return [x[a:len(x) - b] for x in E]
    word = re.compile(r"[\w.]")
    while a and any(x and word.match(x[0]) for x in mids()) and word.match(E[0][a - 1]):
        a -= 1
    while b and any(x and word.match(x[-1]) for x in mids()) and word.match(E[0][len(E[0]) - b]):
        b -= 1
    for _ in range(200):
        M = mids()
        if all(even(x) and x.strip() for x in M):
            break
        if a and any(x.count(")") > x.count("(") or not even(x) and not x.startswith("(") for x in M):
            a -= 1
            while a and word.match(E[0][a]) and word.match(E[0][a - 1]):
                a -= 1
        elif b:
            b -= 1
        else:
            return None
    else:
        return None
    return E[0][:a], E[0][len(E[0]) - b:], mids()


def plainer(e):
    """the casts of a returned value, which say nothing about the place that is read"""
    while True:
        m = re.match(r"^\((?:[su]\d)\)\((.*)\)$", e)
        if m is None or not even(m.group(1)):
            return e
        e = m.group(1)


def holes(s):
    """[(front, back, number of returns)] of the returns that are one statement with one operand open"""
    t = A.tree(s)
    G = {}
    for L, i, _up in A.walk(t):
        q = kept(L, i)
        if q is not None:
            e = plainer(q[1])
            sk = re.sub(r"[\w.]+", "w", re.sub(r"\((?:[suf]\d|P)\)", "", e))
            G.setdefault(sk[-12:], []).append(e)
    out = []
    for E in G.values():
        E = list(dict.fromkeys(E))
        if len(E) < 2 or min(map(len, E)) < 12:
            continue
        h = hole(E)
        if h is not None and len(h[0]) + len(h[1]) >= 10 and re.search(r"\*\([suf]\d\*\)(?:\(s8\))?$", h[0]):
            out.append(h[:2])
    return out


def onehole(front, back):
    """`return f(X1);` .. `return f(X2);` -> `V = X1; goto L;` .. `V = X2; L: return f(V);`: one statement behind ways that each set a
    pointer; copied per way afterwards (FgCodeMotion: at most 20 bytes)"""
    def f(s):
        t = A.tree(s)
        W = []
        for L, i, _up in A.walk(t):
            q = kept(L, i)
            if q is None:
                continue
            e = plainer(q[1])
            if e.startswith(front) and e.endswith(back) and len(e) > len(front) + len(back):
                x = e[len(front):len(e) - len(back)]
                if even(x):
                    W.append((L, q[0], i, x))
        if len(W) < 2:
            return None
        V = s.new()
        lab = "L%d" % (1 + max([int(x) for x in re.findall(r"\bL(\d+)\b", "\n".join(s.body))] + [0]))
        for z, (L, a, i, x) in enumerate(W):
            last = z == len(W) - 1
            m = A.RET.match(L[i]).group(1)
            y = A.bare2(x)
            new = ["%s = (P)%s;" % (V, x if x.startswith("(") and even(x[1:-1]) and x.endswith(")") else "(%s)" % x)]
            if re.match(r"^v\d+(\.o)?$", y) and a and isinstance(L[a - 1], str) and L[a - 1].startswith(y + " = ") and "." in y:
                e = L[a - 1][len(y) + 3:-1]
                if len(re.findall(r"\b%s\b" % re.escape(y), "\n".join(A.lines(t)))) == 2:
                    new, a = ["%s = (P)%s;" % (V, e)], a - 1
            if last:
                c = re.match(r"^((?:\([su]\d\))*)", m).group(1)
                new += ["%s: ;" % lab, "return %s(%s(s8)%s%s);" % (c, front, V, back)]
            else:
                new.append("goto %s;" % lab)
            L[a:i + 1] = new
        return A.made(s, t, ["    P %s;" % V])
    return f


# ---- the variable that one return hands over takes all the others
def takers(s):
    """variables of the return type that some way returns"""
    m = re.match(r'^(?:extern "C" )?(\w+) rt_fn\(', s.head[-1])
    if m is None or m.group(1) not in A.SIZE:
        return []
    out = []
    for x in s.body:
        r = re.search(r"\breturn (.*);$", x)
        y = A.bare2(r.group(1)) if r else ""
        q = re.match(r"^(v\d+)(\.o)?$", y)
        if not q or y in out:
            continue
        T, arr = s.type(q.group(1))
        if q.group(2):
            w = T and re.match(r"^struct \{ (\w+) o; \}$", T)
            T = w.group(1) if w else None
        if T in A.SIZE and not arr and A.SIZE[T] == A.SIZE[m.group(1)] and (T[0] == "f") == (m.group(1)[0] == "f"):
            out.append(y)
    return out


def into(V):
    """returns on several ways = one variable V, which one of them returns already, handed over at the end"""
    def f(s):
        if any(re.search(r"\bgoto\b", x) for x in s.body):
            t = A.leaving(s, V, None, False)
            if t is None:
                return None
            t = A.parse([x for x in t if not re.match(r"^%s = (?:\([suf]\d\)|\()*%s\)*;$" % (re.escape(V), re.escape(V)), x)])
        else:
            t = A.ends(A.tree(s), V)
            if t is None:
                return None
            for x in {x for x in A.lines(t) if re.match(r"^%s = (?:\([suf]\d\)|\()*%s\)*;$" % (re.escape(V), re.escape(V)), x)}:
                t = A.without(t, x)
            t.append("return %s;" % V)
        o = A.made(s, t)
        return o if o.body != s.body else None
    return f


def retwidth(s):
    """the other width of the returned value: a function that returns a byte and one that returns the same byte as int write the
    same `movzx eax, r8` when the value lies in a register (the byte form is widened by the return itself), so the lifter's
    axis `rb` can only choose at the lift; here the same step from any text the search stands on"""
    m = re.match(r'^((?:extern "C" )?)([us])([124]) rt_fn\(', s.head[-1])
    if m is None:
        return None
    R = [i for i, x in enumerate(s.body) if re.match(r"\s*(?:.*\) )?return .*;$", x)]
    if not R:
        return None
    E = [re.search(r"\breturn (.*);$", s.body[i]).group(1) for i in R]
    ty = {}
    for d in s.decl:
        q = re.match(r"\s*(\w+) (v\d+);$", d)
        if q:
            ty[q.group(2)] = q.group(1)
    if m.group(3) == "4":
        T = {ty.get(q.group(1)) for q in (re.match(r"\([us]4\)(v\d+)$", e) for e in E) if q}
        if len(T) != 1 or not T <= {"u1", "s1", "u2", "s2"}:
            return None
        w = T.pop()
        N = []
        for e in E:
            q = re.match(r"\([us]4\)(v\d+)$", e) or re.match(r"((?:\([us]4\))?-?\d+u?)$", e)
            if q is None:
                return None
            N.append(q.group(1) if q.group(1)[0] == "v" else "(%s)%s" % (w, re.sub(r"\(\w+\)|u$", "", q.group(1))))
    else:
        w = m.group(2) + "4"
        N = ["(%s)(%s)" % (w, e) if not re.match(r"v\d+$", e) else "(%s)%s" % (w, e) for e in E]
    z = s.copy()
    z.head = s.head[:-1] + [re.sub(r"\b[us]\d rt_fn\(", w + " rt_fn(", s.head[-1], count=1)]
    for i, e in zip(R, N):
        z.body[i] = re.sub(r"\breturn .*;$", lambda _q: "return %s;" % e, z.body[i])
    return z


def alternatives(s, t=None):
    """[(kind, name, function)]"""
    M = []
    J = spots(s)
    for b, k in J:
        M.append(("dup", "dup %s #%d" % (b, k), dup(b, k)))
    if len(J) > 1:
        M.append(("dup", "dup all", dups))
    t = t if t is not None else A.tree(s)
    for k, (L, i, _up) in list(A.places_of(t)):
        c = canfork(L, i) if A.isif(L[i]) else None
        for m in range(len(c or ())):
            for turn in (False, True):
                M.append(("fork", "fork%s%s %s%s" % (" all" * m, " turned" * turn, k[0][:44], " #%d" % k[1] if k[1] else ""), fork(k, m, turn)))
    n = sum("return " in x for x in s.body)
    if n:
        M.append(("retw", "other width of the return", retwidth))
    if n > 1:
        for a, b in holes(s):
            M.append(("hole", "one return, operand open " + a[:30], onehole(a, b)))
        for v in takers(s):
            M.append(("result", "result into " + v, into(v)))
    return M
