"""rcread: the reader built from the stages: bytes -> lifted list (rclow) -> optimizer undone (rcun) -> C++ (rcil2c), then
the choices the bytes leave open, each tried on the real compiler, many at a time (rcbatch).

Every kind of alternative stands for one compiler routine that throws the information away:
  inline   a value with a name of its own, or the expression written again      GoptOptimizeBlock (value sharing)
  formal   a parameter that is assigned, or a local that starts with it          BuildArgMap, copy merging in Peeps
  order    the order of independent statements                                   Schedule (ready list, priorities)
  scope    the block a frame object is declared in                               ItfRemoveScopes, StackPack
  decl     the order of frame objects                                            StackPack (element list)
  float    a 4-byte constant stored as an integer or as a float                  LoFinalLower (both are mov [m], imm)
  base     an address kept in a variable of its own                              address folding in Lower
The lifter's own open points (rclow.axes: exits, return kind, tail calls, arguments of unknown calls, ...) come first.

    rcread.py show ADDR            best text and rows
    rcread.py rt SAMPLE.. tag=x    -> runs/low/<tag>.jsonl and a summary
"""
import os
import json
import os
import re
import struct
import sys
import time
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rckeep  # noqa: E402
import rcalt  # noqa: E402
import rcbatch  # noqa: E402
import rcloop  # noqa: E402
import rceh  # noqa: E402
import rcjoin  # noqa: E402
import rclow  # noqa: E402
import rcmem  # noqa: E402
import rcsub  # noqa: E402
import rctype  # noqa: E402
import rcwhole  # noqa: E402

VAR = re.compile(r"\b[av]\d+\b")
DEF = re.compile(r"^(?:auto )?(v\d+|a\d+) = (.*);$")
MEM = re.compile(r"\*\((?:volatile )?([suf]\d)\*\)(?:\(\(s8\)([av]\d+) \+ (-?\d+)i64\)|\(s8\)([av]\d+))")
CALL = rcmem.CALLS
SIZE = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "f4": 4, "s8": 8, "u8": 8, "f8": 8, "P": 8, "PR": 8, "PC": 8}


TOK = re.compile(r"\s*(->|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^~!<>?:=.,()\[\]]|[A-Za-z_]\w*|\d+\.?\d*(?:[eE][-+]?\d+)?\w*)")
TYPE = re.compile(r"^(?:[suf]\d|P|PC|void|char|short|int|long|unsigned|signed|float|double|const|volatile|struct|__int64|__m128\w?|"
                  r"VC\d+|[UBS]_?\w*\d+\w*)$")
PREC = {"*": 10, "/": 10, "%": 10, "+": 9, "-": 9, "<<": 8, ">>": 8, "<": 7, ">": 7, "<=": 7, ">=": 7, "==": 6, "!=": 6,
        "&": 5, "^": 4, "|": 3, "&&": 2, "||": 1}


def nodes(e):
    """parts of an expression: [(kind, start, end, parent kind)], kind: bin, cmp, load, call, cast, var, num, addr, un, sel"""
    T, i = [], 0
    while i < len(e):
        m = TOK.match(e, i)
        if not m:
            if e[i:].strip():
                raise ValueError(e[i:i + 20])
            break
        T.append((m.group(1), m.start(1), m.end(1)))
        i = m.end()
    out, k = [], 0

    def peek(n=0):
        return T[k + n][0] if k + n < len(T) else ""

    def add(kind, a, b, ch=()):
        out.append([kind, a, b, None])
        for c in ch:
            if c is not None and out[c][3] is None:
                out[c][3] = kind
        return len(out) - 1

    def unary():
        nonlocal k
        t, a, b = T[k]
        if t in ("*", "&", "-", "~", "!"):
            k += 1
            c = unary()
            return add({"*": "load", "&": "addr"}.get(t, "un"), a, out[c][2], [c])
        if t == "(" and TYPE.match(peek(1)):
            j = k + 1
            while j < len(T) and (TYPE.match(T[j][0]) or T[j][0] == "*"):
                j += 1
            if j < len(T) and T[j][0] == ")":
                k = j + 1
                c = unary()
                return add("cast", a, out[c][2], [c])
        if t == "(":
            k += 1
            c = expr(0)
            assert peek() == ")", e
            z = T[k][2]
            k += 1
            c = add("par", a, z, [c])
        else:
            k += 1
            c = add("num" if t[0].isdigit() else "var", a, b)
        while peek() in ("(", "->", ".", "["):
            q = peek()
            if q == "(":
                k += 1
                ch = [c]
                while peek() != ")":
                    ch.append(expr(0))
                    if peek() == ",":
                        k += 1
                z = T[k][2]
                k += 1
                c = add("call", a, z, ch)
            elif q == "[":
                k += 1
                d = expr(0)
                z = T[k][2]
                k += 1
                c = add("load", a, z, [c, d])
            else:
                z = T[k + 1][2]
                k += 2
                c = add("member", a, z, [c])
        return c

    def expr(lo):
        nonlocal k
        c = unary()
        while k < len(T):
            t = T[k][0]
            if t == "?" and lo <= 0:
                k += 1
                x = expr(0)
                assert peek() == ":", e
                k += 1
                y = expr(0)
                c = add("sel", out[c][1], out[y][2], [c, x, y])
                continue
            q = PREC.get(t)
            if q is None or q < lo:
                break
            k += 1
            d = expr(q + 1)
            c = add("logic" if t in ("&&", "||") else "cmp" if 6 <= q <= 7 else "bin", out[c][1], out[d][2], [c, d])
        return c
    expr(0)
    if k != len(T):
        raise ValueError("rest " + e[T[k][1]:][:30])
    return [tuple(x) for x in out]


def spans(ln):
    """(first column, expressions of a statement line that are computed before its effect)"""
    m = re.match(r"^((?:auto )?[av]\d+ = )(.*);$", ln)
    if m:
        return [(m.start(2), m.group(2), "def")]
    m = re.match(r"^(\} else )?(if \()(.*)(\) \{|\) goto \w+;|\) \{\} else goto \w+;)$", ln)
    if m and not m.group(1):
        return [(m.start(3), m.group(3), "if")]
    m = re.match(r"^(\} while \()(.*)\);$", ln)
    if m:
        return [(m.start(2), m.group(2), "if")]
    m = re.match(r"^(return )(.*);$", ln)
    if m:
        return [(m.start(2), m.group(2), "use")]
    if not simple(ln):
        return []
    d = 0
    for i, c in enumerate(ln):                                # a store: destination = value
        d += c in "([" or -(c in ")]")
        if c == "=" and d == 0 and ln[i - 1] == " " and ln[i + 1] == " ":
            return [(0, ln[:i - 1], "dst"), (i + 2, ln[i + 2:-1], "use")]
    return [(0, ln[:-1], "eff")]


SIZE = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "f4": 4, "s8": 8, "u8": 8, "f8": 8, "P": 8, "PR": 8, "PC": 8, "long": 4, "int": 4}


def width(s, e):
    """size of the value of an expression as far as its first token tells; 0 = not known"""
    e = e.strip()
    while e.startswith("("):
        m = re.match(r"\((\w+)( \*|\*)?\)", e)
        if m and m.group(1) in SIZE:
            return 8 if m.group(2) else SIZE[m.group(1)]
        e = e[1:].strip()
    m = re.match(r"\*\((?:volatile )?(\w+)\*\)", e)
    if m:
        return SIZE.get(m.group(1), 0)
    m = re.match(r"[av]\d+\b", e)
    return SIZE.get(s.type(m.group())[0] or s.formals().get(m.group()), 0) if m else 0


def parts_of(s, conv=False):
    """places where a value inside a statement could have had a variable of its own: [(line, start, end, kind)];
    conv: also conversions that change the size (`cast`) and compares used as values (`cmp`)"""
    out = []
    for i, ln in enumerate(s.body):
        for col, e, how in spans(ln):
            try:
                L = nodes(e)
            except (ValueError, AssertionError, IndexError):
                continue
            top = len(L) - 1
            for n, (k, a, b, up) in enumerate(L):
                if conv and k == "cast":
                    m = re.match(r"\((\w+)\)", e[a:b])
                    z = SIZE.get(m.group(1)) if m else None
                    small = z in (1, 2) and re.search(r" (?:[-+*&|^]|<<|>>) ", e[a + m.end():b]) is not None if z else False
                    if not z or n == top or up == "cast" or width(s, e[a + m.end():b]) in (0, z) and not small:
                        continue                              # an operation on 1 or 2 bytes is an int in C++: its cast is the value
                elif conv and k == "cmp":
                    if how == "if" and up in (None, "par", "un") and (n == top or "&&" in e or "||" in e or up == "un") or n == top:
                        continue
                elif k not in ("bin", "load", "call") or n == top and how in ("def", "dst", "eff"):
                    continue
                if k == "bin" and up in ("par",) and re.search(r"\*\)$", e[:a - 1]):
                    if not conv:
                        continue                              # the address of an access: `base`
                    k = "at"
                if e[a:b].count("(") != e[a:b].count(")"):
                    continue
                out.append((i, col + a, col + b, k))
    return out


