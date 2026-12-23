"""rcdtor: the expansion of a destructor taken out of the main path

The cleanup code of a state calls the destructor out of line; at the end of the object's scope the inliner has put a copy of its
body into the main path.  So the body does not have to be guessed: it is the function the cleanup calls.  Here its text is matched
against the statements behind the state: calls, branches, loops and stores outside the object have to come in the same order (the
optimizer moves none of them over a call); a test may have been folded, because the main path knows the value the object holds;
stores into the dying object and values in between are left-overs of the expansion.

  body(call)            the lifted body of a destructor: class Body
  Body.match(L, v, ..)  statements of L (at its start) that are the copy for the object v -> Found or None
"""
import os
import re

import rcalt

SIZE = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "f4": 4, "s8": 8, "u8": 8, "f8": 8, "P": 8, "PR": 8}
FUN = re.compile(r"(FUN_[0-9a-f]+)$")
NAME = re.compile(r"\b[av]\d+\b")
NUM = re.compile(r"^(?:\(\w+\))*\(?(-?(?:0x[0-9a-f]+|\d+))(?:u?i64|u)?\)?$")


class Fail(Exception):
    pass


def on(rule):
    """a rule can be switched off for a measurement: environment RCOBJ_<rule>=0"""
    return os.environ.get("RCOBJ_" + rule) != "0"


class Region:
    """the statements while state k holds"""

    def __init__(self, k, at=None):                           # at: the address the cleanup code of the state uses, as text
        self.k, self.L, self.at = k, [], at


class Out:
    """a way that leaves state k from inside a block"""

    def __init__(self, k):
        self.k = k


class Flag:
    """the place where the object the function returns is complete"""


def close(tx, i):
    """the place of the bracket that closes the one at i"""
    d = 0
    for j in range(i, len(tx)):
        d += tx[j] in "([{"
        d -= tx[j] in ")]}"
        if not d:
            return j
    raise ValueError("bracket")


def split(tx):
    """the parts of an argument list"""
    out, d, c = [], 0, ""
    for ch in tx:
        if ch == "," and not d:
            out.append(c.strip())
            c = ""
            continue
        d += ch in "([{"
        d -= ch in ")]}"
        c += ch
    return out + [c.strip()] if c.strip() else out


def bare(tx):
    """without casts and brackets around"""
    tx = tx.strip()
    while True:
        m = re.match(r"^\((?:[suf][1248]|P|PC|long|int|\w+ ?\*)\)(?=[\w(*&-])", tx)
        if m:
            tx = tx[m.end():]
        elif tx.startswith("(") and close(tx, 0) == len(tx) - 1:
            tx = tx[1:-1].strip()
        else:
            return tx


def calls(tx, slot):
    """the calls of an expression in the order they are made: [(kind, name, arguments, target)]; kind c = function, i = through a
    pointer (name: the cell it is read from, when that is a global), v = virtual (name: number of the slot), x = intrinsic"""
    at = {}
    for m in re.finditer(r"\(\((?:(\w*VC\d+)\*\)|[\w ]+?(?: ?\*)?\(\*\)(?:\([^()]*\))?\))", tx):
        j = close(tx, m.start())
        if m.group(1):
            if tx.startswith("->v(", j + 1):
                at[j + 4] = ("v", slot.get(m.group(1), m.group(1)), tx[m.end():j])
        elif tx.startswith("(", j + 1):
            t = bare(tx[m.end():j])
            f = FUN.search(t)
            g = re.match(r"^(DAT_[0-9a-f]+)$", t)
            at[j + 1] = ("c", f.group(1), t) if f and re.match(r"^\w+$", t) else ("i", g.group(1) if g else "", t)
    out, st = [], []
    for p, ch in enumerate(tx):
        if ch == "(":
            e = at.get(p)
            if e is None:
                m = re.search(r"(\w+)$", tx[:p])
                w = m.group(1) if m else ""
                f = FUN.search(w)
                if f:
                    e = ("c", f.group(1), w)
                elif re.match(r"^_(?:Interlocked|mm_[msl]fence|ReadWrite)|^__\w+$", w):
                    e = ("x", w, w)
            st.append((e, p))
        elif ch == ")" and st:
            e, q = st.pop()
            if e:
                out.append((e[0], e[1], split(tx[q + 1:p]), e[2]))
    return out


