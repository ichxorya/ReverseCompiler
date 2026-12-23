"""rcmem: the memory places in a printed line (rcil2c / rclow text) and the compiler's rules about them.

One model for both questions the reader asks:
  clash   may two neighbouring statements trade places?  (what Schedule may have done: a store and another access keep
          their order unless they are known to be different places)
  kills   does a statement end the life of a loaded value?  (what GoptOptimizeBlock does: a store through another
          pointer or to a global may hit everything that was read through a pointer, one through the same pointer only
          its own bytes; a call ends all of them)

What a pointer may reach is the compiler's own answer (ComputeReachesAndAliases; probed 2026-12-23, rc_passes 32.4),
independent of the order of the statements:
  a parameter, also with an index, reaches everything but the function's own objects;
  the address of an object or a global, also with an index, reaches only that one;
  a pointer that was read from memory or returned by a call reaches also every local object whose address leaves the
  function's variables anywhere in it (handed to a call, stored); so does an 8-byte number from memory added to a
  parameter, scaled or not;
  a variable reaches what all its definitions reach.
A call ends the reads of globals, of what pointers reach and of the objects whose address leaves; a local object whose
address stays in local variables outlives calls and stores through unknown pointers."""
import re

SIZE = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "f4": 4, "s8": 8, "u8": 8, "f8": 8, "P": 8, "PR": 8, "PC": 8}
CALLS = (r"\bFUN_[0-9a-f]+\)?\(|->v\(|\(\*\)\(|\b_(?!mm_)[A-Z_a-z]\w+\(|\b_mm_(?:prefetch|pause|[lsm]fence|stream|maskmove|[sg]etcsr|clflush)\w*\(|"
         r"\bx\d+_\w*\(|\bmem\w+\(")
CALL = re.compile(CALLS + r"|\bh\d+\(")
CALLS = re.compile(CALLS)                                     # without the inline helpers the reader writes itself
REF = re.compile(r"\*\((?:volatile )?(\w+)\*\)")
FLD = re.compile(r"(?<!&)\b(v\d+(?:\.(?:mv\d+|o\b(?!\d)))*)(?:\.m(\d+)_\w+?_(\d+)\.f\b|\.o(\d+)\b|(?<=\.o)(?![\w.]))")
OBJ = re.compile(r"^&(v\d+(?:\.(?:mv\d+|o\b(?!\d)))*)")
GLOB = re.compile(r"(?<!&)\bDAT_([0-9a-f]+)\b")
DEF = re.compile(r"^(?:auto )?([av]\d+) = (.*);$")
SET = re.compile(r"(?<![\w.)])([av]\d+(?:\.\w+)*) = (?!=)")
CAST = re.compile(r"^\((?:[suf]\d|P|PC)\)")
VAR = re.compile(r"\b[av]\d+\b")


def close(e, i):
    d = 0
    for j in range(i, len(e)):
        d += (e[j] == "(") - (e[j] == ")")
        if d == 0:
            return j
    return len(e) - 1


def strip(e):
    """without outer casts and brackets"""
    while True:
        q = CAST.sub("", e.strip())
        if q.startswith("(") and close(q, 0) == len(q) - 1:
            q = q[1:-1]
        if q == e:
            return e
        e = q


SMALL = ("s1", "u1", "s2", "u2", "s4", "u4", "f4", "f8", "bool", "int", "float", "double", "char")


def split(e, seps):
    """e cut at the operators seps that stand outside every bracket: [(operator in front, text)]"""
    out, d, k, i, op = [], 0, 0, 0, ""
    while i < len(e):
        c = e[i]
        d += (c in "([") - (c in ")]")
        if d == 0 and c == " ":
            q = next((x for x in seps if e.startswith(" " + x + " ", i)), None)
            if q:
                out.append((op, e[k:i]))
                op, k = q, i + len(q) + 2
                i = k
                continue
        i += 1
    out.append((op, e[k:]))
    return out


