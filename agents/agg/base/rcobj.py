"""rcobj: the reader's flat text written with the objects the compiler's exception tables name

The front end numbers a state for every object with a destructor (and for a new expression, whose memory is given back when
the constructor throws); the back end keeps the table "place in the code -> state" and a cleanup funclet per state.  The
lifter marks the places as calls of FUN_e001 + state (rclow.states), rceh reads what the funclets do.  Here the marks become
objects again:

  this      bases and members of a constructor / destructor: classes with (inline) constructors and destructors
  new       `new ((void*)p) C(args)`: the null test, the constructor (a call or an expanded body with its own bases and members)
  object    a local object: declaration with constructor, end of its scope for the destructor
  returned  an object returned by value (cleanup guarded by a flag): the function returns the class
  thunk     `sub rcx, N; jmp F`: a class whose second base sits at N

  raised(text, va) -> text        the flat text without marks where a form is not possible
  rcobj.py show ADDR..            flat text, raised text, rows
"""
import os
import re
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcalt  # noqa: E402
import rceh  # noqa: E402
import rclow  # noqa: E402
import rcscope  # noqa: E402
from rcdtor import Fail, Flag, Out, Region, on  # noqa: E402

MARK = re.compile(r"^(?:x\d+_)?FUN_(e[0-9a-f]{3})\(\);$")
PIN = re.compile(r"^(?:x\d+_)?FUN_ea([0-9a-f]{2})\((.*)\);$")
MARKS = re.compile(r'^(?:extern "C" void )?(?:x\d+_)?FUN_e[0-9a-f]{3}\(.*\);$')
SIG = re.compile(r'^extern "C" (.*?)\brt_fn\((.*)\)$')
DECL = re.compile(r"^(?:volatile )?[\w<>]+(?: \*)?\*? ?[va]\d+(?:\[\d+\])?;$|^struct \{.*\} v\d+;$")
NAME = re.compile(r"\b[av]\d+\b")


def split(text):
    """(lines in front of the signature, return type, [parameter], declarations, body lines) of a printed text"""
    L = text.split("\n")
    i = next((i for i, x in enumerate(L) if SIG.match(x)), None)
    if i is None or i + 1 >= len(L) or L[i + 1].strip() != "{":
        return None
    m = SIG.match(L[i])
    e = max(j for j, x in enumerate(L) if x.strip() == "}")
    B = [x.strip() for x in L[i + 2:e] if x.strip()]
    j = 0
    while j < len(B) and DECL.match(B[j]):
        j += 1
    par = [q.strip() for q in m.group(2).split(",")] if m.group(2).strip() not in ("", "void") else []
    return L[:i], m.group(1).strip(), par, B[:j], B[j:]


def arguments(tx):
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


def mark(n):
    m = MARK.match(n) if isinstance(n, str) else None
    return int(m.group(1), 16) - 0xe001 if m else None


def unmarked(L):
    """a tree without marks"""
    out = []
    for n in L:
        if isinstance(n, str):
            if mark(n) is None:
                out.append(n)
        else:
            out.append([n[0], unmarked(n[1]), None if n[2] is None else unmarked(n[2]), n[3]])
    return out


def text_of(L):
    return "\n".join(rcalt.lines(L))


class State:
    def __init__(self, to, act, depth):
        self.to, self.kind, self.cell, self.call, self.add, self.place, self.n = to, "none", None, None, 0, None, 0
        if not act:
            return
        k, off, cal, rows = rceh.funclet(act)
        T = [str(r).split(None, 1)[1] for r in rows]
        T = [t for t in T if not t.startswith(("push ", "pop ", "sub rsp", "add rsp", "mov rbp, rdx", "ret", "nop",
                                               "mov qword ptr [rsp + 0x10], rdx"))]
        self.kind = k
        if k in ("ptr", "member", "obj"):
            self.cell, self.call, self.add = off - depth, cal, rceh.added(rows)
            if k == "member":
                self.kind = "ptr"
            if not cal.startswith("0x"):
                self.kind = "body"
            return
        C = [int(m.group(2) or "0", 0) - depth if m.group(1) != "-" else -int(m.group(2), 0) - depth
             for m in (rceh.CELL.search(t) for t in T) if m]
        cal = T[-1].split()[-1] if T and T[-1].startswith(("call 0x", "jmp 0x")) else None
        if len(T) == 3 and T[0].startswith("mov rdx, qword") and T[1].startswith("mov rcx, qword") and cal and len(C) == 2:
            self.kind, self.place, self.cell, self.call = "delete", C[0], C[1], cal
        elif T and T[0].startswith("mov eax, dword") and "test eax, eax" in T and cal and len(C) >= 3 and T[-2].startswith("mov rcx, qword"):
            self.kind, self.cell, self.call = "returned", C[-1], cal
        elif T and cal and re.match(r"^lea rcx, \[rip [+-] 0x[0-9a-f]+\]$", T[0]) and (len(T) == 2 or len(T) == 3 and T[1].startswith("add rcx, ")):
            r = next(r for r in rows if "lea rcx" in str(r))  # a base or member of a global object
            m = re.search(r"\[rip ([+-]) (0x[0-9a-f]+)\]", T[0])
            self.kind, self.cell, self.call, self.add = "ptr", "g", cal, rceh.added(rows)
            self.glob = r.addr + 7 + int(m.group(2), 16) * (1 if m.group(1) == "+" else -1)


