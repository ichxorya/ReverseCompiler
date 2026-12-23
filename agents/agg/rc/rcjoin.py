"""rcjoin: one call the compiler made of two

`if (c) v = X; else v = Y; f(.., v, ..);` becomes a conditional move (SsaSearchCmovs, in front of register allocation).  So a
fork of the final code whose two arms only load the same argument registers did not exist at that time: the two arms held a call
each, and the tails that are equal were joined behind register allocation (the branch pass FgTryTailMerge).  The text gets the
statement back in both arms, with the load of the function's address that stands in front of the fork.

  diamonds(fn)    number of such forks in the bytes
  both(text, n)   the text; n = how many forks it may have
Switched off by the option fork="0" or RCOBJ_fork=0.
"""
import re

import rcalt
import rcdtor

ARG = ("rcx", "rdx", "r8", "r9")
SET = re.compile(r"^(v\d+) = (.*);$")


def diamonds(fn):
    ins, B = fn.ins, {b.idx: b for b in fn.blocks}

    def arm(b):
        """{register: source} of a block that only fills argument registers, else None"""
        out = {}
        for k in range(b.start, b.end):
            x = ins[k]
            if x.mn == "jmp" and k == b.end - 1 or x.mn == "nop":
                continue
            o = x.ops
            if len(o) != 2 or o[0].k != "r" or o[0].reg not in ARG or o[0].reg in out:
                return None
            if not (x.mn == "mov" and o[1].k in "ri" or x.mn == "xor" and o[1].k == "r" and o[1].reg == o[0].reg or
                    x.mn == "lea" and not o[1].index and (o[1].base == "rsp" or not o[1].base)):      # the address of a variable
                return None
            out[o[0].reg] = x
        return out
    n = 0
    for b in fn.blocks:
        if b.term != "jcc" or len(b.succ) != 2:
            continue
        x, y = B[b.succ[0]], B[b.succ[1]]
        if x is y or len(x.pred) != 1 or len(y.pred) != 1 or len(x.succ) != 1 or x.succ != y.succ:
            continue
        p, q = arm(x), arm(y)
        if not p or not q or set(p) != set(q):
            continue
        J = B[x.succ[0]]
        call = next((k for k in range(J.start, J.end) if ins[k].mn in ("call", "jmp")), None)
        if call is not None and not any(ins[k].ops and ins[k].ops[0].k == "r" and ins[k].ops[0].reg in p and ins[k].mn not in ("cmp", "test")
                                        for k in range(J.start, call)):
            n += 1
    return n


def both(t, n):
    import rcobj
    w = rcobj.split(t)
    if w is None:
        return t
    tree = rcalt.parse(w[4])
    lines = "\n".join(rcalt.lines(tree))
    hits = []

    def uses(v, tx):
        return len(re.findall(r"\b%s\b" % v, tx))

    def go(L):
        i = 0
        while i < len(L):
            x = L[i]
            if isinstance(x, list):
                go(x[1])
                go(x[2] or [])
                q = L[i + 1] if i + 1 < len(L) else None
                if x[0].startswith("if (") and x[2] and isinstance(q, str) and not re.match(r"^(?:goto|L\d+:)", q):
                    a = [SET.match(z) if isinstance(z, str) else None for z in x[1]]
                    b = [SET.match(z) if isinstance(z, str) else None for z in x[2]]
                    if all(a) and all(b) and sorted(m.group(1) for m in a) == sorted(m.group(1) for m in b) and len(a) <= 2:
                        V = [m.group(1) for m in a]
                        c = [z for z in rcdtor.calls(q, {}) if all(any(uses(v, y) for y in z[2]) for v in V)]
                        if c and all(uses(v, lines) == 3 and uses(v, q) == 1 for v in V):
                            hits.append((L, i, a, b, q))
            i += 1
    go(tree)
    if not hits or len(hits) > n:
        return t
    for L, i, a, b, q in hits:
        j = next(k for k in range(len(L)) if L[k] is not None and k + 1 < len(L) and L[k + 1] is q and isinstance(L[k], list))
        x = L[j]
        m = SET.match(L[j - 1]) if j and isinstance(L[j - 1], str) else None
        if m and re.match(r"^%s?\*\(s8\*\)\(s8\)\w+$" % r"(?:\((?:s8|P)\))", m.group(2)) and uses(m.group(1), lines) == 2 and uses(m.group(1), q) == 1:
            q = re.sub(r"\(s8\)%s\b" % m.group(1), lambda _m: re.sub(r"^\((?:s8|P)\)", "", m.group(2)), q)
            del L[j - 1]
            j -= 1

        def put(S, q=q):
            z = q
            for m in S:
                e = m.group(2)
                z = re.sub(r"\b%s\b" % m.group(1), lambda _m: e if re.fullmatch(r"(?:\(\w+\))*\w+", e) else "(%s)" % e, z)
            return [z]
        L[j] = [x[0], put(a), put(b), x[3]]
        del L[j + 1]
    k = next(k for k, x in enumerate(t.split("\n")) if rcobj.SIG.match(x))
    T = t.split("\n")
    B = rcalt.lines(tree)
    gone = [d for d in w[3] if re.search(r"\bv\d+;$", d) and not uses(re.search(r"\b(v\d+);$", d).group(1), "\n".join(B))]
    return "\n".join(T[:k + 2] + ["    " + x for x in [d for d in w[3] if d not in gone] + B] + ["}"]) + "\n"
