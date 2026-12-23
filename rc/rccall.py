"""rccall.py: the calls of a printed text, their arguments and results in the other forms the source may have had
(alternatives: functions Src -> Src or None, listed by `alternatives`)

join     the same statements at the end of both arms stood once behind them.  FgTryTailMerge 100b6d60 / FgTryCommonTailMerge
         100b4d10 make one of two, FgEarlyTailDup 1016b3f0 two of one: the text may have either
differ   the last statements of both arms are the same but for one value: a variable set in the arms and one statement behind
         them, or `c ? a : b` inside the statement
twice    the reverse for a call: `f(c ? a : b)` was a call in each arm, its result in a variable
comma    `c && f(x)`: `c && (w = x, f(w))`
held     the value of an object with an address (or of a field) is read once into a variable, which is used behind calls
"""
import os
import re

import rcalt
import rcmem

DEF, JUMP, CALL = rcalt.DEF, rcalt.JUMP, rcalt.CALL
LABEL = re.compile(r"^L\d+:")
ARITY = os.environ.get("RC_ARITY", "1")
SIZE = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "f4": 4, "s8": 8, "u8": 8, "f8": 8, "P": 8}


# ---- arms
def cut(A, J):
    """the arm without the jump J at its end; None when it leaves another way"""
    if A and isinstance(A[-1], str) and JUMP.match(A[-1]):
        return A[:-1] if A[-1] == J else None
    return A[:] if rcalt.falls(A) else None


def split(L, i, up):
    """(arm, other arm, what stands behind both) of the test L[i], the statements behind it being an arm as well when the
    first one leaves; None = no two ways that meet"""
    n = L[i]
    if not rcalt.isif(n):
        return None
    if n[2] is not None:
        A, B, rest = n[1], n[2], L[i + 1:]
        a, b = (x[-1] if x and isinstance(x[-1], str) and JUMP.match(x[-1]) else None for x in (A, B))
        if a is None and b is None:
            return A[:], B[:], rest
        J = a or b
        a, b = cut(A, J), cut(B, J)
        if a is None or b is None or not rest and up != J and not (A and B and A[-1] == B[-1] == J) or rest and not (A[-1:] == B[-1:]):
            return None
        return a, b, rest if rest else [J] if up != J else []
    A = n[1]
    J = A[-1] if A and isinstance(A[-1], str) and JUMP.match(A[-1]) else None
    if J is None:
        return None
    B = L[i + 1:]
    if any(isinstance(x, str) and LABEL.match(x) for x in B):
        return None
    if B and isinstance(B[-1], str) and JUMP.match(B[-1]):
        if B[-1] != J:
            return None
        return A[:-1], B[:-1], [J]
    if J != up:
        return None
    return A[:-1], B, []


def leaves(A):
    """[(list, index)] of the statements that run last on the ways through A; None when one way has none or leaves"""
    if not A:
        return None
    x = A[-1]
    if isinstance(x, str):
        return None if JUMP.match(x) or LABEL.match(x) else [(A, len(A) - 1)]
    if rcalt.isif(x) and x[2] is not None:
        a, b = leaves(x[1]), leaves(x[2])
        return None if a is None or b is None else a + b
    return None


def deep(A):
    return [x if isinstance(x, str) else [x[0], deep(x[1]), deep(x[2]) if x[2] is not None else None, x[3]] for x in A]


NIL = re.compile(r"^!?\(?(?:\((?:[su]\d|P)\))*\(*([av]\d+)\)* (!=|==) (?:\((?:[su]\d|P)\))*0(?:i64|ui64|u)?\)?$")


def same(x, y, zero):
    """do two statements say the same, one of them in an arm where the variable `zero` is 0"""
    if x == y:
        return x
    if zero:
        rx = re.compile(r"(?:\((?:[su]\d|P)\))*\(*\b%s\b\)*" % zero)
        m, n = DEF.match(x), DEF.match(y)
        if m and n and m.group(1) == n.group(1) and not CALL.search(x) and rx.fullmatch(m.group(2)) and \
                re.match(r"^(?:\((?:[su]\d|P)\))*0(?:i64|ui64|u)?$", n.group(2)):
            return x
    return None