class Src:
    """a printed function: lines in front of the body, declarations {name: line}, body lines"""
    def __init__(self, text=None):
        self.head, self.decl, self.body, self.log = [], [], [], []
        if text is None:
            return
        L = text.split("\n")
        i = next(k for k, ln in enumerate(L) if " rt_fn(" in ln and not ln.endswith(";"))
        self.head = L[:i + 1]
        j = i + 2
        while j < len(L) and re.match(r"^    [^=(]*\b[av]\d+(\[[^\]]*\])?;$", L[j]) and not L[j].strip().startswith("return"):
            self.decl.append(L[j].strip())
            j += 1
        k = max(n for n, ln in enumerate(L) if ln == "}")
        self.body = [ln.strip() for ln in L[j:k] if ln.strip()]

    def copy(self):
        o = Src()
        o.head, o.decl, o.body, o.log = self.head, list(self.decl), list(self.body), list(self.log)
        return o

    def text(self):
        return "\n".join(self.head + ["{"] + ["    " + d for d in self.decl] + ["    " + b for b in self.body] + ["}", ""])

    def type(self, v):
        for d in self.decl:
            m = re.match(r"^(.*?)\s*\b(%s)(\[[^\]]*\])?;$" % v, d)
            if m:
                return "P" if m.group(1).strip() == "PR" else m.group(1).strip(), bool(m.group(3))
        return None, False

    def formals(self):
        s = self.head[-1]
        out = {}
        for p in s[s.index("rt_fn(") + 6:s.rindex(")")].split(","):
            m = re.match(r"\s*(.*?)\s*\b(a\d+)$", p)
            if m:
                out[m.group(2)] = "P" if m.group(1) == "PR" else m.group(1)
        return out

    def new(self):
        n = [int(x) for x in re.findall(r"\bv(\d+)\b", "\n".join(self.decl + self.body))]
        return "v%d" % (max(n or [0]) + 1)


def simple(ln):
    """a statement that stays inside its block"""
    return ln.endswith(";") and not re.match(r"^(return|goto|break|continue|L\d+:|\}|\{|do\b|for\b|while\b|if\b|switch|case|default)", ln)


def pure(e):
    return not CALL.search(e) and "volatile" not in e and " ? " not in e or not CALL.search(e) and "volatile" not in e


def access(ln):
    """memory places a statement touches: [(write, base, offset, size)], None in it = unknown place"""
    out = []
    m0 = MEM.match(ln)
    for m in MEM.finditer(ln):
        out.append((m0 is not None and m.start() == 0 and " = " in ln, m.group(2) or m.group(4), int(m.group(3) or 0),
                    SIZE.get(m.group(1), 8)))
    rest = MEM.sub("", ln)
    lhs = rest.split(" = ")[0] if " = " in rest else ""
    if re.search(r"\*\((?:volatile )?\w+\*\)|\bDAT_", rest) or re.match(r"^\*\(", ln) and m0 is None:
        out.append((bool(re.match(r"^\*\(", ln) and m0 is None or "DAT_" in lhs), None, 0, 0))
    return out


def steady(s, ln, v, e):
    """would every use of v get the same value if its expression stood there (the compiler's own kill rules)"""
    fl = rcalt.Flow(rcalt.parse(s.body))
    d = [k for k, t in enumerate(fl.text) if t == ln]
    return len(d) == 1 and rcalt.lasting(fl, d[0], v, e, rcmem.of(s))


# ---- alternatives: name -> function(Src) -> Src or None
def inline(v, near=False):
    def f(s):
        D = [i for i, ln in enumerate(s.body) if DEF.match(ln) and DEF.match(ln).group(1) == v]
        T, arr = s.type(v)
        if len(D) != 1 or T is None or arr or T not in SIZE:
            return None
        i = D[0]
        e = DEF.match(s.body[i]).group(2)
        rx = re.compile(r"\b%s\b" % v)
        U = [j for j, ln in enumerate(s.body) if j != i and rx.search(ln)]
        if not pure(e) or not U or any("&" + v in s.body[j] for j in U) or min(U) < i:
            return None
        if not near and not steady(s, s.body[i], v, e):
            return None
        o = s.copy()
        rep = "((%s)(%s))" % (T, e)
        lim = len(s.body)
        if near:
            lim = next((j for j in range(i + 1, len(s.body)) if CALL.search(s.body[j]) or any(w for w, *_ in access(s.body[j]))),
                       len(s.body))
            if not any(j <= lim for j in U) or all(j <= lim for j in U):
                return None
        for j in U:
            if j <= lim:
                o.body[j] = rx.sub(lambda m: rep, o.body[j])
        if not near:
            del o.body[i]
            o.decl = [d for d in o.decl if not rx.search(d)]
        return o
    return f


def inlinesame(v):
    """v is filled from the same place again behind every store that may change it: the source read the place itself each
    time, GoptOptimizeBlock shared the readings in between"""
    def f(s):
        D = [i for i, ln in enumerate(s.body) if DEF.match(ln) and DEF.match(ln).group(1) == v]
        T, arr = s.type(v)
        E = {DEF.match(s.body[i]).group(2) for i in D}
        if len(D) < 2 or len(E) != 1 or T is None or arr or T not in SIZE:
            return None
        e = E.pop()
        rx = re.compile(r"\b%s\b" % v)
        U = [j for j, ln in enumerate(s.body) if j not in D and rx.search(ln)]
        if not pure(e) or rx.search(e) or not re.search(r"\*\(|\.\w", e) or not U or any("&" + v in s.body[j] for j in U):
            return None
        o = s.copy()
        rep = "((%s)(%s))" % (T, e)
        for j in U:
            o.body[j] = rx.sub(lambda m: rep, o.body[j])
        o.body = [ln for i, ln in enumerate(o.body) if i not in D]
        o.decl = [d for d in o.decl if not rx.search(d)]
        return o
    return f


def inlined(s):
    """every value that is only a repeated expression written out (as far as each one allows it)"""
    o, n = s, 0
    for _ in range(4):
        k = n
        for v in dict.fromkeys(m.group(1) for ln in o.body for m in [DEF.match(ln)] if m and m.group(1)[0] == "v"):
            q = inline(v)(o) or inlinesame(v)(o)
            if q is not None:
                o, n = q, n + 1
        if n == k:
            break
    return o if n else None


def shared(x):
    """the expression x, written several times, gets a variable at its first place, up to the next change of it"""
    def f(s):
        at = [i for i, ln in enumerate(s.body) if x in ln]
        if len(at) < 2:
            return None
        i = at[0]
        o, v = s.copy(), s.new()
        n = 0
        for j in range(i, len(s.body)):
            ln = s.body[j]
            if x in ln:
                w = ln.startswith(x + " = ")
                o.body[j] = (x + ln[len(x):].replace(x, v)) if w else ln.replace(x, v)
                n += ln.count(x) - w
                if w:
                    break
            if j > i and (CALL.search(ln) or simple(ln) and any(w for w, *_ in access(ln))):
                break
        while i > 0 and re.match(r"^(\} else|\}|while|L\d+)", s.body[i]):
            i -= 1
        if n < 2:
            return None
        o.body.insert(i, "auto %s = %s;" % (v, x))
        return o
    return f


def formal(a):
    def f(s):
        T = s.formals().get(a)
        if T is None or not any(ln.startswith(a + " = ") for ln in s.body):
            return None
        o = s.copy()
        v = o.new()
        rx = re.compile(r"\b%s\b" % a)
        o.body = [rx.sub(v, ln) for ln in o.body]
        o.body.insert(0, "%s = %s;" % (v, a))
        o.decl.append("%s %s;" % (T, v))
        return o
    return f


def runs(s):
    """straight stretches of simple statements: [(first, end)]"""
    out, i = [], 0
    while i < len(s.body):
        if not simple(s.body[i]):
            i += 1
            continue
        j = i
        while j < len(s.body) and simple(s.body[j]):
            j += 1
        if j - i > 1:
            out.append((i, j))
        i = j
    return out


def order(ln, d, n):
    """the n-th line with this text moves by d lines inside its stretch"""
    def f(s):
        at = [i for i, x in enumerate(s.body) if x == ln]
        if len(at) <= n:
            return None
        i = at[n]
        r = next((r for r in runs(s) if r[0] <= i < r[1]), None)
        if r is None or not r[0] <= i + d < r[1]:
            return None
        o = s.copy()
        step = 1 if d > 0 else -1
        ctx = rcmem.of(s)
        for _ in range(abs(d)):
            if rcmem.clash(o.body[i], o.body[i + step], ctx):
                return None
            o.body[i], o.body[i + step] = o.body[i + step], o.body[i]
            i += step
        return o
    return f


def opens(ln):
    return ln.endswith("{")


def block(s, use):
    """(index of the line that opens the innermost block holding all lines of use) or -1"""
    st, best = [], None
    for i, ln in enumerate(s.body):
        if ln.startswith("}"):
            if st:
                st.pop()
        if i in use:
            best = list(st) if best is None else [x for x, y in zip(best, st) if x == y]
        if opens(ln):
            st.append(i)
    return best[-1] if best else -1