class Ctx:
    """what the declarations and the definitions of a text say about its names"""
    def __init__(self, head=(), body=(), decl=()):
        self.arr, self.gs, self.der = set(), {}, {}
        self.head, self.body, self.decl = head, body, decl
        self.pt, self.points, self.free = {}, {}, None
        for l in head:
            m = re.match(r'^extern "C" (?:__declspec\(\w+\) )?(\w+) DAT_([0-9a-f]+)(\[\])?;', l)
            if m:
                if m.group(3):
                    self.arr.add(m.group(2))
                self.gs[m.group(2)] = SIZE.get(m.group(1), 0) if not m.group(3) else 0
        n, d = {}, {}
        for l in body:
            for m in SET.finditer(l):
                n[m.group(1)] = n.get(m.group(1), 0) + 1
            m = DEF.match(l)
            if m:
                d[m.group(1)] = m.group(2)
        for v, e in d.items():
            m = re.match(r"^(.*) ([+-]) (-?\d+)i64$", strip(e))
            if n[v] == 1 and v[0] == "v" and m:
                b = strip(m.group(1))
                if re.match(r"^[av]\d+$", b) and n.get(b, 0) == (b[0] == "v"):
                    self.der[v] = (b, int(m.group(3)) * (1 if m.group(2) == "+" else -1))

    def addr(self, e):
        """(base, offset) of the address text e"""
        e = strip(e)
        off = 0
        for _ in range(6):
            m = re.match(r"^(.*) ([+-]) (-?\d+)i64$", e)
            if m and m.group(1).count("(") == m.group(1).count(")"):
                off += int(m.group(3)) * (1 if m.group(2) == "+" else -1)
                e = strip(m.group(1))
                continue
            m = re.match(r"^(-?\d+)i64 \+ (.*)$", e)
            if m:
                off += int(m.group(1))
                e = strip(m.group(2))
                continue
            if e in self.der:
                off += self.der[e][1]
                e = self.der[e][0]
                continue
            break
        m = re.match(r"^(&?)DAT_([0-9a-f]+)$", e)
        if m and (m.group(1) or m.group(2) in self.arr):
            return "G", int(m.group(2), 16) + off
        m = OBJ.match(e)
        if m and re.match(r"^(?:\.\w+)*$", e[m.end():]):
            q = re.match(r"^\.(?:m(\d+)_\w+|o(\d+))", e[m.end():])
            return "L" + m.group(1), off + (int(q.group(1) or q.group(2)) if q else 0)
        b = re.sub(r"\((?:[suf]\d|P|PC)\)|[() ]", "", e)
        if b not in self.pt:
            self.pt[b] = e
        return b, off

    # ---- what a pointer may reach
    def prepare(self):
        """definitions, types and the objects whose address leaves the function's own variables"""
        self.free, self.sets, self.type = set(), {}, {}
        for l in self.decl:
            m = re.match(r"^(.*?)\s*\b(v\d+)(\[[^\]]*\])?;", l)
            if m:
                self.type[m.group(2)] = m.group(1).strip()
        for l in self.head[-1:]:
            for m in re.finditer(r"(\w+) (a\d+)\b", l):
                self.type[m.group(2)] = m.group(1)
        give = []
        for l in self.body:
            for m in SET.finditer(l):
                j, d = m.end(), 0
                while j < len(l) and (d or l[j] not in ");,"):
                    d += (l[j] == "(") - (l[j] == ")")
                    j += 1
                if "." in m.group(1):
                    give.append(l[m.end():j])
                else:
                    self.sets.setdefault(m.group(1), []).append(l[m.end():j])
            if l[:2] == "*(" or l.startswith("DAT_"):
                give += [x for _o, x in split(l.rstrip(";"), ["="])[1:]]
            if "&v" in l or VAR.search(l):
                for m in CALL.finditer(l):
                    if m.group(0) == "(*)(":                  # call through a pointer: everything the line names
                        give += re.findall(r"&v\d+|(?<![\w.])[av]\d+\b", l)
                        continue
                    i = m.end() - 1
                    give += [x for _o, x in split(l[i + 1:close(l, i)].replace(",", " ,"), [","])]
        for e in give:
            self.free |= {x for x in self.reach(e) if x[0] == "v"}

    def reach(self, e, seen=()):
        """set of what the address e may lie in: a parameter's world "F", anything "U", a global "G", own objects by name"""
        if e in self.points:
            return self.points[e]
        r = self.reach_(e, seen)
        if not seen:
            self.points[e] = r
        return r

    def reach_(self, e, seen):
        while True:                                           # casts and brackets; a value cut to 4 bytes is no address
            e = e.strip()
            m = re.match(r"^\((\w+)\)(?=[\w(*&~-])", e)
            if m and m.group(1) in SIZE and len(split(e, ["?", "|", "^", "&", "+", "-", "*", "/", "%", "<<", ">>"])) == 1:
                if m.group(1) in SMALL:
                    return set()
                e = e[m.end():]
            elif e[:1] == "(" and close(e, 0) == len(e) - 1:
                e = e[1:-1]
            else:
                break
        q = split(e, ["?", ":"])
        if len(q) == 3:
            return self.reach(q[1][1], seen) | self.reach(q[2][1], seen)
        if len(split(e, ["||", "&&", "==", "!=", "<", ">", "<=", ">="])) > 1:
            return set()
        q = split(e, ["|", "^", "&", "+", "-", "*", "/", "%", "<<", ">>"])
        if len(q) > 1:
            for op, x in q:
                y = strip(x)
                if op in ("", "+", "-") and (OBJ.match(y) or re.match(r"^&?DAT_[0-9a-f]+$", y) and (y[0] == "&" or y[4:] in self.arr)):
                    return self.reach(y, seen)
            return set().union(*[self.reach(x, seen) for op, x in q if op not in ("<<", ">>")])
        m = OBJ.match(e)
        if m:
            return {m.group(1).split(".")[0]}
        m = re.match(r"^(&?)DAT_([0-9a-f]+)$", e)
        if m:
            return {"G"} if m.group(1) or m.group(2) in self.arr else {"U"} if self.gs.get(m.group(2), 8) == 8 else set()
        m = REF.match(e)
        if m:
            return {"U"} if SIZE.get(m.group(1), 8) == 8 and m.group(1) != "f8" else set()
        if re.match(r"^[av]\d+$", e):
            if self.type.get(e) == "PR":                      # unaliased: an object of its own (rc_passes 48)
                return {"R" + e}
            if e in seen or self.type.get(e) in SMALL:
                return set()
            r = {"F"} if e[0] == "a" else set()
            D = self.sets.get(e, ())
            if not D and e[0] == "v":
                return {"U"}
            return r.union(*[self.reach(x, seen + (e,)) for x in D])
        if re.match(r"^-?\d", e) or e[:1] in "!":
            return set()
        if e[:1] in "~-":
            return self.reach(e[1:], seen)
        return {"U"}

    def leaves(self, v):
        if self.free is None:
            self.prepare()
        return v in self.free

    def behind(self, b):
        """what the place with the base b (of refs) may lie in"""
        if self.free is None:
            self.prepare()
        if b[0] == "L":
            return {b[1:].split(".")[0]}
        if b == "G":
            return {"G"}
        return self.reach(self.pt.get(b, b))


