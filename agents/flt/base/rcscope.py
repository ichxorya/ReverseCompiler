"""rcscope: local objects, temporaries and results whose destructor the inliner has put into the main path (part of rcobj.Raise)

What the tables give:    the state of an object, and in its cleanup code the function that destroys it (the out-of-line copy)
What the main path has:  the copy of that function's body at the end of the scope and at every way out of it (rcdtor finds it)

  dtor     a local object: declaration, end of its block; `w = f(&v, ..); .. w ..`: the address of a temporary is the value of the
           call that builds it, that of a named object is computed again
  result   an object returned by value: complete where its flag is set (mark FUN_e801); what stands in front of the flag builds it,
           what stands behind it uses it under a name
  ghost    a state is in the tables only when it held a call that may throw at the start of the optimizer (EhSyncWalk): a state
           without one held the call of a destructor that was folded later
  part     two states of one place side by side: a member at the start of the object is complete, then the object
  hidden   a value stored and read back, or stored twice, while the result is built: a member was complete in between
  param    a class parameter: its state is entered first, the cell of the cleanup code is its home, the function destroys it
  vnew     `new (p) C(args);` at the end of a function without a value; the null value of new set in front of the test

Every rule is switched off by the environment variable RCOBJ_<rule>=0.
"""
import re

import rcalt
import rcdtor
import rceh
from rcdtor import Fail, Flag, Out, Region, bare, on, split

NAME = re.compile(r"\b[av]\d+\b")
CAST = r"(?:\((?:s8|P)\))"


def word(w, tx):
    return re.search(r"\b%s\b" % w, tx) is not None


HEAD = re.compile(r"\((?:x\d+_)?FUN_(e[0-9a-f]{3}\((?:[^()]|\([^()]*\))*\)), ")


def settle(L):
    """marks inside of a condition as statements: in front of an `if`; for a loop in front of it and at the end of its body"""
    out = []
    for n in L:
        if not isinstance(n, list):
            out.append(n)
            continue
        n = [n[0], settle(n[1]), None if n[2] is None else settle(n[2]), n[3]]
        m = HEAD.search(n[0])
        if m and n[0].startswith(("while (", "if (")):
            n[0] = n[0][:m.start() + 1] + n[0][m.end():]
            out.append("FUN_%s;" % m.group(1))
            if n[0].startswith("while ("):
                n[1] = n[1] + ["FUN_%s;" % m.group(1)]
        m = HEAD.search(n[3] or "")
        if m:
            n[3] = n[3][:m.start() + 1] + n[3][m.end():]
            n[1] = n[1] + ["FUN_%s;" % m.group(1)]
        out.append(n)
    return out


def novalue(w, call=False):
    """the parts of a text whose return value was only left over in the register, as a function without a value; None: it has none"""
    head, ret, par, decl, B = w
    if ret == "void" or not any(re.match(r"^return (?:%s)*v\d+;$" % CAST, x) or call and x.startswith("return ") and
                                rcdtor.calls(x[7:-1], {}) for x in B):
        return None
    L = rcalt.lines(rcdtor.voided(rcdtor.voided(rcalt.parse(B))))  # (twice: without the last return an `if` is the end of the function)
    dead = [v for v in (NAME.findall(d)[-1] for d in decl if NAME.findall(d)) if
            not re.search(r"\b%s\b" % v, re.sub(r"(?m)^%s = " % v, "", "\n".join(L)))]
    out = []
    for x in L:
        m = re.match(r"^(v\d+) = (.*);$", x)
        if m and m.group(1) in dead:
            x = re.sub(r"^(?:\((?:[suf][1248]|P)\))+", "", m.group(2)) + ";" if rcdtor.calls(m.group(2), {}) else ""
        out.append(x)
    return head, "void", par, [d for d in decl if not NAME.findall(d) or NAME.findall(d)[-1] not in dead], [x for x in out if x]