def common(a, b, zero=None):
    """the statements at the end that all ways through both arms have in common (the text of the first arm)"""
    k = []
    while True:
        P, Q = leaves(a), leaves(b)
        if P is None and Q is None or P is None or Q is None:
            break
        X = P[0][0][P[0][1]]
        if any(M[j] != X for M, j in P) or any(same(X, M[j], zero) is None for M, j in Q):
            break
        k.insert(0, X)
        for M, j in P + Q:
            del M[j]
    return k


def nil(c):
    """(variable, which arm it is 0 in) of a test against 0"""
    m = NIL.match(c)
    if not m:
        return None, None
    eq = (m.group(2) == "==") != c.startswith("!(")
    return m.group(1), 0 if eq else 1


def dropped(L, i, a, b, S, rest):
    """the test with what is left of its arms, then S, then the rest"""
    c = rcalt.cond(L[i])
    if a:
        n = [["if (%s) {" % c, a, b or None, "}"]]
    elif b:
        n = [["if (%s) {" % rcalt.deny(c), b, None, "}"]]
    else:
        n = None if CALL.search(c) else []
    if n is None:
        return False
    L[i:] = n + S + rest
    return True


def canjoin(L, i, up):
    p = split(L, i, up)
    if p is None:
        return 0
    v, z = nil(rcalt.cond(L[i]))
    a, b = deep(p[0]), deep(p[1])
    return len(common(b, a, v) if z == 0 else common(a, b, v))


def join(k, most=99):
    """the statements both arms end with stand once behind the test"""
    def f(s):
        t = rcalt.tree(s)
        w = rcalt.at(t, k, canjoin)
        if w is None:
            return None
        L, i, up = w
        a, b, rest = split(L, i, up)
        a, b = deep(a), deep(b)
        v, z = nil(rcalt.cond(L[i]))
        S = common(b, a, v) if z == 0 else common(a, b, v)
        if len(S) > most:
            for M in (a, b):                                  # the first ones stay in the arms
                M += S[:-most]
            S = S[-most:]
        return rcalt.made(s, t) if dropped(L, i, a, b, S, rest) else None
    return f


# ---- one value apart
def kind(s, e):
    """the type of the value of an expression as far as its text tells"""
    e = e.strip()
    while e.startswith("(") and rcalt.match(e, 0) == len(e) - 1:
        e = e[1:-1]
    m = re.match(r"^\((\w+)\)", e) or re.match(r"^\*\((?:volatile )?(\w+)\*\)", e)
    if m and m.group(1) in SIZE:
        return m.group(1)
    m = re.match(r"^\(?-?\d+(u?i64|u)?\)?$", e)
    if m:
        return {"i64": "s8", "ui64": "u8", "u": "u4"}.get(m.group(1), "s4")
    if re.match(r"^-?\d+\.\d*(e[-+]?\d+)?f$", e):
        return "f4"
    if re.match(r"^-?\d+\.\d*(e[-+]?\d+)?$", e):
        return "f8"
    m = re.match(r"^([av]\d+)$", e)
    if m:
        T, arr = s.type(m.group(1))
        T = T or s.formals().get(m.group(1))
        return T if T in SIZE and not arr else None
    m = re.match(r"^(FUN_\w+|DAT_\w+)(\(|$)", e)
    if m:
        h = re.search(r"\bextern \"C\" (?:volatile )?(\w+) %s\b" % m.group(1), "\n".join(s.head))
        return h.group(1) if h and h.group(1) in SIZE else None
    return None


def slots(x):
    """[(start, end)] of the expressions of a statement one of which may be a variable"""
    import rcread
    out = []
    y = x if x.endswith(";") else x + ";"
    for col, e, _how in rcread.spans(y) if not x.startswith("return ") else [(7, x[7:-1], "use")]:
        try:
            L = rcread.nodes(e)
        except (ValueError, AssertionError, IndexError):
            continue
        out += [(col + a, col + b, k) for k, a, b, _up in L]
    return out