class Raise(rcscope.Scope):
    def __init__(self, va, x, w, own=False):
        self.own = own                                        # the object at a0 is a parameter, not the one the function belongs to
        self.head, self.ret, self.par, self.decl, B = w
        self.head = list(self.head)
        self.va, self.x = va, x
        self.S = [State(to, act, rceh.depth(va)) for to, act in x["states"]] if x else []
        self.structs, self.n = [], 0
        self.frame = {}
        for ln in self.head:
            if ln.startswith("// frame "):
                for m in re.finditer(r"(v\d+):(-?\d+):(\d+)", ln):
                    self.frame[m.group(1)] = (int(m.group(2)), int(m.group(3)))
        self.type = {}
        for q in self.par + [z[:-1] for z in self.decl]:
            m = re.match(r"^(.*?)\b([av]\d+)$", q)
            if m and "{" not in q:
                self.type[m.group(2)] = m.group(1).strip()
        self.pins, self.cells = {}, rceh.pins(va) if x else []
        self.env, self.held = None, {}
        self.tries = {t[0]: t for t in x["tries"]} if x else {}
        self.tree, _e = self.regions(rcscope.settle(rcalt.parse(self.older(B))), -1)
        if on("split"):
            self.tree = self.split(self.tree)
        if on("home"):
            self.tree = self.homed(self.tree)
        self.unused()
        self.sig, self.flag = None, None
        self.used, self.void, self.quiet = set(), False, False
        self.swap, self.halves = {}, {}
        for x in self.S if on("vol") else []:                 # the cleanup code reads it: that is why it lies in the frame
            for v, (o, _z) in self.frame.items():
                if x.kind == "obj" and x.cell == o and self.type.get(v, "").startswith("volatile "):
                    self.type[v] = self.type[v][9:]
        self.flag = "// result" in self.head

    # ---- marks -> regions
    def up(self, s):
        out = []
        while s != -1:
            out.append(s)
            s = self.S[s].to
        return out

    def regions(self, L, cur):
        """(the list with Region / Out nodes, the state behind it)"""
        out = []
        stack, inside = [out], []
        for n in L:
            s = mark(n)
            if s is None:
                m = PIN.match(n) if isinstance(n, str) else None
                if m:
                    c = self.cells[int(m.group(1), 16)]
                    self.pins[c] = m.group(2)
                    self.held.setdefault(c, []).append(re.sub(r"^(?:\((?:s8|P)\))+", "", m.group(2)))
                    continue
                if isinstance(n, str):
                    stack[-1].append(n)
                    continue
                a, _e = self.regions(n[1], cur)
                b = None if n[2] is None else self.regions(n[2], cur)[0]
                stack[-1].append([n[0], a, b, n[3]])
                continue
            if s == 0x800:
                stack[-1].append(Flag())
                continue
            if s >= len(self.S):
                raise Fail("state")
            P = self.up(s)
            while cur != -1 and cur not in P:
                if inside:
                    inside.pop()
                    stack.pop()
                else:
                    stack[-1].append(Out(cur))
                cur = self.S[cur].to
            for k in reversed(P):
                if k != cur and (cur == -1 or cur in self.up(k)):
                    r = Region(k)
                    r.at = self.pins.get(self.S[k].cell) if self.S[k].kind == "ptr" else None
                    stack[-1].append(r)
                    stack.append(r.L)
                    inside.append(k)
                    cur = k
        return out, cur

    # ---- helpers
    def names(self, L):
        return NAME.findall(self.flat(L))

    def flat(self, L):
        """text of a list, regions opened, for looking at names only"""
        out = []
        for n in L:
            if isinstance(n, str):
                out.append(n)
            elif isinstance(n, Region):
                out.append(self.flat(n.L))
            elif isinstance(n, (Out, Flag)):
                pass
            else:
                out.append(n[0])
                out.append(self.flat(n[1]))
                if n[2] is not None:
                    out.append(self.flat(n[2]))
                out.append(n[3])
        return "\n".join(out)

    def regs(self, L):
        for n in L:
            if isinstance(n, Region):
                yield n
                yield from self.regs(n.L)
            elif isinstance(n, list):
                yield from self.regs(n[1])
                yield from self.regs(n[2] or [])

    def this(self, tx, me, off):
        """the variable me written as this, for an object that lies `off` bytes behind it"""
        def f(m):
            n = int(m.group(1)) - off
            return "(s8)this + %di64" % n if n > 0 else "(s8)this - %di64" % -n if n else "(s8)this"
        tx = re.sub(r"\(s8\)%s \+ (\d+)i64" % me, f, tx)
        if re.search(r"&%s\b" % me, tx):
            raise Fail("address of the object's pointer")
        base = "((s8)this - %di64)" % off if off else "(s8)this"
        if self.type.get(me) == "P":
            tx = re.sub(r"\(s8\)%s\b" % me, base, tx)
            return re.sub(r"\b%s\b" % me, "((P)%s)" % base, tx)
        return re.sub(r"\b%s\b" % me, "(%s)" % base if off else base, tx)

    def body(self, L, me, off, later):
        """(parameters, arguments, text) of an inline function made of the statements L"""
        tx = self.flat(L)
        if re.search(r"\breturn\b|\bgoto\b|^L\d+:", tx, re.M) or self.loose(L):
            raise Fail("jump out of an expanded body")
        rest = self.flat(later) if not isinstance(later, str) else later
        V = [v for v in dict.fromkeys(NAME.findall(tx)) if v != me]
        par, args, loc = [], [], []
        for v in V:
            d = next((z for z in self.decl if re.search(r"\b%s(?:\[\d+\])?;$" % v, z)), None)
            t = self.type.get(v)
            wr = re.search(r"(?m)^(?:\w+ )?%s(?:\.\w+)* = |\(%s = " % (v, v), tx)
            here = not (rcscope.alive(v, rest) if on("alive") else re.search(r"\b%s\b" % v, rest))
            z = re.search(r"\b%s\b" % v, tx).start()          # its first place: a value read there comes from outside
            z = tx[tx.rfind("\n", 0, z) + 1:z + len(v) + 60]
            if d is not None and here and (re.match(r"^(?:\w+ )?%s(?:\.\w+)* = (?!.*\b%s\b)" % (v, v), z.split("\n")[0]) or
                                           "&" + v in z or t is None or "U_" in t or v in self.frame):
                loc.append(d)                                 # used here only
                continue
            if t is None:
                raise Fail("type of " + v)
            obj = "U_" in t or re.search(r"&%s\b" % v, tx)
            if wr and not obj and not here:
                raise Fail("value set in an expanded body")
            par.append("%s%s %s" % (t, "&" if obj else "", v))
            args.append(v)
        self.used |= set(loc)
        t = " ".join(loc + rcalt.lines(self.plain(L)))
        return par, args, self.this(t, me, off) if me else t

    def loose(self, L):
        """a break / continue that belongs to a loop outside of L"""
        for n in L:
            if isinstance(n, str) and n in ("break;", "continue;"):
                return True
            if isinstance(n, list) and n[0].startswith("if (") and (self.loose(n[1]) or self.loose(n[2] or [])):
                return True
        return False

    def plain(self, L):
        """a list without regions in it: the inner ones have to be written first"""
        out = []
        for n in L:
            if isinstance(n, Region):
                raise Fail("state inside")
            if isinstance(n, Out):
                raise Fail("way out inside")
            if isinstance(n, Flag):
                continue
            out.append([n[0], self.plain(n[1]), None if n[2] is None else self.plain(n[2]), n[3]] if isinstance(n, list) else n)
        return out

    def params(self, f):
        """parameter types of a declared function"""
        m = re.search(r'(?m)^extern "C" (?:__declspec\(dllimport\) )?[\w ]+?\b%s\((.*)\);$' % f, "\n".join(self.head))
        return None if m is None else arguments(m.group(1))

    def declare(self, f, args=1):
        if not re.search(r"\b%s\(" % f, "\n".join(self.head + self.structs)):
            m = re.search(r"FUN_([0-9a-f]+)$", f)
            self.structs.append('extern "C" %svoid %s(%s);' % ("__declspec(dllimport) " if m and rclow.iat(int(m.group(1), 16)) else "",
                                                              f, ", ".join(["s8"] * args)))

    def dtor(self, s):
        """body of a destructor that calls the function of the table"""
        f = "FUN_" + s.call[2:]
        P = self.params(f)
        if P is not None and len(P) != 1:                     # printed with another prototype: a name of its own
            f = "d%d_%s" % (len(self.structs), f)
        self.declare(f)
        return "%s((s8)this);" % f

    # ---- a constructor: bases and members in front of its own body
    def chain(self, L, cell):
        """([(state, statements in front of it)], statements of the body): the bases and members set up in the list L"""
        sub, pre = [], []
        while True:
            i = next((i for i, n in enumerate(L) if isinstance(n, Region) and self.S[n.k].kind == "ptr" and self.S[n.k].cell == cell), None)
            if i is None:
                return sub, pre + L
            sub.append((L[i].k, pre + L[:i]))
            pre, L = [], L[i].L + L[i + 1:]

    STORE = re.compile(r"^(\*\(\w+\*\)(?:\(s8\)(\w+)|\(\(s8\)(\w+) \+ (\d+)i64\))) = (.*);$")

    def hidden(self, L, me):
        """where a state without calls began or ended (the tables do not keep it): the optimizer neither forwards a stored
        value nor drops a dead store across a change of state, so a reload or a second store shows that there was one"""
        at = {}
        for i, n in enumerate(L):
            m = self.STORE.match(n) if isinstance(n, str) else None
            if m is None or (m.group(2) or m.group(3)) != me:
                at = {}
                continue
            low = [at[x] for x in at if x == m.group(1) or x in m.group(5)]
            if low:
                return max(low) + 1
            at[m.group(1)] = i
        return None

    def outside(self, L, me, lo, hi):
        """how many leading statements belong to the object around: up to the last one that touches it outside [lo, hi)"""
        k = 0
        for i, n in enumerate(L):
            tx = self.flat([n])
            for m in re.finditer(r"\(s8\)%s\b(?: \+ (\d+)i64)?" % me, tx):
                q = int(m.group(1) or 0)
                if q < lo or hi is not None and q >= hi:
                    k = i + 1
        return k

    def helper(self, L, me, after):
        """statements between two bases as the constructor of a member of one byte -> (class, arguments)"""
        p, a, tx = self.body(L, None, 0, after)
        self.n += 1
        c = "E%d" % self.n
        self.structs.append("struct %s { char b; __forceinline %s(%s) { %s } };" % (c, c, ", ".join(p), tx))
        return c, ["(%s)(s8)this" % self.type[me] if v == me else v for v in a], p, a

    def ctor(self, seg, me, off, after, s, z):
        """class of a base or member: constructor from the statements in front of its state, destructor of the table"""
        h = self.hidden(seg, me)
        self.n += 1
        c = "S%d_D%s" % (self.n, s.call[2:])
        if h is None:
            p, a, tx = self.body(seg, me, off, after)
            self.structs.append("struct %s { char b[%d]; __forceinline %s(%s) { %s } __forceinline ~%s() { %s } };" % (
                c, z, c, ", ".join(p), tx, c, self.dtor(s)))
            return c, p, a
        p, a, tx = self.body(seg[:h], me, off, [])
        d = self.dtor(s)
        self.structs.append("struct V%s { char b[1]; __forceinline V%s(%s) { %s } __forceinline ~V%s() { %s } };" % (
            c, c, ", ".join(p), tx, c, d))
        q, b, ty = self.body(seg[h:], me, off, after)
        P, A = list(p), list(a)
        for x, v in zip(q, b):
            if v not in A:
                A.append(v)
                P.append(x)
        self.structs.append("struct %s { V%s v; char b[%d]; __forceinline %s(%s) : v(%s) { %s } __forceinline ~%s() { %s } };" % (
            c, c, max(1, z - 1), c, ", ".join(P), ", ".join(a), ty, c, d))
        return c, P, A

    def klass(self, name, L, me, cell, later, size=8):
        """a class whose constructor consists of the statements L (me = its address) -> (members and constructor, arguments)"""
        sub, own = self.chain(list(L), cell)
        sub = [(self.S[k], self.write(seg)) for k, seg in sub]
        h = self.hidden(own, me)
        m = self.STORE.match(own[0]) if h else None
        if m and sub and int(m.group(4) or 0) > sub[-1][0].add:
            q = State(-1, 0, 0)                               # one more member, whose state the tables do not keep
            q.kind, q.call, q.add = "ptr", sub[-1][0].call, int(m.group(4) or 0)
            sub.append((q, own[:h]))
            own = own[h:]
        M, at, init, A, par = [], 0, [], [], []
        E = [0] + [self.outside(seg, me, s.add, sub[j + 2][0].add if j + 2 < len(sub) else None)
                   for j, (s, seg) in enumerate(sub[1:])]
        for j, (s, seg) in enumerate(sub):
            z = sub[j + 1][0].add - s.add if j + 1 < len(sub) else 8
            if s.add < at or z <= 0:
                raise Fail("bases out of order")
            after = "\n".join([self.flat(x) for _k, x in sub[j + 1:]] + [self.flat(own), self.flat(later) if not isinstance(later, str) else later])
            if E[j]:
                c, w, p, a = self.helper(seg[:E[j]], me, "\n".join([self.flat(seg[E[j]:]), after]))
                M.append("%s e%d;" % (c, j))
                init.append("e%d(%s)" % (j, ", ".join(w)))
                for q, v in zip(p, a):
                    if v not in A and v != me:
                        A.append(v)
                        par.append(q)
                at += 1
                seg = seg[E[j]:]
            if j + 1 < len(sub) and E[j + 1]:
                z -= 1                                        # room for the helper of the next one
                if not z:
                    raise Fail("no room between two bases")
            c, p, a = self.ctor(seg, me, s.add, after, s, z)
            if s.add > at:
                M.append("char p%d[%d];" % (j, s.add - at))
            M.append("%s m%d;" % (c, j))
            at = s.add + z
            init.append("m%d(%s)" % (j, ", ".join(a)))
            for q, v in zip(p, a):
                if v not in A:
                    A.append(v)
                    par.append(q)
        if not sub:
            M.append("char b[%d];" % size)
        return M, init, par, A, own

    # ---- the forms
    def write(self, L, later=""):
        """the list with its regions written as objects; later: text of what runs behind it"""
        L = list(L)
        i = 0
        while i < len(L):
            n = L[i]
            if isinstance(n, list):
                z = self.flat(L[i + 1:]) + "\n" + later
                if not n[0].startswith("if ("):
                    z = self.flat([n]) + "\n" + z
                L[i] = [n[0], self.write(n[1], z), None if n[2] is None else self.write(n[2], z), n[3]]
            elif isinstance(n, Region):
                s = self.S[n.k]
                if s.kind == "none":
                    if n.k in self.tries and on("try"):
                        L[i:i + 1] = self.tried(n, self.tries[n.k], self.flat(L[i + 1:]) + "\n" + later)
                        i += 2
                        continue
                    L[i:i + 1] = n.L
                    continue
                if s.kind == "delete" or s.kind == "ptr" and s.cell <= 0 and self.isnew(n):
                    if on("vnew") and i and self.voidnew(L, i):
                        i -= 1
                        n = L[i]
                    elif on("vnew") and i and self.prenull(L, i, later):
                        i -= 1
                        n = L[i]
                    L[i:] = self.new(n, L[i + 1:], later)
                    continue
                if s.kind == "ptr":                           # a destructor or constructor expanded here
                    n.at = n.at or self.aimed(L, i, s)
                    if on("pinobj") and re.match(r"^(?:\((?:s8|P)\))*&v\d+$", n.at or ""):
                        return self.pinned(L, i, later)
                    p = self.pointer(L, i)
                    if on("built") and not self.dying(L, i, p):
                        i, L = self.implicit(L, i, p, s.cell, later)
                        continue
                    L = self.explicit(L, i, p, s.cell)
                    i = 0
                    continue
                if s.kind == "obj":
                    if on("part") and self.part(L, i):
                        continue
                    try:
                        if n.k in self.halves:
                            raise Fail("parts of an object")
                        i0, R = self.attempt(self.object, L, i)
                    except Fail as e:
                        if not on("dtor") or str(e) == "object without a name":
                            raise
                        i0, R = self.attempt(self.local, L, i, later)
                    L[i0:] = R
                    i = i0
                    continue
                raise Fail("form " + s.kind)
            i += 1
        return L

    COND = re.compile(r"^if \((?:\(s8\))?([av]\d+) != 0i64\) \{$")

    def isnew(self, r):
        return any(isinstance(n, list) and self.COND.match(n[0]) for n in r.L[:1])

    def expr(self, L):
        """statements as one comma expression (what an argument computes before the call)"""
        out = []
        for n in L:
            if isinstance(n, str):
                if not n.endswith(";") or re.match(r"^(?:return|goto|break|continue|L\d+:)", n):
                    raise Fail("statement in an argument")
                out.append(n[:-1])
            elif isinstance(n, list) and n[0].startswith("if (") and n[0].endswith(") {"):
                out.append("(%s ? (%s) : (%s))" % (n[0][3:-2], self.expr(n[1]), self.expr(n[2]) if n[2] else "0"))
            elif not isinstance(n, (Out, Flag)):
                raise Fail("block in an argument")
        return ", ".join(out + ["0"])

    CALL = re.compile(r"^(?:(return )|([av]\d+) = )?(?:\(\w+\))?((?:x\d+_)?FUN_[0-9a-f]+)\((.*)\);$")

    def new(self, r, after, later=""):
        """`new ((void*)p) C(args)` for a region that consists of the null test and the constructor; -> the list from there on"""
        s = self.S[r.k]
        R = [n for n in r.L if not (isinstance(n, Region) and self.S[n.k].kind == "none" and not n.L)]
        t = next((j for j, n in enumerate(R) if isinstance(n, list) and self.COND.match(n[0])), None)
        behind = self.flat(after) + "\n" + later
        fixed = None
        if t is None and on("place"):                         # `new (&global) C`: the place is a constant
            q = next((self.CALL.match(n) for n in R if isinstance(n, str) and self.CALL.match(n)), None)
            a = arguments(q.group(4))[0] if q and q.group(4) else ""
            if re.match(r"^\(s8\)&?DAT_[0-9a-f]+$", a):
                fixed, self.type["v91"] = a, "s8"
                R = [n.replace(a, "(s8)v91") if isinstance(n, str) else n for n in R]
        if t is None:                                         # the pointer is known not to be null: the test was folded
            q = next((q for q in (self.CALL.match(n) or self.STORE.match(n) for n in R if isinstance(n, str)) if q), None)
            if q is None:
                raise Fail("new without a test")
            p = re.sub(r"^\((?:s8|P)\)", "", arguments(q.group(4))[0]) if q.re is self.CALL and q.group(4) else q.group(2) or q.group(3)
            pre, T, E, tail = [], R, None, after
            if not p or not NAME.fullmatch(p):
                raise Fail("new without a test")
        else:
            p = self.COND.match(R[t][0]).group(1)
            pre, T, E, tail = R[:t], list(R[t][1]), R[t][2], R[t + 1:] + after
        res, val = None, None                                 # how the value is used: None, variable, "return"
        if T and isinstance(T[-1], str) and T[-1].startswith("return ") and isinstance(T[-2] if len(T) > 1 else None, Out):
            z = tail[0] if tail and E is None else E[-1] if E else None
            if E is not None and len(E) > 2 or z is None or not re.match(r"^return (?:\(\w+\))?0\w*;$", str(z)):
                raise Fail("returns behind new")
            val = T[-1][7:-1]
            T = T[:-2]
            tail = tail[1:] if E is None else tail
            res = "return"
        else:
            T = [n for n in T if not isinstance(n, Out)]
            if E is not None:
                E = [n for n in E if not isinstance(n, Out)]
                q = re.match(r"^([av]\d+) = (?:\(P\))?0i64;$", E[0]) if len(E) == 1 and isinstance(E[0], str) else None
                if q is None:
                    raise Fail("other way of new")
                res = q.group(1)
                if res != p:
                    q = re.match(r"^%s = (.*);$" % res, T[-1]) if T and isinstance(T[-1], str) else None
                    if q is None:
                        raise Fail("value of new")
                    val = q.group(1)
                    if re.match(r"^(?:\(\w+\))?(?:x\d+_)?FUN_[0-9a-f]+\(", val):
                        T[-1] = val + ";"
                        val = None
                    else:
                        T = T[:-1]
        if val is not None:
            v = re.sub(r"^\((?:s8|P)\)", "", val)
            if v != p:                                        # the value of the constructor's call in a variable
                q = re.match(r"^%s = (.*);$" % re.escape(v), T[-1]) if T and isinstance(T[-1], str) else None
                if q is None:
                    raise Fail("value of new")
                T[-1] = q.group(1) + ";"
        dele = self.delete(s)
        self.n += 1
        c = "C%d_X%s" % (self.n, s.call[2:])
        q = self.CALL.match(T[-1]) if T and isinstance(T[-1], str) else None
        if q and (q.group(1) or q.group(2) and q.group(2) in self.names(tail) + NAME.findall(later)):
            q = None
        A = arguments(q.group(4)) if q else []
        P = self.params(q.group(3)) if q else None
        if q and A and re.sub(r"^\((?:s8|P)\)", "", A[0]) == p and P is not None and len(P) == len(A) and p not in self.names(T[:-1]) \
                and (len(T) == 1 or len(A) > 1):
            c = "%s_%s" % (c, q.group(3))
            self.structs.append("struct %s { char b[8]; %s(%s); %s };" % (c, c, ", ".join(P[1:]), dele))
            args = A[1:]
            if len(T) > 1:                                    # what the arguments compute: the last one is evaluated first
                args[-1] = "(%s, %s)" % (self.expr(T[:-1])[:-3], args[-1])
        else:
            behind = self.flat(tail) + "\n" + later
            M, init, par, args, own = self.klass(c, T, p, s.cell, behind)
            own = self.write(own, behind)
            bp, ba, tx = self.body(own, p, 0, behind)
            for x, v in zip(bp, ba):
                if v not in args:
                    args.append(v)
                    par.append(x)
            self.structs.append("struct %s { %s __forceinline %s(%s)%s { %s } %s };" % (
                c, " ".join(M), c, ", ".join(par), " : " + ", ".join(init) if init else "", tx, dele))
        e = "new ((void*)%s) %s(%s)" % (p, c, ", ".join(args))
        if fixed:                                             # a variable that holds the constant: the cleanup code has two cells
            pre = pre + ["s8 v91 = %s;" % fixed]
        if res is None:
            return pre + [e + ";"] + tail
        t = self.ret if res == "return" else self.type.get(res)
        return pre + ["%s(%s)%s;" % ("return " if res == "return" else res + " = ", t, e)] + tail

    def delete(self, s):
        f = "FUN_" + s.call[2:]
        n = 2 if s.kind == "delete" else 1
        P = self.params(f)
        if P is not None and len(P) != n:
            f = "d%d_%s" % (len(self.structs), f)
        self.declare(f, n)
        return ("static __forceinline void* operator new(size_t, void* q) { return q; } "
                "static __forceinline void operator delete(void* p, void* q) { %s(%s); }" % (f, "(s8)p, (s8)q" if n == 2 else "(s8)p"))

    def object(self, L, i):
        """a local object: (index of its first statement, the list from there on)"""
        r = L[i]
        s = self.S[r.k]
        v = next((v for v, (o, z) in self.frame.items() if o <= s.cell < o + z), None)
        if v is None or self.frame[v][0] != s.cell or "{" in (self.type.get(v) or "{"):
            raise Fail("object without a name")
        D = "FUN_" + s.call[2:]
        dt = re.compile(r"^(?:\w+_)?%s\(\(s8\)&%s\);$" % (D, v))
        body = self.leave(r.L, r.k, dt)
        after = L[i + 1:]
        if after and isinstance(after[0], str) and dt.match(after[0]):
            after = after[1:]
        elif after or self.falls(body):
            raise Fail("end of an object")
        t = self.type[v]
        self.n += 1
        # the constructor: the call in front, or the stores into the object there
        b, args, ctor = i, [], ""
        c = "O%d_D%s" % (self.n, s.call[2:])
        q = re.match(r"^(?:([av]\d+) = (?:\(\w+\))?)?((?:x\d+_)?FUN_[0-9a-f]+)\((.*)\);$", L[i - 1]) if i and isinstance(L[i - 1], str) else None
        A = arguments(q.group(3)) if q else []
        if q and A and A[0] == "(s8)&%s" % v and not q.group(1):
            P = self.params(q.group(2))
            if P is None or len(P) != len(A):
                raise Fail("constructor's prototype")
            c = "%s_%s" % (c, q.group(2))
            ctor = "%s(%s);" % (c, ", ".join(P[1:]))
            args, b = A[1:], i - 1
        else:
            while b and isinstance(L[b - 1], str) and re.match(r"^%s(?:\.\w+)* = " % v, L[b - 1]):
                b -= 1
            seg = L[b:i]
            tx = "\n".join(seg)
            V = [x for x in dict.fromkeys(NAME.findall(tx)) if x != v]
            if any(self.type.get(x) is None or "U_" in self.type[x] for x in V):
                raise Fail("constructor of an object")
            args = V
            ctor = "__forceinline %s(%s) { %s }" % (c, ", ".join("%s %s" % (self.type[x], x) for x in V), " ".join(self.member(x, v) for x in seg))
        fld = "" if "U_" in t else "%s o0;" % t
        if not fld and re.search(r"(?m)^union %s |^union \w*%s\b" % (t, v), "\n".join(self.head)):
            raise Fail("object in a union")
        self.structs.append("struct %s%s { %s %s __forceinline ~%s() { %s } };" % (c, "" if fld else " : " + t, fld, ctor, c, self.dtor(s)))
        body = [self.field(x, v) if isinstance(x, str) else x for x in body] if fld else body
        if any(re.search(r"\b%s\b" % v, self.flat([x])) for x in L[:b] + after):
            raise Fail("object used outside of its scope")
        self.used |= {z for z in self.decl if re.search(r"\b%s(?:\[\d+\])?;$" % v, z)}
        return b, [["{", ["%s %s%s;" % (c, v, "(%s)" % ", ".join(args) if args else "")] + self.write(body), None, "}"]] + after

    @staticmethod
    def member(ln, v):
        return re.sub(r"\b%s\.(\w)" % v, r"this->\1", re.sub(r"^%s = " % v, "o0 = ", ln))

    def field(self, ln, v):
        return re.sub(r"(?<!&)\b%s\b(?!\.)" % v, v + ".o0", ln)

    def leave(self, L, k, dt):
        """ways out of the object's scope: the compiler writes the destructor's call there itself"""
        out = []
        i = 0
        while i < len(L):
            n = L[i]
            if isinstance(n, Out) and n.k == k:
                if i + 1 >= len(L) or not isinstance(L[i + 1], str) or not dt.match(L[i + 1]):
                    raise Fail("way out without the destructor")
                i += 2
                continue
            if isinstance(n, list):
                n = [n[0], self.leave(n[1], k, dt), None if n[2] is None else self.leave(n[2], k, dt), n[3]]
            elif isinstance(n, Region):
                q = Region(n.k, n.at)
                q.L = self.leave(n.L, k, dt)
                n = q
            out.append(n)
            i += 1
        return out

    def falls(self, L):
        if not L:
            return True
        n = L[-1]
        if isinstance(n, str):
            return not n.startswith(("return", "goto ", "break;", "continue;"))
        if isinstance(n, Region):
            return self.falls(n.L)
        if isinstance(n, (Out, Flag)):
            return True
        return n[2] is None or self.falls(n[1]) or self.falls(n[2])

    # ---- the function itself
    def whole(self):
        if on("param") and self.S:
            keep = dict(self.type), list(self.par), dict(self.swap)
            try:
                self.tree = self.attempt(self.given, self.tree)
            except Fail:
                self.type, self.par, self.swap = keep
        L = self.tree
        if any(s.cell == "g" for s in self.S) and on("glob"):
            return self.globe(L)
        R = [n for n in L if isinstance(n, Region)]
        old = any(self.S[r.k].kind == "returned" and self.S[r.k].cell == 8 for r in self.regs(L))
        if on("result") and any(self.S[r.k].kind == "returned" for r in self.regs(L)):
            try:
                return self.attempt(self.result, L)
            except Fail as e:
                if not old:
                    raise
                why = str(e)
            try:
                return self.attempt(self.returned, L)
            except Fail:
                raise Fail(why)
        if old or self.flag:
            return self.returned(L)
        if len(R) == 1 and self.S[R[0].k].kind == "ptr" and self.S[R[0].k].cell == 8 and self.par and \
                re.sub(r"^(?:\((?:s8|P)\))+", "", R[0].at or "a0") == "a0":
            return self.method(L)
        return self.write(L)

    def nest(self, r, Q, var, cell):
        """the regions of a destructor: ([(state, code behind it, does it begin with the destructor's call)], innermost code)"""
        N, pre = [], []
        x = r
        while True:
            s = self.S[x.k]
            a = r"\(s8\)%s" % var + (r" \+ %di64" % s.add if s.add else "")
            d = re.compile(r"^(?:return )?(?:\(\w+\))?(?:x\d+_)?FUN_%s\(%s\);$" % (s.call[2:], a))
            N.append((x.k, Q, bool(Q) and isinstance(Q[0], str) and bool(d.match(Q[0]))))
            j = next((j for j, n in enumerate(x.L) if isinstance(n, Region) and self.S[n.k].kind == "ptr" and self.S[n.k].cell == cell), None)
            if j is None:
                return N, pre + x.L
            pre, Q, x = pre + x.L[:j], x.L[j + 1:], x.L[j]

    def method(self, L):
        """constructor or destructor: bases and members of the class at a0"""
        i = next(i for i, n in enumerate(L) if isinstance(n, Region))
        N, own = self.nest(L[i], L[i + 1:], "a0", 8)
        K = [q for q in N[0][1] if not (isinstance(q, str) and re.match(r"^return(?: (?:\(\w+\))?a0)?;$", q))]
        if K and not any(h for _k, _q, h in N) and N[0][1][-1:] in (["return (s8)a0;"], ["return a0;"]) and \
                not re.search(r"^if \(\((?:\(\w+\))?a1 & 1", self.flat(K), re.M):
            return self.inner(L, i, K)
        if K and (len(self.par) > 1 or N[0][2] and len(K) > 1 or any(isinstance(q, str) and q.startswith("return ") for q in N[0][1]) and
                  not (N[0][2] and len(K) == 1)):
            return self.explicit(L, i, "a0", 8)
        if K or any(h for _k, _q, h in N):
            return self.destructor(N, L[:i] + own)
        if L and isinstance(L[-1], str) and re.match(r"^return(?: \(s8\)a0| a0)?;$", L[-1]):
            L = L[:-1]
        M, init, par, args, own = self.klass("rt_fn", L, "a0", 8, "")
        for x, v in zip(par, args):
            if v not in [NAME.findall(q)[-1] for q in self.par[1:]]:
                raise Fail("a local in front of the bases")
        own = self.write(own)
        self.structs.append("struct rt_fn { %s rt_fn(%s); };" % (" ".join(M), ", ".join(self.par[1:])))
        self.sig = "rt_fn::rt_fn(%s)%s" % (", ".join(self.par[1:]), " : " + ", ".join(init) if init else "")
        return [self.me(n) for n in own]

    def inner(self, L, i, K):
        """a constructor whose state ends early: that of a base with a constructor of its own, expanded here; the state of
        the finished base covers only code that cannot throw, and the tables do not keep it"""
        self.n += 1
        c = "B%d" % self.n
        M, init, par, args, own = self.klass(c, L[:i + 1], "a0", 8, K)
        bp, ba, tx = self.body(self.write(own), "a0", 0, K)
        for x, v in zip(bp, ba):
            if v not in args:
                args.append(v)
                par.append(x)
        for v in args:
            if v not in [NAME.findall(q)[-1] for q in self.par[1:]]:
                raise Fail("a local in front of the bases")
        self.structs.append("struct %s { %s __forceinline %s(%s)%s { %s } };" % (
            c, " ".join(M), c, ", ".join(par), " : " + ", ".join(init) if init else "", tx))
        self.structs.append("struct rt_fn { %s m0; rt_fn(%s); };" % (c, ", ".join(self.par[1:])))
        self.sig = "rt_fn::rt_fn(%s) : m0(%s)" % (", ".join(self.par[1:]), ", ".join(args))
        return [self.me(n) for n in self.write(K)]

    def pointer(self, L, i):
        """the variable whose object the cleanup of the region L[i] destroys"""
        s = self.S[L[i].k]
        if L[i].at:
            return self.based(L, i)
        v = next((v for v, (o, z) in self.frame.items() if o == s.cell), None)
        if v is not None:                                     # a copy kept for the cleanup alone
            for j in range(i - 1, -1, -1):
                m = re.match(r"^%s = (?:\((?:s8|P)\))?([av]\d+);$" % v, L[j]) if isinstance(L[j], str) else None
                if m:
                    del L[j]
                    L.insert(j, "")
                    self.used |= {z for z in self.decl if re.search(r"\b%s;$" % v, z)}
                    return m.group(1)
        if s.cell in (8, 16, 24, 32) and "a%d" % (s.cell // 8 - 1) in self.type:
            return "a%d" % (s.cell // 8 - 1)
        m = self.CALL.match(L[i + 1]) if i + 1 < len(L) and isinstance(L[i + 1], str) else None
        q = re.match(r"^\((?:s8|P)\)([av]\d+)\b", arguments(m.group(4))[0]) if m and m.group(4) else None
        if q is None:
            raise Fail("pointer of a destructor")
        return q.group(1)

    def explicit(self, L, i, var, cell):
        """a destructor expanded in another function: `((T*)p)->~T();` (deleting destructors)"""
        N, own = self.nest(L[i], L[i + 1:], var, cell)
        rest = N[0][1]
        if N[0][2]:                                           # behind the destructor's call: the caller's code
            N[0] = (N[0][0], rest[:1], True)
            rest = rest[1:]
        else:
            z = self.spot(rest, var, self.S[N[0][0]]) if on("built") else None
            for n in [z] if z else range(1, len(rest) + 1):
                try:
                    p, _a, _t = self.body(self.write(self.again(rest[:n], var)), var, self.S[N[0][0]].add, rest[n:])
                except Fail:
                    continue
                if not p:
                    N[0] = (N[0][0], rest[:n], False)
                    rest = rest[n:]
                    break
            else:
                raise Fail("destructor in the main path")
        M = self.bases(N, var)
        p, _a, tx = self.body(self.write(own), var, 0, rest)
        if p:
            raise Fail("value for a destructor")
        self.n += 1
        c = "T%d" % self.n
        self.structs.append("struct %s { %s __forceinline ~%s() { %s } };" % (c, " ".join(M), c, tx))
        return self.write(L[:i]) + ["((%s*)%s)->~%s();" % (c, var, c)] + self.write(rest)

    def me(self, n):
        if isinstance(n, str):
            return self.this(n, "a0", 0)
        if isinstance(n, list):
            return [self.this(n[0], "a0", 0), [self.me(x) for x in n[1]], None if n[2] is None else [self.me(x) for x in n[2]],
                    self.this(n[3], "a0", 0)]
        raise Fail("state inside")

    def bases(self, N, var):
        """the bases and members a destructor destroys"""
        M, at = [], 0
        K = [(self.S[k], Q, hit) for k, Q, hit in N]
        for j, (s, Q, hit) in enumerate(K):
            z = K[j + 1][0].add - s.add if j + 1 < len(K) else 8
            if s.add < at or z <= 0:
                raise Fail("bases out of order")
            if hit:
                if [q for q in Q[1:] if q != "return;"]:
                    raise Fail("code behind a destructor")
                d = self.dtor(s)
            else:
                Q = [q for q in Q if q != "return;"]
                p, a, d = self.body(self.write(self.again(Q, var)), var, s.add, "")
                if p:
                    raise Fail("value for a destructor")
            self.n += 1
            c = "S%d_FUN_%s" % (self.n, s.call[2:])
            self.structs.append("struct %s { char b[%d]; __forceinline ~%s() { %s } };" % (c, z, c, d))
            if s.add > at:
                M.append("char p%d[%d];" % (j, s.add - at))
            M.append("%s m%d;" % (c, j))
            at = s.add + z
        return M

    def destructor(self, N, own):
        M = self.bases(N, "a0")
        while own and own[-1] == "return;":
            own.pop()
        self.structs.append("struct rt_fn { %s ~rt_fn(); };" % " ".join(M))
        self.sig = "rt_fn::~rt_fn()"
        return [self.me(n) for n in self.write(own)]

    def returned(self, L):
        """an object returned by value: a0 (a1 for a member function) is the place the caller gives for it.  The cleanup code,
        or the flag kept for it (set to 0 at the start and never read), shows that the class has a destructor"""
        i = next((i for i, n in enumerate(L) if isinstance(n, Region) and self.S[n.k].kind == "returned"), None)
        s = None
        if i is not None:
            s = self.S[L[i].k]
            L = L[:i] + L[i].L + L[i + 1:]
        else:
            i = len(L) - 1
        m = re.match(r"^return (?:\(s8\))?a([01]);$", str(L[-1])) if L else None
        if not m or "return" in self.flat(L[:-1]) or int(m.group(1)) >= len(self.par):
            raise Fail("other returns")
        K = int(m.group(1))
        v = "a%d" % K
        q = re.match(r"^((?:x\d+_)?FUN_[0-9a-f]+)\((.*)\);$", L[i - 1]) if i and isinstance(L[i - 1], str) else None
        A = arguments(q.group(2)) if q else []
        self.n += 1
        c = "R%d" % self.n + ("_D" + s.call[2:] if s is not None else "")
        d = self.dtor(s) if s is not None else None
        if q and A and A[0] in ("(s8)" + v, v):
            P = self.params(q.group(1))
            if P is None or len(P) != len(A):
                raise Fail("constructor's prototype")
            c, args, b = "%s_%s" % (c, q.group(1)), A[1:], i - 1
            ctor = "%s(%s);" % (c, ", ".join(P[1:]))
        else:
            b = i
            while b and isinstance(L[b - 1], str) and re.match(
                    r"^\*\(\w+\*\)(?:\(s8\)%s|\(\(s8\)%s \+ \d+i64\)) = |^(?:x\d+_)?FUN_[0-9a-f]+\(\(s8\)%s[,) ]" % (v, v, v), L[b - 1]):
                b -= 1
            if b == i:
                raise Fail("constructor of the result")
            p, args, tx = self.body(L[b:i], v, 0, L[:b] + L[i:-1])
            ctor = "__forceinline %s(%s) { %s }" % (c, ", ".join(p), tx)
        self.structs.append("struct %s { char b[16]; %s %s };" % (c, ctor, "__forceinline ~%s() { %s }" % (c, d) if d else "~%s();" % c))
        rest = L[i:-1]
        if re.search(r"\b%s\b" % v, self.flat(L[:b])):
            raise Fail("result used before its constructor")
        par = [x for j, x in enumerate(self.par) if j != K]
        out = self.write(L[:b])
        if not rest:
            out.append("return %s(%s);" % (c, ", ".join(args)))
        else:
            rest = [re.sub(r"\(s8\)%s\b|\b%s\b" % (v, v), "(s8)&r0", x) for x in rcalt.lines(self.plain(self.write(rest)))]
            out += ["%s r0%s;" % (c, "(%s)" % ", ".join(args) if args else "")] + rcalt.parse(rest) + ["return r0;"]
        if K:
            self.structs.append("struct T_ { %s rt_fn(%s); };" % (c, ", ".join(par[1:])))
            self.sig = "%s T_::rt_fn(%s)" % (c, ", ".join(par[1:]))
            return [self.me(n) for n in out]
        self.sig = "%s rt_fn(%s)" % (c, ", ".join(par))
        return out

    def text(self):
        L = self.plain(self.whole())
        if on("nested"):
            L = self.nested(L)
        if self.void and self.sig is None:
            L, self.ret = rcscope.rcdtor.voided(L), "void"
        B = rcalt.lines(L)
        if any(MARK.match(x) for x in B):
            raise Fail("mark left")
        tx = "\n".join(B)
        D = [d for d in self.decl if d not in self.used or re.search(r"\b%s\b" % NAME.findall(d)[-1], tx) and
             not re.search(r"(?m)(?:^|[ ;{(])[\w<>]+ %s(?:;| = |\()" % NAME.findall(d)[-1], tx)]
        for d in self.decl:                                   # declared in an inner block: is that the first place it stands at?
            v = NAME.findall(d)[-1]
            m = re.search(r"\b%s\b" % v, tx) if d not in D else None
            if m and not re.search(r"(?:^|[ ;{(\n])[\w<>&*]+ $", tx[max(0, m.start() - 60):m.start()]):
                raise Fail("object used outside of its scope")
        head = [h for h in self.head if not MARKS.match(h)]
        sig = self.sig or 'extern "C" %s rt_fn(%s)' % (self.ret, ", ".join(self.par))
        return "\n".join(head + self.structs + [sig, "{"] + ["    " + x for x in D + B] + ["}"]) + "\n"


def flat(text):
    """the text without marks"""
    out = []
    for x in text.split("\n"):
        if MARKS.match(x.strip()):
            continue
        x = re.sub(r"\((?:x\d+_)?FUN_e[0-9a-f]{3}\((?:[^()]|\([^()]*\))*\), ", "(", x)
        out.append(x)
    return "\n".join(out)


WHY = {}


CALLS = ("destructor in the main path", "value for a destructor", "bases out of order")


def raised(text, va):
    """the text with the objects of the exception tables; the flat text without marks where that is not possible"""
    p = rceh.parent(va)
    va = va if p is None else p[0]                            # a piece is written by its parent's text
    t = rceh.thunk(va)
    if t:
        return t
    x = rceh.info(va)
    if x is None and "\n// result\n" not in text:
        return text
    w = split(text)
    if w is None:
        return text
    try:
        r = rcscope.classes(Raise(va, x, w).text(), va)
        WHY[va] = None
        return r
    except Fail as e:
        WHY[va] = str(e)
        if on("param") and x and any(q.kind == "ptr" and q.cell == 8 and q.to == -1 for q in (State(to, act, rceh.depth(va)) for to, act in x["states"])):
            try:
                r = Raise(va, x, w, True)
                r = rcscope.classes(r.text(), va) if r.own else None
                WHY[va] = None
                return r
            except Exception:                                 # noqa: BLE001
                pass
    except Exception as e:                                    # noqa: BLE001 - the flat text is always there
        if os.environ.get("RCOBJ_stop"):
            raise
        WHY[va] = "error: %s %s" % (type(e).__name__, str(e)[:60])
    w = rcscope.novalue(w, WHY[va] in CALLS) if on("novalue") and WHY[va] in ("value set in an expanded body", "value of new",
                                                                              "value of the call that builds an object",
                                                                              "values of a temporary's scope") + CALLS else None
    if w is not None:                                         # what the return gives back is set inside: a function without a value
        try:
            r = rcscope.classes(Raise(va, x, w).text(), va)
            WHY[va] = None
            return r
        except Exception:                                     # noqa: BLE001
            pass
    return flat(text)


def show(a):
    import rcbatch
    import rcread
    va = int(a, 16)
    T, size, _d = rcread.lifted(a)
    _r, how, fl, t = T[0]
    u = raised(t, va)
    print(flat(t) if WHY.get(va) else u)
    r = rcbatch.run([(0, t, va, size)], fl)[0]
    print(a, size, "rows", r.get("rows"), how, "not raised: " + WHY[va] if WHY.get(va) else "raised", (r.get("err") or "")[:300])
    for _t, g, o in (r.get("diff") or [])[:12]:
        print("  G", " | ".join(str(z)[4:] for z in g)[:240])
        print("  O", " | ".join(str(z)[4:] for z in o)[:240])


if __name__ == "__main__":
    for q in sys.argv[2:]:
        show(q)
