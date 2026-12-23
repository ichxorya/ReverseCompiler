"""rcagg: aggregates in a printed text: objects returned by value, struct copies cut into fields and fields put into structs,
objects built on the frame and copied whole, 16-byte copies written with load / store intrinsics.

returned   the function returns a class through a hidden pointer.  The pointer is no pointer for the compiler's points-to
           sets: a store through it hits nothing that is read through a parameter or another pointer (probe a7.cpp), so
           loads cross the stores, and `mov rax, <pointer>` stands early.  Written as pointer parameter that comes back
           (`return (s8)a0;`) every store ends the values read through the other parameters."""
import collections
import re

import rcmem
import rcwhole

SIZE = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "f4": 4, "s8": 8, "u8": 8, "f8": 8, "P": 8, "__m128": 16, "__m128i": 16, "__m128d": 16}
SIG = re.compile(r'^(extern "C" )(?:__declspec\(\w+\) )?s8 rt_fn\((.*)\)$')
CS = re.compile(r"\*\((C(\d+)_(\d+))\*\)")


def back(s):
    """number of the parameter every return hands back, None = none"""
    if not s.head:
        return None
    m = SIG.match(s.head[-1])
    R = {ln for ln in s.body if re.search(r"\breturn\b", ln)}
    q = {re.search(r"\breturn \(s8\)(a[01]);$", ln) for ln in R}
    if not m or not R or None in q or len({x.group(1) for x in q}) != 1:
        return None
    v = next(iter(q)).group(1)
    P = [p.strip() for p in m.group(2).split(",")]
    k = int(v[1:])
    if k >= len(P) or not re.match(r"^(?:P|s8) a%d$" % k, P[k]) or any(re.match(r"^(?:auto )?%s = " % v, ln) for ln in s.body):
        return None
    if k == 1 and not re.match(r"^\w+ a0$", P[0]) or not re.search(r"\n\*\(\w+\*\)(?:\(s8\)%s|\(\(s8\)%s \+ \d+i64\)) = " % (v, v), "\n" + "\n".join(s.body)):
        return None
    if k == 1 and any(re.search(r"(?<![\w.])a0 = ", ln) for ln in s.body):
        return None
    return k


def extent(s, v):
    """bytes of the object the pointer v leads to, as far as the text writes or reads it through v itself"""
    n = 1
    for ln in s.body:
        for m in re.finditer(r"\*\((?:volatile )?(\w+)\*\)(?:\(s8\)%s\b|\(\(s8\)%s \+ (\d+)i64\))" % (v, v), ln):
            q = CS.match("*(%s*)" % m.group(1))
            w = int(q.group(2)) * int(q.group(3)) if q else SIZE.get(m.group(1), 8)
            n = max(n, int(m.group(2) or 0) + w)
    return n