def apart(x, y):
    """(start, end in x, start, end in y): the only value two statements differ in"""
    if x == y:
        return None
    p = 0
    while p < min(len(x), len(y)) and x[p] == y[p]:
        p += 1
    q = 0
    while q < min(len(x), len(y)) - p and x[-1 - q] == y[-1 - q]:
        q += 1
    P = {(a, len(x) - b): k for a, b, k in slots(x) if a <= p and b >= len(x) - q}
    Q = {(a, len(y) - b): k for a, b, k in slots(y) if a <= p and b >= len(y) - q}
    B = sorted(set(P) & set(Q), key=lambda r: (-r[0], -r[1]))
    B = [r for r in B if P[r] != "par" or Q[r] != "par"]
    if not B:
        return None
    a, b = B[0]
    m = DEF.match(x)
    if m and a < x.index(" = ") + 3 or x.startswith("*(") and a < x.index(" = ") + 3 if " = " in x else False:
        return None
    while re.search(r"\((?:[suf]\d|P)\)$", x[:a]) and x[:a] == y[:a]:      # with the casts in front of it
        a = re.search(r"\((?:[suf]\d|P)\)$", x[:a]).start()
    return a, len(x) - b, a, len(y) - b


def candiffer(L, i, up):
    p = split(L, i, up)
    if p is None:
        return None
    P, Q = leaves(p[0]), leaves(p[1])
    if P is None or Q is None or len(P) != 1 or len(Q) != 1:
        return None
    x, y = P[0][0][P[0][1]], Q[0][0][Q[0][1]]
    if not (CALL.search(x) or rcalt.STORE.match(x)) or x.startswith("auto ") or y.startswith("auto "):
        return None
    return apart(x, y)


def differ(k, put=False):
    """`if (c) S(a); else S(b);`: v = a / v = b, S(v) behind (put: S(c ? a : b))"""
    def f(s):
        t = rcalt.tree(s)
        w = rcalt.at(t, k, candiffer)
        if w is None:
            return None
        L, i, up = w
        a, b, rest = split(L, i, up)
        a, b = deep(a), deep(b)
        (P, p), (Q, q) = leaves(a)[0], leaves(b)[0]
        x, y = P[p], Q[q]
        a0, a1, b0, b1 = apart(x, y)
        e, g = x[a0:a1], y[b0:b1]
        T = kind(s, e) or kind(s, g)
        if re.match(r"^\*\((\w+)\*\)", x) and a0 == x.index(" = ") + 3 and " = " in x:
            T = re.match(r"^\*\((\w+)\*\)", x).group(1)
        if T not in SIZE:
            return None
        if put:
            if len(a) > 1 or len(b) > 1:
                return None
            z = "(%s ? (%s)(%s) : (%s)(%s))" % (rcalt.cond(L[i]), T, e, T, g)
            L[i:] = [x[:a0] + z + x[a1:]] + rest
            return rcalt.made(s, t)
        v = s.new()
        P[p], Q[q] = "%s = %s;" % (v, e), "%s = %s;" % (v, g)
        L[i:] = [["if (%s) {" % rcalt.cond(L[i]), a, b, "}"], x[:a0] + v + x[a1:]] + rest
        return rcalt.made(s, t, ["%s %s;" % (T, v)])
    return f


def canreturn(L, i, up):
    """`if (c) return f(a); return f(b);`"""
    n = L[i]
    if not rcalt.isif(n) or not n[1] or not isinstance(n[1][-1], str) or not n[1][-1].startswith("return "):
        return None
    B = n[2] if n[2] is not None else L[i + 1:]
    if not B or not isinstance(B[-1], str) or not B[-1].startswith("return ") or n[2] is not None and L[i + 1:]:
        return None
    x, y = n[1][-1], B[-1]
    return apart(x, y) if CALL.search(x) and CALL.search(y) else None


