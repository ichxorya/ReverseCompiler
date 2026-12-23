"""rcwhole: neighbouring member copies of a printed text put back into one struct copy.

Inverse of LoMBAssign 10045f80 (called from Lower): the copy of a class object is ONE row 0x525 up to the end of the
optimizer and is cut into moves behind it, so the optimizer never sees the pieces and the scheduler gets them side by side.
How it is cut depends on the alignment and the size of the type (measured, sizes 2..136):
  1, 2, 4, 8 bytes            one move (LoTrulySmallMB)
  alignment 1 or 2            moves of 8 bytes, then one of 4, 2, 1 for the rest
  alignment 4                 moves of 4 bytes
  alignment 8                 moves of 8 bytes
  alignment 16                movaps
  64 bytes into or out of a local object: movups, two loads in front of two stores
A float member copied by hand or by a constructor goes through an xmm register, so f4 / f8 copies are never such pieces.
A local struct that is set member by member and copied whole (a pointer to a member function and its 4-byte offset, for
example) keeps in memory only what is read back in another width; a member read in the width it was set in is forwarded
behind the optimizer and its cell never appears: a store of a plain value next to such pieces is that member."""
import re

import rcmem

SIZE = {"s1": 1, "u1": 1, "s2": 2, "u2": 2, "s4": 4, "u4": 4, "s8": 8, "u8": 8, "P": 8, "__m128": 16, "__m128i": 16}
CASTS = re.compile(r"^(?:\((?:P|[su]\d)\))*")
FIELD = re.compile(r"^(v\d+)\.(?:m(\d+)_(\w+?)_(\d+)\.f|o(\d+))$")
PLACE = re.compile(r"^\*\((\w+)\*\)(.*)$")
ASSIGN = re.compile(r"^(?:auto )?(.+?) = (?!=)(.+);$")
MOVUPS = re.compile(r"^_mm_storeu_ps\(\(float ?\*\)(.+), _mm_loadu_ps\(\(float const ?\*\)(.+)\)\);$")
LOOK = 4                                                      # other statements between two pieces, at most


def whole(e):
    """is e one operand: casts, then a name or one bracket"""
    x = e[CASTS.match(e).end():]
    return bool(re.match(r"^&?\w+$", x)) or x.startswith("(") and rcmem.close(x, 0) == len(x) - 1


def place(e, ctx=None):
    """(address text, width) of a plain place in memory"""
    m = re.match(r"^DAT_([0-9a-f]+)$", e)
    if m:
        return ("(s8)&" + e, ctx.gs[m.group(1)]) if ctx and ctx.gs.get(m.group(1)) else None
    m = PLACE.match(e)
    if m:
        return (m.group(2), SIZE[m.group(1)]) if m.group(1) in SIZE and whole(m.group(2)) else None
    m = FIELD.match(e)
    if m and m.group(3) != "5":
        return "((s8)&%s + %si64)" % (m.group(1), m.group(2) or m.group(5)), int(m.group(4) or (ctx.wide(m.group(1), int(m.group(5))) if ctx else 1))
    return None


def simple(ln):
    return ln.endswith(";") and not re.match(r"^(return|goto|break|continue|L\d+:|\}|\{|do\b|for\b|while\b|if\b|switch|case|default)", ln)


def pieces(s):
    """copies of one place to another: (stretch, load line, store line, source, target, width, kind); stores of values"""
    B, out, val, n, st, sets = s.body, [], {}, {}, 0, []
    ctx = rcmem.Ctx(s.head, B, s.decl)
    ctx.wide = lambda v, o: member(s, v, o)
    for ln in B:
        for v in re.findall(r"(?<![\w.&])v\d+\b", ln):
            n[v] = n.get(v, 0) + 1
    for i, ln in enumerate(B):
        if not simple(ln):
            st, val = st + 1, {}
            continue
        m = MOVUPS.match(ln)
        if m and whole(m.group(1)) and whole(m.group(2)):
            out.append((st, i, i, m.group(2), m.group(1), 16, "u"))
            continue
        m = ASSIGN.match(ln)
        if not m:
            continue
        d, e = m.group(1), m.group(2)[CASTS.match(m.group(2)).end():]
        p = place(e, ctx)
        if re.match(r"^v\d+$", d):
            if p and n[d] == 2:
                val[d] = (i, p)
            continue
        q = place(d, ctx)
        if q and "f" not in d.split("*")[0]:
            sets.append((st, i, q[0], q[1]))
        if q and p and p[1] == q[1]:
            out.append((st, i, i, p[0], q[0], p[1], ""))
        elif q and e in val and val[e][1][1] == q[1]:
            out.append((st, val[e][0], i, val[e][1][0], q[0], q[1], ""))
    return out, ctx, sets