class Node:
    """kind: E = one call or store, I = branch, L = loop, R = return, J = other jump, P = nothing the optimizer has to keep, O = mark"""
    def __init__(self, kind, top, tx="", ev=None, A=(), B=()):
        self.kind, self.top, self.tx, self.ev, self.A, self.B = kind, top, tx, ev, list(A), list(B)

    def __repr__(self):
        return "%s%d %s" % (self.kind, self.top, self.tx[:40])


STORE = re.compile(r"^(\*\((?:volatile )?(\w+)\*\)(.*?)|(\w+)((?:\.\w+)*)) = (.*);$")


def nodes(L, mine, slot, top=None):
    """statements -> nodes; mine(address text) = a store there hits the object"""
    out = []
    for i, n in enumerate(L):
        t = i if top is None else top
        if isinstance(n, str):
            tx = n
            r = re.match(r"^return\b ?(.*?);$", n)
            C = calls(n, slot)
            for c in C:
                out.append(Node("E", t, n, c))
            if r:
                out.append(Node("R", t, n))
            elif re.match(r"^(?:goto|break|continue)\b|^L\d+:", n):
                out.append(Node("J", t, n))
            else:
                m = STORE.match(tx)
                if m and m.group(2) and not mine(m.group(3)):
                    out.append(Node("E", t, n, ("s", m.group(2)[1:], [m.group(6)], m.group(3))))
                elif m and m.group(4) and not NAME.fullmatch(m.group(4)):
                    out.append(Node("E", t, n, ("s", m.group(4), [m.group(6)], m.group(4))))
                elif not C:
                    out.append(Node("P", t, n))
        elif isinstance(n, list):
            h = n[0]
            if h.startswith("if (") and h.endswith(") {"):
                for c in calls(h[3:-1], slot):
                    out.append(Node("E", t, h, c))
                out.append(Node("I", t, h[4:-3], None, nodes(n[1], mine, slot, t), nodes(n[2] or [], mine, slot, t)))
            else:
                b = nodes(n[1], mine, slot, t)
                x = [Node("E", t, h, c) for c in calls(h, slot)] + b + [Node("E", t, n[3], c) for c in calls(n[3], slot)]
                out.append(Node("L", t, h + " " + n[3], None, x))
        elif hasattr(n, "L"):                                  # a state inside the expansion
            out += nodes(n.L, mine, slot, t)
        else:
            out.append(Node("O", t))
    return out


def leaves(M):
    return bool(M) and M[-1].kind in "RJ"


def same(a, b):
    if a[0] != b[0]:
        return False
    if a[0] == "i":
        return not (a[1] and b[1]) or a[1] == b[1]
    return a[1] == b[1]


def seq(T, M, i, tr, depth=0):
    """T (the destructor) against M from i on: yields (index behind the copy, trace)"""
    if depth > 60:
        return
    if not T:
        yield i, tr
        return
    j = i
    while j < len(M) and M[j].kind in "PO":
        j += 1
    t, m = T[0], M[j] if j < len(M) else None
    if t.kind == "E":
        if m is not None and m.kind == "E" and same(t.ev, m.ev):
            yield from seq(T[1:], M, j + 1, tr + [(t, m)], depth + 1)
    elif t.kind == "I":
        if m is not None and m.kind == "I":
            for flip in (False, True):
                A, B = (m.B, m.A) if flip else (m.A, m.B)
                yield from arms(t, A, B, T[1:], M, j, tr + [(t, m, flip)], depth + 1)
        yield from seq(t.A + T[1:], M, i, tr + [(t, True)], depth + 1)       # the test is folded
        yield from seq(t.B + T[1:], M, i, tr + [(t, False)], depth + 1)
    elif t.kind == "L" and m is not None and m.kind == "L":
        for x in full(t.A, m.A, tr + [(t, m)], depth + 1):
            yield from seq(T[1:], M, j + 1, x, depth + 1)