def onereturn(k, put=False):
    def f(s):
        t = rcalt.tree(s)
        w = rcalt.at(t, k, canreturn)
        if w is None:
            return None
        L, i, up = w
        n = L[i]
        A, B = list(n[1]), list(n[2] if n[2] is not None else L[i + 1:])
        x, y = A[-1], B[-1]
        a0, a1, b0, b1 = apart(x, y)
        e, g = x[a0:a1], y[b0:b1]
        T = kind(s, e) or kind(s, g)
        if T not in SIZE:
            return None
        if put:
            if len(A) > 1 or len(B) > 1:
                return None
            L[i:] = [x[:a0] + "(%s ? (%s)(%s) : (%s)(%s))" % (rcalt.cond(n), T, e, T, g) + x[a1:]]
            return rcalt.made(s, t)
        v = s.new()
        A[-1], B[-1] = "%s = %s;" % (v, e), "%s = %s;" % (v, g)
        L[i:] = [["if (%s) {" % rcalt.cond(n), A, B, "}"], x[:a0] + v + x[a1:]]
        return rcalt.made(s, t, ["%s %s;" % (T, v)])
    return f


# ---- a call in each arm
def callof(h, v):
    """(start, end) of the only call in the text h that has the variable v among its arguments"""
    import rcread
    try:
        L = rcread.nodes(h)
    except (ValueError, AssertionError, IndexError):
        return None
    R = [(a, b) for k, a, b, _u in L if k == "call" and re.search(r"(?<![\w.&])%s\b" % v, h[a:b])]
    return min(R, key=lambda r: r[1] - r[0]) if R else None


def cantwice(L, i, up):
    """`if (c) v = a; else v = b;  if (f(.., v) ..)`: the variable that only hands the value over"""
    n = L[i]
    if not rcalt.isif(n) or i + 1 >= len(L) or not n[1]:
        return None
    x = L[i + 1]
    if isinstance(x, str):
        return None
    if not rcalt.isif(x):
        return None
    P = leaves(n[1])
    Q = leaves(n[2]) if n[2] is not None else None
    if P is None or len(P) != 1 or Q is None or len(Q) != 1:
        return None
    m, q = DEF.match(P[0][0][P[0][1]]), DEF.match(Q[0][0][Q[0][1]])
    if not m or not q or m.group(1) != q.group(1) or m.group(1)[0] != "v":
        return None
    v, c = m.group(1), rcalt.cond(x)
    r = callof(c, v)
    return (v, r) if r and len(re.findall(r"\b%s\b" % v, c)) == len(re.findall(r"\b%s\b" % v, c[r[0]:r[1]])) else None


def twice(k):
    """the call in both arms with the value written into it, its result in a variable"""
    def f(s):
        t = rcalt.tree(s)
        w = rcalt.at(t, k, cantwice)
        if w is None:
            return None
        L, i, _up = w
        v, (a, b) = cantwice(L, i, _up)
        n, x = L[i], L[i + 1]
        c = rcalt.cond(x)
        g = c[a:b]
        T, V = kind(s, g), s.type(v)[0]
        if T not in SIZE or V not in SIZE or sum(len(re.findall(r"\b%s\b" % v, y)) for y in s.body) != 2 + len(re.findall(r"\b%s\b" % v, g)):
            return None
        r = s.new()
        A, B = deep(n[1]), deep(n[2])
        for M in (A, B):
            (P, p), = leaves(M)
            e = DEF.match(P[p]).group(2)
            P[p] = "%s = %s;" % (r, re.sub(r"\b%s\b" % v, lambda _m: "((%s)(%s))" % (V, e), g))
        L[i] = [n[0], A, B, n[3]]
        L[i + 1] = ["if (%s) {" % (c[:a] + r + c[b:]), x[1], x[2], x[3]]
        return rcalt.made(s, t, ["%s %s;" % (T, r)])
    return f


SEL = " ? "