def cuts(W):
    """does LoMBAssign cut a struct into pieces of these widths: name of the member type"""
    if len(W) < 2:
        return None
    if set(W) == {4}:
        return "s4" if len(W) > 2 else None
    if set(W) == {8}:
        return "s8"
    if set(W) == {16}:
        return "__m128"
    k = 0
    while k < len(W) and W[k] == 8:
        k += 1
    r = W[k:]
    return "char" if r == sorted(set(r), reverse=True) and set(r) <= {4, 2, 1} else None


def groups(s):
    """[(pieces of one struct copy, member type)]"""
    P, ctx, sets = pieces(s)
    G = {}
    for st, i, j, x, y, w, k in P:
        a, b = ctx.addr(x), ctx.addr(y)
        G.setdefault((st, a[0], b[0], b[1] - a[1], k), []).append((a[1], w, i, j, x, y))
    out = []
    used = {}
    for ln in s.body:
        for _w, a, o, n in rcmem.refs(ln, ctx):
            if a[:1] == "L":
                used.setdefault(a, set()).update(range(o, o + n))
        for m in re.finditer(r"(?<![\w&])(v\d+)\.(?:\w+\.)*?(?:m(\d+)_\w+?_(\d+)|o(\d+))\b", ln):
            o = int(m.group(2) or m.group(4))
            used.setdefault("L" + m.group(1), set()).update(range(o, o + int(m.group(3) or 1)))
    for (st, a, b, d, k), L in G.items():
        if a[:1] == "L" and not k:                            # members of the local struct that never reached memory
            n = span(s, a[1:])
            for t, i, y, w in sets:
                o = ctx.addr(y)
                if t == st and o[0] == b and 0 <= o[1] - d < n and not used.get(a, set()) & set(range(o[1] - d, o[1] - d + w)):
                    L.append((o[1] - d, w, i, i, "", y))
        L = sorted(L)
        R = [[L[0]]]
        for p in L[1:]:
            q = R[-1][-1]
            if p[0] == q[0] + q[1] and abs(p[3] - q[3]) <= LOOK + 1:
                R[-1].append(p)
            else:
                R.append([p])
        for r in R:
            C = []
            if k == "u":
                C = [r[x:x + 4] for x in range(0, len(r) - 3, 4)] if len(r) > 3 else []
                out += [(c, "s8") for c in C if a[:1] == "L" or b[:1] == "L"]
                continue
            if cuts([p[1] for p in r]):
                C.append(r)
            u = [[r[0]]]
            for p in r[1:]:
                if p[1] == u[-1][-1][1]:
                    u[-1].append(p)
                else:
                    u.append([p])
            for c in u:
                if c != r and cuts([p[1] for p in c]):
                    C.append(c)
                if c[0][1] == 4 and len(c) > 5:
                    for m in (3, 4):
                        if len(c) % m == 0:
                            C += [c[x:x + m] for x in range(0, len(c), m)]
                if c[0][1] == 8 and len(c) > 3:
                    for m in (2, 3):
                        if len(c) % m == 0:
                            C += [c[x:x + m] for x in range(0, len(c), m)]
            out += [(c, cuts([p[1] for p in c])) for c in C]
    return out


def span(s, v):
    """size of the frame object v"""
    for ln in s.head:
        m = re.search(r"^// frame.*\b%s:-?\d+:(\d+)" % v, ln)
        if m:
            return int(m.group(1))
    return 0


def source(c):
    """address of the copied struct"""
    o, x = next((p[0], p[4]) for p in c if p[4])
    return x if o == c[0][0] else re.sub(r"[+-] -?\d+i64\)$", "+ %di64)" % c[0][0], x)


def key(c):
    return source(c), c[0][5], tuple(p[1] for p in c)