def of(s):
    """model of a source text (rcread.Src)"""
    return Ctx(s.head, s.body, s.decl)


NONE = Ctx()


VEC = re.compile(r"\b_mm_(load|store)[a-z1]*_(ps|pd|si128|ss|sd|pi)1?\(")


def refs(ln, ctx=NONE):
    """[(written, base, offset, size)] of every memory place in a line"""
    out = []
    for m in REF.finditer(ln):
        i = m.end()
        j = i
        while True:                                           # the operand of *: casts, then a name or a bracket
            c = CAST.match(ln[j:])
            if not c:
                break
            j += c.end()
        if ln[j:j + 1] == "(":
            j = close(ln, j) + 1
        else:
            q = re.match(r"&?\w+(?:\.\w+)*", ln[j:])
            r = REF.match(ln[j:])
            if r:                                             # * of a loaded address: up to the end of that operand
                k = j + r.end()
                while CAST.match(ln[k:]):
                    k += CAST.match(ln[k:]).end()
                j = close(ln, k) + 1 if ln[k:k + 1] == "(" else k + len(re.match(r"&?\w*", ln[k:]).group(0))
            else:
                j += q.end() if q else 0
        b, o = ctx.addr(ln[i:j])
        q = re.match(r"^C(\d+)_(\d+)$", m.group(1))           # a struct copied whole (rcwhole)
        out.append((m.start() == 0 and ln[j:j + 3] == " = ", b, o, int(q.group(1)) * int(q.group(2)) if q else SIZE.get(m.group(1), 16)))
    for m in VEC.finditer(ln):                                # vector accesses written as intrinsics
        i, d = m.end(), 0
        j = i
        while j < len(ln) and (d or ln[j] not in ",)"):
            d += (ln[j] == "(") - (ln[j] == ")")
            j += 1
        b, o = ctx.addr(re.sub(r"^\((?:float|double|__m128i|__m64)(?: const)? ?\*\)", "", ln[i:j]))
        out.append((m.group(1) == "store", b, o, {"ss": 4, "sd": 8, "pi": 8}.get(m.group(2), 16)))
    for m in GLOB.finditer(ln):
        if m.group(1) not in ctx.arr:
            out.append((m.start() == 0 and ln[m.end():m.end() + 3] == " = ", "G", int(m.group(1), 16), ctx.gs.get(m.group(1)) or 1))
    for m in FLD.finditer(ln):
        n = int(m.group(3)) if m.group(3) else 1
        out.append((ln[m.end():m.end() + 3] == " = ", "L" + m.group(1), int(m.group(2) or m.group(4) or 0), n))
    return out