def span(s, k):
    """(first, last line) of the block line k opens; -1: the whole body"""
    if k < 0:
        return -1, len(s.body)
    n = 0
    for i in range(k, len(s.body)):
        n += opens(s.body[i])
        if i > k and s.body[i].startswith("}"):
            n -= 1
            if n == (1 if opens(s.body[i]) else 0):
                return k, i
    return k, len(s.body)


def scope(V):
    """declarations of V go into the innermost block that holds their uses. Objects of similar size whose scopes do not
    meet share one place in the frame (ColorStackElements): two that have places of their own live side by side"""
    def f(s):
        o = s.copy()
        ins = []
        F, use, at = frame(s), {}, {}
        for v in F:
            use[v] = {i for i, ln in enumerate(s.body) if re.search(r"\b%s\b" % v, ln)}
            j = next((i for i in use[v] if re.search(r"\b%s(\[[^\]]*\])?;$" % v, s.body[i]) and not re.search(r"[=(]", s.body[i])), None)
            at[v] = -1 if j is None else block(s, {j})
        for v in V:
            use.setdefault(v, {i for i, ln in enumerate(s.body) if re.search(r"\b%s\b" % v, ln)})
            at[v] = block(s, use[v])
        for _ in range(8):
            hit = False
            for v in V:
                for w in F:
                    if w == v or v not in F or F[w][0] == F[v][0] or not use[w] or not use[v]:
                        continue
                    a, b = span(s, at[v]), span(s, at[w])
                    z = sorted((F[v][1], F[w][1]))
                    if (a[1] <= b[0] or b[1] <= a[0]) and z[1] <= 2 * z[0]:
                        at[v] = block(s, use[v] | use[w] | {max(a[0], 0), max(b[0], 0)})
                        if w in V:
                            at[w] = at[v]
                        hit = True
            if not hit:
                break
        for v in V:
            d = next((d for d in o.decl if re.search(r"\b%s(\[[^\]]*\])?;$" % v, d)), None)
            k = at[v] if d else -1
            if k < 0:
                continue
            ins.append((k, d))
            o.decl.remove(d)
        if not ins:
            return None
        for k, d in sorted(ins, key=lambda x: -x[0]):
            o.body.insert(k + 1, d)
        return o
    return f


def nice(c):
    """text of the float with these bits when it looks like a number somebody wrote"""
    f = struct.unpack("<f", struct.pack("<i", c))[0]
    if f != f or not 1e-6 < abs(f) < 1e8:
        return None
    t = "%.6g" % f
    if struct.pack("<f", float(t)) != struct.pack("<i", c) or len(t.lstrip("-").replace(".", "").strip("0")) > 6:
        return None
    return (t if "." in t or "e" in t else t + ".0") + "f"


CST = re.compile(r"^\*\(s4\*\)(.*) = (?:\(s4\))?(-?\d+);$")


def floats(zero, only=None):
    def f(s):
        o, n = s.copy(), 0
        for i, ln in enumerate(o.body):
            m = CST.match(ln)
            if not m or only is not None and ln != only:
                continue
            c = int(m.group(2))
            t = "0.0f" if c == 0 and zero else nice(c) if c else None
            if t:
                o.body[i] = "*(f4*)%s = %s;" % (m.group(1), t)
                n += 1
        return o if n else None
    return f


def based(v, c, n):
    """accesses of v at offsets c <= x < c + n go through a variable that holds v + c, made before the first of them"""
    def f(s):
        rx = re.compile(r"\(\(s8\)%s \+ (\d+)i64\)" % v)
        hit = [i for i, ln in enumerate(s.body) if any(c <= int(m.group(1)) < c + n for m in rx.finditer(ln))]
        if len(hit) < 2 or v.startswith("v") and sum(ln.startswith(v + " = ") for ln in s.body) != 1 or \
                v.startswith("a") and any(ln.startswith(v + " = ") for ln in s.body):
            return None
        i = hit[0]
        k = block(s, set(hit))
        if k >= 0 and k > i:
            return None
        st = 0
        for j in range(i - 1, k, -1):                         # the definition must reach every use: same block or outside
            if s.body[j].startswith("}"):
                st += 1
            if opens(s.body[j]):
                st -= 1
            if st < 0:
                i, st = j, 0
        while i > 0 and not (simple(s.body[i - 1]) or opens(s.body[i - 1])):
            i -= 1
        o = s.copy()
        w = o.new()

        def rep(m):
            x = int(m.group(1))
            if not c <= x < c + n:
                return m.group(0)
            return "((s8)%s + %di64)" % (w, x - c) if x > c else "((s8)%s)" % w
        o.body = [rx.sub(rep, ln) for ln in o.body]
        o.body.insert(i, "%s = (P)((s8)%s + %di64);" % (w, v, c))
        o.decl.append("P %s;" % w)
        return o
    return f


STORE = re.compile(r"^(\*?\(.*|DAT_\w+|v\d+\..*) = (?:\([sufP]\w?\))*(v\d+);$")


def reload(ln, n):
    """behind `M = v` the variable v is read from M again (load reuse of GoptOptimizeBlock the other way round)"""
    m = STORE.match(ln)
    M, v = m.group(1), m.group(2)

    def f(s):
        at = [i for i, x in enumerate(s.body) if x == ln]
        T, arr = s.type(v)
        if len(at) <= n or T is None or arr:
            return None
        i, o, rx, hit = at[n], s.copy(), re.compile(r"\b%s\b" % v), 0
        ctx = rcmem.of(s)
        for j in range(i + 1, len(s.body)):
            x = s.body[j]
            d = DEF.match(x)
            if d and d.group(1) == v:
                if rx.search(d.group(2)):
                    return None
                break
            if rx.search(x):
                o.body[j] = rx.sub(lambda _m: "((%s)%s)" % (T, M), x)
                hit += 1
            if CALL.search(x) and not x.startswith("}") or simple(x) and rcmem.clash(x, ln, ctx) and not d:
                break
        if not hit:
            return None
        if i and DEF.match(o.body[i - 1]) and DEF.match(o.body[i - 1]).group(1) == v and \
                sum(bool(rx.search(x)) for x in o.body) == 2:
            o.body[i] = "%s = %s;" % (M, DEF.match(o.body[i - 1]).group(2))
            del o.body[i - 1]
            o.decl = [x for x in o.decl if not rx.search(x)]
        return o
    return f


def closing(B, i):
    """line that closes the block opened in line i"""
    d = 0
    for j in range(i, len(B)):
        if j > i and B[j].startswith("}"):
            d -= 1
            if d == 0:
                return j
        if opens(B[j]):
            d += 1
    return None


def pretest(ln, n, how):
    """if (C) { .. do { B } while (D); } is a loop whose test LgZtripTest1 copied in front of it"""
    def f(s):
        at = [i for i, x in enumerate(s.body) if x == ln]
        if len(at) <= n:
            return None
        B, i = s.body, at[n]
        e = closing(B, i)
        d = next((j for j in range(i + 1, e or 0) if not simple(B[j])), None)
        if e is None or d is None or B[d] != "do {" or B[e] != "}":
            return None
        w = closing(B, d)
        m = re.match(r"^\} while \((.*)\);$", B[w])
        if w != e - 1 or not m:
            return None
        pre, loop, o = B[i + 1:d], B[d + 1:w], s.copy()
        cond = m.group(1) if how == "own" else re.match(r"^if \((.*)\) \{$", ln).group(1)
        if how == "in":
            o.body[i:e + 1] = ["while (%s) {" % cond] + pre + loop + ["}"]
        else:
            o.body[i:e + 1] = pre + ["while (%s) {" % cond] + loop + ["}"]
        return o
    return f


def frame(s):
    """{variable: (frame offset, size)} of the objects that live in the frame"""
    for x in s.head:
        if x.startswith("// frame "):
            return {y.split(":")[0]: (int(y.split(":")[1]), int(y.split(":")[2])) for y in x[9:].split()}
    return {}


def grown(v, n):
    """v is a larger object than its uses show (StackPack sorts by size)"""
    def f(s):
        d = next((d for d in s.decl if re.search(r"\b%s;$" % v, d)), None)
        fr = frame(s)
        if d is None or v not in fr or n <= fr[v][1]:
            return None
        o = s.copy()
        o.decl[o.decl.index(d)] = "struct { %s o; char x[%d]; } %s;" % (d[:-len(v) - 1].strip(), n - fr[v][1], v)
        o.body = [re.sub(r"\b%s\b" % v, v + ".o", x) for x in o.body]
        return o
    return f