def one(k, how):
    """the group with key k becomes one struct copy; how: at the last piece, at the first, or through a local object"""
    def f(s):
        c = next(((c, t) for c, t in groups(s) if key(c) == k), None)
        if c is None:
            return None
        c, t = c
        B = s.body
        lines = {p[2] for p in c} | {p[3] for p in c}
        lo, hi = min(lines), max(lines)
        other = [i for i in range(lo, hi) if i not in lines]
        ctx = rcmem.Ctx(s.head, B, s.decl)
        n = sum(p[1] for p in c)
        w = {"char": 1, "s4": 4, "s8": 8, "__m128": 16}[t]
        T = "C%d_%d" % (w, n // w)
        x, y = source(c), c[0][5]
        mem = {p[2]: p for p in c if not p[4]}                # stores of values: into the local struct
        if how == "through":
            a, b = max(p[2] for p in c), min(p[3] for p in c)
            if mem or a >= b or any(rcmem.clash(B[i], B[o], ctx) for i in {p[2] for p in c} for o in other if i < o < a) or \
                    any(rcmem.clash(B[j], B[o], ctx) for j in {p[3] for p in c} for o in other if b < o < j):
                return None
            v = s.new()
            new = {a: "auto %s = *(%s*)%s;" % (v, T, x), b: "*(%s*)%s = %s;" % (T, y, v)}
        else:
            at = hi if how == "late" else lo
            for i in lines:
                for o in other:
                    if min(i, at) < o < max(i, at) and rcmem.clash(B[i], B[o], ctx):
                        return None
            if mem and how != "late":
                return None
            new = {}
            for i, p in mem.items():
                e = ASSIGN.match(B[i])
                q = "*(%s*)%s = %s;" % ({1: "s1", 2: "s2", 4: "s4", 8: "s8"}[p[1]], re.sub(r"\+ \d+i64\)$", "+ %di64)" % p[0], x), e.group(2))
                new[i] = q
            new[at] = "\n".join(filter(None, [new.get(at), "*(%s*)%s = *(%s*)%s;" % (T, y, T, x)]))
        o = s.copy()
        o.body = [x for i, ln in enumerate(B) if i in new or i not in lines for x in new.get(i, ln).split("\n")]
        d = "struct %s { %s m[%d]; };" % (T, t, n // w)
        if d not in o.head:
            at = max([i for i, ln in enumerate(o.head) if ln.startswith("typedef")] or [-1]) + 1
            o.head = o.head[:at] + [d] + o.head[at:]
        return o
    return f


def certain(s):
    """the text with the copies the frame proves: a member of a local struct is read wider than it was set, or read
    without having been set, only when the struct is copied whole"""
    for _ in range(8):
        sets, reads = {}, {}
        for ln in s.body:
            m = ASSIGN.match(ln)
            for f in re.finditer(r"(?<![\w&])(v\d+)\.(?:m(\d+)_\w+?_(\d+)\.f|o(\d+))", ln):
                w = int(f.group(3) or 0) or member(s, f.group(1), int(f.group(4)))
                (sets if m and f.start() == 0 and m.group(1) == f.group(0) else reads).setdefault(
                    f.group(1), set()).add((int(f.group(2) or f.group(4)), w))
        done = False
        for c, _t in groups(s):
            for p in c:
                m = re.match(r"^\(\(s8\)&(v\d+) \+ (\d+)i64\)$", p[4])
                if not m:
                    continue
                a, o, S = m.group(1), int(m.group(2)), sets.get(m.group(1), set())
                L = [(x, w) for x, w in S if x < o + p[1] and o < x + w]
                if L and all(w >= p[1] and x <= o for x, w in L) or not L and any("&" + a in ln for ln in s.body):
                    continue
                r = one(key(c), "late")(s)
                if r is not None and r.body != s.body:
                    s, done = r, True
                    break
            if done:
                break
        if not done:
            break
    return s


def every(s, least=2):
    """the text with every run of neighbouring member copies as one struct copy, the longest runs first"""
    for _ in range(12):
        for c, _t in sorted(groups(s), key=lambda g: -len(g[0])):
            if len(c) < least or any(not p[4] for p in c):
                continue
            r = one(key(c), "late")(s)
            if r is not None and r.body != s.body:
                s = r
                break
        else:
            break
    return s


def member(s, v, o):
    """width of the member o<o> of the frame object v"""
    m = next((re.match(r"^(?:struct \{ )?(U_v\d+)", d.strip()) for d in s.decl if re.search(r"\b%s;" % v, d)), None)
    if m:
        for ln in s.head:
            q = re.search(r"\b%s \{(.*)" % m.group(1), ln) and re.search(r"\b(\w+) o%d;" % o, ln)
            if q:
                return SIZE.get(q.group(1), 8)
    return 8


def alternatives(s):
    """[(kind, name, function)]"""
    M, had = [], set()
    for c, _t in groups(s):
        k = key(c)
        if k in had:
            continue
        had.add(k)
        lines = {p[2] for p in c} | {p[3] for p in c}
        gap = len(lines) <= max(lines) - min(lines)
        nm = "%s <- %s %s" % (k[1][:24], k[0][:24], "".join("%x" % w if w < 16 else "x" for w in k[2]))
        M.append(("whole", "whole " + nm, one(k, "late")))
        if gap:
            M.append(("whole", "whole early " + nm, one(k, "early")))
            if any(p[2] != p[3] for p in c):
                M.append(("whole", "whole through " + nm, one(k, "through")))
    return M
