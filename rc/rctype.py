"""rctype: the type of one variable (or parameter) changed as a whole: its declaration, every definition, every use.

The registers show the width of every OPERATION; the width and the sign of the VARIABLE between them show only where a conversion
stands: at the definition (the variable is wide, `movsxd` / `movzx` / `mov r32,r32` behind the value) or at each use (the variable is narrow).
SizeOpt 10143160 and the conversion rules of the optimizer move or drop conversions, so both sources can end in the same bytes.

  retype(v, T)   v has type T; a use keeps the type it was read with (`(old)v`), a conversion that says the same is dropped
"""
import re

SIZE = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "s8": 8, "u8": 8, "P": 8, "PC": 8}
DEF = re.compile(r"^(auto )?([av]\d+) = (.*);$")
CASTS = r"(?:\((?:[su][1248]|P)\))*"
NUM = re.compile(r"^(?:\((?:[su][1248])\))*\(?(-?\d+)(u?)(i64|ui64)?\)?$")


def sign(T):
    return "s" if T[0] == "s" else "u"


def number(e):
    """value of a constant text, None = no constant"""
    m = NUM.match(e)
    return int(m.group(1)) if m else None


def const(x, T):
    """the constant x written with type T"""
    n = SIZE[T]
    x &= (1 << 8 * n) - 1
    if T[0] == "s" and x >> 8 * n - 1:
        x -= 1 << 8 * n
    if T in ("P", "PC"):
        return "(%s)%di64" % (T, x)
    return {"s4": "%d", "u4": "%du", "s8": "%di64", "u8": "%dui64"}.get(T, "(%s)%%d" % T) % x


def close(e, i):
    d = 0
    for j in range(i, len(e)):
        d += (e[j] == "(") - (e[j] == ")")
        if d == 0:
            return j
    return -1


def outer(e):
    """(type of the outermost cast that covers the whole expression, the rest) or (None, e)"""
    m = re.match(r"^\(([su][1248]|P)\)", e)
    if not m:
        return None, e
    r = e[m.end():]
    return (m.group(1), r) if whole(r) else (None, e)


def whole(r):
    """is r one operand (so that a cast in front of it covers all of it)"""
    i = 0
    while i < len(r):
        m = re.match(r"\((?:volatile )?\w+ ?(?:volatile )?\*?\)|[*&~!-](?=[^ ])", r[i:])
        if m and not (m.group(0)[0] == "(" and i + m.end() == len(r)) and not re.match(r"\([av]\d+\)", m.group(0)):
            i += m.end()
            continue
        break
    if i >= len(r):
        return False
    while i < len(r):
        if r[i] in "([":
            j = close(r, i) if r[i] == "(" else r.find("]", i)
            if j < 0:
                return False
            i = j + 1
        else:
            m = re.match(r"[\w.]+(?:<\w+>)?|->\w+", r[i:])
            if not m:
                return False
            i += m.end()
    return True


def of(s, v):
    """declared type of a variable or parameter, None when it has none of its own (auto, array, class)"""
    T, arr = s.type(v) if v[0] == "v" else (s.formals().get(v), False)
    return T if T in SIZE and T != "PC" and not arr else None


def use(T0, T1):
    """replacement for `<casts>v` in a text where v had type T0 and has T1 now"""
    n0, n1 = SIZE[T0], SIZE[T1]

    def g(m, v):
        C = re.findall(r"\((\w+)\)", m)
        if not C:
            return "((%s)%s)" % (T0, v)
        X, rest = C[-1], "".join("(%s)" % c for c in C[:-1])
        n = SIZE[X]
        if n <= max(n0, n1) and (n <= min(n0, n1) or n1 < n0 and n <= n0 or n1 > n0 and sign(T1) == sign(T0)):
            t = v if X == T1 else "(%s)%s" % (X, v)
        else:
            t = "(%s)(%s)%s" % (X, T0, v)
        return rest + t if rest else "(%s)" % t if t[0] == "(" else t
    return g