def classes(text, va):
    """parameters that are classes of one pointer (iterators): the function fills their home in front of its prologue although no piece
    reads it, because such an object is not taken into a register for the whole function where an exception may pass"""
    if not on("classes") or not (rceh.info(va) or {"tries": 0})["tries"]:   # (without a try block it can be a spilled parameter)
        return text
    c = rceh.cells(va)
    H = sorted(set(rceh.homes(va)) - set(c[0]) - set(c[1]))
    i = text.find("rt_fn(", text.rfind("\n", 0, text.find("\n{")))
    if not H or i < 0:
        return text
    j = rcdtor.close(text, i + 5)
    head, par, body = text[:i], text[i:j], text[j:]
    k = head.rfind("\n") + 1
    N = ["a%d" % (o // 8 - 1) for o in H]
    W = [a for a in N if re.search(r"(?m)^\s*%s = " % a, body)]  # stepped by the function, and the end of the range it is compared with
    W += [a for a in N if a not in W and any(re.search(r"\b%s\b\)? ?[!=<>]=? ?(?:\(\w+\))*%s\b" % (x, y), body) for w in W for x, y in ((a, w), (w, a)))]
    for o in H:
        a = "a%d" % (o // 8 - 1)
        if a not in W:
            continue
        m = re.search(r"\b(\w+) %s\b" % a, par)
        if not m or "&" + a in body or m.group(1) not in ("s8", "u8", "P"):
            continue
        par = par.replace(m.group(0), "It%d_ %s" % (o // 8 - 1, a))
        head = head[:k] + "struct It%d_ { %s p; };\n" % (o // 8 - 1, m.group(1)) + head[k:]
        k = head.rfind("\n") + 1
        body = re.sub(r"\b%s\b" % a, a + ".p", body)
    return head + par + body


MOVE = re.compile(r"^([av]\d+) = (?:%s)*([av]\d+);$" % CAST)
SET = re.compile(r"(?m)^([av]\d+) = ")


def halves(L):
    """a tree without the moves that give a variable the value it has: the register allocator had split it (`v = a` in front of a call,
    `a = v` behind it)"""
    def kill(E, x):
        return {p for p in E if x not in p}

    def low(L):
        return {v for n in L for v in (SET.findall(n) if isinstance(n, str) else low(n.L) if isinstance(n, Region) else
                                       low(n[1]) | low(n[2] or []) if isinstance(n, list) else ())}

    def go(L, E):
        out = []
        for n in L:
            if isinstance(n, str):
                m = MOVE.match(n)
                if m:
                    x, y = m.groups()
                    if x == y or (x, y) in E:
                        continue
                    Q = {q for p in E if y in p for q in p} - {x} | {y}
                    E = kill(E, x) | {(x, q) for q in Q} | {(q, x) for q in Q}
                else:
                    for x in SET.findall(n):
                        E = kill(E, x)
                    if "&" in n:
                        for x in re.findall(r"&([av]\d+)\b", n):
                            E = kill(E, x)
                out.append(n)
            elif isinstance(n, Region):
                q = Region(n.k, n.at)
                q.L, E = go(n.L, E)
                out.append(q)
            elif isinstance(n, list) and n[0].startswith("if ("):
                a, A = go(n[1], E)
                b, B = go(n[2], E) if n[2] is not None else (None, E)
                if a and re.match(r"^(?:return|break|continue|goto)\b", str(a[-1])):
                    A = B
                elif b and re.match(r"^(?:return|break|continue|goto)\b", str(b[-1])):
                    B = A
                out.append([n[0], a, b, n[3]])
                E = A & B
            elif isinstance(n, list):
                W = E
                while True:
                    a, A = go(n[1], W)
                    A &= W
                    if A == W:
                        break
                    W = A
                a, A = go(n[1], W)
                b = go(n[2], W)[0] if n[2] is not None else None
                out.append([n[0], a, b, n[3]])
                if any(re.search(r"\b(?:break|continue|goto)\b", str(z)) for z in n[1]) or n[2] is not None:
                    for x in low([n]):
                        A = kill(A, x)
                E = A
            else:
                out.append(n)
        return out, E
    if any(isinstance(n, str) and re.match(r"^(?:L\w+:|goto )", n) for n in L):
        return L
    return go(L, set())[0]


def alive(v, text):
    """is the value the variable has in front of these lines read in them?"""
    R = re.compile(r"\b%s\b" % v)
    if not R.search(text):
        return False
    try:
        T = rcalt.parse([x.strip() for x in text.split("\n") if x.strip()])
    except Exception:                                         # noqa: BLE001 - not a whole block
        return True

    def go(L):                                                # True: read first, False: set first or the function ends, None: not touched
        for n in L:
            if isinstance(n, str):
                if re.match(r"^(?:goto|break|continue)\b|^L\w+:", n):
                    return True
                m = re.match(r"^%s = (.*)$" % v, n)
                if m and not R.search(m.group(1)):
                    return False
                if R.search(n):
                    return True
                if n.startswith("return"):
                    return False
            elif isinstance(n, list):
                if R.search(n[0]):
                    return True
                a, b = go(n[1]), go(n[2]) if n[2] is not None else None
                if a or b or R.search(n[3] or ""):
                    return True
                if a is False and (b is False or n[0].startswith("do")):
                    return False
        return None
    return bool(go(T))


class Scope:
    def attempt(self, f, *a):
        """f(*a); what it declared is taken back when it fails"""
        old = len(self.structs), self.n, set(self.used), list(self.head), self.void
        try:
            return f(*a)
        except Fail:
            del self.structs[old[0]:]
            self.n, self.used, self.head, self.void = old[1], old[2], old[3], old[4]
            raise

    def drop(self, *names):
        """declarations that are not needed any more"""
        for v in names:
            self.used |= {d for d in self.decl if re.search(r"\b%s(?:\[\d+\])?;$" % v, d)}

    # ---- new as a statement
    def voidnew(self, L, i):
        """`new (p) C(args);` as the last statement of a function without a value: p and the constructor's value are left over in the
        return register, so the text reads v = p; if (p != 0) v = C(..); return v;  -> the region without v at L[i - 1]"""
        r = L[i]
        t = next((n for n in r.L if isinstance(n, list) and self.COND.match(n[0])), None)
        m = re.match(r"^(v\d+) = %s?([av]\d+);$" % CAST, L[i - 1]) if isinstance(L[i - 1], str) else None
        if t is None or m is None or t[2] or len(L) != i + 2 or not isinstance(L[i + 1], str) or \
                not re.match(r"^return %s*%s;$" % ("(?:%s)" % CAST, m.group(1)), L[i + 1]):
            return False
        w, p = m.group(1), self.COND.match(t[0]).group(1)
        if p not in (w, m.group(2)) or not t[1] or not isinstance(t[1][-1], str) or not t[1][-1].startswith(w + " = "):
            return False
        last = t[1][-1][len(w) + 3:]
        if not self.CALL.match(last) or word("return", self.flat(t[1])):
            return False
        q = Region(r.k, r.at)
        z = [re.sub(r"\b%s\b" % w, m.group(2), x) if isinstance(x, str) else x for x in t[1][:-1] + [last]]
        q.L = [n if n is not t else [re.sub(r"\b%s\b" % w, m.group(2), t[0]), z, None, "}"] for n in r.L]
        L[i - 1:] = [q]
        self.void = True
        return True

    def prenull(self, L, i, later):
        """v = 0; .. if (p != 0) { .. v = C(p, ..); }: the null value of a new expression, set in front of the test -> its other arm"""
        r = L[i]
        t = next((n for n in r.L if isinstance(n, list) and self.COND.match(n[0])), None)
        m = re.match(r"^(v\d+) = ", t[1][-1]) if t and not t[2] and t[1] and isinstance(t[1][-1], str) else None
        if m is None:
            return False
        w = m.group(1)
        j = next((j for j in range(i - 1, -1, -1) if word(w, self.flat([L[j]]))), None)
        if j is None or not isinstance(L[j], str) or not re.match(r"^%s = (?:\((?:s8|P)\))?0i64;$" % w, L[j]) or \
                not word(w, self.flat(L[i + 1:]) + "\n" + later) or word(w, self.flat([n for n in r.L if n is not t] + t[1][:-1]) + t[0]):
            return False
        q = Region(r.k, r.at)
        q.L = [n if n is not t else [t[0], t[1], [L[j]], "}"] for n in r.L]
        L[i] = q
        del L[j]
        return True

    NEW = re.compile(r"^(v\d+) = (\(\w+\)new \(.*\));$")

    def nested(self, L):
        """v = new (p) C(..); f(&T(v)): the new expression is the argument of the temporary: its cells for the cleanup code live as
        long as the full expression and share no place with the temporary"""
        out = []
        for n in L:
            if isinstance(n, list):
                n = [n[0], self.nested(n[1]), None if n[2] is None else self.nested(n[2]), n[3]]
            m = self.NEW.match(out[-1]) if isinstance(n, str) and out and isinstance(out[-1], str) else None
            if m and re.search(r"\bO\d+_\w*\(%s\)" % m.group(1), n) and len(re.findall(r"\b%s\b" % m.group(1), self.flat(L))) == 2:
                n = re.sub(r"\b(O\d+_\w*\()%s\)" % m.group(1), lambda q: q.group(1) + m.group(2) + ")", n)
                out.pop()
            out.append(n)
        return out

    # ---- the class of an object from its lifted destructor
    def var(self, s):
        v = next((v for v, (o, z) in self.frame.items() if o <= s.cell < o + z), None)
        if v is None or self.frame[v][0] != s.cell or "{" in (self.type.get(v) or "{"):
            raise Fail("object without a name")
        return v

    def lifted(self, s):
        """the body the copies of the destructor of state s have: lifted from the function the cleanup code calls"""
        B = self.swap.get(id(s))
        if B is None:
            B = rcdtor.body(s.call) if re.match(r"^0x[0-9a-f]+$", s.call or "") else None
        if B is None or B != "call" and B.why:
            raise Fail("body of the destructor")
        return B

    def variants(self, s, L):
        """bodies to look for behind the state: the lifted one, a call of it, the lifted one with calls the main path still has"""
        try:
            B = self.lifted(s)
        except Fail:
            yield "call"
            raise
        yield B
        yield "call"
        if B.cls:
            return
        q = B.drop()
        if q is not None:
            yield q
        own = {c[1] for c in rcdtor.calls(rcdtor.text(B.flat), B.slot)}
        for c in dict.fromkeys(c[1] for c in rcdtor.calls(self.flat(L), {}) if c[0] == "c" and len(c[2]) == 1):
            F = rcdtor.body("0x" + c[4:]) if c not in own else None
            q = B.back(F) if F is not None else None
            if q is not None:
                yield q

    def copy(self, B, s, L, v, last, later):
        """the copy of the destructor at the start of L"""
        if B != "call":
            return B.match(L, v, self.head + self.structs, last, later)
        m = re.match(r"^(return )?(?:v\d+ = )?%s*(?:\w+_)?FUN_%s\(\(s8\)&%s\);$" % (CAST, s.call[2:], v), L[0]) if L and isinstance(L[0], str) else None
        return rcdtor.Found(L[1:], [], bool(m.group(1))) if m else None

    def adopt(self, B, s=None):
        """the body of a lifted destructor as text for a class, its declarations added to those of the function"""
        if B == "call":
            return self.dtor(s)
        ren, new = {}, []
        self.n += 1
        tag = "y%d_" % self.n
        if B.cls:
            return self.adopted(B, tag)
        for h in B.head:
            have = self.head + self.structs + new
            if not h.strip() or h.startswith(("typedef", "//")) or h in have:
                continue
            if h.startswith("#include"):
                self.head.insert(0, h)
                continue
            m = re.search(r"\b((?:x\d+_)?((?:FUN|DAT)_[0-9a-f]+))\b", h) if h.startswith("extern") else re.match(r"^(?:struct|union) ((\w+))\b", h)
            if m and word(m.group(1), "\n".join(have)):
                ren[m.group(1)] = tag + m.group(2)
            for a, b in ren.items():
                h = re.sub(r"\b%s\b" % a, b, h)
            new.append(h)
        self.structs += new
        tx = " ".join(B.decl + rcalt.lines(self.plain(B.tree)))
        for a, b in ren.items():
            tx = re.sub(r"\b%s\b" % a, b, tx)
        ty = B.par[0][:-2].strip() if B.par else "s8"
        if re.search(r"(?:^|[ ;{(])a0 = ", tx):
            return "%s a0; a0 = (%s)(s8)this; %s" % (ty, ty, tx)
        if ty == "s8":
            return re.sub(r"\ba0\b", "(s8)this", tx)
        return re.sub(r"\ba0\b", "((%s)(s8)this)" % ty, re.sub(r"\(s8\)a0\b", "(s8)this", tx))

    def adopted(self, B, tag):
        """the same for a destructor with bases and members of its own: the class rcobj wrote for it, its destructor called on this"""
        L = B.cls.split("\n")
        j = next(i for i, x in enumerate(L) if x.startswith("rt_fn::~rt_fn()"))
        e = max(i for i, x in enumerate(L) if x == "}")
        own = " ".join(x.strip() for x in L[j + 2:e])
        ren = {"rt_fn": tag + "rt"}
        have = "\n".join(self.head + self.structs)
        for x in L[:j]:
            m = re.match(r"^(?:struct|union) (\w+)\b", x)
            if m and m.group(1) != "rt_fn" and not re.match(r"^B\d+$", m.group(1)):
                ren[m.group(1)] = tag + m.group(1)
            m = re.search(r"\b((?:[xyd]\d+_)?((?:FUN|DAT)_[0-9a-f]+))\b", x) if x.startswith("extern") else None
            if m and x not in self.head and word(m.group(1), have):
                ren[m.group(1)] = tag + m.group(2)
        for x in L[:j]:
            if not x.strip() or x.startswith(("typedef", "//")) or x in self.head:
                continue
            if x.startswith("#include"):
                self.head.insert(0, x)
                continue
            if x.startswith("struct rt_fn "):
                x = x.replace("~rt_fn();", "__forceinline ~rt_fn() { %s }" % own)
            for a, b in ren.items():
                x = re.sub(r"\b%s\b" % a, b, x)
            if x not in self.head and x not in self.structs:
                self.structs.append(x)
        return "((%srt*)this)->~%srt();" % (tag, tag)

    # ---- the fields of an object in the frame
    def shape(self, v):
        """the line that declares the type of the frame object v, '' for a plain type"""
        return next((h for h in self.head if re.match(r"^(?:struct|union) %s \{" % re.escape(self.type[v]), h)), "")

    @staticmethod
    def offsets(path):
        """offsets a member path of a frame object covers"""
        if not path:
            return [0]
        m = re.match(r"^\.(?:o(\d+)|m(\d+)_\d+_(\d+)\.f)$", path)
        if not m:
            return []
        if m.group(1):
            return [int(m.group(1))]
        return list(range(int(m.group(2)), int(m.group(2)) + int(m.group(3)), 8))

    def last(self, v, L):
        """{offset: value} the object v holds behind the statements L, as far as they tell"""
        out = {}
        for n in L:
            tx = self.flat([n])
            m = re.match(r"^%s((?:\.\w+)*) = (.*);$" % v, n) if isinstance(n, str) else None
            if m:
                for o in self.offsets(m.group(1)):
                    out[o] = "0i64" if "_mm_setzero" in m.group(2) else m.group(2)
            elif isinstance(n, Region):
                out.update(self.last(v, n.L))
            elif re.search(r"&%s\b" % v, tx) or re.search(r"(?m)^%s(?:\.\w+)* = " % v, tx):
                out = {}
        return out

    def cell(self, v, off, ty):
        """a field of the frame object v"""
        h = self.shape(v)
        if not h and off == 0:
            return v
        if re.search(r"[ {]\w+ o%d;" % off, h):
            return "%s.o%d" % (v, off)
        m = re.search(r"\} (m%d_\d+_%d);" % (off, rcdtor.SIZE.get(ty, 0)), h)
        return "%s.%s.f" % (v, m.group(1)) if m else "*(%s*)((s8)&%s + %di64)" % (ty, v, off)

    def inside(self, L, v):
        """statements about the frame object v, now an object of a class around its old type"""
        h = self.shape(v)
        if h.startswith("struct") and "U_" in self.type[v]:
            return L

        def f(n):
            if isinstance(n, str):
                return re.sub(r"(?<!&)\b%s\b" % v, v + ".u", n) if h.startswith("union") else self.field(n, v)
            if isinstance(n, list):
                return [f(n[0]), [f(x) for x in n[1]], None if n[2] is None else [f(x) for x in n[2]], f(n[3])]
            if isinstance(n, Region):
                q = Region(n.k, n.at)
                q.L = [f(x) for x in n.L]
                return q
            return n
        return [f(n) for n in L]

    # ---- how an object was built
    def callof(self, n, v):
        """(variable that takes the value, call, place of v among the arguments, parameter types) for `w = f(.., v, ..);`"""
        m = re.match(r"^(?:(v\d+) = )?(.*);$", n) if isinstance(n, str) and not n.startswith("return") else None
        if m is None:
            return None
        e = re.sub(r"^(?:%s)+" % CAST, "", m.group(2))
        C = rcdtor.calls(e, rcdtor.slots(self.head))
        if not C or not e.endswith(")"):
            return None
        k, name, A, target = C[-1]
        d, i = 0, len(e) - 1
        while i >= 0:
            d += e[i] in ")]}"
            d -= e[i] in "([{"
            if not d:
                break
            i -= 1
        f = e[:i]
        if k == "c" and re.fullmatch(r"\w+", f):
            T = self.params(f)
        elif k == "v" and f.startswith("((") and f.endswith("->v"):
            q = re.search(r"struct %s : \w*VB<\d+> \{ virtual [\w ]+?\bv\(([^()]*)\);" % re.match(r"^\(\((\w+)\*", f).group(1), "\n".join(self.head))
            T = split(q.group(1)) if q else None
        elif k in "ci" and f.startswith("((") and rcdtor.close(f, 0) == len(f) - 1:
            q = re.match(r"^\(\([\w ]+?(?: ?\*)?\(\*\)\(([^()]*)\)\)", f)
            T = split(q.group(1)) if q else None
        else:
            return None
        p = [j for j, a in enumerate(A) if bare(a) == v]
        if len(p) != 1 or T is None or len(T) != len(A):
            return None
        return m.group(1), (k, name, A, target, f), p[0], T

    def gives(self, c, q):
        """an expression whose value is an object of the class c, for a call that gets the place of its result as an argument"""
        _w, (k, name, A, target, f), p, T = q
        me = k == "c" and p == 1                              # a member function: this first, then the place of the result
        rest = ", ".join(a for j, a in enumerate(A) if j != p and not (me and j == 0))
        ty = ", ".join(t for j, t in enumerate(T) if j != p and not (me and j == 0))
        self.n += 1
        if me:
            self.structs.append("struct M%d { %s %s(%s); };" % (self.n, c, name, ty))
            return "((M%d*)%s)->%s(%s)" % (self.n, A[0], name, rest)
        if k == "v" and p == 0:
            q = re.match(r"^\(\((\w+)\*\)(.*)\)->v$", f)
            z = rcdtor.slots(self.head)[q.group(1)]
            self.structs.append("struct M%d : VB<%s> { virtual %s v(%s); };" % (self.n, z, c, ty))
            return "((M%d*)%s)->v(%s)" % (self.n, q.group(2), rest)
        if k == "i" and p == 0:
            return "((%s(*)(%s))%s)(%s)" % (c, ty, target, rest)
        raise Fail("call that builds an object")

    def built(self, L, i, v):
        """how the object v in front of L[i] was made: (index of its first statement, "call" | "stores" | "early", data)"""
        j = i - 1
        while j >= 0 and isinstance(L[j], (Out, Flag)):
            j -= 1
        q = self.callof(L[j], "&" + v) if j >= 0 else None
        if q and not word(v, self.flat(L[:j])):
            return j, "call", q
        b = i
        while b and isinstance(L[b - 1], str) and re.match(r"^%s(?:\.\w+)* = " % v, L[b - 1]):
            b -= 1
        if not word(v, self.flat(L[:b])):
            return b, "stores", L[b:i]
        b = next(x for x, n in enumerate(L) if word(v, self.flat([n])))
        e = max((x for x in range(b, i) if rcdtor.calls(self.flat([L[x]]), {})), default=None)
        if e is not None and on("ctor") and not any(isinstance(n, (Out, Flag, Region)) for n in L[b:i]) and not word("return", self.flat(L[b:i])):
            while e + 1 < i and isinstance(L[e + 1], str) and re.match(r"^%s(?:\.\w+)* = " % v, L[e + 1]):
                e += 1                                        # calls between its first store and its state: they are the constructor's
            return b, "body", (L[b:e + 1], L[e + 1:i])
        return b, "early", None

    # ---- a member (or base) that was complete in front of the whole object
    def part(self, L, i):
        """two states of one place side by side: in the first one a member at the start of the object is complete and the rest of
        the constructor runs, in the second one the object is -> one region of the whole object at L[i]"""
        r = L[i]
        s = self.S[r.k]
        j = next((j for j in range(i + 1, len(L)) if not isinstance(L[j], (str, Out))), None)
        if j is None or not isinstance(L[j], Region) or r.k in self.halves:
            return False
        q = self.S[L[j].k]
        if q.kind != "obj" or q.cell != s.cell or q.to != s.to or any(isinstance(n, Region) for n in r.L) or L[j].k in self.halves:
            return False
        between = [n for n in L[i + 1:j] if isinstance(n, str)]
        tx = self.flat(r.L + between)
        if word("return", tx) or any(isinstance(n, Out) for n in r.L):
            return False
        self.halves[L[j].k] = (s, r.L + between)
        L[i:j + 1] = [L[j]]
        return True

    def whole_of(self, v, s, how, data, later):
        """the class of an object with such a member"""
        first, own = self.halves[next(k for k, x in enumerate(self.S) if x is s)]
        if how == "call" and (data[1][0] != "c" or data[2]):
            raise Fail("constructor of a member")
        D = self.outer(s, first)
        _dec, e = self.klasse(v, first, how, data)
        c1, args = re.match(r"^(\w+)\((.*)\)$", e).groups()
        par, arg, tx = self.body(self.owned(own, v), None, 0, later)
        if how == "call":
            P = ["%s q%d" % (t, j) for j, t in enumerate(data[3][1:])] + par
            A = data[1][2][1:] + arg
            first_ = ", ".join("q%d" % j for j in range(len(data[3]) - 1))
        else:
            A = split(args)
            P = ["%s %s" % (self.type[x], x) for x in A] + [p for p, a in zip(par, arg) if a not in A]
            first_ = ", ".join(A)
            A = A + [a for a in arg if a not in A]
        self.n += 1
        c = "O%d_D%s" % (self.n, s.call[2:])
        self.structs.append("struct %s : %s { __forceinline %s(%s) : %s(%s) { %s } __forceinline ~%s() { %s } };" % (
            c, c1, c, ", ".join(P), c1, first_, tx, c, D))
        return "%s %s%s;" % (c, v, "(%s)" % ", ".join(A) if A else ""), "%s(%s)" % (c, ", ".join(A))

    def owned(self, L, v):
        """statements about the frame object v as part of a member function of its class"""
        union = self.shape(v).startswith("union")

        def f(n):
            if isinstance(n, list):
                return [f(n[0]), [f(x) for x in n[1]], None if n[2] is None else [f(x) for x in n[2]], f(n[3])]
            n = re.sub(r"\(s8\)&%s\b" % v, "(s8)this", n)
            n = re.sub(r"\b%s\." % v, "this->u." if union else "this->", n)
            return re.sub(r"\b%s\b" % v, "this->o0", n)
        return [f(n) for n in L]

    def outer(self, s, first):
        """the part of the whole object's destructor that is not the member's; the destructor of the member"""
        B, C = self.lifted(s), rcdtor.body(first.call)         # the end of the whole destructor is the member's
        d = None
        if B == "call" or C is None or C.why or B.cls or C.cls:
            raise Fail("parts of a destructor")
        for C in (C, C.drop()):
            for j in range(len(B.flat), -1, -1):
                m = C.match(B.flat[j:], "a0", B.head, {}, "") if C is not None and d is None else None
                if m is not None and not m.put and (C.T or j == len(B.flat)) and (j < len(B.flat) or not C.T) and not [n for n in m.rest if not isinstance(n, str) or not n.startswith("return")]:
                    d = B.flat[:j]
                    self.swap[id(first)] = C
        if d is None:
            raise Fail("parts of a destructor")
        D = ""
        if rcdtor.nodes(d, B.mine, B.slot) and d:
            q = rcdtor.Body(B.call, B.head, B.par, B.decl, d, d)
            q.cls = None
            D = self.adopt(q)
        return D

    def klasse(self, v, s, how, data):
        """declares the class of the frame object v: (statement that declares it, expression for a temporary of it)"""
        t = self.type[v]
        self.n += 1
        c = "O%d_D%s" % (self.n, s.call[2:])
        B = self.lifted(s)
        if v in self.frame and B != "call" and not B.cls:
            q = [int(m.group(1)) for m in re.finditer(r"\(\(s8\)a0 \+ (\d+)i64\)", rcdtor.text(B.flat))]
            if q and max(q) >= self.frame[v][1]:
                raise Fail("object of several variables")
        d = self.adopt(B, s)
        U = self.shape(v)
        whole = U.startswith("struct") and "U_" in t
        base, fld = (" : " + t, "") if whole else ("", "%s %s;" % (t, "u" if U.startswith("union") else "o0"))
        ctor, args = "", []
        if how == "call" and data[1][0] == "c" and data[2] == 0:
            c = "%s_%s" % (c, data[1][1])
            ctor, args = "%s(%s);" % (c, ", ".join(data[3][1:])), data[1][2][1:]
        elif how == "stores":
            args = [x for x in dict.fromkeys(NAME.findall("\n".join(data))) if x != v]
            if any(self.type.get(x) is None or "U_" in self.type[x] for x in args):
                raise Fail("constructor of an object")
            seg = [re.sub(r"^%s\." % v, "u.", x) if U.startswith("union") else x for x in data]
            ctor = "__forceinline %s(%s) { %s }" % (c, ", ".join("%s %s" % (self.type[x], x) for x in args), " ".join(self.member(x, v) for x in seg))
        elif how == "early":
            ctor = "__forceinline %s() { }" % c
        elif how == "body":
            par, args, tx = self.body(self.plain(self.owned(data[0], v)), None, 0, self.behind)
            ctor = "__forceinline %s(%s) { %s }" % (c, ", ".join(par), tx)
        self.structs.append("struct %s%s { %s %s __forceinline ~%s() { %s } };" % (c, base, fld, ctor, c, d))
        if how == "call" and not ctor:
            e = self.gives(c, data)
            return "%s %s = %s;" % (c, v, e), e
        return "%s %s%s;" % (c, v, "(%s)" % ", ".join(args) if args else ""), "%s(%s)" % (c, ", ".join(args))

    # ---- its scope
    def ways(self, L, k, B, v, last, later, s=None):
        """the copies of the destructor at the ways out of the object's scope"""
        out = []
        for i, n in enumerate(L):
            now = dict(last)
            now.update(self.last(v, L[:i]))
            if isinstance(n, Out) and n.k == k:
                f = self.copy(B, s, L[i + 1:], v, now, later)
                if f is None:
                    raise Fail("way out without the destructor")
                self.void |= f.void
                return out + ["%s = %s;" % (self.cell(v, o, ty), z) for o, ty, z in f.put] + self.ways(f.rest, k, B, v, now, later, s)
            if isinstance(n, list):
                n = [n[0], self.ways(n[1], k, B, v, now, later, s), None if n[2] is None else self.ways(n[2], k, B, v, now, later, s), n[3]]
            elif isinstance(n, Region):
                q = Region(n.k, n.at)
                q.L = self.ways(n.L, k, B, v, now, later, s)
                n = q
            out.append(n)
        return out

    def scope(self, L, i, later):
        """the object of the region L[i]: (name, index of its first statement, how, data, statements of its scope, statements behind)"""
        s = self.S[L[i].k]
        self.var(s)
        why = None
        for B in self.variants(s, L[i:]):
            try:
                out = self.attempt(self.scoped, L, i, later, s, B)
                self.swap[id(s)] = B
                return out
            except Fail as e:
                why = why or e
        raise why

    def scoped(self, L, i, later, s, B):
        r = L[i]
        v = self.var(s)
        b, how, data = self.built(L, i, v)
        front = L[b:i] if how == "early" else data[1] if how == "body" else []
        after = L[i + 1:]
        body = front + self.ways(r.L, r.k, B, v, self.last(v, L[b:i]), self.flat(after) + "\n" + later, s)
        if self.falls(body):
            q = self.halves[r.k][1] if r.k in self.halves else []
            f = self.copy(B, s, after, v, self.last(v, L[b:i] + q + r.L), later)
            if f is None:
                raise Fail("copy of the destructor")
            self.void |= f.void
            after = f.rest
            body += ["%s = %s;" % (self.cell(v, o, ty), z) for o, ty, z in f.put]
        if word(v, self.flat(L[:b] + after)):
            raise Fail("object used outside of its scope")
        return v, b, how, data, body, after

    def local(self, L, i, later=""):
        """a local object or a temporary whose destructor is expanded: (index of its first statement, the list from there on)"""
        s = self.S[L[i].k]
        v, b, how, data, body, after = self.scope(L, i, later)
        w = data[0] if how == "call" else None
        z = self.flat(after) + "\n" + later
        self.behind = "\n".join([self.flat(L[:b]), self.flat(body), z])
        if w and word(w, z):
            raise Fail("value of the call that builds an object")
        if L[i].k in self.halves:
            dec, e = self.whole_of(v, s, how, data, self.behind)
            w = None
        else:
            dec, e = self.klasse(v, s, how, data)
        self.drop(v)
        if w and word(w, self.flat(body)):                    # its address is the value of that call: a temporary
            if word(v, self.flat(body)):
                raise Fail("temporary with a name")
            self.drop(w)
            return b, self.temporary(self.write(body, z), w, e, z) + after
        return b, [["{", [dec] + self.write(self.inside(body, v), z), None, "}"]] + after

    def temporary(self, body, w, e, later):
        """the statements of a temporary's life as one full expression; w = its address"""
        body = [n for n in body if not isinstance(n, (Out, Flag))]
        tx = self.flat(body)
        if len(body) == 1 and isinstance(body[0], str) and len(re.findall(r"\b%s\b" % w, tx)) == 1:
            return [self.put(w, e, body[0], self.type.get(w))]
        out = [x for x in dict.fromkeys(re.findall(r"(?m)^(v\d+) = ", tx)) if word(x, later)]
        if len(out) > 1 or word("return", tx):
            raise Fail("values of a temporary's scope")
        used = set(self.used)
        p, a, t = self.body(body, None, 0, "%s\n%s" % (re.sub(r"\b%s\b" % out[0], "", later) if out else later, w))
        self.n += 1
        ty = self.type.get(out[0]) if out else "void"
        if out:                                               # declared inside for the helper, outside for its value
            self.used = {d for d in self.used if d in used or not re.search(r"\b%s;$" % out[0], d)}
        self.structs.append("static __forceinline %s h%d_(%s) { %s%s }" % (ty, self.n, ", ".join(p), t, " return %s;" % out[0] if out else ""))
        return ["%sh%d_(%s);" % (out[0] + " = " if out else "", self.n, ", ".join("(%s)&%s" % (self.type.get(w, "s8"), e) if x == w else x for x in a))]

    @staticmethod
    def put(w, e, tx, ty=None):
        """the temporary e in the place of its address w"""
        return re.sub(r"%s%s\b|\b%s\b" % (CAST, w, w), lambda m: "(%s)&%s" % ("s8" if m.group()[0] == "(" else ty or "s8", e), tx)

    # ---- an object returned by value, placed by its flag
    def holds(self, L):
        return any(isinstance(n, Flag) or isinstance(n, Region) and self.holds(n.L) for n in L)

    def result(self, L):
        """an object returned by value: the cleanup code destroys it when its flag is set, and the flag is set where it is complete"""
        i = next((i for i, n in enumerate(L) if isinstance(n, Region) and self.S[n.k].kind == "returned"), None)
        if i is None:
            raise Fail("result in a block")
        s = self.S[L[i].k]
        K = s.cell // 8 - 1 if s.cell > 0 and s.cell % 8 == 0 else 9
        if K > 1 or K >= len(self.par):
            raise Fail("place of the result")
        v = "a%d" % K
        M = L[:i] + L[i].L + L[i + 1:]
        if not M or not isinstance(M[-1], str) or not re.match(r"^return (?:%s)*%s;$" % (CAST, v), M[-1]) or word("return", self.flat(M[:-1])):
            raise Fail("other returns")
        self.quiet = not rcdtor.calls(self.flat(L[i].L), {})
        self.n += 1
        self.rclass = "R%d_D%s" % (self.n, s.call[2:])
        out = self.rvalue(M[:-1], v, s)
        c = self.rclass
        par = [x for j, x in enumerate(self.par) if j != K]
        if not K:
            self.sig = "%s rt_fn(%s)" % (c, ", ".join(par))
            return out
        self.structs.append("struct Q_ { %s rt_fn(%s); };" % (c, ", ".join(par[1:])))
        self.sig = "%s Q_::rt_fn(%s)" % (c, ", ".join(par[1:]))
        return [self.me(n) for n in self.plain(out)]

    def rvalue(self, M, v, s, ctx=""):
        """statements that end with the return of the object built at v; ctx: names that come from outside of M"""
        f = next((i for i, n in enumerate(M) if isinstance(n, Flag) or isinstance(n, Region) and self.holds(n.L)), None)
        if f is None:                                         # nothing behind it can throw: the store of the flag is dead and gone
            if any(isinstance(n, Region) for n in M):
                raise Fail("flag of the result")
            M = M + [Flag()]
            f = len(M) - 1
        if isinstance(M[f], Flag):
            rest = [n for n in M[f + 1:] if not isinstance(n, Out)]
            g = self.leftover(M, f, v, rest) if rest else None
            if g:
                return self.rtemp(M, f, v, s, *g)
            b, e, dec = self.rctor(M, f, v, s, self.flat(rest), ctx)
            pre = self.write([n for n in M[:b] if not isinstance(n, Out)], self.flat(M[b:]))
            if self.quiet and on("ghost"):                    # the state is in the table, so it held a call when the tables were made
                self.structs.append("struct G_ { s8 f; __forceinline G_() { f = 0; } __forceinline ~G_() { if (f) ((void(*)())f)(); } };")
                pre.append("G_ g0;")
            if not rest:
                return pre + ["return %s;" % e]
            rest = [re.sub(r"%s%s\b|\b%s\b" % (CAST, v, v), "(s8)&r0", x) for x in rcalt.lines(self.plain(self.write(rest)))]
            return pre + [dec] + rcalt.parse(rest) + ["return r0;"]
        t = self.S[M[f].k]
        if t.kind != "obj":
            raise Fail("state around the result: " + t.kind)
        x, b, how, data, body, after = self.scope(M, f, "")
        if [n for n in after if not isinstance(n, Out)]:
            raise Fail("statements behind the result")
        w = data[0] if how == "call" else None
        inner = self.rvalue(body, v, s, "%s %s %s %s" % (ctx, self.flat(M[:b]), x, w or ""))
        dec, e = self.klasse(x, t, how, data)
        self.drop(x)
        pre = self.write([n for n in M[:b] if not isinstance(n, Out)], self.flat(M[b:]))
        if w and word(w, self.flat(inner)):
            return pre + self.bound(inner, w, x, e)
        return pre + [["{", [dec] + self.inside(inner, x), None, "}"]]

    def bound(self, inner, w, x, e):
        """the return statement with the temporary e in it"""
        if word(x, self.flat(inner)) or word(w, self.flat(inner[:-1])) or not isinstance(inner[-1], str) or \
                len(re.findall(r"\b%s\b" % w, inner[-1])) != 1:
            raise Fail("temporary in the result")
        self.drop(w)
        return inner[:-1] + [self.put(w, e, inner[-1], self.type.get(w))]

    def leftover(self, M, f, v, rest):
        """statements behind the finished result that only destroy a temporary whose own state held no call (the tables do not keep it):
        (its name, index of the statement that built it, data of that call, statements)"""
        tx = self.flat(rest)
        if word(v, tx) or not on("ghost"):
            return None
        X = [x for x in dict.fromkeys(NAME.findall(tx)) if x in self.frame]
        if len(X) != 1 or [x for x in NAME.findall(tx) if x != X[0] and not re.search(r"(?m)^%s = " % x, tx)]:
            return None
        j = next((j for j in range(f - 1, -1, -1) if re.search(r"&%s\b" % X[0], self.flat([M[j]]))), None)
        q = self.callof(M[j], "&" + X[0]) if j is not None else None
        return (X[0], j, q, rest) if q and q[0] else None

    def rtemp(self, M, f, v, s, x, b, data, rest):
        inner = self.rvalue(M[b + 1:f + 1], v, s, "%s %s" % (self.flat(M[:b]), data[0]))
        t = self.type[x]
        tx = " ".join(rcalt.lines(self.plain(rest)))
        loc = [d for d in self.decl if (NAME.findall(d) or [x])[-1] != x and NAME.findall(d)[-1] in NAME.findall(tx)]
        tx = re.sub(r"\(s8\)&%s\b" % x, "(s8)this", tx)
        tx = re.sub(r"\b%s\." % x, "this->", tx) if "U_" in t else re.sub(r"\b%s\b" % x, "this->o0", tx)
        self.n += 1
        c = "O%d_" % self.n
        base, fld = (" : " + t, "") if "U_" in t else ("", t + " o0;")
        ctor = ""
        if data[1][0] == "c" and data[2] == 0:
            c = "%s_%s" % (c, data[1][1])
            ctor = "%s(%s);" % (c, ", ".join(data[3][1:]))
        self.structs.append("struct %s%s { %s %s __forceinline ~%s() { %s %s } };" % (c, base, fld, ctor, c, " ".join(loc), tx))
        e = "%s(%s)" % (c, ", ".join(data[1][2][1:])) if ctor else self.gives(c, data)
        self.drop(x)
        self.used |= set(loc)
        return self.write([n for n in M[:b] if not isinstance(n, Out)], self.flat(M[b:])) + self.bound(inner, data[0], x, e)

    def rctor(self, M, f, v, s, later, ctx=""):
        """how the result was built in front of its flag M[f]: (index of the first statement, expression, declaration as r0)"""
        c = self.rclass
        j = f - 1
        while j >= 0 and isinstance(M[j], (Out, Flag)):
            j -= 1
        q = self.callof(M[j], v) if j >= 0 else None
        if q and not word(v, self.flat(M[:j])):
            if q[0] and word(q[0], later):
                raise Fail("value of the result's constructor")
            if q[1][0] == "c" and q[2] == 0:
                self.rclass = c = "%s_%s" % (c, q[1][1])
                self.structs.append("struct %s { char b[16]; %s(%s); ~%s(); };" % (c, c, ", ".join(q[3][1:]), c))
                a = ", ".join(q[1][2][1:])
                return j, "%s(%s)" % (c, a), "%s r0%s;" % (c, "(%s)" % a if a else "")
            self.structs.append("struct %s { char b[16]; ~%s(); };" % (c, c))
            e = self.gives(c, q)
            return j, e, "%s r0 = %s;" % (c, e)
        b = next((i for i, n in enumerate(M[:f]) if word(v, self.flat([n]))), None)
        if b is None:
            self.structs.append("struct %s { char b[16]; __forceinline %s() { } ~%s(); };" % (c, c, c))
            return f, c + "()", c + " r0;"
        later = "%s\n%s\n%s" % (later, self.flat(M[:b]), ctx)
        seg = [n for n in M[b:f] if not isinstance(n, Out)]
        h = self.hidden(seg, v) if not any(isinstance(n, Region) for n in seg) else None
        if h and on("hidden"):                                # a member that is destroyed too: complete in front of the statement h
            p, a, tx = self.body(seg[:h], v, 0, later + "\n" + self.flat(seg[h:]))
            q, d, ty = self.body(seg[h:], v, 0, later + "\n" + self.flat(seg[:h]))
            self.structs.append("struct V%s { char b[8]; __forceinline V%s(%s) { %s } ~V%s(); };" % (c, c, ", ".join(p), tx, c))
            P, A = list(p), list(a)
            for x, y in zip(q, d):
                if y not in A:
                    A.append(y)
                    P.append(x)
            self.structs.append("struct %s { V%s v; char b[8]; __forceinline %s(%s) : v(%s) { %s } ~%s(); };" % (
                c, c, c, ", ".join(P), ", ".join(a), ty, c))
            a = ", ".join(A)
            return b, "%s(%s)" % (c, a), "%s r0%s;" % (c, "(%s)" % a if a else "")
        K, init, par, args, own = self.klass(c, seg, v, s.cell, later)
        bp, ba, tx = self.body(self.write(own), v, 0, later)
        for x, a in zip(bp, ba):
            if a not in args:
                args.append(a)
                par.append(x)
        self.structs.append("struct %s { %s __forceinline %s(%s)%s { %s } ~%s(); };" % (
            c, " ".join(K), c, ", ".join(par), " : " + ", ".join(init) if init else "", tx, c))
        a = ", ".join(args)
        return b, "%s(%s)" % (c, a), "%s r0%s;" % (c, "(%s)" % a if a else "")

    # ---- a global object
    def globe(self, L):
        """the start-up / exit function of a global object: its constructor / destructor, expanded.  The cleanup code destroys a base
        or a member of the object at a fixed address: `new ((void*)&g) T(..); atexit(..)` / `((T*)&g)->~T();`"""
        S = [s for s in self.S if s.cell == "g"]
        g, hi = min(s.glob for s in S), max(s.glob + s.add for s in S) + 8
        for s in S:
            s.add += s.glob - g
        name, me = "(s8)&DAT_%x" % g, "a90"
        for h in self.head:
            m = re.match(r'^extern "C" (\w+) DAT_([0-9a-f]+)(\[\])?;$', h)
            if not m or not g <= int(m.group(2), 16) < hi:
                continue
            d, x = int(m.group(2), 16) - g, "DAT_" + m.group(2)
            at = "(s8)%s + %di64" % (me, d) if d else "(s8)" + me
            if not d and m.group(3):
                name = "(s8)" + x

            def f(tx, x=x, at=at, d=d, t=m.group(1)):
                tx = re.sub(r"(?<=[(])\(s8\)&?%s(?=[,)])|(?<=, )\(s8\)&?%s(?=[,)])" % (x, x), at, tx)
                b = "(%s)" % at if d else at
                tx = re.sub(r"\(s8\)&?%s\b|&%s\b" % (x, x), b, tx)
                return re.sub(r"\b%s\b" % x, "*(%s*)%s" % (t, b), tx)
            L = self.each(L, f)
        self.type[me] = "s8"
        i = next((i for i, n in enumerate(L) if isinstance(n, Region) and self.S[n.k].cell == "g"), None)
        if i is None:
            raise Fail("global object in a block")
        N, own = self.nest(L[i], L[i + 1:], me, "g")
        self.n += 1
        c = "T%d" % self.n
        if any(h for _k, _q, h in N):
            K = N[0][1][1:]
            N[0] = (N[0][0], N[0][1][:1], N[0][2])
            M = self.bases(N, me)
            p, _a, tx = self.body(self.write(L[:i] + own), me, 0, K)
            if p:
                raise Fail("value for a destructor")
            self.structs.append("struct %s { %s __forceinline ~%s() { %s } };" % (c, " ".join(M), c, tx))
            out = ["((%s*)%s)->~%s();" % (c, name, c)] + K
        else:
            K = L[i + 1:]
            M, init, par, args, own = self.klass(c, L[:i + 1], me, "g", K)
            own = self.write(own, self.flat(K))
            bp, ba, tx = self.body(own, me, 0, K)
            for x, v in zip(bp, ba):
                if v not in args:
                    args.append(v)
                    par.append(x)
            self.structs.append("struct %s { %s __forceinline %s(%s)%s { %s } };" % (
                c, " ".join(M), c, ", ".join(par), " : " + ", ".join(init) if init else "", tx))
            out = ["((%s*)%s)->%s::%s(%s);" % (c, name, c, c, ", ".join(args))] + K      # not `new`: that keeps the place in a cell
        if self.ret != "void" and not [n for n in out if isinstance(n, str) and n.startswith("return ")]:
            self.void = True
        return self.each(self.write(out), lambda tx: re.sub(r"\(s8\)%s\b|\b%s\b" % (me, me), name, tx))

    def each(self, L, f):
        """f applied to every line of a tree"""
        out = []
        for n in L:
            if isinstance(n, str):
                out.append(f(n))
            elif isinstance(n, list):
                out.append([f(n[0]), self.each(n[1], f), None if n[2] is None else self.each(n[2], f), n[3] and f(n[3])])
            elif isinstance(n, Region):
                q = Region(n.k, n.at and f(n.at))
                q.L = self.each(n.L, f)
                out.append(q)
            else:
                out.append(n)
        return out

    # ---- an object that lies elsewhere: a member or a base of another object, a pointer
    def based(self, L, i):
        """the variable that holds the address the cleanup code of the region L[i] uses"""
        p = re.sub(r"^(?:%s)+" % CAST, "", L[i].at)
        if NAME.fullmatch(p):
            return p
        raise Fail("pointer of a destructor: " + L[i].at)

    def where(self, tx):
        """(variable, offset) of an address, variables that are set once put through; None when it is something else"""
        if self.env is None:
            n, self.env = {}, {}
            for x in self.flat(self.tree).split("\n"):
                m = re.match(r"^(v\d+) = (.*);$", x)
                if m:
                    n[m.group(1)] = n.get(m.group(1), 0) + 1
                    self.env[m.group(1)] = m.group(2)
            self.env = {v: e for v, e in self.env.items() if n[v] == 1 and re.fullmatch(r"[-+() \d]+", re.sub(
                r"\((?:s8|u8|P)\)|i64|\b[av]\d+\b", "", e))}
        for _i in range(6):
            q = NAME.sub(lambda m: "(%s)" % self.env[m.group()] if m.group() in self.env else m.group(), tx)
            if q == tx:
                break
            tx = q
        return rcdtor.place(tx)

    def spot(self, rest, var, s):
        """how many statements of `rest` are the copy of the destructor the cleanup code calls, for the object at var; None: none"""
        at = self.where("(s8)%s + %di64" % (var, s.add))
        B = rcdtor.body(s.call) if re.match(r"^0x[0-9a-f]+$", s.call or "") else None
        if at is None or B is None:
            return None
        for C in (B, B.drop()):
            n = C.placed(rest, at, self.where, self.head + self.structs) if C is not None else None
            if n:
                return n
        return None

    def dying(self, L, i, p):
        """does the object of the region L[i] die behind it: the destructor of the cleanup code is called there, or its copy stands there"""
        s = self.S[L[i].k]
        rest = [n for n in L[i + 1:] if not isinstance(n, Out)]
        a = r"\(s8\)%s" % p + (r" \+ %di64" % s.add if s.add else "")
        if rest and isinstance(rest[0], str) and re.match(r"^(?:return )?(?:\(\w+\))?(?:x\d+_)?FUN_%s\(%s\);$" % (s.call[2:], a), rest[0]):
            return True
        if self.spot(rest, p, s):
            return True
        B = rcdtor.body(s.call) if re.match(r"^0x[0-9a-f]+$", s.call or "") else None
        return B is None and any(isinstance(n, str) for n in rest)

    def implicit(self, L, i, p, cell, later):
        """a constructor expanded in the function: the cleanup code destroys the bases and members that are complete, and nothing
        destroys the object behind it: `((T*)p)->T::T(..);`  -> (index behind it, list)"""
        j = i
        while j and isinstance(L[j - 1], str):
            m = self.STORE.match(L[j - 1])
            q = self.CALL.match(L[j - 1])
            a = m.group(2) or m.group(3) if m else re.sub(r"^%s" % CAST, "", split(q.group(4))[0]) if q and q.group(4) and not q.group(1) and not q.group(2) else None
            if a != p:
                break
            j -= 1
        rest = L[i + 1:]
        z = self.flat(rest) + "\n" + later
        self.n += 1
        c = "K%d" % self.n
        M, init, par, args, own = self.klass(c, L[j:i + 1], p, cell, z)
        own = self.write(own, z)
        bp, ba, tx = self.body(own, p, 0, z)
        for x, v in zip(bp, ba):
            if v not in args:
                args.append(v)
                par.append(x)
        self.structs.append("struct %s { %s __forceinline %s(%s)%s { %s } };" % (
            c, " ".join(M), c, ", ".join(par), " : " + ", ".join(init) if init else "", tx))
        return j, L[:j] + ["((%s*)%s)->%s::%s(%s);" % (c, p, c, c, ", ".join(args))] + rest

    def again(self, L, var):
        """statements of a destructor: a value read from the object in front of them is read again there (the compiler had forwarded it)"""
        if not on("again"):
            return L
        tx, Q = self.flat(self.tree), self.flat(L)
        for v in dict.fromkeys(re.findall(r"\bv\d+\b", Q)):
            E = {re.sub(r"^(?:%s)+" % CAST, "", e) for e in re.findall(r"(?m)^%s = (.*);$" % v, tx)}
            if len(E) != 1 or re.search(r"(?m)^%s = " % v, Q):
                continue
            e = E.pop()
            if re.match(r"^\*\(\w+\*\)(?:\(s8\)%s|\(\(s8\)%s \+ \d+i64\))$" % (var, var), e):
                L = self.each(L, lambda t, v=v, e=e: re.sub(r"\(s8\)%s\b|\b%s\b" % (v, v), lambda m: e, t))
        return L

    def aimed(self, L, i, s):
        """the address of a frame object in the cell the cleanup code reads, when the text has a variable there because something else
        uses the cell too (an empty argument whose address is taken)"""
        v = next((v for v, (o, _z) in self.frame.items() if o == s.cell), None) if on("pinobj") else None
        for j in range(i - 1, -1, -1) if v else ():
            m = re.match(r"^%s = ((?:\((?:s8|P)\))*&v\d+);$" % v, L[j]) if isinstance(L[j], str) else None
            if m:
                L[j] = ""
                return m.group(1)
        return None

    def pinned(self, L, i, later):
        """the cleanup code of the region L[i] has the address of a frame object: the object behind a pointer, written with its name"""
        v = re.sub(r"^(?:%s)+&" % CAST, "", L[i].at)
        me = "v9" + v[1:]
        S = "\n".join(self.head + self.structs)

        def f(tx):
            tx = re.sub(r"&%s\b" % v, me, re.sub(r"\(s8\)&%s\b" % v, "(s8)" + me, tx))

            def g(m):
                t = re.search(r"struct U_%s \{[^{}]*?(\w+) o%s;" % (v, m.group(1)), S)
                if t is None:
                    raise Fail("field of a frame object")
                return "*(%s*)%s" % (t.group(1), "((s8)%s + %si64)" % (me, m.group(1)) if m.group(1) != "0" else "(s8)" + me)
            return re.sub(r"\b%s\.o(\d+)\b" % v, g, tx)
        L = self.each(L, f)
        if word(v, self.flat(L)):
            raise Fail("frame object of a plain type")
        self.type[me] = "s8"
        self.decl = self.decl + ["P %s;" % me]                # the place is a variable: the parameter or the temporary the caller fills

        def h(tx):
            tx = re.sub(r"\(s8\)%s\b|(?<!\*\))\b%s\b" % (me, me), "(s8)&" + v, tx)
            return "%s = (P)&%s;\n%s" % (me, v, tx) if word(me, tx) else tx
        return self.each(self.write(L, later), h)

    def split(self, L):
        """L without the moves between the halves of a variable, and without halves nobody reads any more"""
        L = halves(L)
        while True:
            tx = self.flat(L)
            D = [v for v in dict.fromkeys(SET.findall(tx)) if v[0] == "v" and v not in self.frame and v not in self.kept.values() and
                 len(re.findall(r"\b%s\b" % v, tx)) == len(re.findall(r"(?m)^%s = (?:%s)*[av]\d+;$" % (v, CAST), tx))]
            if not D:
                return L
            L = self.each(L, lambda t: "" if any(t.startswith(v + " = ") for v in D) else t)
            L = self.empty(L)

    def empty(self, L):
        out = []
        for n in L:
            if n == "":
                continue
            if isinstance(n, Region):
                q = Region(n.k, n.at)
                q.L = self.empty(n.L)
                n = q
            elif isinstance(n, list):
                n = [n[0], self.empty(n[1]), None if n[2] is None else self.empty(n[2]), n[3]]
            out.append(n)
        return out

    # ---- variables the pieces read, try blocks
    def older(self, B):
        """lines: the store of a variable into a cell a handler reads, when the variable changes later without another store: the cell
        is a variable of its own (the start of a range that is destroyed again)"""
        C = rceh.caught(self.va) if self.x and on("try") else ()
        H = rceh.homes(self.va) if C else {}
        self.kept = {}
        P = [(i, self.cells[int(m.group(1), 16)], re.sub(r"^(?:\((?:s8|P)\))+", "", m.group(2)))
             for i, m in ((i, re.match(r"^(?:x\d+_)?FUN_ea([0-9a-f]{2})\((.*)\);$", x)) for i, x in enumerate(B)) if m]
        out = list(B)
        for c in sorted({c for _i, c, _e in P if c in C}):
            Q = [(i, e) for i, d, e in P if d == c]
            V = {e for _i, e in Q}
            v = min(V)
            S = [i for i, x in enumerate(B) if len(V) == 1 and re.match(r"^%s = " % re.escape(v), x)]
            z = c in H and bool(S) and re.match(r"^%s = %s*a%d;$" % (re.escape(v), CAST, c // 8 - 1), B[S[0]]) is not None
            S = S[1:] if z else S
            if len(V) == 1 and NAME.fullmatch(v) and all(any(i < j and not any(i < k < j for k in S) for j, _e in Q) for i in S):
                continue
            w = "v%d" % (600 + len(self.kept))
            self.kept[c] = w
            self.type[w] = self.type.get(v, "s8") if len(V) == 1 and NAME.fullmatch(v) else "s8"
            self.decl = self.decl + ["%s %s;" % (self.type[w], w)]
            for i, e in Q:
                out[i] = "%s = %s;" % (w, e if e == v and self.type[w] == self.type.get(v) else "(%s)%s" % (self.type[w], e))
        return out

    def homed(self, L):
        """a variable that is stored into the home of a parameter, which the function itself has filled in front of its prologue, is
        that parameter: `v = aK;` at the start and a name of its own came from the lifter"""
        H = rceh.homes(self.va) if self.x else {}
        V = {c: v for c, v in self.held.items() if c in H}
        if self.x and self.x["tries"]:                         # the loops of a try block step their parameters themselves
            for q in self.par:
                a = NAME.findall(q)[-1]
                m = [m for m in (re.match(r"^(v\d+) = %s*%s;$" % (CAST, a), n) for n in L if isinstance(n, str)) if m]
                if len(m) == 1 and 8 * int(a[1:]) + 8 not in V and len(re.findall(r"(?m)^%s = " % m[0].group(1), self.flat(L))) > 1:
                    V[8 * int(a[1:]) + 8] = [m[0].group(1)]
        for c, V in V.items():
            a = "a%d" % (c // 8 - 1)
            W = {v for v in V if v != a}
            if a not in self.type or len(W) != 1 or not re.fullmatch(r"v\d+", min(W)):
                continue
            v = W.pop()
            i = next((i for i, n in enumerate(L) if isinstance(n, str) and re.match(r"^%s = %s*%s;$" % (v, CAST, a), n)), None)
            if i is None or word(a, self.flat(L[:i] + L[i + 1:])) or v not in self.type:
                continue
            T = [d for d, E in self.held.items() if d != c and set(E) == {a}]
            for d in T:                                       # another cell keeps what the parameter was at the start
                self.kept[d] = "v%d" % (600 + len(self.kept))
                self.type[self.kept[d]] = self.type[v]
                self.decl = self.decl + ["%s %s;" % (self.type[v], self.kept[d])]
            L = L[:i] + ["%s = %s;" % (self.kept[d], a) for d in T] + self.each(L[i + 1:], lambda tx: re.sub(r"\b%s\b" % v, a, tx))
            self.type[a] = self.type[v]
            self.par = ["%s %s" % (self.type[v], a) if NAME.findall(q)[-1:] == [a] else q for q in self.par]
            self.decl = [d for d in self.decl if not re.search(r"\b%s;$" % v, d)]
            if c in self.held:
                self.held[c] = [a for _v in V]
                self.pins[c] = a
        return L

    def unused(self):
        """parameters nobody uses: such a parameter keeps its home, that of a parameter which lives in a register is given to the first
        variable that needs a cell.  A cell of the compiler above homes that stand empty, or below the frame, tells how many there are"""
        n = len(self.par)
        U = [c for c in sorted(set(self.held) | set(self.kept)) if not (c in rceh.homes(self.va) and c // 8 <= n)] if self.x and on("unused") else []
        if not U or n > 3 or [NAME.findall(q)[-1:] for q in self.par] != [["a%d" % i] for i in range(n)]:
            return
        U += [o for o, z in self.frame.values() if z <= 8]
        top = 40 if min(U) < 0 else max(U)
        E = [c for c in (8, 16, 24, 32) if c < top and c // 8 > n and c not in U and c not in rceh.taken(self.va)]
        for i in range(n, max(E) // 8 if E else 0):
            self.par = self.par + ["s8 a%d" % i]
            self.type["a%d" % i] = "s8"

    # ---- class parameters taken by value
    def given(self, L):
        """the function destroys its class parameters: such a state is entered before anything is called, its cell is the home of the
        parameter, which the function fills in front of its prologue, and the destructor stands behind it (called or expanded).
        The last parameter has the outermost state"""
        H, done = rceh.homes(self.va), False
        while True:
            i = next((i for i, n in enumerate(L) if isinstance(n, Region)), None)
            s = self.S[L[i].k] if i is not None else None
            v = "a%d" % (s.cell // 8 - 1) if s is not None and s.kind == "ptr" and s.cell != "g" and (s.cell in H or s.cell >= 40) and not s.add and (
                s.cell != 8 or self.own) else None
            if v is None or v not in self.type or "U_" in self.type[v] or rcdtor.calls(self.flat(L[:i]), {}):
                if not done:
                    raise Fail("no parameter of a class")
                return L
            why = None
            for B in self.variants(s, L[i:]):
                keep = dict(self.type), list(self.par), dict(self.swap)
                try:
                    L = self.attempt(self.givenone, L, i, s, v, B)
                    done = True
                    break
                except Fail as e:
                    self.type, self.par, self.swap = keep
                    why = why or e
            else:
                raise why

    def givenone(self, L, i, s, v, B):
        L = self.turned(L, v, B)
        r, after = L[i], L[i + 1:]
        body = L[:i] + self.ways(r.L, r.k, B, v, {}, self.flat(after), s)
        if self.falls(body):
            f = self.copy(B, s, after, v, {}, "")
            if f is None or f.put:
                raise Fail("copy of the destructor")
            self.void |= f.void
            after = f.rest
        if any(not isinstance(n, str) or not n.startswith("return") for n in after):
            raise Fail("code behind a parameter")
        self.swap[id(s)] = B
        c = self.klasse(v, s, "param", None)[0].split()[0]
        self.par = ["%s %s" % (c, v) if NAME.findall(q)[-1:] == [v] else q for q in self.par]
        return body + after

    def turned(self, L, v, B):
        """the statements with the object v itself in place of its address; its type gets a field for every place that is used"""
        tx = self.flat(L)
        if re.search(r"(?m)^%s = " % v, tx):
            raise Fail("the address of a parameter changes")
        F, q = {}, tx if B == "call" else tx + "\n" + re.sub(r"\ba0\b", v, rcdtor.text(B.flat))
        me = r"\*\((\w+)\*\)(?:\(s8\)%s\b(?! \+)|%s\b|\((?:\(s8\))?%s \+ (\d+)i64\))" % (v, v, v)
        for m in re.finditer(me, q):
            F.setdefault(int(m.group(2) or "0"), set()).add(m.group(1))
        at, body = 0, []
        for o in sorted(F):
            t = min(F[o])
            z = rcdtor.SIZE.get(t)
            if len(F[o]) == 1 and z and o >= at:
                if o > at:
                    body.append("char p%d[%d];" % (at, o - at))
                body.append("%s o%d;" % (t, o))
                at = o + z
            F[o] = t if len(F[o]) == 1 and z and at == o + z else None
        end = max([16] + [(o + 15) // 8 * 8 for o in F])
        if end > at:
            body.append("char p%d[%d];" % (at, end - at))
        self.head.append("struct U_%s { %s };" % (v, " ".join(body)))
        self.type[v] = "U_" + v

        def g(m):
            o = int(m.group(2) or "0")
            return "%s.o%d" % (v, o) if F[o] == m.group(1) else "*(%s*)((s8)&%s + %di64)" % (m.group(1), v, o) if o else "*(%s*)(s8)&%s" % (m.group(1), v)

        def f(t):
            return re.sub(r"\(s8\)%s\b(?!\.)|(?<!&)\b%s\b(?!\.)" % (v, v), "(s8)&" + v, re.sub(me, g, t))
        return self.each(L, f)

    def holder(self, c):
        """the variable whose value lies in the frame cell c when a piece runs"""
        if c in self.kept:
            return self.kept[c]
        V = set(self.held.get(c, []))
        a = "a%d" % (c // 8 - 1)
        if len(V) == 1 and NAME.fullmatch(min(V)):
            return min(V)
        if not V and c in rceh.homes(self.va) and a in self.type:
            return a
        v = next((v for v, (o, _z) in self.frame.items() if o == c), None)
        if not V and v is not None:
            return v
        raise Fail("value for a handler")

    def tried(self, r, t, later):
        """the statements of a try block with its handler: [try node, catch node]"""
        _lo, _hi, _ch, H = t
        if len(H) != 1 or H[0][0] != 64:
            raise Fail("handler of a type")
        L = self.ways_out(r.L, r.k)
        h = self.handler(H[0][3])
        return [["try {", self.write(L, "\n".join(h) + "\n" + later), None, "}"], ["catch (...) {", rcalt.parse(h), None, "}"]]

    def ways_out(self, L, k):
        """L without the marks that leave state k"""
        out = []
        for n in L:
            if isinstance(n, Out) and n.k == k:
                continue
            if isinstance(n, list):
                n = [n[0], self.ways_out(n[1], k), None if n[2] is None else self.ways_out(n[2], k), n[3]]
            elif isinstance(n, Region):
                q = Region(n.k, n.at)
                q.L = self.ways_out(n.L, k)
                n = q
            out.append(n)
        return out

    def bring(self, head, tag):
        """declarations of another text added to those of the function -> {name: new name}"""
        ren = {}
        for h in head:
            have = self.head + self.structs
            if not h.strip() or h.startswith(("typedef", "//", "template")) or h in have:
                continue
            if h.startswith("#include"):
                self.head.insert(0, h)
                continue
            m = re.search(r"\b((?:x\d+_)?((?:FUN|DAT)_[0-9a-f]+))\b", h) if h.startswith("extern") else re.match(r"^(?:struct|union) ((\w+))\b", h)
            if m and word(m.group(1), "\n".join(have)):
                ren[m.group(1)] = tag + m.group(2)
            for a, b in ren.items():
                h = re.sub(r"\b%s\b" % a, b, h)
            self.structs.append(h)
        return ren

    THROW = "FUN_142937684"

    def handler(self, va):
        """the statements of a catch piece: lifted like a function whose second argument is the frame of this one"""
        import rclow
        import rcobj
        import rcread
        a = hex(va)
        try:
            L0 = rclow.Lift(a, {})
            A = rclow.axes(L0)
            w = rcobj.split(rcobj.flat(rcread.made(a, {k: v[0] for k, v in A.items()}, A, L0, {})))
        except Exception as e:                                 # noqa: BLE001 - not liftable
            raise Fail("handler: %s" % str(e)[:40])
        if w is None or not w[4] or not re.match(r"^%s\(0, 0\);$" % self.THROW, w[4][-1]):
            raise Fail("handler that returns")
        self.n += 1
        ren = self.bring([h for h in w[0] if self.THROW not in h], "y%d_" % self.n)
        T = rceh.depth(self.va)
        f = NAME.findall(w[2][1])[-1] if len(w[2]) > 1 else "a1"
        tx = "\n".join(w[3] + w[4][:-1])
        for x, y in ren.items():
            tx = re.sub(r"\b%s\b" % x, y, tx)
        tx = re.sub(r"\bv(\d+)\b", lambda m: "v%d" % (700 + int(m.group(1))), re.sub(r"\ba0\b", "a98", re.sub(r"\b%s\b" % f, "a99", tx)))
        f = "a99"

        def cell(m):
            v = self.holder(int(m.group(2) or 0) - T)
            return "(%s)(s8)%s" % (m.group(1), v) if m.group(1) != "s8" else "(s8)" + v
        tx = re.sub(r"\*\((\w+)\*\)(?:\(\(s8\)%s \+ (\d+)i64\)|\(s8\)%s\b(?! \+))" % (f, f), cell, tx)
        if word("a99", tx) or word("a98", tx):
            raise Fail("frame of a handler")
        D = [x for x in tx.split("\n") if rcobj.DECL.match(x)]
        B = self.whiled(rcalt.parse([x for x in tx.split("\n") if x not in D]))
        B = rcalt.lines(B)
        D = [d for d in D if word(NAME.findall(d)[-1], "\n".join(B))]
        return D + B + ["throw;"]

    def whiled(self, L):
        """`if (c) { x = V; do { .. x .. } while (c); }` was `while (c) { .. V .. }`: the loop was turned over and the value taken out"""
        out = []
        for n in L:
            if isinstance(n, list) and n[0].startswith("if (") and not n[2] and n[1] and isinstance(n[1][-1], list) and n[1][-1][0] == "do {" and \
                    n[1][-1][3] == "} while (%s);" % n[0][4:-3] and all(isinstance(x, str) and re.match(r"^v\d+ = \(s8\)[av]\d+;$", x) for x in n[1][:-1]):
                b = n[1][-1][1]
                for x in n[1][:-1]:
                    v, e = x[:-1].split(" = ")
                    b = self.each(b, lambda tx, v=v, e=e: re.sub(r"\(s8\)%s\b|\b%s\b" % (v, v), e, tx))
                n = ["while (%s) {" % n[0][4:-3], b, None, "}"]
            out.append(n)
        return out