def full(T, M, tr, depth):
    """T against all of M; a return behind it is noted"""
    for i, x in seq(T, M, 0, tr, depth):
        R = [n for n in M[i:] if n.kind not in "PO"]
        if not R or len(R) == 1 and R[0].kind in "RJ":
            yield x + [("left", R[0].tx) for _q in R[:1]]


def arms(t, A, B, rest, M, j, tr, depth):
    a, b = leaves(A), leaves(B)
    for x in full(t.A + (rest if a else []), A, tr, depth):   # an arm that leaves has the rest of the copy inside
        for y in full(t.B + (rest if b else []), B, x, depth):
            if a and b:
                yield j + 1, y
            else:
                yield from seq(rest, M, j + 1, y, depth)


def voided(L, tail=True):
    """the body of a function without a value: what its returns give back is left over in the register"""
    out = []
    for i, n in enumerate(L):
        last = tail and i == len(L) - 1
        if isinstance(n, str):
            m = re.match(r"^return\b ?(.*?);$", n)
            if m:
                if calls(m.group(1), {}):
                    out.append(re.sub(r"^(?:\((?:[suf][1248]|P)\))+", "", m.group(1)) + ";")
                if not last:
                    out.append("return;")
                break
            out.append(n)
        elif isinstance(n, list) and n[0].startswith("if ("):
            out.append([n[0], voided(n[1], last), None if n[2] is None else voided(n[2], last), n[3]])
        elif isinstance(n, list):
            out.append([n[0], voided(n[1], False), None if n[2] is None else voided(n[2], False), n[3]])
        else:
            if hasattr(n, "L"):
                n.L = voided(n.L, last)
            out.append(n)
    return out


def nojump(L):
    """`if (c) { ..; return; } rest` -> `if (c) { .. } else { rest }`: returns of a destructor end only the copy"""
    out = []
    for i, n in enumerate(L):
        if isinstance(n, list) and n[0].startswith("if ("):
            a, b = nojump(n[1]), nojump(n[2] or [])
            if a and a[-1] == "return;":
                return out + [[n[0], a[:-1], b + nojump(L[i + 1:]), n[3]]]
            if b and b[-1] == "return;":
                return out + [[n[0], a + nojump(L[i + 1:]), b[:-1], n[3]]]
            out.append([n[0], a, b or None, n[3]])
        else:
            out.append(n)
    return out


def place(tx):
    """(variable, offset) of an address made of one variable and constants, else None"""
    if "*" in re.sub(r"\(P\)|\(\w+ ?\*\)", "", tx):
        return None
    q = re.sub(r"\((?:[suf][1248]|P)\)", "", tx)
    V = NAME.findall(q)
    q = NAME.sub("0", re.sub(r"u?i64\b", "", q))
    if len(V) != 1 or not re.fullmatch(r"[-+() \d]+", q):
        return None
    return V[0], eval(q)  # noqa: S307 - digits, signs and brackets only


def slots(head):
    """{class of the reader's virtual calls: slot number}"""
    return {m.group(1): m.group(2) for h in head for m in re.finditer(r"struct (\w*VC\d+) : \w*VB<(\d+)>", h)}


class Found:
    """rest = statements behind the copy; put = [(offset, type, value)] stores that have to stand at the end of the scope;
    void = a return belongs to the copy, so that the function has no value"""
    def __init__(self, rest, put, void):
        self.rest, self.put, self.void = rest, put, void