def value(e, T0, T1):
    """the right side of a definition of a variable that had type T0 and has T1 now"""
    c = number(e)
    if c is not None:
        c &= (1 << 8 * SIZE[T0]) - 1
        if T0[0] == "s" and c >> 8 * SIZE[T0] - 1:
            c -= 1 << 8 * SIZE[T0]
        return const(c, T1)
    X, r = outer(e)
    if X is None:
        return "(%s)(%s)" % (T1, e) if " " in e else "(%s)%s" % (T1, e)
    if X == T1:
        return e
    if SIZE[T1] <= SIZE[X]:
        Y, q = outer(r)                                       # (s8)(s4)x -> (s4)x
        return r if Y == T1 else "(%s)%s" % (T1, r)
    return "(%s)%s" % (T1, e)


WRAP = re.compile(r"^\s*struct \{ ([su][1248]|P) o; \} (v\d+);$")


def unwrap(s, v):
    """the text with `struct { T o; } v` (alternative local: a variable that is no candidate of the optimizer) as a plain variable"""
    d = next((d for d in s.decl if WRAP.match(d) and WRAP.match(d).group(2) == v), None)
    if d is None or any(re.search(r"\b%s\b(?!\.o\b)" % v, x) for x in s.body):
        return None
    o = s.copy()
    o.decl = [x if x is not d else "%s %s;" % (WRAP.match(d).group(1), v) for x in s.decl]
    o.body = [re.sub(r"\b%s\.o\b" % v, v, x) for x in s.body]
    return o


def wrap(s, v):
    if s is None:
        return None
    o = s.copy()
    o.decl = [re.sub(r"^\s*(\w+) %s;$" % v, r"struct { \1 o; } %s;" % v, x) for x in s.decl]
    o.body = [re.sub(r"\b%s\b" % v, v + ".o", x) for x in s.body]
    return o


def retype(v, T):
    """declaration, definitions and uses of v with type T"""
    def f(s):
        w = unwrap(s, v)
        if w is not None:
            return wrap(retype(v, T)(w), v)
        T0 = of(s, v)
        if T0 is None or T0 == T or any("&" + v in x for x in s.body):
            return None
        o = s.copy()
        rx = re.compile(r"(%s)(?<![\w.&])%s\b(?![.(\w])" % (CASTS, v))
        g = use(T0, T)
        for i, ln in enumerate(s.body):
            m = DEF.match(ln)
            if m and m.group(1):
                if m.group(2) == v:
                    return None
            if m and m.group(2) == v:
                e = rx.sub(lambda q: g(q.group(1), v), m.group(3))
                o.body[i] = "%s = %s;" % (v, value(e, T0, T))
                continue
            if re.search(r"(?<![\w.)])%s = (?!=)" % v, ln):    # assigned inside a condition: (v = X, ..)
                out, k = [], 0
                for q in re.finditer(r"(?<![\w.)])%s = (?!=)" % v, ln):
                    d, j = 0, q.end()
                    while j < len(ln):
                        d += (ln[j] in "([") - (ln[j] in ")]")
                        if d < 0 or d == 0 and ln[j] == ",":
                            break
                        j += 1
                    out.append(rx.sub(lambda z: g(z.group(1), v), ln[k:q.start()]) + q.group(0) +
                               value(rx.sub(lambda z: g(z.group(1), v), ln[q.end():j]), T0, T))
                    k = j
                o.body[i] = "".join(out) + rx.sub(lambda z: g(z.group(1), v), ln[k:])
                continue
            o.body[i] = rx.sub(lambda q: g(q.group(1), v), ln)
        if v[0] == "v":
            o.decl = [re.sub(r"^.*?(?=\b%s;$)" % v, T + " ", d) if re.search(r"\b%s;$" % v, d) else d for d in o.decl]
        else:
            h = s.head[-1]
            i = h.index("rt_fn(")
            o.head = s.head[:-1] + [h[:i] + re.sub(r"\b%s (?=%s\b)" % (T0, v), T + " ", h[i:])]
        return o
    return f