def sized(v, n):
    """v is only passed by address: its size is open"""
    def f(s):
        d = next((d for d in s.decl if re.search(r"\b%s;$" % v, d)), None)
        if d is None or any(re.search(r"(?<!&)\b%s\b" % v, x) for x in s.body):
            return None
        o = s.copy()
        z = 8 if n % 8 == 0 else 4 if n % 4 == 0 else 1
        o.decl[o.decl.index(d)] = "struct { s%d q[%d]; } %s;" % (z, n // z, v)
        return o
    return f


def joined(V):
    """neighbours in the frame are members of one object"""
    def f(s):
        fr = frame(s)
        D = {v: next((d for d in s.decl if re.search(r"\b%s;$" % v, d)), None) for v in V}
        if any(d is None for d in D.values()):
            return None
        L = sorted(V, key=lambda v: fr[v][0])
        o, t, at = s.copy(), [], fr[L[0]][0]
        for k, v in enumerate(L):
            if fr[v][0] > at:
                t.append("char x%d[%d];" % (k, fr[v][0] - at))
            t.append("%s %s;" % (D[v][:-len(v) - 1].strip(), "m" + v))
            at = fr[v][0] + fr[v][1]
            o.decl.remove(D[v])
        w = o.new()
        o.decl.append("struct { %s } %s;" % (" ".join(t), w))
        o.body = [re.sub(r"\b(%s)\b" % "|".join(L), lambda m: "%s.m%s" % (w, m.group(1)), x) for x in o.body]
        return o
    return f


def wrapped(v):
    """v is the only member of a class object (a guard, a handle, an iterator): the allocator takes aggregates like floats
    before every integer (NColPrioritizeCandidates 10184d70: type class outside 1..4 comes first)"""
    def f(s):
        d = next((d for d in s.decl if re.match(r"^\w+ %s;$" % v, d.strip())), None)
        o = s.copy()
        if d is not None:
            o.decl[o.decl.index(d)] = "struct { %s o; } %s;" % (d.split()[0], v)
            o.body = [re.sub(r"\b%s\b" % v, v + ".o", x) for x in o.body]
            return o
        at = [i for i, x in enumerate(s.body) if x.startswith("auto %s = " % v)]
        if len(at) != 1:
            return None
        e = s.body[at[0]][len("auto %s = " % v):-1]
        o.body = [re.sub(r"\b%s\b" % v, v + ".o", x) for x in o.body]
        o.body[at[0]] = "struct { decltype(%s) o; } %s; %s.o = %s;" % (e, v, v, e)
        return o
    return f


def fieldtype(s, v, f):
    """(offset, type) of the member f of the own object v"""
    m = re.match(r"^m(\d+)_(\d+)_(\d+)\.f$", f)
    if m:
        k, n = int(m.group(2)), int(m.group(3))
        t = "f%d" % n if k == 5 else "%s%d" % ("u" if k == 2 else "s", n)
        return (int(m.group(1)), t) if t in SIZE else None
    if "." in v:
        o, k = v.split(".")
        d = next((d for d in s.decl if d.endswith("} %s;" % o)), "")
        q = re.search(r"\b(\w+) %s;" % k, d)
        t = q and q.group(1)
    else:
        t = s.type(v)[0]
    h = next((h for h in s.head if t and re.match(r"^(?:struct|union) %s \{" % re.escape(t), h)), "")
    q = re.search(r"\b(\w+) %s;" % f, h)
    return (int(f[1:]), q.group(1)) if q and q.group(1) in SIZE and re.match(r"^o\d+$", f) else None


def via(v):
    """the own object v is reached through a pointer: the `this` of its inlined member functions.  The address takes the
    pointer's place in GlobalOptimize behind the first round of single-use values, so what was stored through it and read
    again is not folded together with the reading statement (rc_passes 32.5)"""
    rx = re.compile(r"(?<![\w.&])%s\.(m\d+_\d+_\d+\.f|o\d+)\b" % re.escape(v))

    def f(s):
        o, w = s.copy(), s.new()
        ok = [True]

        def g(m):
            t = fieldtype(s, v, m.group(1))
            if t is None:
                ok[0] = False
                return m.group(0)
            return "*(%s*)%s" % (t[1], "((s8)%s + %di64)" % (w, t[0]) if t[0] else "(s8)" + w)
        o.body = [rx.sub(g, x) for x in s.body]
        if not ok[0] or o.body == s.body:
            return None
        r = v.split(".")[0]
        k = next((i for i, x in enumerate(s.body) if re.search(r"\b%s;$" % r, x) and " = " not in x and not x.startswith("return")), -1)
        o.decl.append("P %s;" % w)
        o.body.insert(k + 1, "%s = (P)(s8)&%s;" % (w, v))
        return o
    return f


def name(ln, n, x):
    """the value with text x (n-th place in a line with text ln) gets a variable made in front of the statement"""
    def f(s):
        at = [i for i, y in enumerate(s.body) if y == ln]
        if len(at) <= n:
            return None
        i = at[n]
        o = s.copy()
        v = o.new()
        o.body[i] = o.body[i].replace(x, v)
        o.body.insert(i, "auto %s = %s;" % (v, x))
        return o
    return f


SCALAR = ("s1", "u1", "s2", "u2", "s4", "u4", "s8", "u8", "f4", "f8", "P")


def oldvalues(s):
    """[(v, line of its definition, line of the store, line of the later use, start, end)]: v = [m]; [m] = f(v); .. X(v) ..:
    the source made X in front of the change of [m] (`p = &a[n]; ++n; return p`), each reading written out.  The readings
    are shared in GoptOptimizeBlock and the only use of X takes its place behind the store, which leaves v in a variable"""
    out, B, ctx = [], s.body, None
    for i, ln in enumerate(B):
        m = DEF.match(ln)
        if not m or m.group(1)[0] != "v" or not pure(m.group(2)) or not re.search(r"\*\(|\.\w|DAT_", m.group(2)):
            continue
        v, e = m.group(1), m.group(2)
        rx = re.compile(r"(?<![\w.&])%s\b" % v)
        if sum(1 for x in B if DEF.match(x) and DEF.match(x).group(1) == v) != 1 or any("&" + v in x for x in B):
            continue
        ctx = ctx or rcmem.of(s)
        P = rcmem.refs(e, ctx)
        j = i + 1
        while j < len(B) and simple(B[j]) and not CALL.search(B[j]) and not (rcmem.kills(B[j], e, P, ctx) and rx.search(B[j])):
            j += 1
        if j >= len(B) or not simple(B[j]) or CALL.search(B[j]):
            continue
        k = j + 1
        while k < len(B) and simple(B[k]) and not rx.search(B[k]):
            k += 1
        if k >= len(B) or not rx.search(B[k]) or not (simple(B[k]) or B[k].startswith(("return ", "if ("))):
            continue
        for q, a, b, kind in parts_of(s):
            if q != k or kind == "call" or not rx.search(B[k][a:b]) or not pure(B[k][a:b]):
                continue
            x = B[k][a:b]
            Q = rcmem.refs(x, ctx)
            if not any(rcmem.kills(B[n], x, Q, ctx) for n in range(j, k)):
                out.append((v, i, j, k, a, b))
    return out


def ahead(t, out=True):
    def f(s):
        if t not in oldvalues(s):
            return None
        v, i, j, k, a, b = t
        o, w = s.copy(), s.new()
        e, T = DEF.match(s.body[i]).group(2), s.type(v)[0]
        rx = re.compile(r"(?<![\w.&])%s\b" % v)
        x = s.body[k][a:b]
        o.body[k] = s.body[k][:a] + w + s.body[k][b:]
        if out:
            if any(rx.search(y) for n, y in enumerate(o.body) if n not in range(i, j + 1)):
                return None
            x = rx.sub(lambda m: "((%s)(%s))" % (T, e), x)
            for n in range(i + 1, j + 1):
                o.body[n] = rx.sub(lambda m: "((%s)(%s))" % (T, e), o.body[n])
            o.decl = [d for d in o.decl if not rx.search(d)]
        o.body.insert(j, "auto %s = %s;" % (w, x))
        if out:
            del o.body[i]
        return o
    return f


EXT = re.compile(r"^\((s8|u8|s4|u4)\)(.*)$")


def narrower(s, v):
    """type of the values that all definitions of v extend; None = there is no single one"""
    T = s.type(v)
    if T[0] not in SIZE or T[1] or any("&" + v in x for x in s.body):
        return None
    t = set()
    for ln in s.body:
        m = DEF.match(ln)
        if not m or m.group(1) != v:
            continue
        if ln.startswith("auto "):
            return None
        e = ln[ln.index(" = ") + 3:-1]
        c = EXT.match(e)
        k = re.match(r"\*\((?:volatile )?([su][124])\*\)|\(([su][124])\)", c.group(2)) if c else None
        try:
            if not k or nodes(e)[-1][0] != "cast":
                return None
        except (ValueError, AssertionError, IndexError):
            return None
        t.add(k.group(1) or k.group(2))
    t = t.pop() if len(t) == 1 else None
    return t if t and SIZE[t] < SIZE[T[0]] else None


def narrow(v):
    """the variable has the type its value had in memory, the extension belongs to its wide readers.  One instruction loads
    and extends (Lower: 0x514 of a load), so the bytes do not show which of the two the source had; the readers that take
    the narrow value and the copies made for the wide ones differ (GoptSingleUseCopyProp, the hash of the converted value)"""
    def f(s):
        t = narrower(s, v)
        if t is None:
            return None
        o, T = s.copy(), s.type(v)[0]
        rx = re.compile(r"(\((s1|u1|s2|u2|s4|u4)\))?(?<![\w.&])%s\b(?![\w.])" % v)

        def g(m):
            c = m.group(1)
            if c and SIZE[m.group(2)] <= SIZE[t]:
                return v if SIZE[m.group(2)] == SIZE[t] and m.group(2) == t else c + v
            return (c or "") + "((%s)%s)" % (T, v)
        for i, ln in enumerate(o.body):
            m = DEF.match(ln)
            if m and m.group(1) == v:
                e = EXT.match(ln[ln.index(" = ") + 3:-1]).group(2)
                o.body[i] = "%s = %s;" % (v, rx.sub(g, e))
            else:
                o.body[i] = rx.sub(g, ln)
        o.decl = [re.sub(r"^.*?(?=\b%s;$)" % v, t + " ", d) if re.search(r"\b%s;$" % v, d) else d for d in o.decl]
        return o
    return f


def keep(v):
    """the variable v stays although its value is read once. GoptSingleUseCopyProp moves such a value to its use, but it
    collects its candidates once, in front of its first run: a variable with a second reading at that time keeps its place
    also when that reading is folded away later. `v = v ? v : v` is such a reading that leaves nothing behind"""
    def f(s):
        at = [i for i, y in enumerate(s.body) if DEF.match(y) and DEF.match(y).group(1) == v]
        if len(at) != 1:
            return None
        o = s.copy()
        o.body.insert(at[0] + 1, "%s = %s ? %s : %s;" % (v, v, v, v))
        return o
    return f


def keepart(ln, n, x):
    """`name`, and the variable stays"""
    def f(s):
        o = name(ln, n, x)(s)
        if o is not None:
            i = next(i for i, y in enumerate(o.body) if y.startswith("auto ") and y not in s.body)
            v = DEF.match(o.body[i]).group(1)
            o.body.insert(i + 1, "%s = %s ? %s : %s;" % (v, v, v, v))
        return o
    return f


def alternatives(s, far=3):
    """[(kind, name, function)]"""
    M = rcalt.alternatives(s)
    B = s.body
    defs = {}
    for ln in B:
        m = DEF.match(ln)
        if m:
            defs[m.group(1)] = defs.get(m.group(1), 0) + 1
    for v, n in defs.items():
        if v.startswith("v") and n == 1:
            M.append(("inline", "inline %s" % v, inline(v)))
            M.append(("inline", "inline near %s" % v, inline(v, True)))
            if s.type(v)[0] in SCALAR and not s.type(v)[1]:
                M.append(("keep", "keep %s" % v, keep(v)))
        if v.startswith("v") and n > 1:
            M.append(("inline", "inline same %s" % v, inlinesame(v)))
        if v.startswith("a"):
            M.append(("formal", "local for %s" % v, formal(v)))
        elif narrower(s, v):
            M.append(("width", "narrow %s" % v, narrow(v)))
    M.append(("inline", "inline all", inlined))
    M += rctype.alternatives(s)
    for t in oldvalues(s):
        M.append(("ahead", "ahead %s in %s" % (t[0], B[t[3]][t[4]:t[5]][:60]), ahead(t)))
        M.append(("ahead", "ahead of the change of %s, %s" % (t[0], B[t[3]][t[4]:t[5]][:60]), ahead(t, False)))
    M += rcwhole.alternatives(s)
    if CALLS != "0":
        import rccall
        M += rccall.alternatives(s)
    for v in defs:
        if v[0] == "v" and (s.type(v)[0] in SCALAR and not s.type(v)[1] or s.type(v)[0] is None) and not any("&" + v in ln for ln in B):
            M.append(("object", "object %s" % v, wrapped(v)))
    many = {}
    for i, a, b, k in parts_of(s):
        if k != "call":
            many.setdefault(B[i][a:b], set()).add(i)
    for x, at in many.items():
        if len(at) > 1:
            M.append(("share", "share %s" % x[:60], shared(x)))
    obj = [re.search(r"\b([av]\d+)(\[[^\]]*\])?;$", d).group(1) for d in s.decl if re.search(r"\b([av]\d+)(\[[^\]]*\])?;$", d)]
    fr = [v for v in obj if any("&" + v in ln for ln in B)]
    if fr:
        M.append(("scope", "scopes " + " ".join(fr), scope(fr)))
        for v in fr if len(fr) > 1 else ():
            M.append(("scope", "scope " + v, scope([v])))
    own = sorted({m.group(1) for ln in B for m in re.finditer(r"(?<![\w.&])(v\d+(?:\.mv\d+)?)\.(?:m\d+_\d+_\d+\.f|o\d+)\b", ln)})
    for v in own:
        M.append(("via", "via %s" % v, via(v)))
    F = {v: x for v, x in frame(s).items() if v in fr}
    for v, (_o, z) in F.items():
        up = min([o for o, _z in F.values() if o > F[v][0]] or [1 << 30]) - F[v][0]
        plain = not any(re.search(r"(?<!&)\b%s\b" % v, x) for x in B)
        for n in sorted({(z + 7) // 8 * 8, z // 8 * 8 + 8, z // 8 * 8 + 16} | ({1, 4, 12, z // 2 // 8 * 8} if plain else set())):
            if n != z and 0 < n <= up and plain:
                M.append(("frame", "size %s %d" % (v, n), sized(v, n)))
            elif z < n <= up:
                M.append(("frame", "grow %s %d" % (v, n), grown(v, n)))
    O = sorted(F, key=lambda v: F[v][0])
    for a, b in zip(O, O[1:]):
        M.append(("frame", "join %s %s" % (a, b), joined([a, b])))
    if len(O) > 2:
        M.append(("frame", "join all", joined(O)))
    had = {}
    for ln in B:
        n = had[ln] = had.get(ln, -1) + 1
        if STORE.match(ln):
            M.append(("reload", "reload %s" % ln[:50], reload(ln, n)))
        if ln.startswith("if (") and ln.endswith(") {"):
            for how in ("in", "out", "own"):
                M.append(("loop", "loop %s %s" % (how, ln[:40]), pretest(ln, n, how)))
    if any(CST.match(ln) for ln in B):
        M.append(("float", "floats", floats(False)))
        M.append(("float", "floats and zeros", floats(True)))
    off = {}
    for ln in B:
        for m in re.finditer(r"\(\(s8\)([av]\d+) \+ (\d+)i64\)", ln):
            off.setdefault(m.group(1), {}).setdefault(int(m.group(2)), 0)
            off[m.group(1)][int(m.group(2))] += 1
    for v, O in off.items():
        K = sorted(O)
        for i, c in enumerate(K):
            for n in {8 * 2, 64, 1 << 20}:
                if sum(O[k] for k in K[i:] if k < c + n) > 1 and c >= 8:
                    M.append(("base", "address %s+%d %d" % (v, c, n), based(v, c, n)))
    had = set()
    for i, a, b, k in parts_of(s, True):
        ln = s.body[i]
        n = [j for j, y in enumerate(s.body) if y == ln].index(i)
        if (i, ln[a:b]) not in had:
            had.add((i, ln[a:b]))
            if k != "at":
                M.append(("name", "name %s in %s" % (ln[a:b][:40], ln[:30]), name(ln, n, ln[a:b])))
            if k in ("bin", "cast", "cmp", "at"):
                M.append(("keep", "keep %s in %s" % (ln[a:b][:40], ln[:30]), keepart(ln, n, ln[a:b])))
    seen = {}
    for a, b in runs(s):
        for i in range(a, b):
            n = seen.get(B[i], 0)
            seen[B[i]] = n + 1
            for d in range(-far, far + 1):
                if d and a <= i + d < b and not (d == -1):    # one up = the neighbour one down
                    M.append(("order", "move %d %s" % (d, B[i][:40]), order(B[i], d, n)))
    return M


def dist(r):
    return r["rows"] if r.get("ok") and r.get("rows") is not None else 1 << 20


REG = re.compile(r"\b(r[a-ds]?[a-z0-9]{1,3}|e[a-ds][a-z]|[a-ds][ihxlp]l?|xmm\d+)\b")


def shape(r):
    """rows that differ when the names of the registers are left out"""
    n = 0
    for tag, g, o in r.get("diff", []):
        if tag == "target":
            n += 1
            continue
        a = [x.mn + " " + REG.sub("R", x.ops) for x in g]
        b = [x.mn + " " + REG.sub("R", x.ops) for x in o]
        if len(a) == len(b):
            n += sum(x != y for x, y in zip(a, b))
        else:
            c = {}
            for x in a:
                c[x] = c.get(x, 0) + 1
            hit = 0
            for y in b:
                if c.get(y, 0):
                    c[y] -= 1
                    hit += 1
            n += max(len(a), len(b)) - hit
    return n


FRAME = re.compile(r"\[rsp(?: \+ (?:0x[0-9a-f]+|\d+))?\]|\[rbp - (?:0x[0-9a-f]+|\d+)\]")


def skeleton(r):
    """rows that differ when registers, places in the frame and the order inside a differing run are left out: what the
    passes before the register allocator decided"""
    n = 0
    for tag, g, o in r.get("diff", []):
        if tag == "target":
            n += 1
            continue
        c = {}
        for x in g:
            k = x.mn + " " + REG.sub("R", FRAME.sub("[F]", x.ops))
            c[k] = c.get(k, 0) + 1
        hit = 0
        for x in o:
            k = x.mn + " " + REG.sub("R", FRAME.sub("[F]", x.ops))
            if c.get(k, 0):
                c[k] -= 1
                hit += 1
        n += max(len(g), len(o)) - hit
    return n


FAIL = (1 << 20, 1 << 20, 1 << 20)
LATENT = ("inline", "reload", "loop", "scope", "exit", "split", "else", "known", "home", "unshare", "result", "volatile", "swap",
          "head", "own", "count", "keep", "tail", "object", "whole", "apart", "flag", "via", "type", "behind", "dup", "fork", "hole")       # kinds whose effect may show only together with another one


SCHED = os.environ.get("RC_SCHED", "0") != "0"               # exchanges called for by the scheduler's order
LAST = {}                                                    # text -> its comparison with source lines (hot)


def hot(s, va, size, flags):
    """body lines of the statements behind the differing rows"""
    import rccmp
    try:
        r = rccmp.compile_and_compare(s.text(), list(flags), va, size, "rt_fn")
    except Exception:
        return None
    if not r.get("ok"):
        return None
    base = len("\n".join(s.head).split("\n")) + 1 + len(s.decl) + 1
    O = r.get("O") or []
    at = {o.addr: i for i, o in enumerate(O)}
    LAST[s.text()] = r
    out = set()
    prev = 0
    for tag, g, o in r["diff"]:
        L = [x.line for x in o]
        if o:
            prev = at.get(o[-1].addr, prev)
        else:
            L = [O[prev].line] if prev < len(O) else []
        out |= {x - base for x in L if x}
    return {x for x in out if 0 <= x < len(s.body)}


def focus(s, va, size, flags):
    """body lines behind the FIRST decision of NColor (10066390) that differs, when registers are all that differs; the other
    rows follow from it.  None: something else differs"""
    import rcreg
    R = rcreg.lines(s.text(), va, size, flags)
    if R is None:
        return None
    base = len("\n".join(s.head).split("\n")) + 1 + len(s.decl) + 1
    one, two = [{x - base for x in r if 0 <= x - base < len(s.body)} for r in R]
    return (one, two) if one else (two, set()) if two else None


def directed(t, va, size, flags):
    """[(name, text)]: the changes that the first differing decision of the register allocator calls for.  The lifetime y that has
    the root's register in the game was served first there, here later: as a one-member object (a smart pointer) its value appears
    more often in front of NColor and ranks higher"""
    import rcreg
    try:
        rep = rcreg.study([(0, t, va, size)], list(flags))[0]
        if not rep.get("reg") or rep["root"] is None:
            return []
        c, _w = rcreg.reason(rep)
    except Exception:
        return []
    out = []
    y = rep.get("y")
    if y is not None and "order" in c:
        v = (y["sym"]["name"] or "").split("$")[0]
        if re.match(r"v\d+$", v):
            try:
                o = wrapped(v)(Src(t))
            except Exception:
                o = None
            if o is not None:
                out.append(("object " + v, o.text()))
    return out


def reach(s, o, H):
    """distance between the lines an alternative changes and the lines behind the differing rows"""
    if not H:
        return 0
    A, B = s.body, o.body
    if len(A) == len(B):
        T = [i for i, (x, y) in enumerate(zip(A, B)) if x != y]
    else:
        p = 0
        while p < min(len(A), len(B)) and A[p] == B[p]:
            p += 1
        q = 0
        while q < min(len(A), len(B)) - p and A[-1 - q] == B[-1 - q]:
            q += 1
        T = [p, max(p, len(A) - 1 - q)]
        if any(p <= h <= T[1] for h in H):
            return 0
    if not T:
        return 0
    return min(abs(h - t) for h in H for t in T)


def search(s, va, size, flags, cap=200, rounds=6, secs=12.0, log=None, width=3, first=3, deep=False):
    """best source found by applying alternatives -> (rows, Src, texts tried)

    A compiler pass that works before the register allocator is judged by what it leaves behind, not by the registers:
    while more than `first` rows differ in structure, those are counted first, the rows as they are only afterwards."""
    t0 = time.time()
    cost, text = {}, {}
    tried = 0

    def judge(L):
        nonlocal tried
        todo = []
        for c in L:
            t = c.text()
            if t not in cost:
                cost[t], text[t] = None, c
                todo.append((t, t, va, size))
        tried += len(todo)
        for t, r in rcbatch.run(todo, flags).items():
            d = dist(r)
            cost[t] = (d, shape(r), skeleton(r)) if d < 1 << 20 else FAIL
        return [cost[c.text()] or FAIL for c in L]
    sc = judge([s])[0]
    done = set()
    phases = [True, False] if first is not None and FAIL > sc and sc[2] > first else [False]
    top = (sc, s)
    for early in phases:
        lim = secs * (0.6 if early else 1)

        def key(c):
            return (c[2], c[0], c[1]) if early else c
        if not early and len(phases) > 1:                    # go on from the best of both orders
            P = sorted([(c, text[t]) for t, c in cost.items() if c and c < FAIL], key=lambda x: (x[0], len(x[1].log)))
            beam = P[:2] + [x for x in [top] if x[1].text() not in [y[1].text() for y in P[:2]]]
            top = P[0]
        else:
            beam = [top]
        stale = 0
        for rd in range(rounds):
            if top[0][0] == 0 or time.time() - t0 > lim:
                break
            new = {}
            for k, (sc, st) in enumerate(beam):
                if (early, st.text()) in done or time.time() - t0 > lim:
                    continue
                done.add((early, st.text()))
                F = focus(st, va, size, flags) if FOCUS != "0" and not early else None
                H = F[0] | F[1] if F else hot(st, va, size, flags)
                C = []
                r9 = LAST.pop(st.text(), None)
                X = []
                if r9 is not None and SCHED and not early:
                    import rcsched
                    X = rcsched.alternatives(st, r9)
                for kind, name, f in X + alternatives(st):
                    if early and kind == "order":
                        continue
                    o = f(st)
                    if o is not None and (o.text() not in cost or not early and len(phases) > 1):
                        C.append((min(reach(st, o, F[0]), 1 + reach(st, o, H)) if F else reach(st, o, H), kind, name, f, o))
                m = cap if k == 0 else cap // 3
                if len(C) > m:                                # near ones first, every kind keeps its share
                    C.sort(key=lambda c: min(c[0], 9))
                    by = {}
                    for c in C:
                        by.setdefault(c[1], []).append(c)
                    C = []
                    while len(C) < m and any(by.values()):
                        for q in list(by):
                            if by[q]:
                                C.append(by[q].pop(0))
                if not C:
                    continue
                sk = key(sc)
                near = [c for c in C if c[0] <= 1] if F else C
                R = [key(x) for x in judge([c[4] for c in near])]
                if len(near) < len(C):                        # what the root decision calls for comes first, on its own
                    if any(r[0] == 0 for r in R):
                        C = near
                    else:
                        far = [c for c in C if c[0] > 1]
                        C, R = near + far, R + [key(x) for x in judge([c[4] for c in far])]
                for c, r in zip(C, R):
                    if r[0] < 1 << 20:
                        new[c[4].text()] = (r, c[4], st.log + [c[2]])
                G = sorted([i for i in range(len(C)) if R[i] <= sk], key=lambda i: R[i])
                J = []

                def chain(I):
                    cur, nm, n = st, list(st.log), 0
                    for i in I:
                        o = C[i][3](cur)
                        if o is not None:
                            cur, nm, n = o, nm + [C[i][2]], n + 1
                            if n > 1:
                                J.append((cur, list(nm)))
                up = [i for i in G if R[i] < sk][:14]
                flat = [i for i in G if R[i] == sk and C[i][1] in LATENT][:14]
                chain(up)
                chain(flat)
                if up:
                    chain(up[:4] + flat)
                E = sorted([i for i in range(len(C)) if R[i][0] <= sk[0] + 2 and (R[i] < sk or C[i][1] not in ("order",))],
                           key=lambda i: (R[i], C[i][0]))[:10 if k == 0 else 5]
                for x in range(len(E)):
                    for y in range(x):
                        a, b = C[E[y]], C[E[x]]
                        o = a[3](st)
                        o = o and b[3](o)
                        if o is not None:
                            J.append((o, st.log + [a[2], b[2]]))
                if J:
                    for (o, nm), r in zip(J, judge([x[0] for x in J])):
                        if r < FAIL and o.text() not in new:
                            new[o.text()] = (key(r), o, nm)
            L = sorted(new.values(), key=lambda x: (x[0], len(x[1].decl), len(x[2])))
            for r, o, nm in L[:40]:
                o.log = nm
                text[o.text()] = o
            if not L:
                break
            old = key(top[0])
            if L[0][0] < old:
                top = (cost[L[0][1].text()], L[0][1])
                if log is not None:
                    log.append((rd, top[0][0], list(top[1].log)))
            stale = 0 if key(top[0]) < old else stale + 1
            if stale > 1:
                break
            zero = [o for r, o, _n in L[:40] if cost[o.text()][0] == 0]
            if zero:
                top = (cost[zero[0].text()], zero[0])
                break
            beam = [(cost[o.text()], o) for r, o, _n in L if r[0] <= key(top[0])[0] + 2 and (early, o.text()) not in done][:width]
            if not beam:
                break
        if top[0][0] == 0:
            break
    c, o = min([(c, len(text[t].log), t) for t, c in cost.items() if c and c < FAIL] or [(top[0], 0, None)])[::2]
    if o is not None and c[0] < top[0][0]:
        top = (c, text[o])

    def second():
        """time is left and no single step helps: steps that only exist behind another one, then pairs near the rows"""
        st, b0 = top[1], top[0]
        H = hot(st, va, size, flags)
        C = []
        for kind, name, f in alternatives(st):
            o = f(st)
            if o is not None:
                C.append((min(reach(st, o, H), 9), (cost.get(o.text()) or FAIL)[0], kind, name, f, o))
        C.sort(key=lambda c: c[:2])
        names = {c[2:4] for c in C}

        def batches():
            J = []
            for d, _r, kind, name, f, o in C:
                if kind == "order" or time.time() - t0 > secs:
                    continue
                for k2, n2, g in alternatives(o):
                    if (k2, n2) not in names and k2 != "order":
                        q = g(o)
                        if q is not None and q.text() not in cost:
                            J.append((q, st.log + [name, n2]))
                if len(J) >= 90:
                    yield J
                    J = []
            yield J
            J = []
            N = [c for c in C if c[0] <= 1][:60]
            for x in range(len(N)):
                for y in range(x):
                    if N[y][2] == N[x][2] == "order":
                        continue
                    o = N[x][4](N[y][5])
                    if o is not None and o.text() not in cost:
                        J.append((o, st.log + [N[y][3], N[x][3]]))
                    if len(J) >= 90:
                        yield J
                        J = []
            yield J
        for J in batches():
            if time.time() - t0 > secs:
                break
            R = judge([o for o, _n in J]) if J else []
            for (o, nm), r in zip(J, R):
                o.log = nm
            w = [i for i in range(len(J)) if R[i] < b0]
            if w:
                i = min(w, key=lambda i: R[i])
                return R[i], J[i][0]
        return None
    while deep and top[0][0] and time.time() - t0 < secs - 1:
        w = second()
        if w is None:
            break
        top = w
        if top[0][0] and time.time() - t0 < secs - 1:
            r, o, n = search(top[1], va, size, flags, cap, rounds, secs - (time.time() - t0), None, width, None, False)
            tried += n
            if r < top[0][0]:
                top = ((r,) + top[0][1:], o)
    return top[0][0], top[1], tried


def statements(s, k):
    """[(first, last line)] of the statements that stand directly in the block line k opens (-1: the whole body)"""
    a, b = span(s, k)
    out, d, st = [], 0, a + 1
    for i in range(a + 1, b):
        ln = s.body[i]
        d += opens(ln) - ln.startswith("}")
        if d == 0:
            out.append((st, i))
            st = i + 1
    return out


def ended(s, inner=True):
    """a call in front of a return becomes a jump only when no own object whose address went away is still in scope (the callee
    could use it).  The bytes hold such a jump: the scope of these objects was over, they get a block of their own"""
    V = [v for v in (re.search(r"\b([av]\d+)(\[[^\]]*\])?;$", d) for d in s.decl) if v]
    V = [m.group(1) for m in V if any(re.search(r"&%s\b" % m.group(1), ln) for ln in s.body)]
    U = {i for i, ln in enumerate(s.body) if any(re.search(r"(?<![\w.])%s\b" % v, ln) for v in V)}
    if not U:
        return s
    k = block(s, U)
    S = statements(s, k)
    lo = next((j for j, (a, b) in enumerate(S) if a <= min(U) <= b), None)
    hi = next((j for j, (a, b) in enumerate(S) if a <= max(U) <= b), None)
    if lo is None or hi is None or lo == 0 and hi == len(S) - 1 and (k < 0 or not inner):
        return s
    o = s.copy()
    D = [d for d in s.decl if any(re.search(r"\b%s(\[[^\]]*\])?;$" % v, d) for v in V)]
    o.decl = [d for d in s.decl if d not in D]
    if lo == 0 and hi == len(S) - 1:                          # an inner block all of whose statements belong to them: they live in it
        o.body[k + 1:k + 1] = D
        return o
    o.body[S[lo][0]:S[hi][1] + 1] = ["{"] + D + s.body[S[lo][0]:S[hi][1] + 1] + ["}"]
    return o


AXIS = "1"
CALLS = os.environ.get("RC_CALLS", "1")                     # "0": without the forms of rccall.py
WHOLE = "0"                                                   # "1": neighbouring member copies are one struct copy (axis)
ROOTS = os.environ.get("RC_REG", "1")                         # "0": no change is taken from the allocator's first other decision
LOCKS = os.environ.get("RC_LOCK", "1")                      # named pointers for accesses that keep their place
FOCUS = os.environ.get("RC_FOCUS", "0")                       # "1": the search looks at the lines of that decision first (no gain measured)


def made(addr, q, A, L0, opts=None):
    """the text for the choices q (A: all axes, L0: the lifter's object without any), its struct copies put together"""
    p = {k: v for k, v in q.items() if v not in ("", None)}
    if q.get("exit") == "":
        p.pop("exit", None)
    kn = p.pop("known", None)
    ix = p.pop("idx", None)
    wh = p.pop("whole", (opts or {}).get("whole", WHOLE))
    up = {k: v for k, v in p.items() if k not in rclow.PRINT and not (re.match(r"a\d+$", k) and v == A[k][0])}
    p = dict(opts or {}, **p)
    L = rclow.Lift(addr, dict(opts or {}, **up), dec=L0.dec) if up else L0
    t = rclow.text(addr, p, L)
    if "U_v" in t:
        s = Src(t)
        c = rcwhole.certain(s)
        if c is not s:
            t = c.text()
    if wh != "0":
        s = Src(t)
        c = rcwhole.every(s)
        if c is not s:
            t = c.text()
    c = L.early() if p.get("early") != "0" else None
    if c is not None:                                         # the returned variable had its constant long before the return
        s = Src(t)
        m = re.match(r'^(?:extern "C" )?([us]\d) rt_fn\(', s.head[-1])
        o = rcalt.result("(%s)%d" % (m.group(1), c))(s) if m else None
        if o is not None:
            t = o.text()
    if kn:
        t = rcalt.knowns(Src(t)).text()
    if ix != "0" and (opts or {}).get("idx") != "0" and "do {" in t:
        t = rcloop.indexed(Src(t)).text()
    van = p.get("van") or "25"
    if van != "0" and rckeep.empty(L.fn):
        t = rckeep.objects(Src(t), DEF, CALL, block, opens, simple, int(van)).text()
    if L.wides:
        t = rckeep.truth(t)
    if (opts or {}).get("iv") != "0" and " * " in t:
        t = rckeep.product(Src(t)).text()
    if p.get("ended") != "0" and any(b.term == "tail" for b in L.fn.blocks) and re.search(r"&v\d+\b", t):
        t = ended(Src(t), p.get("inner") != "0").text()
    if p.get("fork") != "0" and os.environ.get("RCOBJ_fork") != "0":
        n = rcjoin.diamonds(L.fn)
        if n:
            t = rcjoin.both(t, n)
    return t


def start(addr, opts=None):
    """the text the reader begins with, before anything is compiled: every open point at its first value"""
    addr = rceh.owner(addr)                                   # a cleanup or catch piece is written by its parent's text
    o = dict(opts or {})
    L0 = rclow.Lift(addr, o)
    A = rclow.axes(L0)
    return made(addr, {k: v[0] for k, v in A.items() if k not in o}, A, L0, o)


def lifted(addr, tries=2):
    """the lifter's own open points, tried all at a time -> [(rows, choices, flags, text)] best first"""
    import rctruth
    own = rceh.owner(addr)                                    # a piece: the text of the parent, the rows of the piece
    L0 = rclow.Lift(own, {})
    A = {k: list(v) for k, v in rclow.axes(L0).items()}
    size = rctruth.size_of(addr)
    va = int(addr, 16)
    seen = {}
    fl = [list(f) for f in L0_flags(addr)]

    def make(q):
        return made(own, q, A, L0)

    def judge(Q):
        todo = {}
        for q in Q:
            k = json.dumps(q, sort_keys=True)
            if k in seen:
                continue
            try:
                todo[k] = make(q)
            except Exception as e:                            # an alternative the lifter or printer cannot do
                seen[k] = (1 << 20, q, None, "%s: %s" % (type(e).__name__, str(e)[:80]))
        T = {}
        for k, t in todo.items():
            T.setdefault(t, []).append(k)
        for f in fl:
            res = rcbatch.run([(t, t, va, size) for t in T], f)
            for t, ks in T.items():
                r = dist(res[t])
                for k in ks:
                    if k not in seen or r < seen[k][0]:
                        seen[k] = (r, json.loads(k), f, t)
        return [seen[json.dumps(q, sort_keys=True)] for q in Q]
    cur = {k: v[0] for k, v in A.items()}
    best = judge([cur])[0]
    if best[0] and best[2] is not None:
        s = Src(best[3])
        if rcalt.knowns(s) is not s:
            A["known"] = ["", "1"]
            cur["known"] = ""
        if "do {" in best[3] and make(dict(cur, idx="0")) != best[3]:
            A["idx"] = ["", "0"]
            cur["idx"] = ""
        if AXIS != "0" and rcwhole.every(s) is not s:                         # no byte shows it but the window it shortens: both are tried
            A["whole"] = ["", "1"]
            cur["whole"] = ""
    for _ in range(tries):
        Q = [dict(cur, **{k: v}) for k in A for v in A[k] if v != cur[k]]
        if best[0] == 0 or not Q:
            break
        R = judge(Q)
        good = sorted(((r[0], i) for i, r in enumerate(R) if r[0] < best[0]))
        if not good:
            break
        new = dict(R[good[0][1]][1])
        top = R[good[0][1]]
        for r, i in good[1:]:                                 # improvements on other axes together
            d = {k: v for k, v in R[i][1].items() if v != cur[k]}
            if all(new[k] == cur[k] for k in d):
                new.update(d)
        both = judge([new])[0]
        best = both if both[0] < top[0] else top
        cur = dict(best[1])
    out = sorted((v for v in seen.values() if v[2] is not None), key=lambda v: v[0])
    if out and out[0][0]:                                     # struct copies that do not settle it hide the member copies from the search
        out = [v for v in out if not v[1].get("whole")] or out
    if LOCKS != "0" and out and 0 < out[0][0] < 1 << 20:      # an order the game kept and the scheduler changed (rc_passes 37)
        import rcsched
        T = []
        for v in out:
            if v[3] not in [x[3] for x in T] and v[0] <= out[0][0] * 1.2 + 2:
                T.append(v)
        for d, q, f, t in T[:2]:
            e, o, _n = rcsched.settle(Src(t), va, size, f, 4, A=rcsched.locks)
            if e is not None and e < out[0][0]:
                out.insert(0, (e, dict(q, lock="; ".join(o.log)), f, o.text()))
            if e == 0:
                break
    for _ in range(3 if ROOTS != "0" and out else 0):         # what the register allocator's first other decision calls for
        d, q, f, t = out[0]
        if not 0 < d < 1 << 20:
            break
        C = directed(t, va, size, f)
        R = rcbatch.run([(x, x, va, size) for _n, x in C], f) if C else {}
        N = sorted((dist(R[x]), n, x) for n, x in C)
        if not N or N[0][0] >= d:
            break
        out.insert(0, (N[0][0], dict(q, root=(q.get("root", "") + "; " + N[0][1]).strip("; ")), f, N[0][2]))
    return out, size, dict({k: v[0] for k, v in A.items()}, root="", lock="")


def subs(addr, L, size, dflt):
    """a register the game saves and never names held `pointer + C` across a call (rcsub.py): the lifted texts with such a
    pointer in front of the ones without, best first"""
    if not L or not L[0][0] or not rcsub.unused(addr):
        return L
    new, seen = [], set()
    for v in L:
        if len(seen) < 2 and v[3] not in seen and v[0] < 1 << 20:
            seen.add(v[3])
            new += [(r, dict(v[1], sub=k), v[2], t) for r, _i, k, t in rcsub.tried(v[3], addr, v[2], size)[:4]]
            if any(x[0] == 0 for x in new):
                break
    dflt["sub"] = ""
    return sorted(L + [x for x in new if x[0] <= L[0][0]], key=lambda v: v[0])


def L0_flags(addr):
    import rccmp
    import rcbench
    import rctruth
    addr = rceh.owner(addr)
    return rclow.cpp(rcbench.flag_sets_of(addr, rccmp.game(int(addr, 16), rctruth.size_of(addr))))


def one(q):
    addr, opts = q
    t0 = time.time()
    r = {"addr": addr}
    try:
        L, r["size"], dflt = lifted(addr)
        L = subs(addr, L, r["size"], dflt)
        if not L or L[0][0] >= 1 << 20:
            r["err"] = L[0][3][-200:] if L else "no text"
            r["sec"] = round(time.time() - t0, 2)
            return r
        r["low"] = L[0][0]
        best, src, tried = None, None, 0
        log = []
        tops, texts = [], set()
        for v in L:                                           # the best lifted texts, one per set of rows
            if v[3] not in texts and v[0] <= L[0][0] + 2:
                texts.add(v[3])
                tops.append(v)
        secs = float(opts.get("secs", 12))
        F = {}                                                # the best text of every partition of the frame
        for v in L:
            if v[0] <= L[0][0] * 1.5 + 6:
                F.setdefault(v[1].get("fit", ""), v)
        S = [(v, None, []) for v in tops[:int(opts.get("tops", 2))]]
        if len(F) > 1 and L[0][0]:                            # a short look from each, then on from the two best
            S = []
            for v in sorted(F.values(), key=lambda v: v[0]):
                lg = []
                b, s, n = search(Src(v[3]), int(addr, 16), r["size"], v[2], log=lg, secs=secs / 6, rounds=2)
                tried += n
                S.append((b, len(S), v, s, lg))
                if b == 0:
                    break
            S = [(v, s, lg) for _b, _i, v, s, lg in sorted(S, key=lambda x: x[:2])[:2]]
        for v, s, lg in S:
            b, s, n = search(s or Src(v[3]), int(addr, 16), r["size"], v[2], log=lg, secs=secs)
            tried += n
            if best is None or b < best:
                best, src, log = b, s, lg
                r["flags"], r["how"] = v[2], {k: x for k, x in v[1].items() if x != dflt[k]}
            if best == 0:
                break
        r.update(rows=best, log=[(0, best, src.log)] if src.log else [], text=src.text(), n=tried + len(L))
    except rclow.Unsupported as e:
        r["unsup"] = str(e)
    except Exception as e:
        import traceback
        r["bug"] = "%s: %s" % (type(e).__name__, str(e)[:160])
        r["tb"] = traceback.format_exc()[-600:]
    r["sec"] = round(time.time() - t0, 2)
    return r


def bench(names, tag, procs, o):
    """the reader on the samples of rcbench, result files in the format of its table"""
    import rcbench
    import rccmp
    import rctruth
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(procs) as ex:
        for nm in names:
            p = rcbench.OUT / ("rcbench_%s_v14f.jsonl" % nm)
            old = {r["addr"]: r for r in map(json.loads, open(p, encoding="utf-8"))} if p.exists() else {}
            t0, c, both = time.time(), {}, 0
            with open(rcbench.OUT / ("rcbench_%s_%s.jsonl" % (nm, tag)), "w", encoding="utf-8", newline="\n") as f:
                for r in ex.map(one, [(a, o) for a in rcbench.sample(nm)]):
                    a, v = r["addr"], old.get(r["addr"], {})
                    z = r.get("size") or v.get("size") or rctruth.size_of(a)
                    st = "thunk" if v.get("status") == "thunk" else "unsupported" if "unsup" in r or "bug" in r else \
                        "nobuild" if "err" in r else "ok"
                    q = {"addr": a, "size": z, "n": v.get("n") or len(rccmp.game(int(a, 16), z)), "flags": " ".join(r.get("flags") or []),
                         "tried": r.get("n", 0), "compile_errors": 0, "status": st, "first_rows": r.get("low"), "best_rows": r.get("rows"),
                         "best_label": "rcread", "sec": r.get("sec"), "how": r.get("how"), "log": r.get("log"), "text": r.get("text"),
                         "why": r.get("unsup") or r.get("bug") or r.get("err")}
                    f.write(json.dumps(q) + "\n")
                    f.flush()
                    c[st] = c.get(st, 0) + 1
                    c["exact"] = c.get("exact", 0) + (st == "ok" and q["best_rows"] == 0)
                    was = v.get("status") == "ok" and v.get("best_rows") == 0
                    c["old exact"] = c.get("old exact", 0) + was
                    both += was or st == "ok" and q["best_rows"] == 0
            print(nm, c, "one of the two readers", both, "%.0f s" % (time.time() - t0), flush=True)


def main(argv):
    A, o = rclow.args(argv[1:])
    if argv[0] == "bench":
        bench(A, o.pop("tag", "new"), int(o.pop("procs", 2)), o)
        return
    if argv[0] == "show":
        for a in A:
            r = one((a, o))
            print(r.get("text") or "")
            print({k: v for k, v in r.items() if k != "text"})
    elif argv[0] == "rt":
        import rcprint
        from concurrent.futures import ProcessPoolExecutor
        tag = o.pop("tag", "read")
        f = open(ROOT / "runs" / "low" / (tag + ".jsonl"), "w")
        t0, tot = time.time(), {}
        with ProcessPoolExecutor(int(o.pop("procs", 2))) as ex:
            for nm in A:
                L = rcprint.sample(nm)[:int(o.get("n", 9999))]
                c = {"n": 0, "low": 0, "exact": 0}
                for r in ex.map(one, [(a, o) for a in L]):
                    r["s"] = nm
                    f.write(json.dumps(r) + "\n")
                    f.flush()
                    c["n"] += 1
                    c["low"] += r.get("low") == 0
                    c["exact"] += r.get("rows") == 0
                    for k in ("unsup", "bug", "err"):
                        c[k] = c.get(k, 0) + (k in r)
                print(nm, c, "%.0f s" % (time.time() - t0), flush=True)
                for k, v in c.items():
                    tot[k] = tot.get(k, 0) + v
        print("total", tot)


if __name__ == "__main__":
    main(sys.argv[1:])