class Body:
    def __init__(self, call, head, par, decl, tree, flat, why=""):
        self.call, self.head, self.par, self.decl, self.tree, self.flat, self.why = call, head, par, decl, tree, flat, why
        self.slot = slots(head)
        self.env = {}
        self.fix(flat)
        self.T = [n for n in self.prune(nodes(nojump(flat), self.mine, self.slot))]

    def fix(self, L):
        """values of the variables that are set once"""
        n, D = {}, {}

        def go(L):
            for x in L:
                if isinstance(x, str):
                    m = re.match(r"^(v\d+) = (.*);$", x)
                    if m:
                        n[m.group(1)] = n.get(m.group(1), 0) + 1
                        D[m.group(1)] = m.group(2)
                elif isinstance(x, list):
                    go(x[1])
                    go(x[2] or [])
        go(L)
        self.env = {v: e for v, e in D.items() if n[v] == 1 and not calls(e, self.slot)}

    def value(self, tx, env=None):
        env = self.env if env is None else env
        for _i in range(6):
            q = NAME.sub(lambda m: "(%s)" % env[m.group()] if m.group() in env else m.group(), tx)
            if q == tx:
                break
            tx = q
        return tx

    def offset(self, addr):
        """distance from the object for an address made of it and constants, else None"""
        tx = self.value(addr)
        if not re.search(r"\ba0\b", tx) or "*" in re.sub(r"\(P\)|\(\w+ ?\*\)", "", tx):
            return None
        q = re.sub(r"\((?:[suf][1248]|P)\)", "", tx)
        q = re.sub(r"u?i64\b", "", q).replace("a0", "0")
        return eval(q) if re.fullmatch(r"[-+() \d]+", q) else None  # noqa: S307 - digits, signs and brackets only

    def mine(self, addr):
        return self.offset(addr) is not None

    def prune(self, N):
        """only what the optimizer has to keep"""
        out = []
        for n in N:
            if n.kind in "PORJ":
                continue
            if n.kind == "I":
                n.A, n.B = self.prune(n.A), self.prune(n.B)
                if not n.A and not n.B:
                    continue
            elif n.kind == "L":
                n.A = self.prune(n.A)
                if not n.A:
                    continue
            out.append(n)
        return out

    def field(self, tx):
        """(offset, type) when the value is read from the object"""
        m = re.match(r"^\*\((?:volatile )?(\w+)\*\)(.*)$", bare(self.value(tx)))
        if not m:
            return None
        o = self.offset(m.group(2))
        return None if o is None else (o, m.group(1))

    def drop(self):
        """this body without the calls of imported functions that have neither arguments nor a value: std::_Container_base0::_Orphan_all
        is inline and empty in the header and exported by the library, so that one copy calls it and another one has nothing;
        None when there is no such call"""
        E = set(re.findall(r'(?m)^extern "C" __declspec\(dllimport\) void (\w+)\(\);$', "\n".join(self.head)))
        if not E or self.cls:
            return None

        def go(L):
            out = []
            for n in L:
                if isinstance(n, str) and n.endswith("();") and n[:-3] in E:
                    continue
                out.append([n[0], go(n[1]), None if n[2] is None else go(n[2]), n[3]] if isinstance(n, list) else n)
            return out
        z = go(self.flat)
        if text(z) == text(self.flat):
            return None
        B = Body(self.call, self.head, self.par, self.decl, z, z)
        B.cls = None
        return B

    def back(self, F):
        """the inliner went one level deeper in the out-of-line destructor than in the main path: this body with the copy of F
        (a function of one parameter) written as the call again, None when there is none in it"""
        if not F.T or F.why or F.cls or len(F.par) != 1:
            return None
        name = "FUN_" + F.call[2:]

        def go(L):
            M = nodes(L, self.mine, self.slot)
            for j in range(len(M)):
                if j and M[j].top == M[j - 1].top:
                    continue
                for i, tr in seq(F.T, M, j, []):
                    if i == j or any(len(x) < 2 or not isinstance(x[1], Node) for x in tr) or i < len(M) and M[i].top == M[i - 1].top:
                        continue
                    A = {bare(b) for t, m in ((x[0], x[1]) for x in tr) if t.kind == "E" for a, b in zip(t.ev[2], m.ev[2]) if bare(F.value(a)) == "a0"}
                    if len(A) == 1:
                        t = min(x[1].top for x in tr)
                        return L[:t] + ["%s((s8)%s);" % (name, A.pop())] + L[M[i - 1].top + 1:]
            for k, n in enumerate(L):
                if isinstance(n, list):
                    for q in (1, 2):
                        z = go(n[q]) if n[q] else None
                        if z is not None:
                            n = list(n)
                            n[q] = z
                            return L[:k] + [n] + L[k + 1:]
            return None
        z = go(self.flat)
        if z is None:
            return None
        decl = 'extern "C" void %s(s8);' % name
        B = Body(self.call, self.head + ([] if re.search(r"\b%s\(" % name, "\n".join(self.head)) else [decl]), self.par, self.decl, z, z)
        B.cls = None
        return B

    # ---- the copy in the main path
    def match(self, L, v, head, last, later="", loose=False):
        """the copy of this destructor for the object v at the start of L; last = {offset: value stored last}; later = text of what
        runs behind L -> Found or None"""
        me = re.compile(r"\b%s\b" % v)
        env, two = {}, set()

        def mine(addr):
            q = self.value(addr, env)
            return bool(me.search(q)) and "*" not in re.sub(r"\(P\)|\(\w+ ?\*\)", "", q)
        for n in L:
            m = re.match(r"^(v\d+) = (.*);$", n) if isinstance(n, str) else None
            if m and m.group(1) in env:
                two.add(m.group(1))
            elif m and not calls(m.group(2), {}):
                env[m.group(1)] = m.group(2)
        for x in two:                                          # set twice: its value depends on the place
            del env[x]
        M = nodes(L, mine, slots(head))
        for i, tr in seq(self.T, M, 0, []):
            f = self.found(L, M, i, tr, v, env, last, later)
            if f is not None:
                return f
        return None

    def placed(self, L, at, where, head):
        """the copy for an object at the address `at` = (variable, offset), not in the frame: here its stores stay
        -> number of statements of L, None when L does not begin with it"""
        T = [n for n in self.prune(nodes(nojump(self.flat), lambda a: False, self.slot))]
        M = nodes(L, lambda a: False, slots(head))
        if not T:
            return None

        def mine(a, b):                                       # an address in the object: the same place in both
            x = self.offset(a)
            return x is None or where(b) == (at[0], at[1] + x)
        for i, tr in seq(T, M, 0, []):
            used = [x for x in tr if len(x) >= 2 and isinstance(x[1], Node)]
            if not used or i < len(M) and M[i].top == M[i - 1].top and M[i].kind != "R":
                continue
            if any(len(x) == 2 and x[1] in (True, False) for x in tr) and len(used) < 2 or any(x[0] == "left" for x in tr):
                continue
            if all(mine(a, b) for t, m in ((x[0], x[1]) for x in used) if t.kind == "E" for a, b in
                   (list(zip(t.ev[2], m.ev[2])) if t.ev[0] != "s" else [(t.ev[3], m.ev[3])])):
                return M[i - 1].top + 1
        return None

    def found(self, L, M, i, tr, v, env, last, later):
        used = [x for x in tr if len(x) >= 2 and isinstance(x[1], Node)]
        if not used and any(isinstance(n, str) and re.search(r"&%s\b|\b%s\." % (v, v), n) and calls(n, {}) for n in L[:1]):
            return None                                        # nothing left of it, but a call with the object follows
        n = M[i - 1].top + 1 if i else 0
        if i and i < len(M) and M[i].top == M[i - 1].top and M[i].kind != "R":
            return None                                        # a statement only half used
        void = False
        if i and i < len(M) and M[i].top == M[i - 1].top:      # `return f(x);` whose call is the last one of the copy
            void = True
        if any(isinstance(x[1], Node) and x[1].kind == "E" and x[1].tx.startswith("return") for x in used):
            void = True
        # left-overs behind the last kept part
        cut, rest = L[:n], L[n:]
        left = {x[1] for x in tr if x[0] == "left" and not calls(x[1], {})}
        if left and not void:                                  # an arm of the copy that leaves: with the same statement as the end
            if len(left) > 1 or rest and rest[0] not in left:
                return None
            rest = rest or list(left)
        k = 0
        while k < len(rest) and isinstance(rest[k], str):
            m = STORE.match(rest[k])
            if m and (m.group(4) == v or m.group(2) and re.search(r"&%s\b" % v, m.group(3))) and not calls(rest[k], {}):
                k += 1
                continue
            break
        rest = rest[k:]
        tail = text(rest) + "\n" + later
        W = {m.group(1) for x in text(cut).split("\n") for m in [re.match(r"^(v\d+) = ", x)] if m and calls(x, {})}
        for w in W:                                            # a value of the copy: left over in the return register, or no copy
            z = re.sub(r"(?m)^return (?:\((?:[suf][1248]|P)\))*%s;$" % w, "return;", tail)
            if re.search(r"\b%s\b" % w, z):
                return None
            void = void or z != tail
        keep = []
        for x in reversed(cut):                                # values the code behind uses
            m = re.match(r"^(v\d+) = (.*);$", x) if isinstance(x, str) else None
            if m and re.search(r"\b%s\b" % m.group(1), tail + "\n" + "\n".join(keep)):
                if calls(x, {}):
                    if void or not re.search(r"\b%s\b" % m.group(1), tail):
                        continue
                    return None                                # a value of the copy is used behind it
                keep.insert(0, x)
        put = self.values(tr, env, v, last)
        return None if put is None else Found(keep + rest, put, void)

    def values(self, tr, env, v, last):
        """what the object must hold at the end of its scope for this copy to come out"""
        put = {}

        def want(t, m):
            f = self.field(t)
            if f is None:
                return
            q = bare(self.value(m, env))
            if re.search(r"\b%s\b" % v, q):
                return
            if last.get(f[0]) is not None and bare(self.value(last[f[0]], env)) == q:
                return
            if NUM.match(q):
                put[f[0]] = (f[1], q)
        for x in tr:
            if x[0] == "left":
                continue
            t, m = x[0], x[1]
            if m is True or m is False:
                q = re.match(r"^(.*?) (!=|==|>=|<|>|<=) (.*)$", t.tx)
                f = self.field(q.group(1)) if q else None
                if f is None:                                  # a test of something else is never folded
                    return None
                op, c = q.group(2), NUM.match(q.group(3))
                if c is None:
                    return None
                c = int(c.group(1), 0)
                z = put[f[0]][1] if f[0] in put else last.get(f[0])
                z = NUM.match(bare(z)) if z is not None else None
                if z is not None:
                    z = int(z.group(1), 0)
                    if {"!=": z != c, "==": z == c, ">=": z >= c, "<": z < c, ">": z > c, "<=": z <= c}[op] == m:
                        continue
                if op == "!=" and not m or op == "==" and m:
                    put[f[0]] = (f[1], "%d" % c)
                elif last.get(f[0]) and re.match(r"^\(?(?:\(s8\))?&?(?:FUN|DAT)_", last[f[0]]) and c == 0:
                    continue                                   # the address of something is not null
                else:
                    return None
            elif isinstance(m, Node):
                if t.kind == "E":
                    for a, b in zip(t.ev[2], m.ev[2]):
                        want(a, b)
                    if t.ev[0] == "i":
                        want(t.ev[3], m.ev[3])
        return [(o, y, z) for o, (y, z) in sorted(put.items())]