def picks(s):
    """[(line text, start, end of the call, start, end of the choice)]: calls with `c ? a : b` among the arguments"""
    import rcread
    out = []
    for i, ln in enumerate(s.body):
        if SEL not in ln or not CALL.search(ln):
            continue
        for col, e, _how in rcread.spans(ln):
            try:
                N = rcread.nodes(e)
            except (ValueError, AssertionError, IndexError):
                continue
            C = [(a, b) for k, a, b, _u in N if k == "call"]
            for k, a, b, _u in N:
                if k != "sel":
                    continue
                R = [c for c in C if c[0] < a and b < c[1]]
                if R:
                    c = min(R, key=lambda r: r[1] - r[0])
                    out.append((i, col + c[0], col + c[1], col + a, col + b))
    return out


def three(e):
    """c, a, b of `c ? a : b`"""
    d = 0
    for i, ch in enumerate(e):
        d += ch in "([" or -(ch in ")]")
        if ch == "?" and d == 0:
            q = 0
            for j in range(i + 1, len(e)):
                d += e[j] in "([" or -(e[j] in ")]")
                if e[j] == "?" and d == 0:
                    q += 1
                if e[j] == ":" and d == 0:
                    if q == 0:
                        return e[:i].strip(), e[i + 1:j].strip(), e[j + 1:].strip()
                    q -= 1
    return None


def twocalls(m):
    """`S(f(c ? a : b))` came from the call in each arm of a test"""
    def f(s):
        if m not in picks(s):
            return None
        i, a, b, p, q = m
        ln = s.body[i]
        w = three(ln[p:q])
        if w is None:
            return None
        c, x, y = w
        g = ln[a:b]
        A, B = g[:p - a] + x + g[q - a:], g[:p - a] + y + g[q - a:]
        o = s.copy()
        d = DEF.match(ln)
        if d and not ln.startswith("auto ") and ln[ln.index(" = ") + 3:-1] == g:
            o.body[i:i + 1] = ["if (%s) {" % c, "%s = %s;" % (d.group(1), A), "} else {", "%s = %s;" % (d.group(1), B), "}"]
            return o
        if ln == g + ";":
            o.body[i:i + 1] = ["if (%s) {" % c, A + ";", "} else {", B + ";", "}"]
            return o
        T = kind(s, g)
        if T not in SIZE or ln.startswith(("}", "while")):
            return None
        r = s.new()
        o.body[i:i + 1] = ["if (%s) {" % c, "%s = %s;" % (r, A), "} else {", "%s = %s;" % (r, B), "}", ln[:a] + r + ln[b:]]
        o.decl.append("%s %s;" % (T, r))
        return o
    return f


# ---- an argument in a variable, inside a condition
SPLIT = re.compile(r" (?:&&|\|\||\?) ")


def handed(e, a, b):
    """[(start, end)] of the arguments of the call e[a:b]"""
    d, j = 0, b - 1
    while j >= a:
        d += e[j] in ")]" or -(e[j] in "([")
        if d == 0:
            break
        j -= 1
    out, i0, d = [], j + 1, 0
    for i in range(j + 1, b):
        if e[i] in "([":
            d += 1
        elif e[i] in ")]":
            d -= 1
        if e[i] == "," and d == 0 or i == b - 1:
            if e[i0:i].strip():
                p = i0 + len(e[i0:i]) - len(e[i0:i].lstrip())
                out.append((p, i))
            i0 = i + 1
    return out


def commas(s):
    """[(line text, start, end of the call, start, end of the argument)]: computed arguments of calls that run only when an
    earlier part of the condition lets them, or in the condition of a loop: no statement can stand in front of them"""
    import rcread
    out = []
    for ln in dict.fromkeys(s.body):
        if not CALL.search(ln):
            continue
        for col, e, how in rcread.spans(ln):
            loop = ln.startswith("} while (")
            if not loop and not SPLIT.search(e):
                continue
            try:
                N = rcread.nodes(e)
            except (ValueError, AssertionError, IndexError):
                continue
            for k, a, b, _u in N:
                if k != "call" or not loop and not SPLIT.search(e[:a]):
                    continue
                for p, q in handed(e, a, b):
                    x = e[p:q]
                    if re.match(r"^(?:\(\w+\))*\(*(?:[av]\d+|&\w+|-?[\d.]+\w*|DAT_\w+|FUN_\w+)\)*$", x) or " = " in x:
                        continue
                    if kind(s, x) in SIZE:
                        out.append((ln, col + a, col + b, col + p, col + q))
    return out


