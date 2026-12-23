"""rckeep: pointer variables that the late peephole took out again

`p = b + C` with several readers gets a register of its own.  Behind the allocator `PpSsaLea` 1008d760 deletes the `lea` when
every reader is a memory operand or a plain register move and b is unchanged there: the readers become [b + C + d] and
`lea r,[b+C]`.  What stays behind is the saved and never used register, which proves that such a variable was there.

    empty(fn)      callee-saved registers a function saves without using them
    objects(s, ..)  the text with the addresses of member objects in pointer variables (option van)
    product(s)     the product back in place of the loop variable made for it (option iv)
    truth(t)       result type bool (option wide)
"""
import collections
import re

from rcfn import SAVED

G = ("rbx", "rbp", "rsi", "rdi", "r12", "r13", "r14", "r15")


def empty(F):
    n, sv = collections.Counter(), []
    for y in F.ins:
        for k, o in enumerate(y.ops):
            if o.k == "r" and o.reg in G:
                if y.mn in ("push", "pop") or y.mn == "mov" and o.w == 64 and any(p.k == "m" and p.base in ("rsp", "r11", "rax", "rbp") for p in y.ops):
                    if o.reg not in sv:
                        sv.append(o.reg)
                    n[o.reg, "s" if y.mn == "push" or y.mn != "pop" and k else "l"] += 1
                else:
                    n[o.reg, "u"] += 1
            elif o.k == "m":
                for r in (o.base, o.index):
                    if r in G:
                        n[r, "u"] += 1
    return [r for r in sv if n[r, "s"] == 1 and n[r, "l"] and not n[r, "u"]]


REF = re.compile(r"\*\((?:volatile )?([suf]\d|__m128\w?)\*\)\(\(s8\)([av]\d+) \+ (\d+)i64\)|(?:(?<=\()|(?<=, ))\(s8\)([av]\d+) \+ (\d+)i64(?=[,)])")


def refs(s, b):
    """[(line, start, end, offset, size of the access or 0 for an address)] of the places b + C in the order of the text"""
    out = []
    for i, ln in enumerate(s.body):
        eq = ln.find(" = ") if ln.startswith("*") else -1
        L = [(i, m.start(), m.end(), int(m.group(3) or m.group(5)),
              (int(m.group(1)[1]) if m.group(1)[1].isdigit() else 16) if m.group(1) else 0)
             for m in REF.finditer(ln) if (m.group(2) or m.group(4)) == b]
        out += [r for r in L if r[1] > eq] + [r for r in L if r[1] <= eq]
    return out


def bases(s, defs):
    """variables that hold one value"""
    D = collections.Counter(m.group(1) for ln in s.body for m in [defs.match(ln)] if m)
    V = {m.group(2) or m.group(4) for ln in s.body for m in REF.finditer(ln)}
    return sorted(v for v in V if D[v] == (v[0] == "v"))


def put(s, b, c, H, block, opens, simple, early=False):
    """the references H of b (all at or above c) through a variable made in front of the first of them"""
    use = {r[0] for r in H}
    i, k = min(use), block(s, use)
    if k >= i:
        return None
    st = 0
    for j in range(i - 1, k, -1):                             # the definition stands in the block that holds every use
        st += s.body[j].startswith("}")
        st -= opens(s.body[j])
        if st < 0:
            i, st = j, 0
    while i > 0 and not (simple(s.body[i - 1]) or opens(s.body[i - 1]) or s.body[i - 1] == "}"):
        i -= 1
    o, w = s.copy(), s.new()
    for r in sorted(H, reverse=True):
        ln = o.body[r[0]]
        t = ln[r[1]:r[2]]
        n = "(s8)%s" % w if r[3] == c else "(s8)%s + %di64" % (w, r[3] - c)
        if t.startswith("*"):
            n = t[:t.index("*)") + 2] + (n if r[3] == c else "(%s)" % n)
        o.body[r[0]] = ln[:r[1]] + n + ln[r[2]:]
    o.body.insert(i, "%s = (P)((s8)%s + %di64);" % (w, b, c))
    o.decl.append("P %s;" % w)
    return o


def crosses(s, H, call):
    """a call stands between two of the references (or hands one over and another one follows)"""
    a, z = min(r[0] for r in H), max(r[0] for r in H)
    return any(call.search(s.body[i]) for i in range(a, z))


def split(s, R, E, rep, callee, at=False):
    """the references in the order of the text cut into objects: [(c, [refs])]"""
    out, cur, c, hi, seen = [], [], None, 1 << 40, set()
    for r in R:
        f = callee(s.body[r[0]]) if r[4] == 0 else None
        ok = cur and c <= r[3] < min(c + E, hi) and not (rep and f and r[3] != cur[-1][3] and f in seen)
        if not ok and at and r[4]:                            # an object begins with its address
            continue
        if not ok:
            if cur:
                out.append((c, cur))
                hi = c if r[3] < c else 1 << 40
            cur, c, seen = [], r[3], set()
        cur.append(r)
        if f:
            seen.add(f)
    if cur:
        out.append((c, cur))
    return out


INIT = re.compile(r"^(v\d+) = (?:\(P\))?((?:\(s8\))?\((?:\([su]8\))+([av]\d+) \* (\d+)(?:u?i64)\)|\((?:\([su]8\))+([av]\d+) \* (\d+)(?:u?i64)\));$")


STATE = re.compile(r"FUN_e0[0-9a-f]{2}\(")                    # a change of the exception state (rclow.Lift.barred)