def returned(pod=False):
    """the function returns the object its parameter a0 (a1: a member function) leads to"""
    def f(s):
        k = back(s)
        if k is None:
            return None
        v = "a%d" % k
        n = extent(s, v)
        if pod and n <= 8:
            return None
        o, x = s.copy(), s.new()
        r = "U_" + x
        ACC = re.compile(r"(?<![\w.)])\*\((\w+)\*\)(?:\(s8\)%s\b|\(\(s8\)%s \+ (\d+)i64\))" % (v, v))
        F = {(int(m.group(2) or 0), m.group(1)) for ln in s.body for m in ACC.finditer(ln)}
        F = sorted(F)
        w = 16 if any(t.startswith("__m128") for _o, t in F) else 8 if n % 8 == 0 else 4 if n % 4 == 0 else 1
        if all(t in SIZE for _o, t in F) and all(a[0] + SIZE[a[1]] <= b[0] for a, b in zip(F, F[1:])) and all(o_ % SIZE[t] == 0 for o_, t in F):
            M, at, own = [], 0, True
            for a, t in F:
                if at < a:
                    M.append("char p%d[%d];" % (at, a - at))
                M.append("%s o%d;" % (t, a))
                at = a + SIZE[t]
            if at < (n + w - 1) // w * w:
                M.append("char p%d[%d];" % (at, (n + w - 1) // w * w - at))
        else:
            own = False
            M = ["%s m[%d];" % ({16: "__m128", 8: "__int64", 4: "int", 1: "char"}[w], max(1, (n + w - 1) // w))]
        d = "struct %s { %s%s };" % (r, " ".join(M), "" if pod else " %s() {}" % r)
        P = [p.strip() for p in SIG.match(s.head[-1]).group(2).split(",")]
        L = [re.sub(r"\breturn \(s8\)%s;$" % v, "return %s;" % x, ln) for ln in s.body]
        if own:
            L = [ACC.sub(lambda m: "%s.o%s" % (x, m.group(2) or 0), ln) for ln in L]
        L = [re.sub(r"\(s8\)%s\b" % v, "(s8)&" + x, ln) for ln in L]
        L = [re.sub(r"(?<![\w.])%s\b" % v, "(P)(s8)&" + x, ln) for ln in L]
        if k == 1:
            L = [re.sub(r"\(s8\)a0\b", "(s8)this", ln) for ln in L]
            c = P[0].split()[0]
            L = [re.sub(r"(?<![\w.])a0\b", "(P)this" if c == "P" else "(%s)(s8)this" % c, ln) for ln in L]
            q = ", ".join(P[2:])
            o.head = s.head[:-1] + [d, "struct Q_ { %s rt_fn(%s); };" % (r, q), "%s Q_::rt_fn(%s)" % (r, q)]
        else:
            o.head = s.head[:-1] + [d, 'extern "C" %s rt_fn(%s)' % (r, ", ".join(P[1:]))]
        o.decl.append("%s %s;" % (r, x))
        o.body = L
        return o
    return f


FIELD = re.compile(r"^(v\d+)\.o(\d+) = ")


def lined(s):
    """neighbouring stores into the returned object in the order of its members: the scheduler took them apart"""
    m = next((re.match(r"^return (v\d+);$", ln) for ln in s.body if ln.startswith("return v")), None)
    if m is None or not re.search(r"^U_%s |^\S*U_%s Q_::|\" U_%s rt_fn" % ((m.group(1),) * 3), s.head[-1].replace('extern "C"', '"')):
        return s
    v, B, ctx = m.group(1), list(s.body), rcmem.of(s)

    def at(ln):
        q = FIELD.match(ln)
        return int(q.group(2)) if q and q.group(1) == v else None
    again = True
    while again:
        again = False
        for i in range(len(B) - 1):
            a, b = at(B[i]), at(B[i + 1])
            if a is not None and b is not None and b < a and not rcmem.clash(B[i], B[i + 1], ctx):
                B[i], B[i + 1] = B[i + 1], B[i]
                again = True
    if B == s.body:
        return s
    o = s.copy()
    o.body = B
    return o


# ---- copies
CLINE = re.compile(r"^\*\((C(\d+)_(\d+))\*\)(.+) = \*\(\1\*\)(.+);$")
PLAIN = re.compile(r"^\*\((\w+)\*\)(\(s8\)&?\w+|\(\(s8\)&?\w+ \+ -?\d+i64\)) = \*\((\w+)\*\)(\(s8\)&?\w+|\(\(s8\)&?\w+ \+ -?\d+i64\));$")
STORE = re.compile(r"^\*\((\w+)\*\)(\(s8\)&?\w+|\(\(s8\)&?\w+ \+ -?\d+i64\)) = (.+);$")
VCOPY = re.compile(r"^\*\(__m128\*\)(\(s8\)&?\w+|\(\(s8\)&?\w+ \+ -?\d+i64\)|\(.+\)) = \*\(__m128\*\)(\(s8\)&?\w+|\(\(s8\)&?\w+ \+ -?\d+i64\)|\(.+\));$")


VSTORE = re.compile(r"^\*\((__m128)\*\)(.+?) = (_mm_.+);$")


def base(x):
    """(name with cast, offset) of a plain address text"""
    m = re.match(r"^\(\((s8)\)(&?\w+) \+ (-?\d+)i64\)$", x)
    if m:
        return "(s8)" + m.group(2), int(m.group(3))
    return (x, 0) if re.match(r"^\(s8\)&?\w+$", x) else None


def plus(x, k):
    """the address text x moved by k bytes"""
    q = base(x)
    if q is None:
        return "(%s + %di64)" % (x, k) if k else x
    k += q[1]
    return "(%s + %di64)" % (q[0], k) if k else q[0]


def cut(ln, f4=False):
    """a struct copy becomes copies of its members: LoMBAssign 10045f80 cuts the copy into the same moves, but behind the
    optimizer; members copied one by one are values it knows (read again behind the copy they need no load).  An address
    that is more than a variable and an offset gets a pointer first (`p = &a[n]; .. = p->x; .. = p->y`)"""
    def f(s):
        m = CLINE.match(ln)
        if not m or ln not in s.body or not rcwhole.whole(m.group(4)) or not rcwhole.whole(m.group(5)):
            return None
        w, n = int(m.group(2)), int(m.group(2)) * int(m.group(3))
        T, at = [], 0
        while at < n:
            z = w if w > 1 else next(z for z in (8, 4, 2, 1) if z <= n - at)
            T.append((at, {16: "__m128", 8: "s8", 4: "f4" if f4 else "s4", 2: "s2", 1: "s1"}[z]))
            at += z
        if f4 and w != 4:
            return None
        o = s.copy()
        k = o.body.index(ln)
        N, X = [], []
        for x in (m.group(4), m.group(5)):
            if base(x) is None:
                if rcmem.CALL.search(x):
                    return None
                v = o.new()
                o.decl.append("P %s;" % v)
                N.append("%s = (P)%s;" % (v, x))
                x = "(s8)" + v
            X.append(x)
        o.body[k:k + 1] = N + ["*(%s*)%s = *(%s*)%s;" % (t, plus(X[0], a), t, plus(X[1], a)) for a, t in T]
        return o
    return f


def runs_(s, rx, ok, key):
    """[[body lines]] of neighbouring statements that match rx, continue one another in memory and share key"""
    out, cur = [], None
    for i, ln in enumerate(s.body):
        m = rx.match(ln)
        q = base(m.group(2)) if m and ok(m) else None
        if q is None or m.group(1) not in SIZE:
            cur = None
            continue
        x = (q[0], q[1], SIZE[m.group(1)], key(m), i)
        if cur and cur[-1][0] == x[0] and cur[-1][1] + cur[-1][2] == x[1] and cur[-1][3] == x[3]:
            cur.append(x)
        else:
            cur = [x]
            out.append(cur)
    return [[x[4] for x in r] for r in out if len(r) > 1]


def shift(m):
    a, c = base(m.group(2)), base(m.group(4))
    return (c[0], c[1] - a[1]) if c else None


def floats(lines):
    """4-byte members copied from place to place are floats: the same bytes (an f4 that only goes from memory to memory moves
    through an integer register), another list"""
    def f(s):
        if any(x not in s.body for x in lines):
            return None
        o = s.copy()
        o.body = [re.sub(r"\*\([su]4\*\)", "*(f4*)", x) if x in lines else x for x in s.body]
        return o
    return f


def intrinsics(lines, load=True, store=True):
    """16-byte copies written _mm_store_ps(_mm_load_ps()): each intrinsic leaves a place-holder tuple behind, so a register is
    free for 4 tuples instead of 2 between two copies and NColDeterminePhysregAvail 10069570 (3 for vectors) hands xmm0 out
    again; plain copies alternate between two registers"""
    def f(s):
        if any(x not in s.body for x in lines):
            return None
        o = s.copy()

        def g(x):
            m = re.match(r"^\*\(__m128\*\)(.+?) = (.+);$", x)
            if store and m and rcwhole.whole(m.group(1)):
                x = "_mm_store_ps((float*)%s, %s);" % (m.group(1), m.group(2))
            return loads(x) if load else x
        o.body = [g(x) if x in lines else x for x in s.body]
        return o if o.body != s.body else None
    return f


def vectors(t, how, ins):
    """the whole text with 16-byte accesses by intrinsics: how = store, load, both, copy; "" = what the registers say of the copies"""
    if "*(__m128*)" not in t:
        return t
    from rcread import Src
    s = Src(t)
    V = [x for x in dict.fromkeys(s.body) if "*(__m128*)" in x and x.endswith(";") and not x.startswith("return")]
    C = [x for x in V if VCOPY.match(x)]
    if how in ("", None):
        r = intrinsics(C)(s) if C and reused(ins) else None
    elif how == "copy":
        r = intrinsics(C)(s) if C else None
    else:
        r = intrinsics(V, load=how in ("load", "both"), store=how in ("store", "both"))(s) if V else None
    return t if r is None else r.text()


def reused(ins):
    """do neighbouring 16-byte copies go through one register, again and again?  Plain ones take xmm0 and xmm1 in turn"""
    P = []
    for k in range(len(ins) - 1):
        x, y = ins[k], ins[k + 1]
        if x.mn == "movaps" and y.mn == "movaps" and x.ops[0].k == "r" and x.ops[1].k == "m" and y.ops[0].k == "m" and y.ops[1].k == "r" and \
                x.ops[0].reg == y.ops[1].reg and x.ops[1].base != "rsp" and y.ops[0].base != "rsp":
            P.append((k, x.ops[0].reg))
    N = [(a, b) for a, b in zip(P, P[1:]) if b[0] - a[0] <= 3]
    return bool(N) and all(a[1] == b[1] for a, b in N)


def loads(x):
    """*(__m128*)p read by a statement -> _mm_load_ps((float const*)p)"""
    out, i = "", 0
    for m in re.finditer(r"\*\(__m128\*\)", x):
        if m.start() < i or m.start() == 0:
            continue
        j = m.end()
        c = rcwhole.CASTS.match(x[j:])
        j += c.end()
        if x[j:j + 1] == "(":
            j = rcmem.close(x, j) + 1
        else:
            j += re.match(r"&?\w*(?:\.\w+)*", x[j:]).end()
        out += x[i:m.start()] + "_mm_load_ps((float const*)%s)" % x[m.end():j]
        i = j
    return out + x[i:]


def built(at, early=0):
    """stores of values that continue one another become one local object, set member by member and copied whole behind the
    last one (a temporary T(a, b), a result kept in an object first).  Other statements may stand between them.  early: the
    members are set further up, 1 = in front of the call before, 2 = as far up as their values allow"""
    def f(s):
        if any(s.body.count(x) != 1 for x in at):
            return None
        I = [s.body.index(x) for x in at]
        M = [STORE.match(x) for x in at]
        if I != sorted(I):
            return None
        Q = sorted(range(len(at)), key=lambda k: base(M[k].group(2))[1])
        w0, n = max(SIZE[m.group(1)] for m in M), sum(SIZE[m.group(1)] for m in M)
        if n % w0 and w0 < 8:
            return None
        o, v, F, k = s.copy(), s.new(), {}, 0
        for q in Q:
            t = M[q].group(1)
            if k % SIZE[t]:
                return None
            F[q] = (k, "%s o%d;" % (t, k), "%s.o%d = %s;" % (v, k, M[q].group(3)))
            k += SIZE[t]
        y = "*(U_%s*)%s = %s;" % (v, M[Q[0]].group(2), v)
        if early:
            head = [x for x in s.body[:I[0]]]
            J = up(head, [m.group(3) for m in M], early)
            if J is None or I[-1] - I[0] != len(I) - 1:
                return None
            o.body = head[:J] + [F[q][2] for q in range(len(at))] + head[J:] + [y] + s.body[I[-1] + 1:]
        else:
            o.body = []
            for z, ln in enumerate(s.body):
                if z in I:
                    o.body.append(F[I.index(z)][2])
                    if z == I[-1]:
                        o.body.append(y)
                else:
                    o.body.append(ln)
        o.decl.append("U_%s %s;" % (v, v))
        d = "struct U_%s { %s };" % (v, " ".join(F[q][1] for q in Q))
        q = max([k for k, ln in enumerate(o.head) if ln.startswith("typedef")] or [-1]) + 1
        o.head = o.head[:q] + [d] + o.head[q:]
        return o
    return f


def up(head, E, how):
    """place in head in front of which the values E can be taken: over statements and whole blocks that do not set them"""
    j, best = len(head), None
    while j:
        x, k = head[j - 1], j - 1
        if x.startswith("}"):
            n = 0
            while k >= 0:                                     # the whole block, with its else
                n += head[k].count("}") - head[k].count("{")
                if n <= 0 and not head[k].startswith("}"):
                    break
                k -= 1
            if k < 0:
                break
        elif not rcwhole.simple(x):
            break
        if any(hides(ln, e) for ln in head[k:j] for e in E) or any(re.match(r"^L\d+:|^goto |^return", ln) for ln in head[k:j]):
            break
        called = any(rcmem.CALL.search(ln) for ln in head[k:j])
        j = k
        if called:
            best = j
            if how == 1:
                break
    return best


def gathered(s):
    """[stores that continue one another at one address, in one stretch without a call, a label or a branch between]"""
    out, cur = [], []

    def flush():
        G = collections.defaultdict(list)
        for x in cur:
            G[x[1][0]].append(x)
        for L in G.values():
            L.sort(key=lambda x: x[1][1])
            r = L[:1]
            for x in L[1:]:
                if x[1][1] == r[-1][1][1] + r[-1][2]:
                    r.append(x)
                else:
                    out.append(r)
                    r = [x]
            out.append(r)
        del cur[:]
    for i, ln in enumerate(s.body):
        m = STORE.match(ln)
        q = base(m.group(2)) if m and m.group(1) in SIZE else None
        if q:
            cur.append((i, q, SIZE[m.group(1)], ln))
        elif not rcwhole.simple(ln) or rcmem.CALL.search(ln):
            flush()
    flush()
    return [r for r in out if len(r) > 1]


def hides(ln, e):
    """does the statement set a variable of e, or could it change a place e reads (a call, a store)"""
    m = rcwhole.ASSIGN.match(ln)
    if m and re.match(r"^v\d+$", m.group(1)) and re.search(r"\b%s\b" % m.group(1), e):
        return True
    return ("*(" in e or "DAT_" in e.replace("&DAT_", "")) and (rcmem.CALL.search(ln) is not None or bool(re.match(r"^\*\(|^DAT_|^v\d+\.", ln)))


def values(at, obj=False):
    """the values of neighbouring stores are computed into variables first and stored behind each other; obj: into the
    members of small local objects (a vector class with one __m128), which the single use does not take back"""
    def f(s):
        if any(x not in s.body for x in at):
            return None
        I = [s.body.index(x) for x in at]
        if I != list(range(I[0], I[0] + len(I))):
            return None
        o, D, S = s.copy(), [], []
        for x in at:
            m = STORE.match(x) or VSTORE.match(x)
            e = m.group(3)
            if re.match(r"^(?:\(\w+\))*(?:v\d+|a\d+|-?[\d.]+\w*)$", e):
                S.append(x)
                continue
            v = o.new()
            o.body = o.body + ["auto %s = 0;" % v]            # (takes the name)
            t = m.group(1)
            if obj:
                o.decl.append("struct { %s o; } %s;" % (t, v))
                D.append("%s.o = %s;" % (v, e))
                S.append("*(%s*)%s = %s.o;" % (t, m.group(2), v))
                continue
            D.append("auto %s = %s;" % (v, e if t in ("f4", "f8", "__m128") else "(%s)(%s)" % (t, e)))
            S.append("*(%s*)%s = %s;" % (t, m.group(2), v))
        o.body = s.body[:I[0]] + D + S + s.body[I[0] + len(I):]
        return o if D else None
    return f


def dies(s, ln, v):
    """is the local v, set in this stretch, read for the last time in the statement ln"""
    B, i = s.body, s.body.index(ln)
    rx = re.compile(r"(?<![\w.&])%s\b" % v)
    D = [k for k, x in enumerate(B) if re.match(r"^%s = " % v, x)]
    if not D or max(D) > i or any("&" + v in x for x in B) or any(rx.search(x) for x in B[i + 1:]):
        return False
    return not any(re.match(r"^(?:do|while|for)\b|^L\d+:|^\} while", x) for x in B[max(D):i])


def inplace(ln, v):
    """the value goes into the variable it was computed from and is stored from there (`v.transform(m, v); *p = v;`): the
    variable has two definitions, so the only use does not take the value back (GoptOptimizeBlock folds single ones)"""
    def f(s):
        if s.body.count(ln) != 1 or not dies(s, ln, v):
            return None
        m = VSTORE.match(ln) or STORE.match(ln)
        o = s.copy()
        k = o.body.index(ln)
        o.body[k:k + 1] = ["%s = %s;" % (v, m.group(3)), "*(%s*)%s = %s;" % (m.group(1), m.group(2), v)]
        return o
    return f


def sooner(ln, q=None, own=None, thru=True):
    """the stored value is computed before another one that is stored behind it (`a = f(x); b = g(y); *p = a; *q = b;`): a
    value whose only use stands behind another definition stays a variable.  q: the statement it goes in front of, None =
    as far up as its operands allow; own: the value goes back into this variable, one of its operands
    (`v.transform(m, v)`); thru: it is set through the variable's address, what an inlined member function or a reference
    parameter does: such a variable is no candidate of GoptSingleUseCopyProp 1010c770, its only use leaves it alone"""
    def f(s):
        if s.body.count(ln) != 1 or own and not dies(s, ln, own):
            return None
        m = VSTORE.match(ln) or STORE.match(ln)
        i = j = s.body.index(ln)
        e, ctx = m.group(3), rcmem.of(s)
        while j and rcwhole.simple(s.body[j - 1]) and not rcmem.clash(s.body[j - 1], "v0_ = %s;" % e, ctx) and not hides(s.body[j - 1], e):
            j -= 1
            if s.body[j] == q:
                break
        if j == i or q is not None and s.body[j] != q:
            return None
        if own and any(re.search(r"(?<![\w.&])%s\b" % own, x) for x in s.body[j:i]):
            return None
        o = s.copy()
        v = own or o.new()
        if not own:
            o.decl.append("%s %s;" % (m.group(1), v))
        o.body = s.body[:j] + ["%s = %s;" % ("(&%s)[0]" % v if thru else v, e)] + s.body[j:i] + ["*(%s*)%s = %s;" % (m.group(1), m.group(2), v)] + s.body[i + 1:]
        return o
    return f


def through(v):
    """the local v is set through its address (an out parameter or `this` of an inlined function): it keeps its value,
    GoptSingleUseCopyProp 1010c770 does not move it to its only use"""
    def f(s):
        T, rx = s.type(v), re.compile(r"^(auto )?%s = (.+);$" % v)
        at = [k for k, x in enumerate(s.body) if rx.match(x)]
        if not at or T[1]:
            return None
        o = s.copy()
        for k in at:
            m = rx.match(s.body[k])
            if m.group(1):
                if len(at) > 1:
                    return None
                t = "__m128" if m.group(2).startswith(("_mm_", "*(__m128*)")) and not re.match(r"^_mm_cvts\w\d*_|^_mm_extract|^_mm_movemask", m.group(2)) else \
                    (re.match(r"^\*?\((\w+)\*?\)", m.group(2)) or [None, None])[1]
                if t not in SIZE:
                    return None
                o.decl.append("%s %s;" % (t, v))
            o.body[k] = "(&%s)[0] = %s;" % (v, m.group(2))
        return o
    return f


def moved(x, v, X):
    """the line x with the address X in place of the pointer v"""
    x = re.sub(r"\(\(s8\)%s \+ (-?\d+)i64\)" % v, lambda m: plus(X, int(m.group(1))), x)
    return re.sub(r"\(s8\)%s\b" % v, lambda m: X, x)


def lasts(s):
    """[(first line of a tail in front of a return, its length, first line of the same statements at the end of the function, v, X)]:
    equal but for a pointer v that is X in the first"""
    B, out = s.body, []
    e = len(B)
    while e and B[e - 1] == "}":
        e -= 1
    fin = B[e - 1] if e and B[e - 1].startswith("return") else "return;"
    e -= B[e - 1].startswith("return") if e else 0
    for r in [i for i, x in enumerate(B[:max(0, e - 1)]) if x == fin]:
        best = None
        for n in range(1, 7):
            if r - n < 0 or e - n <= r or not rcwhole.simple(B[r - n]) or not rcwhole.simple(B[e - n]):
                break
            S, T = B[r - n:r], B[e - n:e]
            for v in dict.fromkeys(re.findall(r"\(s8\)(v\d+)\b", " ".join(T))):
                if s.type(v)[0] != "P":
                    continue
                k = next((k for k in range(n) if S[k] != T[k]), None)
                m = re.search(r"\(s8\)%s\b" % v, T[k]) if k is not None else None
                if not m or not T[k][m.end():] or not S[k].startswith(T[k][:m.start()]):
                    continue
                j = rcwhole.CASTS.match(S[k][m.start():]).end() + m.start()
                j = rcmem.close(S[k], j) + 1 if S[k][j:j + 1] == "(" else j + re.match(r"&?\w*", S[k][j:]).end()
                X = S[k][m.start():j]
                if X and rcwhole.whole(X) and all(moved(y, v, X) == x for x, y in zip(S, T)):
                    best = (r - n, n, e - n, v, X)
        if best:
            out.append(best)
    return out


def onetail(q, named=False):
    """two ways end with the same statements for another object: the source set the pointer and went on to the common end
    (`p = next; } .. p->next = -2; --n;`); FgEarlyTailDup copied the end and the pointer's value went into the copy.
    named: the address was in a pointer from its first use on (`next = &a[k]; *p = *next; p = next;`)"""
    def f(s):
        if q not in lasts(s):
            return None
        i, n, t, v, X = q
        o, B = s.copy(), s.body
        m = re.match(r"^(L\d+): ;$", B[t - 1])
        L = m.group(1) if m else "L%d" % (1 + max([int(x) for x in re.findall(r"\bL(\d+)\b", "\n".join(B))] + [0]))
        A, S = B[:i], X
        if named:
            c = re.match(r"^\((.*) \+ (-?\d+)i64\)$", X)
            E, k = (c.group(1), int(c.group(2))) if c and rcwhole.whole(c.group(1)) else (X, 0)
            j = i
            while j and rcwhole.simple(B[j - 1]):
                j -= 1
            at = [g for g in range(j, i) if E in B[g]]
            if not at or re.match(r"^\(s8\)&?\w+$", E):
                return None
            w = o.new()
            o.decl.append("P %s;" % w)
            S = "(s8)" + w

            def f1(x):
                x = re.sub(re.escape("(" + E) + r" \+ (-?\d+)i64\)", lambda z: plus(S, int(z.group(1)) - k), x)
                return x.replace(E, plus(S, -k))
            A = B[:at[0]] + ["%s = (P)%s;" % (w, X)] + [f1(x) for x in B[at[0]:i]]
        o.body = A + ["%s = (P)%s;" % (v, S), "goto %s;" % L] + B[i + n + 1:t] + ([] if m else [L + ": ;"]) + B[t:]
        return o
    return f


def alternatives(s):
    """[(kind, name, function)]"""
    M = []
    for q in lasts(s):
        M.append(("tail", "one end for two, %s = %s" % (q[3], q[4][:40]), onetail(q)))
        M.append(("tail", "one end for two, pointer for %s = %s" % (q[3], q[4][:40]), onetail(q, True)))
    if back(s) is not None:
        M.append(("byret", "returned by value", returned()))
        M.append(("byret", "returned by value, plain", returned(True)))
    B = s.body
    for ln in dict.fromkeys(B):
        m = CLINE.match(ln)
        if m:
            M.append(("whole", "fields " + m.group(4)[:30], cut(ln)))
            if m.group(2) == "4":
                M.append(("whole", "fields f4 " + m.group(4)[:30], cut(ln, True)))
    R = runs_(s, PLAIN, lambda m: m.group(1) == m.group(3) and m.group(1) in ("s4", "u4") and base(m.group(4)), shift)
    for r in R:
        M.append(("copyf", "floats " + B[r[0]][:40], floats([B[i] for i in r])))
    F = [x for x in B for m in [PLAIN.match(x)] if m and m.group(1) == m.group(3) and m.group(1) in ("s4", "u4")]
    if len(F) > (len(R[0]) if len(R) == 1 else 0):
        M.append(("copyf", "all copies floats", floats(F)))
    V = [x for x in dict.fromkeys(B) if "*(__m128*)" in x and x.endswith(";") and not x.startswith("return")]
    if V:
        C = [x for x in V if VCOPY.match(x)]
        if C:
            M.append(("mmcopy", "copies by intrinsics", intrinsics(C)))
        if len(V) > len(C):
            M.append(("mmcopy", "all by intrinsics", intrinsics(V)))
            M.append(("mmcopy", "loads by intrinsics", intrinsics(V, store=False)))
        for x in V if 1 < len(V) < 9 else ():
            M.append(("mmcopy", "by intrinsics " + x[:40], intrinsics([x])))
            M.append(("mmcopy", "load by intrinsic " + x[:40], intrinsics([x], store=False)))
    for v in dict.fromkeys(m.group(1) for x in B for m in [re.match(r"^(?:auto )?(v\d+) = ", x)] if m):
        t = s.type(v)[0]
        if not any("&" + v in x for x in B) and (t in ("f4", "f8", "__m128") or t is None and any(re.match(r"^auto %s = (?:_mm_|\*\(__m128\*\)|\*?\(f[48]\*?\))" % v, x) for x in B)):
            M.append(("thru", "%s set through its address" % v, through(v)))     # (numbers: `keep` does the same)
    for r in gathered(s):
        L = [x[3] for x in r]
        if len(set(L)) < len(L) or len(L) > 8:
            continue
        P = [L] + ([L[:k] for k in range(2, len(L))] + [L[k:] for k in range(1, len(L) - 1)] if len(L) < 6 else [])
        for q in P:
            q = sorted(q, key=B.index)
            if not all(PLAIN.match(x) for x in q):
                M.append(("built", "built %d %s" % (len(q), q[0][:40]), built(q)))
                M.append(("built", "built early %d %s" % (len(q), q[0][:40]), built(q, 1)))
                M.append(("built", "built first %d %s" % (len(q), q[0][:40]), built(q, 2)))
    for r in runs_(s, STORE, lambda m: m.group(1) in SIZE, lambda m: 0):
        L = [B[i] for i in r]
        if len(set(L)) < len(L) or len(L) > 8:
            continue
        if any(not re.match(r"^(?:\(\w+\))*(?:v\d+|a\d+|-?[\d.]+\w*)$", STORE.match(x).group(3)) for x in L):
            M.append(("values", "values first " + L[0][:40], values(L)))
    for x in dict.fromkeys(B):
        m = VSTORE.match(x)
        if m and rcwhole.whole(m.group(2)):
            M.append(("object", "value in an object " + x[:60], values([x], True)))
        m = m or STORE.match(x)
        if m and m.group(1) in ("__m128", "f4") and not re.match(r"^v\d+$", m.group(3)) and rcwhole.whole(m.group(2)):
            M.append(("early", "value first " + x[:50], sooner(x)))
            k = B.index(x)
            for y in [y for y in B[max(0, k - 12):k] if re.match(r"^(?:auto )?v\d+ = _mm_", y)][-3:]:
                M.append(("early", "value of %s before %s" % (x[:40], y[:24]), sooner(x, y)))
            for v in list(dict.fromkeys(re.findall(r"(?<![\w.&])v\d+\b(?!\.)", m.group(3))))[:6]:
                if s.type(v)[0] == m.group(1) and dies(s, x, v):
                    M.append(("object", "back into %s, %s" % (v, x[:50]), inplace(x, v)))
                    M.append(("early", "first back into %s, %s" % (v, x[:50]), sooner(x, None, v)))
                    for y in [y for y in B[max(0, k - 12):k] if re.match(r"^(?:auto )?v\d+ = _mm_", y)][-3:]:
                        M.append(("early", "back into %s before %s" % (v, y[:24]), sooner(x, y, v)))
    return M