def kinds(s, v, most=3):
    """the types v can have instead, from the conversions that stand at its definitions and at its uses, the likeliest first.

    A conversion is written once in the source, the bytes show it at the place where it was needed: at the definition when the variable has
    the wide type, at each reader when it has the narrow one.  So every type that a definition converts from or a reader converts to is
    a type the variable itself can have.  Definitions that are only constants say nothing about the width (`mov r32, imm` and
    `xor r32, r32` serve 1, 2 and 4 bytes): such a flag can have 1 byte or 4"""
    s = unwrap(s, v) or s
    T0 = of(s, v)
    if T0 is None or any("&" + v in x for x in s.body):
        return []
    C = {}
    n0 = SIZE[T0]
    rx = re.compile(r"(%s)(?<![\w.&])%s\b(?![.(\w])" % (CASTS, v))

    def add(T, k=1):
        if T != T0 and T in SIZE and T != "PC" and not (T == "P" or T0 == "P" and T in ("s8", "P")):
            C[T] = C.get(T, 0) + k
    flag = True
    for ln in s.body:
        m = DEF.match(ln)
        e = ln
        if m and m.group(2) == v:
            if m.group(1):
                return []
            e = m.group(3)
            if number(e) is None:
                flag = flag and re.search(r" [<>=!]=? | && | \|\| ", e) is not None
            X, r = outer(e)
            while X is not None:                              # (s8)(s4)x: every type on the way
                add(X)
                X, r = outer(r)
            k = re.match(r"\*\((?:volatile )?([su][1248])\*\)", r)
            if k and whole(r):
                add(k.group(1))
        elif re.search(r"(?<![\w.)])%s = (?!=)" % v, ln):
            flag = False
        for m in rx.finditer(e):
            for X in re.findall(r"\((\w+)\)", m.group(1)):
                add(X)
    if flag:                                                  # only constants and truth values
        add({1: "s4", 2: "s4", 4: "u1", 8: "u1"}[n0], 1)
        if n0 == 4:
            add("s1", 0)
    if n0 < 4:                                                # loaded with an extension: movzx r32, m8 is the load of both
        add("u4" if T0[0] == "u" else "s4", 0)
    if T0 == "P":
        T = extends(s, v)                                     # an address, or an index with no reader that shows its type
        C = {T: 1} if T else {}
    return sorted(C, key=lambda T: (-C[T], T))[:most]


def extends(s, v):
    """the 4-byte type when every definition of v (8 bytes) extends a value of it or is a constant, else None"""
    if of(s, v) not in ("s8", "u8", "P") or any("&" + v in x for x in s.body):
        return None
    K = set()
    for ln in s.body:
        m = DEF.match(ln)
        if m and m.group(2) == v:
            X, r = outer(m.group(3))
            k = None
            while X is not None and k is None:
                k = X if SIZE[X] == 4 else None
                X, r = outer(r)
            if k is None and whole(r):
                m2 = re.match(r"\*\((?:volatile )?([su]4)\*\)", r)
                k = m2.group(1) if m2 else s.type(r)[0] if re.match(r"^v\d+$", r) and s.type(r)[0] in ("s4", "u4") else None
            K.add("c" if number(m.group(3)) is not None else k)
        elif re.search(r"(?<![\w.)])%s = (?!=)" % v, ln):
            K.add(None)
    K.discard("c")
    return K.pop() if len(K) == 1 else None


def narrowed(s):
    """every variable of 8 bytes whose definitions only extend 4-byte values (or are constants): -> [(name, 4-byte type)].  The extension
    is then at the readers.  A source writes its indexes one way: all of them together are one change"""
    V = [(v, extends(s, v)) for v in [m.group(1) for d in s.decl for m in [re.search(r"\b(v\d+);$", d)] if m]]
    return [(v, T) for v, T in V if T]


def together(V):
    def f(s):
        for v, T in V:
            s = retype(v, T)(s) or s
        return s
    return f


def alternatives(s):
    """[(kind, name, function)]: one variable, one other type"""
    M = []
    V = narrowed(s)
    if len(V) > 1:
        M.append(("type", "type all " + " ".join(v for v, _T in V), together(V)))
    for v in [m.group(1) for d in s.decl for m in [re.search(r"\b(v\d+);$", d)] if m] + list(s.formals()):
        for T in kinds(s, v):
            M.append(("type", "type %s %s" % (v, T), retype(v, T)))
    return M