def comma(m):
    """`c && f(x)`: `c && (w = x, f(w))`, what an expanded function in a condition leaves of its variables"""
    def f(s):
        ln, a, b, p, q = m
        at = [i for i, y in enumerate(s.body) if y == ln]
        if len(at) != 1:
            return None
        o, w = s.copy(), s.new()
        x = ln[p:q]
        o.body[at[0]] = "%s(%s = %s, %s%s%s)%s" % (ln[:a], w, x, ln[a:p], w, ln[q:b], ln[b:])
        o.decl.append("%s %s;" % (kind(s, x), w))
        return o
    return f


# ---- parameters that are handed on in the registers they came in
EXT = re.compile(r'^(extern "C" (?:[\w ]+?[ *]+))(FUN_\w+)\(([^()]*)\);$')


def fresh(s):
    """[(name of the callee, statement)] of the calls no other call stands in front of on the way from the start: rcx, rdx, r8, r9 may
    still hold what the caller of the function left there"""
    out = []

    def one(x, seen):
        N = re.findall(r"\b(FUN_\w+)\)?\(", x)
        if CALL.search(x):
            if not seen and N and len(CALL.findall(x)) == 1:
                out.append((N[0], x))
            return True
        return seen

    def run(L, seen):
        for n in L:
            if isinstance(n, str):
                seen = one(n, seen)
            else:
                seen = one(n[0], seen)
                a = run(n[1], seen)
                b = run(n[2], seen) if n[2] is not None else seen
                fa = not n[1] or not isinstance(n[1][-1], str) or not JUMP.match(n[1][-1])
                seen = a and fa or b and (n[2] is None or not n[2] or not isinstance(n[2][-1], str) or not JUMP.match(n[2][-1])) or seen
        return seen
    run(rcalt.tree(s), False)
    return out


def arities(s):
    """[(callee, how many arguments, wanted number)]: a last argument that is the function's own parameter in the same register may be
    dropped, a parameter behind the last argument may be handed on as well"""
    H = {m.group(2): m for m in map(EXT.match, s.head) if m}
    P = list(s.formals())
    F, out = fresh(s), []
    for f in dict.fromkeys(f for f, _x in F):
        m = H.get(f)
        if m is None or "..." in m.group(3):
            continue
        n = len([t for t in m.group(3).split(",") if t.strip() and t.strip() != "void"])
        L = [x for x in s.body if re.search(r"\b%s\b" % f, x)]
        if len(L) != 1 or n > 4:                              # one prototype for all calls
            continue
        x = L[0]
        c = x.index(f)
        a, b = c, None
        d = 0
        for j in range(x.index("(", c), len(x)):
            d += (x[j] == "(") - (x[j] == ")")
            if d == 0:
                b = j + 1
                break
        A = [x[p:q] for p, q in handed(x, a, b)]
        if len(A) != n:
            continue
        k = n
        while k and k <= len(P) and re.fullmatch(r"(?:\(\w+\))*a%d" % (k - 1), A[k - 1]):
            k -= 1
            out.append((f, n, k))
        for k in range(n + 1, min(len(P), 4) + 1):
            if not any(re.match(r"^a%d = " % (k - 1), y) for y in s.body) and P[k - 1] == "a%d" % (k - 1):
                out.append((f, n, k))
    return out