def same(p, q, ctx=NONE):
    """may the places p and q overlap"""
    if p[1] == q[1]:
        return p[2] < q[2] + q[3] and q[2] < p[2] + p[3]
    if p[1][0] == q[1][0] == "L":                             # parts of one object, or two objects
        a, b = sorted((p[1][1:].split("."), q[1][1:].split(".")), key=len)
        return b[:len(a)] == a
    A, B = ctx.behind(p[1]), ctx.behind(q[1])
    if (A - B if len(A & B) == 0 else ()) or not A or not B:
        far = {"F", "U", "G"}
        if not A or not B:                                    # nothing known about one of them
            return not (p[1][0] == "L" or q[1][0] == "L")
        return bool(A & far and B & far) or "U" in A and any(x not in far and ctx.leaves(x) for x in B) or \
            "U" in B and any(x not in far and ctx.leaves(x) for x in A)
    return True


def clash(a, b, ctx=NONE):
    """may the statements a and b not trade places"""
    sa, sb = {m.group(1).split(".")[0] for m in SET.finditer(a)}, {m.group(1).split(".")[0] for m in SET.finditer(b)}
    da = {x for x in sa if re.search(r"(?<![\w.)])%s = (?!=)" % x, a)}
    db = {x for x in sb if re.search(r"(?<![\w.)])%s = (?!=)" % x, b)}
    va, vb = set(VAR.findall(a)), set(VAR.findall(b))
    if da & vb or db & va:
        return True
    A, B = refs(a, ctx), refs(b, ctx)
    ca, cb = bool(CALL.search(a)), bool(CALL.search(b))
    if ca and (cb or B) or cb and A:
        return True
    for x, X, Y in ((a, A, B), (b, B, A)):                    # an object whose address is taken against its fields
        for v in re.findall(r"&(v\d+)\b(?!\.)", x):
            if any(p[1].split(".")[0] == "L" + v and p[0] for p in Y) or \
                    any(p[1].split(".")[0] == "L" + v and p[0] for p in X) and any(p[1].split(".")[0] == "L" + v for p in Y):
                return True
    return any((p[0] or q[0]) and same(p, q, ctx) for p in A for q in B)


def kills(ln, e, P, ctx=NONE):
    """does the text ln change the value of the expression e (P = refs(e))"""
    for m in SET.finditer(ln):
        if "." not in m.group(1) and re.search(r"\b%s\b" % m.group(1), e):
            return True
    if not P:
        return False
    if CALL.search(ln):
        for q in P:
            R = ctx.behind(q[1])
            if not R or R & {"F", "U", "G"} or any(x[0] == "R" or ctx.leaves(x) for x in R):
                return True
    return any(p[0] and same(p, q, ctx) for p in refs(ln, ctx) for q in P)