def closing(B, k):
    """index of the line that closes the block line k opens"""
    dep = 0
    for j in range(k, len(B)):
        dep -= B[j].startswith("}")
        if dep == 0 and j > k:
            return j
        dep += B[j].endswith("{")
    return len(B)


def product(s):
    """`p = i * S; loop { .. p .. ; i = i + 1; p = p + S; }`: p is the variable LoptStrengthReduce 1015e900 made for the
    product i * S (LoptInsertIVUpdates puts its step behind the step of i); the source has the product at its uses"""
    n = 0
    for k, ln in enumerate(list(s.body)):
        m = INIT.match(ln)
        if not m:
            continue
        p, e, i, S = m.group(1), m.group(2), m.group(3) or m.group(5), int(m.group(4) or m.group(6))
        B = s.body
        try:
            k = B.index(ln)
        except ValueError:
            continue
        D = [j for j, x in enumerate(B) if x.startswith(p + " = ")]
        st = re.compile(r"^%s = (?:\(P\)\(\(s8\)%s \+ %di64\)|%s \+ %du?i64);$" % (p, p, S, p, S))
        if len(D) != 2 or D[0] != k or not st.match(B[D[1]]):
            continue
        z = D[1]
        I = [j for j, x in enumerate(B) if j > k and re.match(r"^%s = " % i, x)]
        if len(I) != 1 or not re.match(r"^%s = %s \+ 1(?:u|i64|ui64)?;$" % (i, i), B[I[0]]):
            continue
        a, b = sorted((I[0], z))
        if any(re.search(r"\b%s\b" % p, x) or x.startswith("}") or x.endswith("{") for x in B[a + 1:b]):
            continue
        dep, top = 0, None                                    # the loop the steps stand in
        for j in range(z, k, -1):
            dep += B[j].startswith("}") and j != z
            if B[j].endswith("{"):
                if dep == 0:
                    if B[j].startswith(("do", "while", "for")):
                        top = j
                        break
                else:
                    dep -= 1
        U = [j for j, x in enumerate(B) if j not in (k, z) and re.search(r"\b%s\b" % p, x)]
        if top is not None and STATE.search("\n".join(B[top:closing(B, top)])):
            continue
        if top is None or not U or min(U) < top or max(U) > b and any(j > b and not B[j].startswith("} while") for j in U) or max(U) > b:
            continue
        o = s.copy()
        o.body = [x if j in (k, z) else re.sub(r"(?:\((?:s8|P)\))?(?<![\w.])%s\b" % p, lambda _m: "((s8)%s)" % e, x) for j, x in enumerate(B)]
        o.body = [x for j, x in enumerate(o.body) if j not in (k, z)]
        o.decl = [d for d in o.decl if not re.search(r"\b%s;$" % p, d)]
        s, n = o, n + 1
    return s


WIDE = re.compile(r"(?m)^(\s*return )\([us]1\)\(s4\)(?:\([us]1\))?(.*;)$")
BYTE = re.compile(r"(?m)^\s*return (?!true;|false;)(?!\([us]1\)[01];)(?!\([us]1\)\(s4\)).*;$")


def truth(t):
    """results that were widened to int on their way into al: the function returns bool, `return a == b`.  Beside a byte that
    is no constant the type stays, and the way over int goes"""
    if not WIDE.search(t):
        return t
    if BYTE.search(t) or not re.search(r'(?m)^extern "C" [us]1 rt_fn\(', t):
        return WIDE.sub(lambda m: m.group(1) + "(u1)" + m.group(2), t)
    t = WIDE.sub(lambda m: m.group(1) + m.group(2), t)
    t = re.sub(r"(?m)^(\s*return )\([us]1\)([01]);", lambda m: m.group(1) + ("false", "true")[int(m.group(2))] + ";", t)
    return re.sub(r'(?m)^extern "C" [us]1 rt_fn\(', 'extern "C" bool rt_fn(', t, 1)


CALLEE = re.compile(r"\b(FUN_\w+)\)?\(")


def callee(ln):
    m = CALLEE.search(ln)
    return m.group(1) if m else None


def twice(s, b, call, opens):
    """is the address b + C written, and again (or as the place of an access) behind a call it is on every way to?
    GlobalOptimize makes the second one a use of the first: a register of its own without any variable, the saved register is explained"""
    first = {}
    for i, _x, _e, c, n in refs(s, b):
        if n == 0 or c in first:
            first.setdefault(c, []).append(i)
    for L in first.values():
        for i, j in zip(L, L[1:]):
            st, ok = 0, i == j or any(call.search(s.body[k]) for k in range(i, j))
            for k in range(i + 1, j):
                if s.body[k].startswith("}"):
                    st -= 1
                    ok = ok and st >= 0
                if opens(s.body[k]):
                    st += 1
            if ok and not s.body[i].startswith(("}", "while")):
                return True
    return False


def objects(s, defs, call, block, opens, simple, E=25, rep=1, at=False):
    """a pointer variable for every member object of a base: the references b + C in the order of the text, a new object when
    one lies in front of the current start or E bytes and more behind it.  Only objects whose address is used on both sides
    of a call count: the others are folded into the operands before the allocator (AddrModes 10062620) and leave nothing"""
    for b in bases(s, defs):
        while not twice(s, b, call, opens):
            o = None
            for c, H in split(s, refs(s, b), E, rep, callee, at):
                if c >= 8 and len(H) > 1 and any(r[4] == 0 for r in H) and crosses(s, H, call):
                    o = put(s, b, c, H, block, opens, simple)
                    if o:
                        break
            if not o:
                break
            s = o
    return s