def arity(m):
    """the call gets k arguments instead of n"""
    def f(s):
        if m not in arities(s):
            return None
        g, n, k = m
        T = s.formals()
        o = s.copy()
        o.head = list(s.head)
        i = next(i for i, y in enumerate(o.body) if re.search(r"\b%s\b" % g, y))
        x = o.body[i]
        c = x.index(g)
        d, b = 0, None
        for j in range(x.index("(", c), len(x)):
            d += (x[j] == "(") - (x[j] == ")")
            if d == 0:
                b = j + 1
                break
        R = handed(x, c, b)
        h = next(j for j, y in enumerate(o.head) if EXT.match(y) and EXT.match(y).group(2) == g)
        e = EXT.match(o.head[h])
        Q = [t.strip() for t in e.group(3).split(",") if t.strip() and t.strip() != "void"]
        if k < n:
            e0 = R[k - 1][1] if k else x.index("(", c) + 1
            o.body[i] = x[:e0] + x[b - 1:]
            Q = Q[:k]
        else:
            new = ["a%d" % j for j in range(n, k)]
            o.body[i] = x[:b - 1] + (", " if n else "") + ", ".join(new) + x[b - 1:]
            Q += [T["a%d" % j] for j in range(n, k)]
        o.head[h] = "%s%s(%s);" % (e.group(1), g, ", ".join(Q))
        return o
    return f


# ---- a value held
def shown(s):
    """locals with an address that are read as plain values, with their types"""
    out = {}
    for d in s.decl:
        m = re.match(r"^(\w+) (v\d+);$", d)
        if m and m.group(1) in SIZE and any("&" + m.group(2) in x for x in s.body):
            out[m.group(2)] = m.group(1)
    return out


def reads(s, v):
    """lines that read the plain value of v and do not write it"""
    rx = re.compile(r"(?<![\w.&])%s\b(?!\.)" % v)
    return [i for i, x in enumerate(s.body) if rx.search(re.sub(r"^(?:auto )?%s = " % v, "", x))]


def helds(s):
    """[(variable, first line, last line)]: runs of reads one of which stands behind a call"""
    out = []
    for v in shown(s):
        R = reads(s, v)
        W = [i for i, x in enumerate(s.body) if re.match(r"^%s = " % v, x) or "&" + v in x]
        for p, i in enumerate(R):
            for q in range(p + 1, len(R)):
                j = R[q]
                if any(i <= w < j for w in W):
                    break
                if any(CALL.search(s.body[n]) for n in range(i, j)):
                    out.append((v, i, j))
    return out


def held(v, i, j):
    """a variable gets the value of v in front of line i and is what the lines i .. j read"""
    def f(s):
        if (v, i, j) not in helds(s):
            return None
        o, w = s.copy(), s.new()
        rx = re.compile(r"(?<![\w.&])%s\b(?!\.)" % v)
        for n in range(i, j + 1):
            o.body[n] = rx.sub(w, o.body[n])
        k = i
        while k > 0 and re.match(r"^(\} else|\}|while)", o.body[k]):
            k -= 1
        o.body.insert(k, "%s = %s;" % (w, v))
        o.decl.append("%s %s;" % (shown(s)[v], w))
        return o
    return f


def alternatives(s):
    M = []
    t = rcalt.tree(s)
    for k, (L, i, up) in list(rcalt.places_of(t)):
        nm = "%s%s" % (k[0][:44], " #%d" % k[1] if k[1] else "")
        if not rcalt.isif(L[i]):
            continue
        n = canjoin(L, i, up)
        if n:
            M.append(("join", "join %s" % nm, join(k)))
            if n > 1:
                M.append(("join", "join 1 %s" % nm, join(k, 1)))
        if candiffer(L, i, up):
            M.append(("differ", "differ %s" % nm, differ(k)))
            M.append(("differ", "differ %s, put" % nm, differ(k, True)))
        if canreturn(L, i, up):
            M.append(("differ", "one return %s" % nm, onereturn(k)))
            M.append(("differ", "one return %s, put" % nm, onereturn(k, True)))
        if cantwice(L, i, up):
            M.append(("twice", "twice %s" % nm, twice(k)))
    for m in picks(s):
        M.append(("twice", "two calls %s" % s.body[m[0]][m[3]:m[4]][:44], twocalls(m)))
    for m in commas(s)[:24]:
        M.append(("comma", "comma %s" % m[0][m[3]:m[4]][:44], comma(m)))
    if ARITY != "0":
        for m in arities(s)[:8]:
            M.append(("arity", "arity %s %d -> %d" % m, arity(m)))
    H = helds(s)
    for v, i, j in H[:24]:
        M.append(("held", "held %s %d %d" % (v, i, j), held(v, i, j)))
    return M