def text(L):
    out = []
    for n in L:
        if isinstance(n, str):
            out.append(n)
        elif isinstance(n, list):
            out += [n[0], text(n[1]), text(n[2] or []), n[3]]
        elif hasattr(n, "L"):
            out.append(text(n.L))
    return "\n".join(out)


_BODY = {}


def body(call):
    """the lifted body of the destructor at an address (text), None when it cannot be used"""
    if call in _BODY:
        return _BODY[call]
    import rcobj
    import rcread
    _BODY[call] = None                                         # a destructor that calls itself
    out = None
    try:
        t = rcread.start(call)
        w = rcobj.split(rcobj.flat(t))
        if w is not None and len(w[2]) <= 1 and not re.search(r"\bgoto\b|^\s*L\d+:", t, re.M):
            head, _ret, par, decl, B = w
            tree = voided(rcalt.parse(B))
            out = Body(call, head, par, decl, tree, tree)
            out.cls = None
            if "FUN_e001" in t or "FUN_e000" in t:             # bases and members: the class as rcobj writes it
                u = rcobj.raised(t, int(call, 16))
                out.cls = u if rcobj.WHY.get(int(call, 16)) is None and "rt_fn::~rt_fn()" in u else None
                if out.cls is None:
                    out.why = "tables of the destructor"
    except Exception as e:                                     # noqa: BLE001 - not liftable: no body
        out = None
        WHY[call] = "%s %s" % (type(e).__name__, str(e)[:80])
    _BODY[call] = out
    return out


WHY = {}