if __name__ == "__main__":
    c = Ctx(['extern "C" char DAT_10[];', 'extern "C" s4 DAT_20;', 'extern "C" s4 rt_fn(P a0, P a1, s4 a2, P a5)'],
            ["v1 = (P)((s8)a0 + 16i64);", "v2 = *(s4*)((s8)a1 + 8i64);", "FUN_2((s8)&v10);", "v6 = (P)FUN_3();", "v7 = v2 ? (P)&v10 : (P)&v11;",
             "v8 = v2 ? (P)&v10 : v6;", "v14 = *(s8*)(s8)a1;", "v15.o8 = (s8)&v16;", "((void(*)(s4))DAT_30)(5);", "v18 = v18 + 1i64;"],
            ["s4 v2;", "U_v10 v10;", "U_v11 v11;", "P v6;", "P v7;", "P v8;", "s8 v14;", "U v15;", "U v16;", "struct { U mv1; U mv2; } v17;"])
    T = [("*(s4*)((s8)a0 + 16i64) = 1;", "*(s8*)(s8)v1 = 0i64;", True), ("*(s4*)((s8)a0 + 12i64) = 1;", "*(s8*)(s8)v1 = 0i64;", False),
         ("*(s4*)&DAT_20 = 1;", "DAT_20 = 2;", True), ("*(s4*)((s8)DAT_10 + 4i64) = 1;", "DAT_20 = 2;", False),
         ("*(s4*)((s8)a1 + 4i64) = 1;", "*(s4*)((s8)a0 + 4i64) = 2;", True), ("v4.m0_1_8.f = v5;", "*(s8*)(s8)a5 = v4.m0_1_8.f;", True),
         ("v4.m8_1_8.f = v5;", "*(s8*)(s8)a5 = v4.m0_1_8.f;", False), ("v4.m8_1_8.f = 0i64;", "FUN_1((s8)&v4);", True),
         ("v5 = *(s8*)(s8)a5;", "v4.m8_1_8.f = 0i64;", False), ("v3 = 1;", "if (v3 == 2) {", True), ("v3 = 1;", "v5 = v6;", False),
         ("*(s8*)(s8)a0 = 0i64;", "*(s4*)((s8)a0 + 16i64) = 1;", False), ("*(s8*)(s8)a0 = 0i64;", "v5 = *(s4*)((s8)a0 + 4i64);", True),
         ("*(s8*)(*(s8*)((s8)a0 + 8i64) + 16i64) = 0i64;", "*(s8*)((s8)a0 + 8i64) = 0i64;", True),
         ("*(s4*)(s8)a0 = 5;", "v3 = v10.o0;", False), ("*(s4*)(s8)v6 = 5;", "v3 = v10.o0;", True), ("*(s4*)(s8)v6 = 5;", "v3 = v11.o0;", False),
         ("*(s4*)(s8)v7 = 5;", "v3 = v11.o0;", True), ("*(s4*)(s8)v7 = 5;", "v3 = *(s4*)(s8)a0;", False), ("*(s4*)(s8)v8 = 5;", "v3 = v11.o0;", False),
         ("*(s4*)(s8)v8 = 5;", "v3 = *(s4*)(s8)a0;", True), ("*(s4*)((s8)a0 + (s8)v2 * 4) = 5;", "v3 = v10.o0;", False),
         ("*(s4*)((s8)a0 + v14 * 4) = 5;", "v3 = v10.o0;", True), ("*(s4*)((s8)DAT_10 + v14 * 4) = 5;", "v3 = v10.o0;", False),
         ("*(s4*)(s8)v6 = 5;", "v3 = v16.o0;", True), ("DAT_20 = 5;", "v3 = v10.o0;", False), ("DAT_20 = 5;", "v3 = *(s4*)(s8)v6;", True),
         ("v17.mv1.o0 = 5;", "v3 = v17.mv2.o0;", False), ("v17.mv1.m0_1_4.f = 5;", "v3 = (u4)v17.mv1.m0_1_4.f;", True),
         ("*(s4*)(s8)&v17.mv1 = 5;", "v3 = v17.mv1.o0;", True), ("v3 = ((s8(*)(s4))DAT_30)(7);", "*(s4*)(s8)a0 = 5;", True)]
    for a, b, w in T:
        print("ok " if clash(a, b, c) == w else "BAD", a, "|", b, refs(a, c), refs(b, c))
